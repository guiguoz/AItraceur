"""
Pont v1 — traduit le terrain et les sites du moteur v2 vers le vocabulaire du moteur v1.
Hors du paquet aitraceur : connaît les codes internes du moteur v1.

GET /api/v2/maps/{map_id}/v1-inputs
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

import numpy as np
import shapely
from aitraceur.mapmodel.package import MapPackage
from aitraceur.sites.model import Site
from aitraceur.symbols.classify import MapReading
from aitraceur.terrain.layers import usable_semantics
from aitraceur.terrain.rasterize import iter_polygons
from fastapi import APIRouter, HTTPException
from shapely.geometry import MultiPolygon, Polygon, box

from api.v2 import storage
from api.v2.reading import read_stored_map
from api.v2.terrain_store import MapNotReady, TerrainData, lnglat_converter, terrain_data

router = APIRouter()


# ---------------------------------------------------------------------------
# Traductions vers le vocabulaire privé du moteur v1 (tableaux du plan §2.8)
# ---------------------------------------------------------------------------

# Bande interdite autour du terrain dessiné, et taille de ses carreaux. source="implementation"
_OUTSIDE_MARGIN_M = 500.0
_OUTSIDE_TILE_M = 100.0

# genre de site → (code v1, attractiveness)
_PATH_SITES: dict[str, tuple[int, float]] = {
    "jonction":   (401, 0.70),
    "croisement": (401, 0.70),
    "coude":      (404, 0.65),
    "extremite":  (405, 0.60),
}
_SMALL_SURFACE = (301, 0.60)
_OTHER = (301, 0.50)

# (famille, genre de site) → (code v1, attractiveness) pour les lignes autres que les chemins.
# Cours d'eau : codes 211 et 212 des commentaires d'ISOM_ATT (ancien App.jsx).
_LINE_SITES: dict[str, dict[str, tuple[int, float]]] = {
    "ouvrage":    {"coin": (516, 0.50), "extremite": (516, 0.50)},
    "batiment":   {"coin": (521, 0.50), "extremite": (521, 0.50)},
    "relief":     {"coin": (106, 0.80), "extremite": (106, 0.80)},
    "roche":      {"coin": (120, 0.80), "extremite": (120, 0.80)},
    "eau":        {"coin": (211, 0.70), "extremite": (212, 0.65)},
    "vegetation": {"coin": (301, 0.60), "extremite": (301, 0.60)},
}

# Éléments ponctuels : par libellé du registre, puis par famille.
_POINT_SITES_BY_LABEL: tuple[tuple[str, tuple[int, float]], ...] = (
    ("butte", (107, 1.00)),
    ("dépression", (109, 1.00)),
    ("trou d'eau", (209, 0.80)),
    ("trou rocheux", (118, 1.00)),
    ("trou", (109, 1.00)),
    ("groupe de rochers", (119, 1.00)),
    ("falaise", (120, 0.80)),
    ("talus", (106, 0.80)),
    ("arbre remarquable", (416, 0.90)),
)
_POINT_SITES_BY_FAMILY: dict[str, tuple[int, float]] = {
    "relief":     (107, 1.00),
    "roche":      (118, 1.00),
    "eau":        (209, 0.80),
    "batiment":   (521, 0.50),
    "vegetation": (301, 0.60),
    "ouvrage":    (301, 0.60),
}

# Lignes du modèle perceptif v1. Le libellé du registre dit la nature du chemin, que ni
# la vitesse ni la classe de ligne ne distinguent (une route et un sentier sont V1 et L1).
_LINE_CODE_BY_LABEL: dict[tuple[str, str], int] = {
    ("chemin", "route large"): 501,
    ("chemin", "route"): 501,
    ("chemin", "chemin pavé"): 501,
    ("chemin", "chemin pavé / bord de zone pavée / escalier (ISSOM 2007)"): 501,
    ("chemin", "chemin carrossable"): 516,
    ("chemin", "sentier ou chemin non pavé"): 505,
    ("chemin", "chemin"): 505,
    ("chemin", "chemin net"): 505,
    ("chemin", "sentier"): 505,
    ("chemin", "escalier"): 505,
    ("chemin", "sentier peu visible"): 507,
    ("chemin", "chemin peu visible"): 507,
    ("chemin", "layon"): 504,
    ("chemin", "layon, course aisée"): 504,
    ("chemin", "layon, course ralentie"): 504,
    ("chemin", "layon, marche"): 504,
    ("relief", "contour"): 101,
    ("relief", "courbe de niveau"): 101,
    ("relief", "courbe maîtresse"): 102,
    ("relief", "courbe de forme"): 103,
    ("eau", "cours d'eau franchissable"): 305,
    ("eau", "petit cours d'eau franchissable"): 305,
    ("eau", "rigole, cours d'eau saisonnier"): 305,
    ("eau", "eau franchissable"): 305,
    ("eau", "trait de rive (eau infranchissable)"): 306,
    ("eau", "contour de marais (infranchissable)"): 306,
    ("vegetation", "limite de culture nette"): 215,
    ("vegetation", "limite de végétation nette"): 215,
    ("vegetation", "contour de culture"): 215,
}


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------

@router.get("/api/v2/maps/{map_id}/v1-inputs")
def get_v1_inputs(map_id: str) -> dict:
    """Génère les entrées WGS84 compatibles moteur v1."""
    if not storage.package_exists(map_id):
        raise HTTPException(status_code=404, detail=f"Carte inconnue : {map_id!r}")
    try:
        data = terrain_data(map_id)
    except MapNotReady as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    pkg, reading, _ = read_stored_map(map_id)
    return build_v1_inputs(pkg, reading, data)


def build_v1_inputs(pkg: MapPackage, reading: MapReading, data: TerrainData) -> dict:
    """Traduit une carte lue en entrées du moteur v1 (coordonnées WGS84)."""
    to_lnglat = lnglat_converter(data.epsg)
    walls = data.geoms["impassable"].difference(data.buildings)
    blocked = [*iter_polygons(data.geoms["forbidden"]), *iter_polygons(walls),
               *iter_polygons(data.geoms["inaccessible"]), *_outside(data.geoms["mapped"])]

    # Le moteur v1 teste des points contre des polygones : on lui donne la place du coureur,
    # toujours dehors, plutôt que le coin de mur lui-même.
    places: dict[tuple[float, float], Site] = {}
    for site in data.sites:
        # Le moteur v1 ne trie pas par niveau : un rentrant irait sur un circuit de débutant.
        if site.rejected is None and site.kind != "rentrant":
            places.setdefault(site.stand_xy, site)
    points = to_lnglat(places)

    semantics, _ = usable_semantics(reading, allow_unresolved=True)
    lines = [
        (code, obj.geom)
        for obj in pkg.objects
        if obj.kind == "L" and obj.geom is not None and not obj.geom.is_empty
        and (sem := semantics.get(obj.sym_num)) is not None
        and (code := _LINE_CODE_BY_LABEL.get((sem.family, sem.label_fr))) is not None
    ]
    return {
        "forbidden_zones_polygons": _rings_lnglat(blocked, to_lnglat),
        "building_polygons": _rings_lnglat(iter_polygons(data.buildings), to_lnglat),
        "candidate_points": [
            {
                "x": lng, "y": lat,
                "isom": isom,
                "attractiveness": attractiveness,
                "description": site.label_fr,
                "role": site.kind,
            }
            for site, (lng, lat) in zip(places.values(), points)
            for isom, attractiveness in (_v1_code(site),)
        ],
        "line_features": [
            {
                "type": "Feature",
                "geometry": {
                    "type": "LineString",
                    "coordinates": [list(p) for p in to_lnglat(geom.coords)],
                },
                "properties": {"sym": code},
            }
            for code, geom in lines
        ],
    }


def _v1_code(site: Site) -> tuple[int, float]:
    """Code et attrait d'un site pour le moteur v1."""
    if site.kind == "croisement" or (site.family == "chemin" and site.kind in _PATH_SITES):
        return _PATH_SITES[site.kind]
    if site.kind == "petite_surface":
        return _SMALL_SURFACE
    if site.kind == "ponctuel":
        return next(
            (v for key, v in _POINT_SITES_BY_LABEL if key in site.label_fr),
            _POINT_SITES_BY_FAMILY.get(site.family, _OTHER),
        )
    codes = _LINE_SITES.get(site.family)
    if codes is None:
        return _OTHER
    return codes["extremite" if site.kind == "extremite" else "coin"]


# ---------------------------------------------------------------------------
# Géométrie
# ---------------------------------------------------------------------------

def _outside(mapped: MultiPolygon) -> Iterator[Polygon]:
    """Ce qui entoure le terrain dessiné, en carreaux.

    Le moteur v1 cherche dans tout le rectangle de la carte : sans ces zones, il pose des postes
    dans la marge blanche. De petits carreaux, parce qu'il teste chaque point contre un contour
    entier : un seul contour de plusieurs milliers de sommets le ralentirait.
    """
    xmin, ymin, xmax, ymax = mapped.buffer(_OUTSIDE_MARGIN_M).bounds
    shapely.prepare(mapped)
    for x in np.arange(xmin, xmax, _OUTSIDE_TILE_M):
        for y in np.arange(ymin, ymax, _OUTSIDE_TILE_M):
            tile = box(x, y, x + _OUTSIDE_TILE_M, y + _OUTSIDE_TILE_M)
            if not mapped.contains(tile):
                yield from iter_polygons(tile.difference(mapped))


def _without_holes(poly: Polygon) -> Iterator[Polygon]:
    """Découpe un polygone à trous en morceaux pleins.

    Le moteur v1 ne connaît que des anneaux simples : sans découpe, une rue ou une cour
    enclavée dans une zone interdite deviendrait interdite elle aussi.
    """
    if not poly.interiors:
        yield poly
        return
    xmin, ymin, xmax, ymax = poly.bounds
    hx0, _, hx1, _ = Polygon(poly.interiors[0]).bounds
    cut = (hx0 + hx1) / 2
    for half in (box(xmin, ymin, cut, ymax), box(cut, ymin, xmax, ymax)):
        for part in iter_polygons(poly.intersection(half)):
            yield from _without_holes(part)


def _rings_lnglat(polygons: Iterable[Polygon], to_lnglat) -> list[list[list[float]]]:
    return [
        [list(p) for p in to_lnglat(piece.exterior.coords)]
        for poly in polygons
        for piece in _without_holes(poly)
    ]
