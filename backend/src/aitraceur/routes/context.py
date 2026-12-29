"""Tout ce qu'il faut pour analyser les jambes d'une carte, et les champs de temps gardés (étape 5.5)."""

from __future__ import annotations

import hashlib
import json
import math
import os
from collections import OrderedDict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import shapely
from scipy import ndimage

from aitraceur.mapmodel.package import MapPackage
from aitraceur.relief.dtm import Dtm
from aitraceur.routes.config import (
    DEFAULT_COST,
    CostConfig,
    RouteConfig,
    corridor_for,
    feature_config,
    route_config,
)
from aitraceur.routes.cost import cost_grid, guided_mask, open_mask
from aitraceur.routes.features import RouteContext
from aitraceur.routes.segments import LineSegments
from aitraceur.routes.timefield import XY, TimeField, time_field, window_around
from aitraceur.sites.lines import LineIndex
from aitraceur.sites.model import Site
from aitraceur.symbols.classify import MapReading
from aitraceur.symbols.roles import Passability
from aitraceur.terrain.config import is_sprint
from aitraceur.terrain.grid import Grid
from aitraceur.terrain.layers import Terrain, usable_semantics
from aitraceur.terrain.rasterize import iter_polygons

HOME_GAP_M = 5.0
"""Entre une maison et la zone interdite qui l'entoure. source="implementation" """

PHYSICAL = "libre"            # clé du coût sans contrainte de ligne

_RADII_M = tuple(round(200 * 1.5**k) for k in range(10))   # 200 m à 7,7 km
"""Rayons des champs : par paliers, pour qu'un champ serve à plusieurs jambes."""


@dataclass
class LegContext:
    sprint: bool
    cost: Mapping[str, np.ndarray]        # PHYSICAL, et une entrée par classes de lignes suivies
    routes: RouteConfig
    features: RouteContext
    multi_level: shapely.Geometry
    fields: FieldStore
    homes: shapely.Geometry = field(default_factory=shapely.MultiPolygon)   # maisons et leurs jardins
    buildings: shapely.Geometry = field(default_factory=shapely.MultiPolygon)
    basins: shapely.Geometry = field(default_factory=shapely.MultiPolygon)  # ville : grandes eaux infranchissables
    _zones: dict[str, np.ndarray] = field(default_factory=dict)

    @property
    def grid(self) -> Grid:
        return self.features.grid

    def zones(self, cost_key: str) -> np.ndarray:
        """Numéro de la zone d'un seul tenant de chaque cellule, 0 si l'on n'y passe pas."""
        if cost_key not in self._zones:
            # Mêmes huit directions que le champ de temps.
            self._zones[cost_key], _ = ndimage.label(np.isfinite(self.cost[cost_key]), np.ones((3, 3)))
        return self._zones[cost_key]

    def connected(self, cost_key: str, a_xy: XY, b_xy: XY) -> bool:
        """Peut-on aller de l'un à l'autre ? Évite de chercher sur toute la carte un chemin qui
        n'existe pas."""
        zones = self.zones(cost_key)
        zone_a, zone_b = (zones[self.grid.cell_of(*p)] for p in (a_xy, b_xy))
        return bool(zone_a == zone_b and zone_a > 0)


@dataclass(frozen=True)
class SharedContext:
    """Contexte à envoyer à d'autres processus : les grandes grilles sont dans des fichiers que tous
    lisent, au lieu d'une copie chacun (plus d'un Go sur une grande carte de ville)."""

    light: LegContext             # sans les grilles
    folder: Path
    keys: tuple[str, ...]

    @classmethod
    def save(cls, ctx: LegContext, folder: Path) -> SharedContext:
        folder.mkdir(parents=True, exist_ok=True)
        for n, key in enumerate(ctx.cost):
            np.save(folder / f"cost_{n}.npy", ctx.cost[key])
            np.save(folder / f"zones_{n}.npy", ctx.zones(key))
        np.save(folder / "speed_class.npy", ctx.features.speed_class)
        np.save(folder / "in_open.npy", ctx.features.in_open)
        nothing = np.empty((0, 0))
        light = replace(
            ctx, cost={}, _zones={}, features=replace(ctx.features, speed_class=nothing, in_open=nothing),
            fields=replace(ctx.fields, cost={}, _ram=OrderedDict()),
        )
        return cls(light, folder, tuple(ctx.cost))

    def load(self) -> LegContext:
        def read(name: str) -> np.ndarray:
            return np.load(self.folder / f"{name}.npy", mmap_mode="r")

        cost = {key: read(f"cost_{n}") for n, key in enumerate(self.keys)}
        return replace(
            self.light, cost=cost, _zones={key: read(f"zones_{n}") for n, key in enumerate(self.keys)},
            features=replace(self.light.features, speed_class=read("speed_class"), in_open=read("in_open")),
            fields=replace(self.light.fields, cost=cost, _ram=OrderedDict()),
        )


def guided_key(classes: Collection[str]) -> str:
    """{"L1", "L2"} → "L1L2"."""
    return "".join(sorted(classes))


def build_context(
    pkg: MapPackage, reading: MapReading, terrain: Terrain, sites: Sequence[Site], *,
    guided: Mapping[str, bool] | None = None,
    cost_config: CostConfig = DEFAULT_COST,
    dtm: Dtm | None = None,
    cache_dir: Path | None = None,
    cache_key: str = "",
) -> LegContext:
    """`guided` : classes de lignes ("L1", "L1L2L3") et si le terrain ouvert guide aussi.
    `cache_key` : empreinte de tout ce qui a produit le terrain."""
    standard = reading.detection.standard
    lines = LineIndex(pkg, reading, terrain.mapped_geom)
    config, res = route_config(standard), terrain.grid.res_m
    corridor = corridor_for(config, res)
    in_open = open_mask(terrain, pkg, reading)
    free = cost_grid(terrain, cost_config)
    cost = {PHYSICAL: free}
    for key, open_counts in (guided or {}).items():
        classes = [key[i:i + 2] for i in range(0, len(key), 2)]
        mask = guided_mask(terrain, lines, classes, open_counts=open_counts, open_mask=in_open, corridor_m=corridor)
        cost[key] = np.where(mask, free, np.float32(np.inf))

    semantics, _ = usable_semantics(reading, allow_unresolved=True)
    slow = [
        (obj.geom, sem.family) for obj in pkg.objects
        if obj.kind == "L" and obj.geom is not None and not obj.geom.is_empty
        and (sem := semantics.get(obj.sym_num)) is not None and sem.passability is Passability.SLOW
    ]
    valid = [s for s in sites if s.rejected is None]
    digest = hashlib.sha256(json.dumps(
        [cache_key, dict(cost_config.speed_ratio), _plain(cost_config),
         sorted((guided or {}).items()), corridor], sort_keys=True,
    ).encode()).hexdigest()[:16]
    water = [
        obj.geom for obj in pkg.objects
        if obj.kind == "A" and obj.geom is not None and (sem := semantics.get(obj.sym_num)) is not None
        and sem.family == "eau" and sem.passability is Passability.IMPASSABLE
    ] if is_sprint(standard) else []
    return LegContext(
        sprint=is_sprint(standard),
        cost=cost,
        routes=config,
        features=RouteContext(
            grid=terrain.grid, speed_class=terrain.speed_class, in_open=in_open,
            segments=LineSegments(lines.lines),
            slow_tree=shapely.STRtree([geom for geom, _ in slow]),
            slow_families=tuple(family for _, family in slow),
            site_xy=np.array([s.xy for s in valid], dtype=float).reshape(-1, 2),
            site_obviousness=np.array([s.obviousness for s in valid], dtype=int),
            site_label=tuple(s.label_fr for s in valid),
            corridor_m=corridor, config=feature_config(standard),
            dtm=dtm, cost=cost_config,
        ),
        multi_level=terrain.flagged_geom.get("multi_niveaux", shapely.MultiPolygon()),
        fields=FieldStore(terrain.grid, cost, None if cache_dir is None else cache_dir / digest),
        homes=homes(terrain),
        buildings=terrain.building_geom,
        basins=_large(water, config.basin_min_m2),
    )


def _large(water: Sequence[shapely.Geometry], min_m2: float) -> shapely.MultiPolygon:
    whole = shapely.union_all(water) if water else shapely.MultiPolygon()
    return shapely.MultiPolygon([p for p in iter_polygons(whole) if p.area >= min_m2])


def homes(terrain: Terrain) -> shapely.MultiPolygon:
    """Zones interdites qui touchent un bâtiment : maisons, fermes et leurs jardins. Un champ, une
    clairière à protéger ou une cabane en pleine forêt n'en sont pas."""
    buildings = terrain.building_geom
    near = [zone for zone in terrain.forbidden_geom.geoms if not buildings.is_empty and zone.distance(buildings) <= HOME_GAP_M]
    return shapely.MultiPolygon(near)


def _plain(config: CostConfig) -> dict:
    return {k: v for k, v in vars(config).items() if isinstance(v, (int, float))}


def radius_for(distance_m: float) -> float:
    """Rayon du champ pour une jambe : une fois et demie sa longueur, au palier supérieur."""
    return next((r for r in _RADII_M if r >= 1.5 * distance_m), math.inf)


def wider(radius_m: float) -> float:
    return next((r for r in _RADII_M if r > radius_m), math.inf)


@dataclass
class FieldStore:
    """Champs de temps, par coût, cellule de départ et rayon. En mémoire les derniers utilisés ;
    sur disque, si un dossier est donné, les autres."""

    grid: Grid
    cost: Mapping[str, np.ndarray]
    folder: Path | None = None
    ram_mb: float = 600
    disk_mb: float = 2000
    mmap: bool = False            # champs lus sans copie : plusieurs processus se les partagent
    n_computed: int = 0
    _ram: OrderedDict = field(default_factory=OrderedDict)

    def get(self, cost_key: str, origin_xy: XY, radius_m: float) -> TimeField:
        cell = self.grid.cell_of(*origin_xy)
        if cell is None:
            raise ValueError(f"Point hors de la carte : {origin_xy}")
        window = window_around(self.grid, cell, None if math.isinf(radius_m) else radius_m)
        key = (cost_key, cell, window)
        if key in self._ram:
            self._ram.move_to_end(key)
            return self._ram[key]
        path = None if self.folder is None else (
            self.folder / cost_key / f"{cell[0]}_{cell[1]}_{'tout' if math.isinf(radius_m) else round(radius_m)}.npy"
        )
        # Le champ part du centre de la cellule : deux points d'une même cellule le partagent.
        origin = self.grid.center_of(*cell)
        if path is not None and path.exists():
            found = TimeField(self.grid, origin, window, np.load(path, mmap_mode="r" if self.mmap else None))
            path.touch()      # le dernier utilisé sera effacé en dernier
        else:
            found = time_field(self.cost[cost_key], self.grid, origin, radius_m=None if math.isinf(radius_m) else radius_m)
            self.n_computed += 1
            if path is not None:
                self._save(path, found.t_s)
                if self.mmap:          # le fichier remplace le tableau : la mémoire reste libre
                    found = TimeField(self.grid, origin, window, np.load(path, mmap_mode="r"))
        self._ram[key] = found
        while len(self._ram) > 1 and sum(f.t_s.nbytes for f in self._ram.values()) > self.ram_mb * 1e6:
            self._ram.popitem(last=False)
        return found

    def release(self) -> None:
        """Oublie les champs en mémoire : leurs fichiers peuvent être effacés."""
        self._ram.clear()

    def _save(self, path: Path, t_s: np.ndarray) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        with tmp.open("wb") as out:
            np.save(out, t_s)
        tmp.replace(path)
        if math.isinf(self.disk_mb):
            return
        files = sorted(self.folder.rglob("*.npy"), key=lambda p: p.stat().st_mtime)
        total = sum(p.stat().st_size for p in files)
        for old in files[:-1]:
            if total <= self.disk_mb * 1e6:
                break
            total -= old.stat().st_size
            old.unlink()
