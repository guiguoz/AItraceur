"""Terrain et sites d'une carte enregistrée, calculés une fois puis relus.

Le calcul prend de 1 à 25 s selon la carte. Son résultat est rangé sous une clé qui dépend de
tout ce qui peut le changer : la carte, les choix du traceur, les observations, et le code.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import threading
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import shapely
from pyproj import Transformer
from shapely.geometry import MultiPolygon, Polygon

import aitraceur
from aitraceur.levels.ffco import Color, map_limit
from aitraceur.levels.map_limit import MapMeasures, max_color, measure_map, reason_fr
from aitraceur.mapmodel.package import MapPackage
from aitraceur.sites.extract import extract_sites
from aitraceur.sites.lines import LineIndex
from aitraceur.sites.model import Site
from aitraceur.symbols.classify import MapReading
from aitraceur.terrain.layers import Terrain, build_terrain
from aitraceur.terrain.reach import compute_reachability, inaccessible_geom
from api.v2 import storage
from api.v2.reading import read_stored_map

OBSERVATIONS = "observations.json"
COURSE_AREA = "course_area.json"
FLAG_DECISIONS = "flag_decisions.json"
MAX_COLOR = "max_color.json"

LAYERS = ("forbidden", "impassable", "inaccessible", "mapped")
_FLAGGED = "flagged:"
_BUILDINGS = "buildings"

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


class MapNotReady(ValueError):
    """La carte ne permet pas encore le calcul ; le message est destiné au traceur."""


@dataclass(frozen=True)
class TerrainData:
    epsg: int
    summary: Mapping
    sites: tuple[Site, ...]
    geoms: Mapping[str, MultiPolygon]   # mètres, dans le système de la carte

    @property
    def buildings(self) -> MultiPolygon:
        return self.geoms[_BUILDINGS]

    def flagged(self) -> dict[str, MultiPolygon]:
        return {k.removeprefix(_FLAGGED): g for k, g in self.geoms.items() if k.startswith(_FLAGGED)}


def terrain_data(map_id: str) -> TerrainData:
    """Terrain de la carte ; recalculé seulement si quelque chose a changé."""
    with _locks_guard:
        lock = _locks.setdefault(map_id, threading.Lock())
    with lock:   # l'interface demande plusieurs calques à la fois : un seul calcul
        path = storage.map_dir(map_id) / f"terrain_{state_key(map_id)}.json.gz"
        if path.exists():
            return _read(path)
        data = _compute(map_id)
        for old in path.parent.glob("terrain_*.json.gz"):
            old.unlink()
        _write(path, data)
        return data


def map_level(map_id: str) -> dict | None:
    """Couleur la plus difficile que la carte permet, et pourquoi ; `None` pour une carte de ville.
    Le choix du traceur prime sur la mesure."""
    found = terrain_data(map_id).summary["level_measures"]
    if found is None:
        return None
    measures, limit = MapMeasures(**found), map_limit()
    measured, chosen = max_color(measures, limit), storage.load_json(map_id, MAX_COLOR)
    return {
        "max_color": Color(chosen or measured).value, "measured": measured.value, "chosen": chosen,
        "reason_fr": reason_fr(measures, limit),
    }


def line_index(map_id: str) -> LineIndex:
    """Lignes à suivre de la carte. Gardées en mémoire : les relire prend quelques secondes."""
    return _line_index(map_id, state_key(map_id))


@lru_cache(maxsize=2)
def _line_index(map_id: str, key: str) -> LineIndex:
    pkg, reading, _ = read_stored_map(map_id)
    return LineIndex(pkg, reading, terrain_data(map_id).geoms["mapped"])


# ---------------------------------------------------------------------------
# Calcul
# ---------------------------------------------------------------------------

def choices(map_id: str) -> dict:
    """Choix du traceur qui changent le terrain : arguments de `usable_terrain`."""
    return {
        "course_ring": storage.load_json(map_id, COURSE_AREA),
        "flag_decisions": storage.load_json(map_id, FLAG_DECISIONS, {}),
    }


def _compute(map_id: str) -> TerrainData:
    pkg, reading, _ = read_stored_map(map_id)
    return compute(
        pkg, reading, **choices(map_id),
        observations=storage.load_json(map_id, OBSERVATIONS, []),
    )


def compute(
    pkg: MapPackage,
    reading: MapReading,
    *,
    course_ring: list | None = None,
    flag_decisions: Mapping[str, str] | None = None,
    observations: Iterable[Mapping] = (),
) -> TerrainData:
    """Terrain et sites d'une carte lue. `course_ring` : zone de course, [[lng, lat], …]."""
    terrain = usable_terrain(pkg, reading, course_ring=course_ring, flag_decisions=flag_decisions)
    reach = compute_reachability(terrain)
    sites = extract_sites(pkg, reading, terrain, reach, observations=observations)
    closed = inaccessible_geom(terrain, reach)
    cell = terrain.grid.cell_area_m2
    measures = measure_map(pkg, reading, terrain, map_limit())
    summary = {
        "standard": reading.detection.standard,
        "resolution_m": terrain.grid.res_m,
        "policy": terrain.choice.policy,
        "reason": terrain.choice.reason,
        "grid": [terrain.grid.n_rows, terrain.grid.n_cols],
        "area_m2": {
            "passable": round(float(terrain.passable.sum() * cell)),
            "forbidden": round(float((terrain.forbidden & terrain.mapped).sum() * cell)),
            "impassable": round(float((terrain.impassable & terrain.mapped).sum() * cell)),
            "inaccessible": round(float(terrain.passable.sum() * cell) - sum(reach.area_m2[k] for k in (reach.main_label, *reach.other_labels))),
        },
        "n_components": reach.n_components,
        "warnings": list(terrain.warnings),
        "narrow_access": [list(xy) for xy in reach.narrow_access],
        "flags": sorted(terrain.flagged_geom),
        "level_measures": asdict(measures) if measures is not None else None,
    }
    geoms = {
        "forbidden": terrain.forbidden_geom,
        "impassable": terrain.impassable_geom,
        "inaccessible": closed,
        "mapped": terrain.mapped_geom,
        _BUILDINGS: terrain.building_geom,
        **{_FLAGGED + flag: geom for flag, geom in terrain.flagged_geom.items()},
    }
    return TerrainData(pkg.georef.epsg, summary, tuple(sites), geoms)


def usable_terrain(
    pkg: MapPackage, reading: MapReading, *, course_ring: list | None, flag_decisions: Mapping[str, str] | None,
) -> Terrain:
    """Terrain de la carte, ou `MapNotReady` avec ce qui manque."""
    if not pkg.georef.georeferenced or pkg.georef.epsg is None:
        raise MapNotReady("La carte n'est pas géoréférencée : impossible de la placer sur le terrain.")
    if reading.detection.standard is None:
        raise MapNotReady("La norme de la carte n'est pas reconnue : choisissez-la dans « Lecture de la carte ».")
    try:
        terrain = build_terrain(
            pkg, reading,
            course_area=_course_area(course_ring, pkg.georef.epsg),
            flag_decisions=flag_decisions,
            allow_unresolved=True,   # un symbole en attente est signalé dans les avertissements
        )
    except ValueError as exc:
        raise MapNotReady(str(exc)) from exc
    if not terrain.passable.any():
        raise MapNotReady("Aucun terrain franchissable sur cette carte.")
    return terrain


def _course_area(ring: list | None, epsg: int) -> Polygon | None:
    if not ring:
        return None
    to_map = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    return shapely.make_valid(Polygon(list(zip(*to_map.transform(*zip(*ring))))))


# ---------------------------------------------------------------------------
# Clé et fichiers
# ---------------------------------------------------------------------------

def _code_version() -> str:
    """Empreinte du moteur v2 : toute correction du code ou des tables refait le calcul."""
    root = Path(aitraceur.__file__).parent
    digest = hashlib.sha256()
    for path in sorted((*root.rglob("*.py"), *root.rglob("*.json"))):
        digest.update(path.read_bytes())
    return digest.hexdigest()


_CODE_VERSION = _code_version()


def state_key(map_id: str) -> str:
    """Empreinte de tout ce qui peut changer le terrain de la carte."""
    d = storage.map_dir(map_id)
    digest = hashlib.sha256(_CODE_VERSION.encode())
    for name in ("map_package.json.gz", "forced_standard.txt", COURSE_AREA, FLAG_DECISIONS):
        digest.update(b"|" + ((d / name).read_bytes() if (d / name).exists() else b""))
    relevant = {
        "overrides": storage.load_overrides(map_id),
        "library": storage.load_symbol_library(),
        # La note ou la date d'une observation ne change pas le terrain.
        "observations": [
            [o.get("ocadObjectId"), o.get("status")]
            for o in storage.load_json(map_id, OBSERVATIONS, []) if o.get("status") != "to_verify"
        ],
    }
    digest.update(json.dumps(relevant, sort_keys=True).encode())
    return digest.hexdigest()[:16]


def _write(path: Path, data: TerrainData) -> None:
    raw = {
        "epsg": data.epsg,
        "summary": data.summary,
        "sites": [asdict(s) for s in data.sites],
        "geoms": {k: shapely.to_wkb(g, hex=True) for k, g in data.geoms.items()},
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(json.dumps(raw).encode(), compresslevel=3))
    tmp.replace(path)   # un arrêt en cours d'écriture ne laisse pas de fichier à moitié écrit


def _read(path: Path) -> TerrainData:
    raw = json.loads(gzip.decompress(path.read_bytes()))
    return TerrainData(
        epsg=raw["epsg"],
        summary=raw["summary"],
        sites=tuple(Site(**{k: tuple(v) if isinstance(v, list) else v for k, v in s.items()}) for s in raw["sites"]),
        geoms={k: shapely.from_wkb(g) for k, g in raw["geoms"].items()},
    )


# ---------------------------------------------------------------------------
# WGS84
# ---------------------------------------------------------------------------

def lnglat_converter(epsg: int):
    """Fonction qui convertit une suite de points (x, y) en (lng, lat)."""
    transformer = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:4326", always_xy=True)

    def convert(coords: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
        coords = list(coords)
        if not coords:
            return []
        lngs, lats = transformer.transform([c[0] for c in coords], [c[1] for c in coords])
        return list(zip(lngs, lats))

    return convert
