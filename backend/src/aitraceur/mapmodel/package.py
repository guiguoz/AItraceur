"""
Lecture du paquet de carte aitraceur.mappackage/1.
Convertit le JSON brut en objets Python immutables avec géométries Shapely.
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import shapely
from shapely.geometry import shape as shapely_shape

MAP_PACKAGE_SCHEMA = "aitraceur.mappackage/1"


@dataclass(frozen=True)
class MapSymbol:
    sym_num: int
    code: str
    major: int
    minor: int
    name: str
    kinds: frozenset[str]
    line_width_mm: float | None
    n_objects: int
    #: rang d'impression de l'aplat blanc (0 = par-dessus tout) ; None si ce n'en est pas un,
    #: ou si le paquet date d'avant cette information
    white_fill_order: int | None = None
    #: rang d'impression de la couleur la plus haute du symbole
    top_order: int | None = None
    #: ligne à barbes : 1 si elles sont à gauche du sens de dessin, -1 à droite ; None sans barbe, ou dans un ancien paquet
    tag_side: int | None = None


@dataclass(frozen=True)
class MapObject:
    index: int
    object_index: int | None
    sym_num: int | None
    kind: str           # "P" | "L" | "A"
    geom: shapely.Geometry  # coordonnées en mètres projetés
    bearing_deg: float | None = None    # point : où pointe le haut du symbole ; None dans un ancien paquet


@dataclass(frozen=True)
class GeoRef:
    georeferenced: bool
    epsg: int | None
    scale: int
    easting: float
    northing: float
    grivation_deg: float


@dataclass(frozen=True)
class MapPackage:
    source: dict
    georef: GeoRef
    bbox: tuple[float, float, float, float]
    symbols: Mapping[int, MapSymbol]       # sym_num → MapSymbol
    objects: tuple[MapObject, ...]
    n_repaired: int                        # surfaces réparées par make_valid


def load_map_package(data: bytes | str | Path | dict) -> MapPackage:
    """Accepte JSON brut, JSON gzippé, chemin ou dict déjà parsé.

    Lève ValueError si le schéma est absent ou inconnu, ou si un champ
    obligatoire manque.
    """
    raw = _to_dict(data)

    schema = raw.get("schema")
    if schema != MAP_PACKAGE_SCHEMA:
        raise ValueError(
            f"Schéma inconnu : {schema!r} (attendu {MAP_PACKAGE_SCHEMA!r})"
        )

    for field in ("source", "georef", "bbox", "symbols", "objects"):
        if field not in raw:
            raise ValueError(f"Champ obligatoire manquant : {field!r}")

    georef = _parse_georef(raw["georef"])
    symbols = _parse_symbols(raw["symbols"])
    objects, n_repaired = _parse_objects(raw["objects"])

    bbox_raw = raw["bbox"]
    bbox = (
        float(bbox_raw[0]),
        float(bbox_raw[1]),
        float(bbox_raw[2]),
        float(bbox_raw[3]),
    )

    return MapPackage(
        source=raw["source"],
        georef=georef,
        bbox=bbox,
        symbols=symbols,
        objects=tuple(objects),
        n_repaired=n_repaired,
    )


def to_wgs84(
    pkg: MapPackage, xy: Sequence[tuple[float, float]]
) -> list[tuple[float, float]]:
    """Convertit des coordonnées projetées en (lng, lat) WGS84 via pyproj.

    Lève ValueError si la carte n'est pas géoréférencée.
    """
    if not pkg.georef.georeferenced or pkg.georef.epsg is None:
        raise ValueError("La carte n'est pas géoréférencée : conversion WGS84 impossible.")

    from pyproj import Transformer

    transformer = Transformer.from_crs(
        f"EPSG:{pkg.georef.epsg}", "EPSG:4326", always_xy=True
    )
    result = []
    for x, y in xy:
        lng, lat = transformer.transform(x, y)
        result.append((lng, lat))
    return result


# ---------------------------------------------------------------------------
# Helpers privés
# ---------------------------------------------------------------------------

def _to_dict(data: bytes | str | Path | dict) -> dict:
    if isinstance(data, dict):
        return data
    if isinstance(data, Path):
        data = data.read_bytes()
    if isinstance(data, str):
        data = data.encode()
    # Détection gzip par magic bytes
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return json.loads(data)


def _parse_georef(raw: dict) -> GeoRef:
    return GeoRef(
        georeferenced=bool(raw["georeferenced"]),
        epsg=raw.get("epsg"),
        scale=int(raw.get("scale", 0)),
        easting=float(raw.get("easting", 0.0)),
        northing=float(raw.get("northing", 0.0)),
        grivation_deg=float(raw.get("grivation_deg", 0.0)),
    )


def _parse_symbols(raw: list[dict]) -> Mapping[int, MapSymbol]:
    result: dict[int, MapSymbol] = {}
    for s in raw:
        sym_num = int(s["sym_num"])
        result[sym_num] = MapSymbol(
            sym_num=sym_num,
            code=s["code"],
            major=int(s["major"]),
            minor=int(s["minor"]),
            name=s.get("name", ""),
            kinds=frozenset(s.get("kinds", [])),
            line_width_mm=s.get("line_width_mm"),
            n_objects=int(s.get("n_objects", 0)),
            white_fill_order=s.get("white_fill_order"),
            top_order=s.get("top_order"),
            tag_side=s.get("tag_side"),
        )
    return result


def _parse_objects(raw: list[dict]) -> tuple[list[MapObject], int]:
    objects = []
    n_repaired = 0
    for obj in raw:
        kind = obj["k"]
        geom = _coords_to_shapely(kind, obj["c"])
        if geom is not None and not geom.is_valid:
            geom = shapely.make_valid(geom)
            n_repaired += 1
        objects.append(
            MapObject(
                index=int(obj["i"]),
                object_index=obj.get("oi"),
                sym_num=obj.get("s"),
                kind=kind,
                geom=geom,
                bearing_deg=obj.get("a"),
            )
        )
    return objects, n_repaired


def _coords_to_shapely(kind: str, coords) -> shapely.Geometry | None:
    """Reconstruit la géométrie Shapely depuis les coordonnées du paquet."""
    try:
        if kind == "P":
            return shapely_shape({"type": "Point", "coordinates": coords})
        elif kind == "L":
            return shapely_shape({"type": "LineString", "coordinates": coords})
        elif kind == "A":
            return shapely_shape({"type": "Polygon", "coordinates": coords})
    except Exception:
        return None
    return None
