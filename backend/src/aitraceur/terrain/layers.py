"""Calques de terrain : où l'on passe, où l'on ne passe pas, à quelle vitesse (3.3 et 3.4)."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

import numpy as np
import shapely
from scipy import ndimage
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import nearest_points

from aitraceur.mapmodel.package import MapObject, MapPackage
from aitraceur.symbols.classify import MapReading, SymbolReading
from aitraceur.symbols.roles import Passability, SymbolSemantics
from aitraceur.terrain.config import (
    CENTER,
    DEFAULT_CONFIG,
    PRUDENT,
    TerrainConfig,
    is_sprint,
)
from aitraceur.terrain.grid import Grid, GridChoice, choose_grid
from aitraceur.terrain.rasterize import (
    block_areas,
    burn_points,
    fill_polygons,
    iter_polygons,
    thicken_lines,
)

BLOCKED = (Passability.FORBIDDEN, Passability.IMPASSABLE)

# Drapeaux que le traceur tranche (« libre » ou « interdit »), et effet tant qu'il n'a rien dit.
FLAG_FREE, FLAG_FORBIDDEN = "libre", "interdit"
UNDECIDED_BLOCKS = ("voie_ferree", "circulation")   # A1 §3.3
UNDECIDED_FREE = ("saisonnier",)
DECIDABLE_FLAGS = UNDECIDED_BLOCKS + UNDECIDED_FREE
_FLAG_LABELS = {
    "voie_ferree": "voie ferrée", "circulation": "route à grande circulation",
    "saisonnier": "culture",
}
_LISTED_FLAGS = (*DECIDABLE_FLAGS, "multi_niveaux")


class UnresolvedSymbols(ValueError):
    """Des symboles utilisés par la carte n'ont pas de sens sûr : au traceur de trancher."""

    def __init__(self, readings: list[SymbolReading]) -> None:
        self.symbols = tuple(r.symbol for r in readings)
        names = ", ".join(f"{s.code} {s.name}".strip() for s in self.symbols)
        super().__init__(f"Symboles à confirmer dans « Lecture de la carte » : {names}")


@dataclass(frozen=True)
class Terrain:
    grid: Grid
    choice: GridChoice
    mapped: np.ndarray            # bool
    forbidden: np.ndarray         # bool — interdit par la règle
    impassable: np.ndarray        # bool — infranchissable physiquement
    passable: np.ndarray          # bool = mapped & ~forbidden & ~impassable
    passable_center: np.ndarray | None  # idem sans la marge de prudence (ville seulement)
    speed_class: np.ndarray       # uint8 : 0 = non franchissable, 1..5 = V1..V5
    cross_penalty_s: np.ndarray   # float16 : secondes perdues en franchissant la cellule
    mapped_geom: MultiPolygon
    forbidden_geom: MultiPolygon      # vecteurs exacts, sans marge de prudence
    impassable_geom: MultiPolygon
    building_geom: MultiPolygon       # part d'impassable_geom due aux bâtiments
    flagged_geom: Mapping[str, MultiPolygon]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class _Item:
    """Objet de la carte et son sens."""

    obj: MapObject
    sem: SymbolSemantics
    half_width_m: float   # demi-largeur du trait au sol (0 si inconnue ou sans objet)

    @property
    def geom(self):
        return self.obj.geom

    @property
    def kind(self) -> str:
        return self.obj.kind


# ---------------------------------------------------------------------------
# Zone cartographiée (3.3)
# ---------------------------------------------------------------------------

def mapped_area(
    pkg: MapPackage, geoms: Iterable, radius_m: float, config: TerrainConfig = DEFAULT_CONFIG,
) -> tuple[MultiPolygon, int]:
    """Terrain réellement dessiné : voisinage des objets. Renvoie (zone, morceaux écartés).

    Le blanc d'une carte 2017 est souvent de la forêt : on ne peut pas s'y fier pour savoir
    où s'arrête la carte. Calcul sur une grille grossière, dont le bord est celui des objets.
    """
    geoms = [g for g in geoms if g is not None and not g.is_empty]
    if not geoms:
        return MultiPolygon(), 0
    bounds = shapely.bounds(np.array(geoms, dtype=object))
    bbox = (*bounds[:, :2].min(axis=0), *bounds[:, 2:].max(axis=0))
    res = config.coarse_res_m
    grid = Grid.covering(bbox, res)

    surfaces = [g for g in geoms if g.geom_type.endswith("Polygon")]
    others = [g for g in geoms if not g.geom_type.endswith("Polygon")]
    touched = fill_polygons(grid, surfaces) | _cells_along(grid, surfaces)
    # Lignes et points comptent une cellule de plus tout autour.
    touched |= ndimage.binary_dilation(_cells_along(grid, others), structure=np.ones((3, 3)))
    pad = math.ceil(radius_m / res)
    padded = np.pad(touched, pad)
    rows, cols = np.ogrid[-pad:pad + 1, -pad:pad + 1]
    closed = ndimage.binary_closing(padded, structure=rows**2 + cols**2 <= pad**2)
    filled = ndimage.binary_fill_holes(closed)[pad:-pad, pad:-pad]

    labels, n = ndimage.label(filled, structure=np.ones((3, 3)))
    sizes = np.bincount(labels.ravel(), minlength=n + 1)
    sizes[0] = 0
    keep = sizes >= config.min_piece_share * sizes.max()
    keep[0] = False
    # Le bord des cellules grossières dépasse celui de la carte : on s'arrête aux objets.
    zone = cells_to_geom(grid, keep[labels]).intersection(box(*bbox))
    return _as_multi(zone), int(n - keep.sum())


def _without_margin(zone: MultiPolygon, surfaces: list, config: TerrainConfig) -> MultiPolygon:
    """La zone sans le papier blanc qui entoure le dessin. En ville, tout le terrain est couvert d'une surface ;
    un blanc entouré de dessin reste sur la carte : c'est un bois."""
    seal = config.blank_seal_m
    drawn = shapely.union_all([g.buffer(seal, quad_segs=2) for g in surfaces]) if surfaces else MultiPolygon()
    whole = shapely.union_all([Polygon(p.exterior) for p in iter_polygons(drawn)]).buffer(-seal, quad_segs=2)
    kept = _as_multi(zone.intersection(whole))
    return kept if kept.area >= (1 - config.max_blank_share) * zone.area else zone


def hidden_area(
    pkg: MapPackage, semantics: Mapping[int, SymbolSemantics],
) -> shapely.Geometry | None:
    """Morceaux de carte cachés par un aplat blanc imprimé par-dessus tout le terrain.

    Le dessin existe toujours dessous, mais le coureur ne le voit pas. Le blanc de la forêt,
    lui, est imprimé sous les autres couleurs : il ne cache rien.
    """
    terrain_tops = [
        s.top_order for num, s in pkg.symbols.items()
        if s.n_objects and s.top_order is not None and s.white_fill_order is None
        and num in semantics and semantics[num].family != "mise_en_page"
    ]
    if not terrain_tops:
        return None
    covers = {
        num for num, s in pkg.symbols.items()
        if s.white_fill_order is not None and s.white_fill_order < min(terrain_tops)
    }
    geoms = [
        o.geom for o in pkg.objects
        if o.sym_num in covers and o.kind == "A" and o.geom is not None and not o.geom.is_empty
    ]
    return shapely.union_all(geoms) if geoms else None


def _cells_along(grid: Grid, geoms: list) -> np.ndarray:
    """Cellules traversées par les bords, les lignes et les points."""
    mask = np.zeros(grid.shape, dtype=bool)
    if geoms:
        xy = shapely.get_coordinates(
            shapely.segmentize(np.array(geoms, dtype=object), grid.res_m / 2)
        )
        rows = np.clip((grid.y0 - xy[:, 1]) / grid.res_m, 0, grid.n_rows - 1).astype(int)
        cols = np.clip((xy[:, 0] - grid.x0) / grid.res_m, 0, grid.n_cols - 1).astype(int)
        mask[rows, cols] = True
    return mask


def cells_to_geom(grid: Grid, mask: np.ndarray) -> shapely.Geometry:
    """Union des cellules d'un masque, une bande par suite de cellules d'une même ligne."""
    if not mask.any():
        return MultiPolygon()
    padded = np.pad(mask, ((0, 0), (1, 1))).astype(np.int8)
    rows, cols = np.nonzero(np.diff(padded, axis=1))
    starts, stops, rows = cols[::2], cols[1::2], rows[::2]
    strips = shapely.box(
        grid.x0 + starts * grid.res_m, grid.y0 - (rows + 1) * grid.res_m,
        grid.x0 + stops * grid.res_m, grid.y0 - rows * grid.res_m,
    )
    return shapely.union_all(strips)


# ---------------------------------------------------------------------------
# Construction (3.4)
# ---------------------------------------------------------------------------

def usable_semantics(
    reading: MapReading, *, allow_unresolved: bool = False,
) -> tuple[dict[int, SymbolSemantics], list[SymbolReading]]:
    """Sens des symboles, et symboles que le traceur doit encore confirmer.

    Un symbole en attente reste sans effet, sauf s'il ferme un passage : dans le doute, on ne
    fait pas passer la course dans une propriété privée.
    """
    semantics: dict[int, SymbolSemantics] = {}
    pending: list[SymbolReading] = []
    for sym_num, r in sorted(reading.readings.items()):
        blocks = r.semantics is not None and r.semantics.passability in BLOCKED
        waits = r.status in ("inconnu", "conflit", "herite") or (r.status == "nom" and not blocks)
        if waits:
            pending.append(r)
        if r.semantics is not None and (not waits or blocks):
            semantics[sym_num] = r.semantics
    blocking = [r for r in pending if r.status in ("inconnu", "conflit")]
    if blocking and not allow_unresolved:
        raise UnresolvedSymbols(blocking)
    return semantics, pending


def build_terrain(
    pkg: MapPackage,
    reading: MapReading,
    *,
    choice: GridChoice | None = None,
    course_area=None,
    flag_decisions: Mapping[str, str] | None = None,
    allow_unresolved: bool = False,
    config: TerrainConfig = DEFAULT_CONFIG,
) -> Terrain:
    """Transforme une carte lue en terrain. `course_area` : zone de course dessinée, prioritaire."""
    standard = reading.detection.standard
    if standard is None:
        raise ValueError("La norme de la carte n'est pas reconnue : impossible de lire le terrain.")
    decisions = _checked_decisions(flag_decisions)
    semantics, pending = usable_semantics(reading, allow_unresolved=allow_unresolved)
    warnings = []
    if pending:
        names = ", ".join(f"{r.symbol.code} {r.symbol.name}".strip() for r in pending)
        warnings.append(f"Symboles à confirmer : {names}.")

    items = [
        _Item(obj, sem, _half_width_m(pkg, obj))
        for obj in pkg.objects
        if (sem := semantics.get(obj.sym_num)) is not None
        and sem.family != "mise_en_page"
        and obj.geom is not None and not obj.geom.is_empty
    ]

    if course_area is not None:
        zone = _as_multi(course_area)
    else:
        radius = config.mapped_radius_sprint_m if is_sprint(standard) else config.mapped_radius_forest_m
        zone, n_dropped = mapped_area(pkg, (i.geom for i in items), radius, config)
        if n_dropped:
            warnings.append(f"{n_dropped} dessin(s) isolé(s) hors du terrain, non pris en compte.")
        if is_sprint(standard):
            zone = _without_margin(zone, [i.geom for i in items if i.kind == "A"], config)
        hidden = hidden_area(pkg, semantics)
        if hidden is not None and hidden.intersects(zone):
            zone = _as_multi(zone.difference(hidden))
            warnings.append("Une partie du dessin est cachée par un aplat blanc : elle est hors de la carte.")
    if zone.is_empty:
        raise ValueError("La carte ne contient aucun objet de terrain utilisable.")

    choice = choice or choose_grid(standard, pkg.georef.scale, zone.bounds, config)
    grid = Grid.covering(zone.bounds, choice.res_m)
    if choice.degraded:
        warnings.append(choice.reason)
    near = shapely.box(*zone.bounds)
    items = [i for i in items if shapely.intersects(near, i.geom)]

    def pick(kind: str, test) -> list[_Item]:
        return [i for i in items if i.kind == kind and test(i.sem)]

    def is_forbidden(sem: SymbolSemantics) -> bool:
        return sem.passability is Passability.FORBIDDEN or any(
            decisions.get(f) == FLAG_FORBIDDEN for f in sem.flags
        )

    def is_impassable(sem: SymbolSemantics) -> bool:
        return sem.passability is Passability.IMPASSABLE or any(
            f in sem.flags and f not in decisions for f in UNDECIDED_BLOCKS
        )

    # 1 à 4 — zone cartographiée et vitesses
    mapped = fill_polygons(grid, zone)
    speed = _speed_layer(grid, items, config)

    # 5 à 8 — obstacles, puis ouvertures
    opened = _openings(grid, items, config)
    walls = _line_and_point_mask(grid, pick("L", is_impassable), pick("P", is_impassable), config)
    if is_sprint(standard):
        trees = [i.geom for i in items if i.kind == "P" and i.sem.family == "vegetation"]
        closing = pick("A", lambda s: is_impassable(s) or is_forbidden(s))
        walls |= fill_polygons(grid, _unreadable_gaps(
            pick("L", is_impassable), closing, trees, pkg.georef.scale, config,
        ))
    ribbons = _line_and_point_mask(grid, pick("L", is_forbidden), pick("P", is_forbidden), config)
    solid = [i.geom for i in pick("A", is_impassable)]
    private = [i.geom for i in pick("A", is_forbidden)]

    def blocked(policy: str) -> tuple[np.ndarray, np.ndarray]:
        impassable = (block_areas(grid, solid, policy) | walls) & ~opened
        # Un pont ne perce jamais une surface interdite, seulement une ligne interdite.
        forbidden = block_areas(grid, private, policy) | (ribbons & ~opened)
        return impassable, forbidden

    impassable, forbidden = blocked(choice.policy)
    passable = mapped & ~impassable & ~forbidden
    passable_center = None
    if choice.policy == PRUDENT:
        loose_impassable, loose_forbidden = blocked(CENTER)
        passable_center = mapped & ~loose_impassable & ~loose_forbidden

    # 9 et 10
    speed[opened] = 1
    speed[~passable] = 0
    penalty = _penalty_layer(grid, pick("L", lambda s: s.passability is Passability.SLOW), config)
    penalty[opened] = 0   # sur un pont ou une passerelle, rien à franchir

    flagged = {
        flag: _exact_geom([i for i in items if flag in i.sem.flags]) for flag in _LISTED_FLAGS
    }
    flagged = {flag: geom for flag, geom in flagged.items() if not geom.is_empty}
    for flag in DECIDABLE_FLAGS:
        if flag in flagged and flag not in decisions:
            effect = "traitée comme infranchissable" if flag in UNDECIDED_BLOCKS else "laissée libre"
            warnings.append(f"{_FLAG_LABELS[flag].capitalize()} : {effect} tant que vous n'avez pas tranché.")
    forbidden_geom = _exact_geom([i for i in items if is_forbidden(i.sem)])
    n_crossing = _count_paths_across(forbidden_geom, items)
    if n_crossing:
        warnings.append(
            f"{n_crossing} chemin(s) dessiné(s) à travers une zone interdite : le passage y reste interdit."
        )

    return Terrain(
        grid=grid, choice=choice,
        mapped=mapped, forbidden=forbidden, impassable=impassable,
        passable=passable, passable_center=passable_center,
        speed_class=speed, cross_penalty_s=penalty,
        mapped_geom=zone,
        forbidden_geom=forbidden_geom,
        impassable_geom=_exact_geom([i for i in items if is_impassable(i.sem)]),
        building_geom=_exact_geom(
            [i for i in items if i.sem.family == "batiment" and is_impassable(i.sem)]
        ),
        flagged_geom=flagged,
        warnings=tuple(warnings),
    )


def _checked_decisions(decisions: Mapping[str, str] | None) -> dict[str, str]:
    decisions = dict(decisions or {})
    for flag, value in decisions.items():
        if flag not in DECIDABLE_FLAGS or value not in (FLAG_FREE, FLAG_FORBIDDEN):
            raise ValueError(f"Décision inconnue : {flag!r} = {value!r}")
    return decisions


def _half_width_m(pkg: MapPackage, obj: MapObject) -> float:
    sym = pkg.symbols.get(obj.sym_num)
    if obj.kind != "L" or sym is None or not sym.line_width_mm:
        return 0.0
    return sym.line_width_mm * pkg.georef.scale / 2000


def _speed_layer(grid: Grid, items: list[_Item], config: TerrainConfig) -> np.ndarray:
    """Classe de vitesse 1 à 5 de chaque cellule, sans les obstacles."""
    ground: dict[int, list] = {}
    built: dict[int, list] = {}
    paths: dict[int, dict[float, list]] = {}
    seal = config.line_seal_cells * grid.res_m
    for i in items:
        if i.sem.speed is None or i.sem.passability in BLOCKED:
            continue
        rank = int(i.sem.speed.value[1:])
        if i.kind == "A":
            (built if i.sem.family in ("chemin", "batiment") else ground).setdefault(rank, []).append(i.geom)
        elif i.kind == "L" and i.sem.family == "chemin":
            width = max(i.half_width_m, seal)
            paths.setdefault(rank, {}).setdefault(width, []).append(i.geom)

    speed = np.zeros(grid.shape, dtype=np.uint8)
    for rank in sorted(ground):                 # la plus lente des surfaces superposées
        speed[fill_polygons(grid, ground[rank])] = rank
    speed[speed == 0] = int(config.default_speed.value[1:])
    for rank in sorted(built, reverse=True):    # le revêtement l'emporte sur le sol
        speed[fill_polygons(grid, built[rank])] = rank
    for rank in sorted(paths):                  # un chemin accélère, ne ralentit jamais
        for width, lines in sorted(paths[rank].items()):
            on_path = fill_polygons(grid, thicken_lines(lines, width))
            speed[on_path] = np.minimum(speed[on_path], rank)
    return speed


def _line_and_point_mask(
    grid: Grid, lines: list[_Item], points: list[_Item], config: TerrainConfig,
) -> np.ndarray:
    seal = config.line_seal_cells * grid.res_m
    by_width: dict[float, list] = {}
    for i in lines:
        by_width.setdefault(max(i.half_width_m, seal), []).append(i.geom)
    mask = burn_points(grid, [i.geom for i in points], config.point_obstacle_radius_m)
    for width, group in sorted(by_width.items()):
        mask |= fill_polygons(grid, thicken_lines(group, width))
    mask |= _joints(grid, by_width, seal)
    return mask


def _unreadable_gaps(
    lines: list[_Item], areas: list[_Item], trees: list, scale: int, config: TerrainConfig,
) -> list:
    """Bouts de haie à prolonger jusqu'à l'obstacle voisin.

    Le cartographe interrompt souvent sa haie sous un arbre, ou s'arrête un peu avant le jardin d'à
    côté. Sur le papier, on ne voit pas de passage : la norme en demande 0,40 mm au moins. Un trou dans un mur
    ou une clôture reste ouvert : il est dessiné exprès, pour une porte.
    """
    others = [*lines, *areas]
    if not lines:
        return []
    gap_m, tree_m = config.min_gap_mm * scale / 1000, config.tree_radius_mm * scale / 1000
    tree_of, tree_at = shapely.STRtree(trees), shapely.STRtree([i.geom for i in others])
    patches = []
    for k, line in enumerate(lines):
        if line.geom.is_ring or line.sem.family != "vegetation":
            continue
        ends = [Point(line.geom.coords[0]), Point(line.geom.coords[-1])]
        for end, other_end in (ends, ends[::-1]):
            hiding = [trees[t] for t in tree_of.query(end, predicate="dwithin", distance=tree_m)]
            reach = (2 * tree_m if hiding else gap_m) + max(i.half_width_m for i in lines)
            for j in tree_at.query(end, predicate="dwithin", distance=reach):
                other = others[j]
                target = other_end if j == k else nearest_points(end, other.geom)[1]
                hole = end.distance(target) - (0.0 if _is_end(target, other) else other.half_width_m)
                under_tree = any(target.distance(t) <= tree_m for t in hiding)
                if 0 < hole < gap_m or (0 < hole and under_tree):
                    patches.append(LineString([end, target]).buffer(max(line.half_width_m, gap_m / 4)))
    return patches


def _is_end(point: Point, item: _Item) -> bool:
    if item.kind != "L":
        return False
    first, last = item.geom.coords[0], item.geom.coords[-1]
    return min(point.distance(Point(first)), point.distance(Point(last))) < 1e-6


def _joints(grid: Grid, by_width: Mapping[float, list], seal: float) -> np.ndarray:
    """Raccords entre murs d'épaisseurs différentes, que chaque groupe ne voit pas seul."""
    if len(by_width) < 2:
        return np.zeros(grid.shape, dtype=bool)
    seen: dict[tuple[float, float], set[float]] = {}
    for width, group in by_width.items():
        for line in group:
            if not line.is_ring:
                for x, y in (line.coords[0], line.coords[-1]):
                    seen.setdefault((round(x, 2), round(y, 2)), set()).add(width)
    return fill_polygons(grid, [Point(xy).buffer(seal) for xy, w in seen.items() if len(w) >= 2])


def _openings(grid: Grid, items: list[_Item], config: TerrainConfig) -> np.ndarray:
    """Ponts, tunnels et points de passage : cellules rouvertes à travers un infranchissable."""
    half_width = max(config.opening_half_width_m, 1.5 * grid.res_m)
    radius = max(config.opening_point_radius_m, 2.5 * grid.res_m)
    shapes = []
    for i in items:
        if i.sem.passability is not Passability.OPENING:
            continue
        if i.kind == "L":
            shapes += thicken_lines([_extended(i.geom, 2 * grid.res_m)], half_width)
        elif i.kind == "P":
            shapes.append(i.geom.buffer(radius))
        else:
            shapes += iter_polygons(i.geom)
    return fill_polygons(grid, shapes)


def _extended(line: LineString, by_m: float) -> LineString:
    """Ligne prolongée tout droit de `by_m` à chaque bout : le pont dépasse de ses rives."""
    coords = [c for k, c in enumerate(line.coords) if k == 0 or c != line.coords[k - 1]]
    if len(coords) < 2 or line.is_ring:
        return line

    def beyond(end, inner):
        d = math.dist(end, inner)
        return tuple(e + (e - i) / d * by_m for e, i in zip(end, inner))

    return LineString([beyond(coords[0], coords[1]), *coords, beyond(coords[-1], coords[-2])])


def _penalty_layer(grid: Grid, slow_lines: list[_Item], config: TerrainConfig) -> np.ndarray:
    penalty = np.zeros(grid.shape, dtype=np.float16)
    groups: dict[float, list] = {}
    for i in slow_lines:
        groups.setdefault(i.sem.cross_penalty_s, []).append(i.geom)
    for seconds, lines in sorted(groups.items()):   # la plus forte en dernier : c'est le maximum
        penalty[fill_polygons(grid, thicken_lines(lines, config.line_seal_cells * grid.res_m))] = seconds
    return penalty


# Largeur donnée à une ligne sans épaisseur connue dans les géométries exactes, en mètres.
_MIN_HALF_WIDTH_M = 0.1


def _exact_geom(items: list[_Item]) -> MultiPolygon:
    """Emprise réelle au sol, sans marge de prudence."""
    shapes: list = []
    for i in items:
        if i.kind == "A":
            shapes += iter_polygons(i.geom)
        elif i.kind == "L":
            shapes += thicken_lines([i.geom], max(i.half_width_m, _MIN_HALF_WIDTH_M))
        else:
            shapes.append(i.geom.buffer(DEFAULT_CONFIG.point_obstacle_radius_m))
    return _as_multi(shapely.union_all(shapes)) if shapes else MultiPolygon()


def _count_paths_across(forbidden: MultiPolygon, items: list[_Item]) -> int:
    """Chemins qui traversent une zone interdite sur plus d'un mètre."""
    if forbidden.is_empty:
        return 0
    paths = np.array([i.geom for i in items if i.kind == "L" and i.sem.family == "chemin"], dtype=object)
    if not len(paths):
        return 0
    tree = shapely.STRtree(list(iter_polygons(forbidden)))
    return len({
        a for a, b in zip(*tree.query(paths, predicate="crosses"))
        if paths[a].intersection(tree.geometries[b]).length > 1.0
    })


def _as_multi(geom) -> MultiPolygon:
    return MultiPolygon(list(iter_polygons(geom)))
