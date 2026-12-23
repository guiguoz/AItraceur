"""
Pont v1 — traduit les données du registre de symboles vers le vocabulaire du moteur v1.
Hors du paquet aitraceur : connaît les codes internes du moteur v1.

GET /api/v2/maps/{map_id}/v1-inputs?mode=sprint|forest

Toute la géométrie se fait en mètres, dans le système projeté de la carte ; la
conversion en WGS84 n'a lieu qu'une fois, à la sortie.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Literal

import shapely
from fastapi import APIRouter, HTTPException, Query
from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString, Point, Polygon, box
from shapely.ops import linemerge

from aitraceur.mapmodel.package import MapPackage
from aitraceur.symbols.classify import MapReading, SymbolReading
from aitraceur.symbols.roles import LineClass, Passability, SymbolSemantics
from api.v2 import storage
from api.v2.reading import read_stored_map

# Surfaces où l'on ne passe pas.
_BLOCKED = (Passability.FORBIDDEN, Passability.IMPASSABLE)

router = APIRouter()

XY = tuple[float, float]


# ---------------------------------------------------------------------------
# Réglages (plan §2.8, sauf mention « implementation »)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BridgeConfig:
    corner_min_turn_deg: float = 60.0
    corner_min_side_m: float = 3.0
    path_bend_min_turn_deg: float = 45.0
    path_bend_arm_m: float = 10.0
    line_corner_arm_m: float = 3.0        # implementation
    path_gap_tolerance_m: float = 1.0     # implementation : bout de chemin dessiné un peu court
    noding_grid_m: float = 0.01           # implementation
    zone_margin_m: float = 0.01           # implementation : un point sur le bord reste valable


CONFIG = BridgeConfig()

# Plus grande dimension d'une « petite surface », et distance de fusion des candidats.
_SMALL_SURFACE_MAX_DIM_M = {"sprint": 10.0, "forest": 30.0}
_MERGE_DIST_M = {"sprint": 3.0, "forest": 10.0}


# ---------------------------------------------------------------------------
# Traductions vers le vocabulaire privé du moteur v1 (tableaux du plan §2.8)
# ---------------------------------------------------------------------------

# rôle → (code v1, attractiveness, description)
_PATH_SITES: dict[str, tuple[int, float, str]] = {
    "jonction":  (401, 0.70, "jonction de chemins"),
    "coude":     (404, 0.65, "coude de chemin"),
    "extremite": (405, 0.60, "extrémité de chemin"),
}
_BUILDING_CORNER = (521, 0.50, "coin de bâtiment")
_SMALL_SURFACE = (301, 0.60, "petite surface")

# (famille, rôle) → (code v1, attractiveness) pour les lignes autres que les chemins.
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


@dataclass(frozen=True)
class _Candidate:
    x: float          # mètres
    y: float
    isom: int
    attractiveness: float
    description: str
    role: str


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------

@router.get("/api/v2/maps/{map_id}/v1-inputs")
def get_v1_inputs(
    map_id: str,
    mode: Literal["sprint", "forest"] = Query("sprint"),
) -> dict:
    """Génère les entrées WGS84 compatibles moteur v1."""
    if not storage.package_exists(map_id):
        raise HTTPException(status_code=404, detail=f"Carte inconnue : {map_id!r}")

    pkg, reading, _ = read_stored_map(map_id)
    if not pkg.georef.georeferenced or pkg.georef.epsg is None:
        raise HTTPException(
            status_code=422,
            detail="La carte n'est pas géoréférencée : conversion WGS84 impossible.",
        )

    if reading.detection.standard is None:
        raise HTTPException(
            status_code=422,
            detail="La norme de la carte n'est pas reconnue : choisissez-la dans « Lecture de la carte ».",
        )

    return build_v1_inputs(pkg, usable_semantics(reading), mode)


def usable_semantics(reading: MapReading) -> dict[int, SymbolSemantics]:
    """Sens des symboles que le moteur peut utiliser, par numéro de symbole."""
    return {
        sym_num: r.semantics
        for sym_num, r in reading.readings.items()
        if r.semantics is not None and not _awaits_confirmation(r)
    }


def _awaits_confirmation(reading: SymbolReading) -> bool:
    """Symbole reconnu à son seul nom : appliqué d'office s'il ferme le passage, par
    prudence ; sinon il attend que le traceur confirme dans « Lecture de la carte »."""
    return reading.status == "nom" and reading.semantics.passability not in _BLOCKED


def build_v1_inputs(
    pkg: MapPackage,
    semantics: dict[int, SymbolSemantics],
    mode: Literal["sprint", "forest"],
) -> dict:
    """Traduit une carte lue en entrées du moteur v1 (coordonnées WGS84)."""
    forbidden: list[Polygon] = []     # interdites, et infranchissables hors bâtiments
    buildings: list[Polygon] = []
    paths: list[LineString] = []      # chemins nets (L1), pour jonctions, coudes, bouts
    lines: list[tuple[int, LineString]] = []
    candidates: list[_Candidate] = []

    for obj in pkg.objects:
        sem = semantics.get(obj.sym_num) if obj.sym_num is not None else None
        if sem is None or obj.geom is None or obj.geom.is_empty:
            continue
        blocked = sem.passability in _BLOCKED

        if obj.kind == "A":
            polygons = list(_polygons(obj.geom))
            if sem.family == "batiment":
                if blocked:
                    buildings.extend(polygons)
                if sem.site == "coin":
                    for poly in polygons:
                        candidates.extend(_surface_corners(poly))
            elif blocked:
                forbidden.extend(polygons)
            elif sem.site == "petite_surface":
                candidates.extend(
                    _small_surface(poly) for poly in polygons
                    if _max_dim_m(poly) <= _SMALL_SURFACE_MAX_DIM_M[mode]
                )

        elif obj.kind == "L":
            code = _LINE_CODE_BY_LABEL.get((sem.family, sem.label_fr))
            if code is not None:
                lines.append((code, obj.geom))
            if sem.family == "chemin":
                if sem.line is LineClass.L1:
                    paths.append(obj.geom)
            elif sem.site:
                candidates.extend(_line_sites(obj.geom, sem))

        elif obj.kind == "P" and sem.site:
            candidates.append(_point_site(obj.geom, sem))

    candidates.extend(_path_sites(paths))
    candidates = _drop_blocked(candidates, forbidden + buildings)
    candidates = _merge_nearby(candidates, _MERGE_DIST_M[mode])

    to_lnglat = _lnglat_converter(pkg)
    points = to_lnglat([(c.x, c.y) for c in candidates])
    return {
        "forbidden_zones_polygons": _rings_lnglat(forbidden, to_lnglat),
        "building_polygons": _rings_lnglat(buildings, to_lnglat),
        "candidate_points": [
            {
                "x": lng, "y": lat,
                "isom": c.isom,
                "attractiveness": c.attractiveness,
                "description": c.description,
                "role": c.role,
            }
            for c, (lng, lat) in zip(candidates, points)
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


# ---------------------------------------------------------------------------
# Sites (candidats)
# ---------------------------------------------------------------------------

def _surface_corners(poly: Polygon) -> Iterator[_Candidate]:
    """Coins d'un bâtiment ou d'un auvent : angle ≥ 60°, deux côtés ≥ 3 m."""
    ring = list(poly.exterior.coords)[:-1]
    isom, att, desc = _BUILDING_CORNER
    for i, p1 in enumerate(ring):
        p0, p2 = ring[i - 1], ring[(i + 1) % len(ring)]
        if (
            math.dist(p0, p1) >= CONFIG.corner_min_side_m
            and math.dist(p1, p2) >= CONFIG.corner_min_side_m
            and _turn_deg(p0, p1, p2) >= CONFIG.corner_min_turn_deg
        ):
            yield _Candidate(p1[0], p1[1], isom, att, desc, "coin")


def _small_surface(poly: Polygon) -> _Candidate:
    isom, att, desc = _SMALL_SURFACE
    c = poly.centroid
    return _Candidate(c.x, c.y, isom, att, desc, "petite_surface")


def _point_site(geom: Point, sem: SymbolSemantics) -> _Candidate:
    isom, att = next(
        (v for key, v in _POINT_SITES_BY_LABEL if key in sem.label_fr),
        _POINT_SITES_BY_FAMILY.get(sem.family, (301, 0.50)),
    )
    return _Candidate(geom.x, geom.y, isom, att, sem.label_fr or "élément ponctuel", "ponctuel")


def _line_sites(geom: LineString, sem: SymbolSemantics) -> Iterator[_Candidate]:
    """Coins ≥ 60° et extrémités d'une ligne autre qu'un chemin (clôture, mur, ruisseau…)."""
    codes = _LINE_SITES.get(sem.family)
    if codes is None:
        return
    isom, att = codes["coin"]
    for x, y in _bends(geom, CONFIG.corner_min_turn_deg, CONFIG.line_corner_arm_m):
        yield _Candidate(x, y, isom, att, f"coin : {sem.label_fr}", "coin")
    if not geom.is_ring:
        isom, att = codes["extremite"]
        for x, y in (geom.coords[0], geom.coords[-1]):
            yield _Candidate(x, y, isom, att, f"extrémité : {sem.label_fr}", "extremite")


def _path_sites(paths: list[LineString]) -> list[_Candidate]:
    """Jonctions (≥ 3 branches), bouts libres et coudes du réseau de chemins.

    Le réseau est d'abord découpé à chaque intersection : deux chemins qui se croisent
    sans sommet commun, ou qui se rejoignent en T, forment bien un nœud.
    """
    if not paths:
        return []
    network = shapely.union_all(paths + _gap_links(paths), grid_size=CONFIG.noding_grid_m)
    edges = [g for g in shapely.get_parts(network) if g.geom_type == "LineString"]

    degree: dict[XY, int] = {}
    for edge in edges:
        for end in (edge.coords[0], edge.coords[-1]):
            degree[end] = degree.get(end, 0) + 1

    found: list[tuple[XY, str]] = [
        (node, "jonction" if n >= 3 else "extremite")
        for node, n in degree.items() if n >= 3 or n == 1
    ]
    merged = linemerge(MultiLineString(edges))
    for chain in shapely.get_parts(merged):
        found.extend(
            (xy, "coude")
            for xy in _bends(chain, CONFIG.path_bend_min_turn_deg, CONFIG.path_bend_arm_m)
        )
    return [
        _Candidate(x, y, _PATH_SITES[role][0], _PATH_SITES[role][1], _PATH_SITES[role][2], role)
        for (x, y), role in found
    ]


def _gap_links(paths: list[LineString]) -> list[LineString]:
    """Petits raccords entre un bout de chemin et le chemin voisin qu'il touche presque."""
    tree = shapely.STRtree(paths)
    links = []
    for i, path in enumerate(paths):
        for end in (Point(path.coords[0]), Point(path.coords[-1])):
            near = tree.query(end, predicate="dwithin", distance=CONFIG.path_gap_tolerance_m)
            gaps = sorted((paths[j].distance(end), int(j)) for j in near if j != i)
            if gaps and gaps[0][0] > 0:
                other = paths[gaps[0][1]]
                links.append(LineString([end, other.interpolate(other.project(end))]))
    return links


def _bends(line: LineString, min_turn_deg: float, arm_m: float) -> list[XY]:
    """Sommets où la ligne tourne d'au moins `min_turn_deg`, mesuré `arm_m` avant et après.

    Dans un virage dessiné avec plusieurs sommets, seul le plus marqué est gardé.
    """
    coords = list(line.coords)
    if len(coords) < 3:
        return []
    length = line.length
    closed = line.is_ring
    at = [0.0]
    for a, b in zip(coords, coords[1:]):
        at.append(at[-1] + math.dist(a, b))

    def point_at(s: float) -> XY:
        s = s % length if closed else min(max(s, 0.0), length)
        p = line.interpolate(s)
        return p.x, p.y

    turns = []
    # Sur un anneau, le premier sommet est aussi le dernier : ne le compter qu'une fois.
    for i in range(0 if closed else 1, len(coords) - 1):
        turn = _turn_deg(point_at(at[i] - arm_m), coords[i], point_at(at[i] + arm_m))
        if turn >= min_turn_deg:
            turns.append((-turn, at[i], coords[i]))

    kept: list[tuple[float, XY]] = []
    for _, s, xy in sorted(turns):
        gaps = [abs(s - other) for other, _ in kept]
        if closed:
            gaps = [min(g, length - g) for g in gaps]
        if all(g >= arm_m for g in gaps):
            kept.append((s, xy))
    return [xy for _, xy in sorted(kept)]


# ---------------------------------------------------------------------------
# Filtrage et fusion
# ---------------------------------------------------------------------------

def _drop_blocked(candidates: list[_Candidate], blocked: list[Polygon]) -> list[_Candidate]:
    """Retire les candidats à l'intérieur d'une surface interdite ou infranchissable.

    Un point posé sur le bord (coin de maison donnant sur la rue) est conservé.
    """
    if not candidates or not blocked:
        return candidates
    inner = shapely.union_all(blocked).buffer(-CONFIG.zone_margin_m)
    shapely.prepare(inner)
    inside = shapely.contains_xy(inner, [c.x for c in candidates], [c.y for c in candidates])
    return [c for c, is_in in zip(candidates, inside) if not is_in]


def _merge_nearby(candidates: Iterable[_Candidate], dist_m: float) -> list[_Candidate]:
    """Garde un candidat par groupe de voisins à moins de `dist_m` : le plus attractif.

    Le résultat ne dépend pas de l'ordre d'entrée.
    """
    kept: list[_Candidate] = []
    grid: dict[tuple[int, int], list[_Candidate]] = {}
    for c in sorted(candidates, key=lambda c: (-c.attractiveness, c.x, c.y, c.isom)):
        col, row = math.floor(c.x / dist_m), math.floor(c.y / dist_m)
        neighbours = (
            other
            for i in (col - 1, col, col + 1)
            for j in (row - 1, row, row + 1)
            for other in grid.get((i, j), ())
        )
        if any(math.hypot(c.x - o.x, c.y - o.y) < dist_m for o in neighbours):
            continue
        kept.append(c)
        grid.setdefault((col, row), []).append(c)
    return kept


# ---------------------------------------------------------------------------
# Géométrie
# ---------------------------------------------------------------------------

def _turn_deg(p0: XY, p1: XY, p2: XY) -> float:
    """Changement de direction en p1, en degrés (0 = tout droit)."""
    ax, ay = p1[0] - p0[0], p1[1] - p0[1]
    bx, by = p2[0] - p1[0], p2[1] - p1[1]
    if math.hypot(ax, ay) < 1e-9 or math.hypot(bx, by) < 1e-9:
        return 0.0
    return abs(math.degrees(math.atan2(ax * by - ay * bx, ax * bx + ay * by)))


def _max_dim_m(poly: Polygon) -> float:
    """Plus grande dimension d'une surface (plus long côté du rectangle orienté)."""
    rect = shapely.oriented_envelope(poly)
    if rect.geom_type != "Polygon":
        return rect.length
    a, b, c = list(rect.exterior.coords)[:3]
    return max(math.dist(a, b), math.dist(b, c))


def _polygons(geom: shapely.Geometry) -> Iterator[Polygon]:
    """Polygones d'une surface, y compris quand la réparation l'a rendue composite."""
    for part in shapely.get_parts(geom):
        if part.geom_type == "Polygon" and not part.is_empty:
            yield part
        elif part.geom_type in ("MultiPolygon", "GeometryCollection"):
            yield from _polygons(part)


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
        for part in _polygons(poly.intersection(half)):
            yield from _without_holes(part)


# ---------------------------------------------------------------------------
# Sortie WGS84
# ---------------------------------------------------------------------------

def _lnglat_converter(pkg: MapPackage):
    transformer = Transformer.from_crs(f"EPSG:{pkg.georef.epsg}", "EPSG:4326", always_xy=True)

    def convert(coords: Iterable[XY]) -> list[XY]:
        coords = list(coords)
        if not coords:
            return []
        lngs, lats = transformer.transform([c[0] for c in coords], [c[1] for c in coords])
        return list(zip(lngs, lats))

    return convert


def _rings_lnglat(polygons: list[Polygon], to_lnglat) -> list[list[list[float]]]:
    return [
        [list(p) for p in to_lnglat(piece.exterior.coords)]
        for poly in polygons
        for piece in _without_holes(poly)
    ]
