"""Extraction des sites d'une carte : où l'on peut poser un poste, et pourquoi pas ailleurs."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
import shapely
from scipy.spatial import cKDTree
from shapely.geometry import Point

from aitraceur.mapmodel.package import MapObject, MapPackage
from aitraceur.sites.model import FOREST, SPRINT, XY, Site, SiteConfig
from aitraceur.sites.shapes import (
    bends,
    corners,
    lone_sides,
    max_dim_m,
    merge_lines,
    network,
)
from aitraceur.symbols.classify import MapReading
from aitraceur.symbols.roles import SymbolSemantics
from aitraceur.terrain.config import is_sprint
from aitraceur.terrain.layers import BLOCKED, Terrain, usable_semantics
from aitraceur.terrain.rasterize import iter_polygons
from aitraceur.terrain.reach import Reachability

# Observation de terrain (étape 3.7) → motif de refus.
_OBSERVED = {"absent": "terrain_absent", "inaccessible": "terrain_inaccessible"}

_NETWORK_NAMES = {"chemin": ("chemin", "chemins"), "eau": ("cours d'eau", "cours d'eau")}


@dataclass(frozen=True)
class _Candidate:
    xy: XY
    kind: str
    sem: SymbolSemantics
    label: str
    obviousness: int
    obj: MapObject
    line_classes: tuple[str, ...] = ()
    half_width_m: float = 0.0     # demi-épaisseur du mur dont c'est un élément, ou qui le recouvre
    pending: bool = False


@dataclass(frozen=True)
class _Item:
    obj: MapObject
    sem: SymbolSemantics
    half_width_m: float


def extract_sites(
    pkg: MapPackage,
    reading: MapReading,
    terrain: Terrain,
    reach: Reachability,
    *,
    observations: Iterable[Mapping] = (),
    config: SiteConfig | None = None,
) -> list[Site]:
    """Sites valables et refusés, triés par identifiant."""
    if config is None:
        config = SPRINT if is_sprint(reading.detection.standard) else FOREST
    mm = pkg.georef.scale / 1000   # un millimètre de carte, en mètres

    candidates = _candidates(pkg, reading, config, mm)
    if not candidates:
        return []
    candidates = _with_wall_width(candidates, pkg, reading, mm)
    sites = _judge(candidates, terrain, reach, _observed(observations), config, mm)
    sites = _merge(sites, config.merge_m)
    return sorted(_with_context(sites, config.similar_radius_m), key=lambda s: s.id)


# ---------------------------------------------------------------------------
# Candidats
# ---------------------------------------------------------------------------

def _candidates(pkg: MapPackage, reading: MapReading, config: SiteConfig, mm: float) -> list[_Candidate]:
    semantics, pending = usable_semantics(reading, allow_unresolved=True)
    waiting = {r.symbol.sym_num: r.symbol.name or r.symbol.code for r in pending}
    items: list[_Item] = []
    found: list[_Candidate] = []
    for obj in pkg.objects:
        if obj.geom is None or obj.geom.is_empty:
            continue
        if obj.sym_num in waiting:
            if obj.kind == "P":
                sem = SymbolSemantics(family="mise_en_page")
                found.append(_Candidate(
                    (obj.geom.x, obj.geom.y), "ponctuel", sem, waiting[obj.sym_num], 4, obj, pending=True,
                ))
            continue
        sem = semantics.get(obj.sym_num)
        if sem is not None and sem.site:
            width = pkg.symbols[obj.sym_num].line_width_mm if obj.kind == "L" else None
            items.append(_Item(obj, sem, (width or 0.0) * mm / 2))

    points = [i for i in items if i.obj.kind == "P"]
    areas = [i for i in items if i.obj.kind == "A"]
    lines = [i for i in items if i.obj.kind == "L" and i.obj.geom.length > 0]

    found += [
        _Candidate((i.obj.geom.x, i.obj.geom.y), "ponctuel", i.sem, _name(i.sem), i.sem.obviousness or 4, i.obj)
        for i in points
    ]
    found += _area_sites(areas, config)
    networks = [i for i in lines if i.sem.site == "jonction"]
    for family in sorted({i.sem.family for i in networks}):
        found += _network_sites([i for i in networks if i.sem.family == family], family, config, mm)
    found += _line_sites([i for i in lines if i.sem.site != "jonction"], areas, config, mm)
    found += _family_crossings(lines, config)
    return found


def _with_wall_width(
    candidates: list[_Candidate], pkg: MapPackage, reading: MapReading, mm: float,
) -> list[_Candidate]:
    """Un angle de pelouse ou un coude de chemin est souvent dessiné sous l'axe d'un mur : on
    l'atteint alors depuis le bord de ce mur, comme les coins du mur lui-même."""
    semantics, _ = usable_semantics(reading, allow_unresolved=True)
    walls, widths = [], []
    for obj in pkg.objects:
        sem = semantics.get(obj.sym_num)
        if obj.kind == "L" and sem is not None and sem.passability in BLOCKED and obj.geom is not None:
            walls.append(obj.geom)
            widths.append((pkg.symbols[obj.sym_num].line_width_mm or 0.0) * mm / 2)
    if not walls:
        return candidates
    points = shapely.points([c.xy for c in candidates])
    under = [c.half_width_m for c in candidates]
    for k, w in zip(*shapely.STRtree(walls).query(points, predicate="dwithin", distance=max(widths))):
        if widths[w] > under[k] and points[k].distance(walls[w]) <= widths[w]:
            under[k] = widths[w]
    return [replace(c, half_width_m=w) for c, w in zip(candidates, under)]


def _area_sites(areas: list[_Item], config: SiteConfig) -> Iterable[_Candidate]:
    """Petites surfaces (un site), et coins des autres."""
    outlines: dict[str, list[tuple[_Item, object]]] = {}
    for item in areas:
        for poly in iter_polygons(item.obj.geom):
            if item.sem.site == "petite_surface" and max_dim_m(poly) <= config.small_surface_max_m:
                p = poly.point_on_surface()
                yield _Candidate((p.x, p.y), "petite_surface", item.sem, _name(item.sem),
                                 item.sem.obviousness or 3, item.obj)
            elif item.sem.site in ("coin", "petite_surface"):
                outlines.setdefault(_name(item.sem), []).append((item, poly))

    for label, group in sorted(outlines.items()):
        polys = [poly for _, poly in group]
        # L'union d'abord : la limite entre deux morceaux d'une même rue n'est pas un coin.
        xys = [
            xy
            for poly in iter_polygons(shapely.union_all(polys))
            if poly.area >= config.corner_min_area_m2 or group[0][0].sem.family == "batiment"
            for ring in (poly.exterior, *poly.interiors)
            for xy in corners(ring, config.corner_min_turn_deg, config.corner_min_side_m, config.simplify_m)
        ]
        for xy, k in zip(xys, _nearest(polys, xys)):
            item = group[k][0]
            yield _Candidate(xy, "coin", item.sem, _of("coin", label), item.sem.obviousness or 2, item.obj)
        yield from _facades(group, label, config)


def _facades(group: list[tuple[_Item, object]], label: str, config: SiteConfig) -> Iterable[_Candidate]:
    """Milieu d'un côté de bâtiment, quand « bâtiment, côté est » ne peut désigner que lui."""
    solid = [(item, poly) for item, poly in group
             if item.sem.family == "batiment" and item.sem.passability in BLOCKED]
    if config.facade_min_m is None or not solid:
        return
    polys = [poly for _, poly in solid]
    xys = [
        xy
        for poly in iter_polygons(shapely.union_all(polys))   # deux maisons accolées : un seul bâtiment
        for xy in lone_sides(poly.exterior, config.corner_min_turn_deg,
                             config.facade_min_m, config.facade_max_m, config.simplify_m)
    ]
    for xy, k in zip(xys, _nearest(polys, xys)):
        item = solid[k][0]
        # Moins net qu'un coin : le coureur doit estimer le milieu.
        yield _Candidate(xy, "cote", item.sem, _of("côté", label), (item.sem.obviousness or 2) + 1, item.obj)


def _line_sites(
    lines: list[_Item], areas: list[_Item], config: SiteConfig, mm: float,
) -> Iterable[_Candidate]:
    """Coins et bouts des murs, clôtures, talus, limites de végétation…"""
    groups: dict[tuple[str, str], list[_Item]] = {}
    for item in lines:
        groups.setdefault((_name(item.sem), item.sem.site), []).append(item)
    merged = [
        (key, line)
        for key, group in sorted(groups.items())
        for line in merge_lines([i.obj.geom for i in group])
    ]
    if not merged:
        return
    # Ce qu'un bout de mur peut toucher : les autres lignes, et les bâtiments.
    walls = [line for _, line in merged]
    walls += [p for i in areas if i.sem.family == "batiment" for p in iter_polygons(i.obj.geom)]
    tree = shapely.STRtree(walls)

    spots: dict[tuple[str, str], list[tuple[XY, str]]] = {}
    for k, (key, line) in enumerate(merged):
        if key[1] == "coin":
            spots.setdefault(key, []).extend(
                (xy, "coin")
                for xy in corners(line, config.corner_min_turn_deg, config.corner_min_side_m, config.simplify_m)
            )
        if line.is_ring:
            continue
        for x, y in (line.coords[0], line.coords[-1]):
            touching = tree.query(Point(x, y), predicate="dwithin", distance=config.free_end_mm * mm)
            if all(j == k for j in touching):
                spots.setdefault(key, []).append(((x, y), "extremite"))

    for key, group_spots in sorted(spots.items()):
        label, group = key[0], groups[key]
        owners = _nearest([i.obj.geom for i in group], [xy for xy, _ in group_spots])
        for (xy, kind), k in zip(group_spots, owners):
            item = group[k]
            name = _of("coin" if kind == "coin" else "extrémité", label)
            yield _Candidate(xy, kind, item.sem, name, item.sem.obviousness or 3, item.obj,
                             (item.sem.line.value,) if item.sem.line else (), item.half_width_m)


def _network_sites(
    items: list[_Item], family: str, config: SiteConfig, mm: float,
) -> Iterable[_Candidate]:
    """Jonctions, croisements, bouts et coudes d'un réseau de chemins ou de cours d'eau."""
    lines = [i.obj.geom for i in items]
    classes = [i.sem.line.value if i.sem.line else "L3" for i in items]
    nodes, chains = network(lines, classes, config.snap_mm * mm, config.noding_grid_m)
    one, many = _NETWORK_NAMES.get(family, (family, family))

    spots: list[tuple[XY, str, str, int, tuple[str, ...]]] = []
    for xy, n, branch_classes in nodes:
        if n >= 3:
            kind = "croisement" if n >= 4 else "jonction"
            spots.append((xy, kind, f"{kind} de {many}", _junction_obviousness(branch_classes), branch_classes))
        elif n == 1:
            spots.append((xy, "extremite", _of("extrémité", one), _single_obviousness(branch_classes[0]), branch_classes))
    for chain, cls in chains:
        for xy in bends(chain, config.bend_min_turn_deg, config.bend_arm_m):
            spots.append((xy, "coude", f"coude de {one}", _single_obviousness(cls), (cls,)))

    for (xy, kind, label, obviousness, found_classes), k in zip(spots, _nearest(lines, [s[0] for s in spots])):
        yield _Candidate(xy, kind, items[k].sem, label, obviousness, items[k].obj, found_classes)


def _junction_obviousness(classes: Sequence[str]) -> int:
    """A1 §3.2 : L1 × L1 évident, L1 × L2 facile, le reste moyen."""
    n_clear = sum(c == "L1" for c in classes)
    if n_clear >= 3 or n_clear == len(classes):
        return 1
    return 2 if n_clear and "L3" not in classes else 3


def _single_obviousness(cls: str) -> int:
    return 2 if cls == "L1" else 3


def _family_crossings(lines: list[_Item], config: SiteConfig) -> Iterable[_Candidate]:
    """Chemin net qui franchit une autre ligne : ruisseau, clôture, limite de végétation…"""
    paths = [i for i in lines if i.sem.family == "chemin" and i.sem.line and i.sem.line.value == "L1"]
    others = [i for i in lines if i.sem.family != "chemin" and i.sem.line]
    if not paths or not others:
        return
    tree = shapely.STRtree([o.obj.geom for o in others])
    for a, b in zip(*tree.query([p.obj.geom for p in paths], predicate="intersects")):
        path, other = paths[a], others[b]
        classes = ("L1", other.sem.line.value)
        for part in shapely.get_parts(path.obj.geom.intersection(other.obj.geom)):
            if part.geom_type == "Point":
                yield _Candidate(
                    (part.x, part.y), "croisement", other.sem, f"chemin × {_name(other.sem)}",
                    _junction_obviousness(classes), other.obj, classes, other.half_width_m,
                )


def _nearest(geoms: list, xys: list[XY]) -> list[int]:
    """Pour chaque point, le premier objet parmi les plus proches."""
    if not xys:
        return []
    points, owners = shapely.STRtree(geoms).query_nearest(shapely.points(xys), all_matches=True)
    best = np.full(len(xys), len(geoms))
    np.minimum.at(best, points, owners)
    return best.tolist()


def _name(sem: SymbolSemantics) -> str:
    """Nom de l'élément, sans la précision entre parenthèses (« bâtiment (ISSOM 2007) »)."""
    return sem.label_fr.split(" (")[0]


def _of(what: str, label: str) -> str:
    return f"{what} d'{label}" if label[:1].lower() in "aeiouéèê" else f"{what} de {label}"


# ---------------------------------------------------------------------------
# Place du coureur et refus
# ---------------------------------------------------------------------------

def _observed(observations: Iterable[Mapping]) -> dict[int, str]:
    """Numéro d'objet → motif de refus. La dernière observation d'un objet l'emporte."""
    out: dict[int, str] = {}
    for o in observations:
        index = o.get("ocadObjectId")
        if index is None:
            continue
        reason = _OBSERVED.get(o.get("status"))
        if reason:
            out[int(index)] = reason
        elif o.get("status") == "ok":
            out.pop(int(index), None)
    return out


def _judge(
    candidates: list[_Candidate], terrain: Terrain, reach: Reachability,
    observed: Mapping[int, str], config: SiteConfig, mm: float,
) -> list[Site]:
    xs, ys = np.array([c.xy for c in candidates]).T
    points = shapely.points(xs, ys)
    zone = terrain.mapped_geom
    shapely.prepare(zone)
    in_zone = shapely.contains_xy(zone, xs, ys) | (shapely.distance(zone, points) < 1e-6)
    edge_dist = shapely.distance(zone.boundary, points)
    # Un coin de maison dessiné quelques centimètres trop loin dans l'interdit est sur le bord.
    inner = terrain.forbidden_geom.buffer(-config.drawing_error_mm * mm)
    shapely.prepare(inner)
    in_forbidden = shapely.contains_xy(inner, xs, ys)
    levels = terrain.flagged_geom.get("multi_niveaux")
    if levels is not None:
        shapely.prepare(levels)
    on_levels = shapely.contains_xy(levels, xs, ys) if levels is not None else np.zeros(len(xs), bool)

    order = sorted(range(len(candidates)), key=lambda k: (candidates[k].obj.index, candidates[k].xy, candidates[k].kind))
    ranks: dict[str, int] = {}
    find_stand = _stand_finder(terrain, reach, config)
    sites = []
    for k in order:
        c = candidates[k]
        index = c.obj.object_index
        prefix = f"{c.obj.sym_num}:{index if index is not None else f'i{c.obj.index}'}"
        rank = ranks[prefix] = ranks.get(prefix, -1) + 1

        stand, in_main = find_stand(c)
        if c.pending:
            rejected = "symbole_a_confirmer"
        elif index in observed:
            rejected = observed[index]
        elif not in_zone[k]:
            rejected = "hors_zone"
        elif edge_dist[k] < config.edge_margin_m:
            rejected = "bord_de_carte"
        elif in_forbidden[k] or (
            stand is None and terrain.forbidden_geom.distance(points[k]) < config.near_forbidden_m
        ):
            rejected = "interdit"
        elif on_levels[k]:
            rejected = "multi_niveaux"
        elif stand is None or not in_main:
            rejected = "inaccessible"
        else:
            rejected = None

        bearing = None
        if stand is not None and stand != c.xy:
            bearing = round(math.degrees(math.atan2(stand[0] - c.xy[0], stand[1] - c.xy[1])) % 360, 1)
        sites.append(Site(
            id=f"{prefix}:{rank}", xy=c.xy, stand_xy=stand, kind=c.kind, family=c.sem.family,
            label_fr=c.label, obviousness=c.obviousness, n_similar=0, n_similar_objects=0, line_classes=c.line_classes,
            sym_num=c.obj.sym_num, object_index=index, access_bearing_deg=bearing, rejected=rejected,
        ))
    return sites


def _stand_finder(
    terrain: Terrain, reach: Reachability, config: SiteConfig,
) -> Callable[[_Candidate], tuple[XY | None, bool]]:
    grid, passable, labels = terrain.grid, terrain.passable, reach.labels
    res = grid.res_m
    base_radius = max(config.stand_radius_m, config.stand_radius_cells * res)

    def find(c: _Candidate) -> tuple[XY | None, bool]:
        """Place du coureur, et si elle est dans une zone où un circuit peut se tenir."""
        x, y = c.xy
        cell = grid.cell_of(x, y)
        if cell is not None and passable[cell]:
            return c.xy, bool(reach.usable[cell])
        # Un mur épais cache ses propres cellules : on part de son bord, pas de son axe.
        own = 1.5 * c.half_width_m
        radius = base_radius + own
        hidden = 1.5 * res + own    # l'élément lui-même ne gêne pas la vue
        r0 = max(0, math.floor((grid.y0 - y - radius) / res))
        c0 = max(0, math.floor((x - radius - grid.x0) / res))
        r1 = math.ceil((grid.y0 - y + radius) / res) + 1
        c1 = math.ceil((x + radius - grid.x0) / res) + 1
        if r1 <= 0 or c1 <= 0:
            return None, False
        window = labels[r0:r1, c0:c1]
        rows, cols = np.nonzero(window)
        if not len(rows):
            return None, False
        px = grid.x0 + (cols + c0 + 0.5) * res
        py = grid.y0 - (rows + r0 + 0.5) * res
        dist = np.round(np.hypot(px - x, py - y), 6)
        is_main = reach.usable[r0:r1, c0:c1][rows, cols]
        for k in np.lexsort((cols, rows, dist, ~is_main)):
            if dist[k] <= radius and _in_sight(c.xy, (px[k], py[k]), dist[k], hidden):
                return (float(px[k]), float(py[k])), bool(is_main[k])
        return None, False

    def _in_sight(a: XY, b: XY, dist: float, hidden: float) -> bool:
        for step in np.arange(hidden, dist, res / 2):
            t = step / dist
            cell = grid.cell_of(a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            if cell is None or not passable[cell]:
                return False
        return True

    return find


# ---------------------------------------------------------------------------
# Fusion et contexte
# ---------------------------------------------------------------------------

def _merge(sites: list[Site], dist_m: float) -> list[Site]:
    """Parmi des sites valables presque au même endroit, garde le plus évident."""
    kept: list[Site] = []
    cells: dict[tuple[int, int], list[Site]] = {}
    for s in sorted((s for s in sites if s.rejected is None), key=lambda s: (s.obviousness, s.id)):
        col, row = math.floor(s.xy[0] / dist_m), math.floor(s.xy[1] / dist_m)
        near = (o for i in (-1, 0, 1) for j in (-1, 0, 1) for o in cells.get((col + i, row + j), ()))
        if any(math.dist(s.xy, o.xy) < dist_m for o in near):
            continue
        kept.append(s)
        cells.setdefault((col, row), []).append(s)
    return kept + [s for s in sites if s.rejected is not None]


def _with_context(sites: list[Site], radius_m: float) -> list[Site]:
    """Un élément est moins évident quand d'autres pareils l'entourent (A1 §3.2)."""
    out = [s for s in sites if s.rejected is not None]
    by_label: dict[str, list[Site]] = {}
    for s in sites:
        if s.rejected is None:
            by_label.setdefault(s.label_fr, []).append(s)
    for group in by_label.values():
        xy = np.array([s.xy for s in group])
        owners = [s.id.rsplit(":", 1)[0] for s in group]
        around = cKDTree(xy).query_ball_point(xy, radius_m)
        for s, owner, near in zip(group, owners, around):
            n = len(near) - 1
            harder = min(4, s.obviousness + 1) if n >= 2 else s.obviousness
            # « Bâtiment, coin nord-est » : les autres coins de la même maison ne trompent pas.
            others = {owners[k] for k in near} - {owner}
            out.append(replace(s, n_similar=n, n_similar_objects=len(others), obviousness=harder))
    return out
