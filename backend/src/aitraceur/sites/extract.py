"""Extraction des sites d'une carte : où l'on peut poser un poste, et pourquoi pas ailleurs."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
import shapely
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point

from aitraceur.mapmodel.package import MapObject, MapPackage
from aitraceur.relief.landforms import closed_forms, marked_reentrants
from aitraceur.sites.model import FOREST, SPRINT, XY, Site, SiteConfig
from aitraceur.sites.shapes import (
    bends,
    corners,
    end_headings,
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

# Lignes dont un coude net est un poste, en plus des bouts ; et celles qui ont un haut et un bas.
_BENT_FAMILIES = ("relief", "roche", "eau", "vegetation")
_STEEP_FAMILIES = ("relief", "roche")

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
    elements: tuple[str, ...] = ()          # vide : le nom de `sem`
    points_to_deg: float | None = None
    wedge_deg: float | None = None


@dataclass(frozen=True)
class _Item:
    obj: MapObject
    sem: SymbolSemantics
    half_width_m: float
    tag_side: int | None = None   # côté du bas, d'après les barbes : 1 à gauche du trait, -1 à droite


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
            symbol = pkg.symbols[obj.sym_num]
            width = symbol.line_width_mm if obj.kind == "L" else None
            items.append(_Item(obj, sem, (width or 0.0) * mm / 2, symbol.tag_side))

    points = [i for i in items if i.obj.kind == "P"]
    areas = [i for i in items if i.obj.kind == "A"]
    lines = [i for i in items if i.obj.kind == "L" and i.obj.geom.length > 0]

    found += [
        _Candidate((i.obj.geom.x, i.obj.geom.y), "ponctuel", i.sem, element_name(i.sem), i.sem.obviousness or 4, i.obj)
        for i in points
    ]
    found += _area_sites(areas, config)
    networks = [i for i in lines if i.sem.site == "jonction"]
    for family in sorted({i.sem.family for i in networks}):
        found += _network_sites([i for i in networks if i.sem.family == family], family, config, mm)
    found += _line_sites([i for i in lines if i.sem.site != "jonction"], areas, config, mm)
    found += _family_crossings(lines, config)
    if config.contour_sites:
        found += _contour_sites(pkg, semantics)
    if config.clearing_min_m is not None:
        found += _clearings(areas, config)
    return found


def _contour_sites(pkg: MapPackage, semantics: Mapping[int, SymbolSemantics]) -> Iterable[_Candidate]:
    """Rentrants marqués d'un tiret de pente, et petites courbes fermées : collines et dépressions."""
    def drawn(kind: str, flag: str) -> list[MapObject]:
        return [o for o in pkg.objects if o.kind == kind and o.sym_num in semantics
                and flag in semantics[o.sym_num].flags and o.geom is not None and not o.geom.is_empty]

    curves = drawn("L", "courbe")
    lines = [np.asarray(o.geom.coords)[:, :2] for o in curves]
    marks = [o for o in drawn("P", "tiret_de_pente") if o.bearing_deg is not None]
    ticks = [(o.geom.x, o.geom.y, o.bearing_deg) for o in marks]
    relief = SymbolSemantics(family="relief")
    for form, t in marked_reentrants(lines, ticks):
        yield _Candidate(form.xy, "rentrant", relief, "rentrant", 4, marks[t], elements=("rentrant",))
    tops = closed_forms(lines, ticks)
    for (label, xy), k in zip(tops, _nearest([o.geom for o in curves], [xy for _, xy in tops])):
        yield _Candidate(xy, "ponctuel", relief, label, 4, curves[k], elements=(label,))


def _clearings(areas: list[_Item], config: SiteConfig) -> Iterable[_Candidate]:
    """Petites clairières : le poste est la clairière elle-même. Deux sortes de découvert qui se touchent n'en font qu'une."""
    pieces = [(i, poly) for i in areas if i.sem.family == "vegetation" and "ouvert" in i.sem.flags
              for poly in iter_polygons(i.obj.geom)]
    if not pieces:
        return
    # Deux surfaces dessinées à quelques centimètres l'une de l'autre se touchent.
    whole = shapely.union_all([poly.buffer(0.5) for _, poly in pieces])
    small = [p for p in iter_polygons(whole)
             if config.clearing_min_m <= max_dim_m(p) <= config.small_surface_max_m and p.area >= config.corner_min_area_m2]
    xys = [(p.x, p.y) for p in (poly.point_on_surface() for poly in small)]
    for xy, k in zip(xys, _nearest([poly for _, poly in pieces], xys)):
        yield _Candidate(xy, "petite_surface", pieces[k][0].sem, "petite clairière", 3, pieces[k][0].obj,
                         elements=("petite clairière",))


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
                yield _Candidate((p.x, p.y), "petite_surface", item.sem, element_name(item.sem),
                                 item.sem.obviousness or 3, item.obj)
            elif item.sem.site in ("coin", "petite_surface"):
                outlines.setdefault(element_name(item.sem), []).append((item, poly))

    for label, group in sorted(outlines.items()):
        polys = [poly for _, poly in group]
        # L'union d'abord : la limite entre deux morceaux d'une même rue n'est pas un coin.
        found = [
            corner
            for poly in iter_polygons(shapely.union_all(polys))
            if poly.area >= config.corner_min_area_m2 or group[0][0].sem.family == "batiment"
            for ring in (poly.exterior, *poly.interiors)
            for corner in corners(ring, config.corner_min_turn_deg, config.corner_min_side_m, config.simplify_m)
        ]
        for corner, k in zip(found, _nearest(polys, [c.xy for c in found])):
            item = group[k][0]
            yield _Candidate(corner.xy, "coin", item.sem, _of("coin", label), item.sem.obviousness or 2, item.obj,
                             points_to_deg=corner.points_to_deg, wedge_deg=corner.wedge_deg)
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
    """Coins et bouts des murs, clôtures, limites de végétation ; bouts, coudes et pied des talus, falaises, fossés…"""
    lines, tags = _without_tags(lines, config, mm)
    groups: dict[tuple[str, str], list[_Item]] = {}
    for item in lines:
        groups.setdefault((element_name(item.sem), item.sem.site), []).append(item)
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

    spots: dict[tuple[str, str], list[tuple[XY, str, float | None, float | None]]] = {}
    for k, (key, line) in enumerate(merged):
        if key[1] == "coin":
            spots.setdefault(key, []).extend(
                (c.xy, "coin", c.points_to_deg, c.wedge_deg)
                for c in corners(line, config.corner_min_turn_deg, config.corner_min_side_m, config.simplify_m)
            )
        elif groups[key][0].sem.family in _BENT_FAMILIES:
            ends = [line.coords[0], line.coords[-1]] if not line.is_ring else []
            spots.setdefault(key, []).extend(
                (xy, "coude", None, None)
                for xy in bends(line, config.bend_min_turn_deg, config.bend_arm_m)
                if all(math.dist(xy, end) >= config.bend_arm_m for end in ends)
            )
        if line.is_ring:
            continue
        foot = _foot(line, groups[key], tags.get(key[0], ()), config, mm)
        if foot is not None:
            spots.setdefault(key, []).append((foot, "pied", None, None))
            if line.length < 2 * config.merge_m:            # le pied et les deux bouts sont au même endroit
                continue
        for xy, points_to in end_headings(line, config.bend_arm_m):
            touching = tree.query(Point(xy), predicate="dwithin", distance=config.free_end_mm * mm)
            if all(j == k for j in touching):
                spots.setdefault(key, []).append((xy, "extremite", points_to, None))

    for key, group_spots in sorted(spots.items()):
        label, group = key[0], groups[key]
        owners = _nearest([i.obj.geom for i in group], [spot[0] for spot in group_spots])
        for (xy, kind, points_to, wedge), k in zip(group_spots, owners):
            item = group[k]
            name = _of("extrémité" if kind == "extremite" else kind, label)
            yield _Candidate(xy, kind, item.sem, name, item.sem.obviousness or 3, item.obj,
                             (item.sem.line.value,) if item.sem.line else (), item.half_width_m,
                             points_to_deg=points_to, wedge_deg=wedge)


def _without_tags(
    lines: list[_Item], config: SiteConfig, mm: float,
) -> tuple[list[_Item], dict[str, list[tuple[XY, XY]]]]:
    """Met de côté les barbes de talus et de falaise que le cartographe a dessinées une à une : ce ne sont pas des talus.
    Renvoie les vraies lignes et, par nom d'élément, chaque barbe : le bout qui touche, le bout libre, vers le bas."""
    walls = [i for i in lines if i.sem.family in _STEEP_FAMILIES]
    if not walls:
        return lines, {}
    tree = shapely.STRtree([i.obj.geom for i in walls])
    touch = config.snap_mm * mm
    tags: dict[str, list[tuple[XY, XY]]] = {}
    aside: set[int] = set()
    for item in walls:
        line = item.obj.geom
        if line.length > config.tag_max_mm * mm:
            continue
        ends = [line.coords[0][:2], line.coords[-1][:2]]
        for start, tip in (ends, ends[::-1]):
            near = [walls[k] for k in tree.query(Point(start), predicate="dwithin", distance=touch)]
            if any(element_name(o.sem) == element_name(item.sem) and o.obj.geom.length > line.length
                   and o.obj.geom.distance(Point(tip)) > line.length / 2 and not _at_end(start, o.obj.geom, touch)
                   for o in near):
                tags.setdefault(element_name(item.sem), []).append((start, tip))
                aside.add(item.obj.index)
                break
    return [i for i in lines if i.obj.index not in aside], tags


def _at_end(xy: XY, line: LineString, dist_m: float) -> bool:
    return any(math.dist(xy, end[:2]) <= dist_m for end in (line.coords[0], line.coords[-1]))


def _foot(
    line: LineString, group: list[_Item], tags: Iterable[tuple[XY, XY]], config: SiteConfig, mm: float,
) -> XY | None:
    """Au pied d'une falaise ou d'un talus court, à mi-longueur. `None` si les barbes ne disent pas où est le bas."""
    if line.length > config.foot_max_m or group[0].sem.family not in _STEEP_FAMILIES:
        return None
    middle = line.interpolate(0.5, normalized=True)
    item = group[_nearest([i.obj.geom for i in group], [(middle.x, middle.y)])[0]]
    own = item.obj.geom
    at = own.project(middle)
    (ax, ay), (bx, by) = (own.interpolate(max(0.0, at + d)).coords[0][:2] for d in (-1.0, 1.0))
    side = item.tag_side or 0
    if not side:
        votes = [(bx - ax) * (tip[1] - start[1]) - (by - ay) * (tip[0] - start[0])
                 for start, tip in tags if own.distance(Point(start)) <= config.snap_mm * mm]
        n_left, n_right = sum(v > 0 for v in votes), sum(v < 0 for v in votes)
        side = (n_left > n_right) - (n_left < n_right)
    along = math.hypot(bx - ax, by - ay)
    if not side or along < 1e-9:
        return None
    off = side * (item.half_width_m + config.foot_off_m) / along
    return middle.x - (by - ay) * off, middle.y + (bx - ax) * off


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

    tree = shapely.STRtree(lines)
    ends = [end for chain, _ in chains for end in end_headings(chain, config.bend_arm_m)]
    for (xy, kind, label, obviousness, found_classes), k in zip(spots, _nearest(lines, [s[0] for s in spots])):
        elements, points_to = (element_name(items[k].sem),), None
        if kind in ("jonction", "croisement"):
            meeting = tree.query(Point(xy), predicate="dwithin", distance=2 * config.snap_mm * mm)
            clear = sorted({(items[i].sem.line.value if items[i].sem.line else "L3", element_name(items[i].sem)) for i in meeting})
            elements = tuple(dict.fromkeys(name for _, name in clear)) or elements
        elif kind == "extremite":
            points_to = next((to for end, to in ends if math.dist(end, xy) <= config.noding_grid_m), None)
        yield _Candidate(xy, kind, items[k].sem, label, obviousness, items[k].obj, found_classes,
                         elements=elements, points_to_deg=points_to)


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
                    (part.x, part.y), "croisement", other.sem, f"chemin × {element_name(other.sem)}",
                    _junction_obviousness(classes), other.obj, classes, other.half_width_m,
                    elements=(element_name(path.sem), element_name(other.sem)),
                )


def _nearest(geoms: list, xys: list[XY]) -> list[int]:
    """Pour chaque point, le premier objet parmi les plus proches."""
    if not xys:
        return []
    points, owners = shapely.STRtree(geoms).query_nearest(shapely.points(xys), all_matches=True)
    best = np.full(len(xys), len(geoms))
    np.minimum.at(best, points, owners)
    return best.tolist()


def element_name(sem: SymbolSemantics) -> str:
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
            elements=c.elements or (element_name(c.sem),),
            points_to_deg=_rounded(c.points_to_deg), wedge_deg=_rounded(c.wedge_deg),
        ))
    return sites


def _rounded(angle_deg: float | None) -> float | None:
    return None if angle_deg is None else round(angle_deg, 1)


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
