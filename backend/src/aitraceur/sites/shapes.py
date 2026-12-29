"""Géométrie des sites : coins, coudes, nœuds d'un réseau de lignes."""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from typing import NamedTuple

import numpy as np
import shapely
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
from shapely.geometry import LineString, MultiLineString, Point, Polygon
from shapely.ops import linemerge

XY = tuple[float, float]


# implementation : deux surfaces dessinées côte à côte laissent entre elles une fente de quelques centimètres ; ce n'est
# pas un angle du terrain.
_CRACK_DEG = 10.0


class Corner(NamedTuple):
    xy: XY
    points_to_deg: float    # vers où l'angle pointe : 0 au nord, 90 à l'est
    wedge_deg: float        # ouverture de l'angle : 90 pour un coin de maison


def heading_deg(a: XY, b: XY) -> float:
    """Direction de a vers b : 0 au nord, 90 à l'est."""
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360


def turn_deg(p0: XY, p1: XY, p2: XY) -> float:
    """Changement de direction en p1, en degrés (0 = tout droit)."""
    ax, ay = p1[0] - p0[0], p1[1] - p0[1]
    bx, by = p2[0] - p1[0], p2[1] - p1[1]
    if math.hypot(ax, ay) < 1e-9 or math.hypot(bx, by) < 1e-9:
        return 0.0
    return abs(math.degrees(math.atan2(ax * by - ay * bx, ax * bx + ay * by)))


def corners(line, min_turn_deg: float, min_side_m: float, simplify_m: float) -> list[Corner]:
    """Sommets d'angle marqués (`min_turn_deg` > 0), dont les deux côtés sont assez longs, après simplification."""
    pts = list(line.simplify(simplify_m).coords)
    closed = len(pts) > 3 and pts[0] == pts[-1]
    if closed:
        pts = pts[:-1]
    found = []
    for i in range(len(pts)) if closed else range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
        if (
            math.dist(p0, p1) >= min_side_m
            and math.dist(p1, p2) >= min_side_m
            and min_turn_deg <= turn_deg(p0, p1, p2) <= 180 - _CRACK_DEG
        ):
            found.append(_corner(p0, p1, p2))
    return found


def _corner(p0: XY, p1: XY, p2: XY) -> Corner:
    wedge = 180.0 - turn_deg(p0, p1, p2)
    # La bissectrice des deux côtés entre dans l'angle ; sa direction opposée est celle de la pointe.
    ux, uy = ((p0[k] - p1[k]) / math.dist(p0, p1) + (p2[k] - p1[k]) / math.dist(p2, p1) for k in (0, 1))
    return Corner((p1[0], p1[1]), heading_deg((ux, uy), (0.0, 0.0)), wedge)


def end_headings(line: LineString, arm_m: float) -> list[tuple[XY, float]]:
    """Les deux bouts d'une ligne, et vers où chacun pointe, mesuré sur `arm_m`."""
    if line.is_ring or line.length < 1e-9:
        return []
    arm_m = min(arm_m, line.length)
    out = []
    for end, inner in ((line.coords[0], line.interpolate(arm_m)), (line.coords[-1], line.interpolate(line.length - arm_m))):
        out.append(((end[0], end[1]), heading_deg((inner.x, inner.y), end[:2])))
    return out


def lone_sides(
    ring, min_turn_deg: float, min_side_m: float, max_side_m: float, simplify_m: float,
) -> list[XY]:
    """Milieu des façades droites que leur seule orientation suffit à désigner.

    Deux façades tournées vers le même point cardinal (huit directions) ne se distinguent pas dans
    une définition de poste : aucune des deux n'est gardée.
    """
    pts = list(shapely.geometry.polygon.orient(Polygon(ring)).exterior.simplify(simplify_m).coords)[:-1]
    # Une façade va d'un angle marqué au suivant ; une façade courbe n'a pas de milieu net.
    n = len(pts)
    marked = [turn_deg(pts[i - 1], pts[i], pts[(i + 1) % n]) >= min_turn_deg for i in range(n)]
    facing: dict[int, list[tuple[float, XY, bool]]] = {}
    for i in range(n):
        (ax, ay), (bx, by) = pts[i], pts[(i + 1) % n]
        length = math.dist(pts[i], pts[(i + 1) % n])
        if length < min_side_m / 2:
            continue
        outward = math.degrees(math.atan2(by - ay, -(bx - ax))) % 360   # anneau direct : dehors à droite
        middle = ((ax + bx) / 2, (ay + by) / 2)
        facing.setdefault(round(outward / 45) % 8, []).append((length, middle, marked[i] and marked[(i + 1) % n]))
    return [
        group[0][1] for _, group in sorted(facing.items())
        if len(group) == 1 and group[0][2] and min_side_m <= group[0][0] <= max_side_m
    ]


def bends(line: LineString, min_turn_deg: float, arm_m: float) -> list[XY]:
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

    # Sur un anneau, le premier sommet est aussi le dernier : ne le compter qu'une fois.
    index = range(0 if closed else 1, len(coords) - 1)
    where = np.array([(at[i] - arm_m, at[i] + arm_m) for i in index])
    where = where % length if closed else np.clip(where, 0.0, length)
    arms = shapely.get_coordinates(shapely.line_interpolate_point(line, where.ravel())).reshape(-1, 2, 2)
    turns = []
    for i, (before, after) in zip(index, arms):
        turn = turn_deg(tuple(before), coords[i], tuple(after))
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


def max_dim_m(poly: Polygon) -> float:
    """Plus grande dimension d'une surface (plus long côté du rectangle orienté)."""
    rect = shapely.oriented_envelope(poly)
    if rect.geom_type != "Polygon":
        return rect.length
    a, b, c = list(rect.exterior.coords)[:3]
    return max(math.dist(a, b), math.dist(b, c))


def merge_lines(lines: Sequence[LineString]) -> list[LineString]:
    """Lignes mises bout à bout quand elles se suivent."""
    if len(lines) < 2:
        return list(lines)
    merged = linemerge(MultiLineString(list(lines)))
    return [g for g in shapely.get_parts(merged) if g.geom_type == "LineString"]


def network(
    lines: Sequence[LineString], classes: Sequence[str], snap_m: float, grid_m: float,
) -> tuple[list[tuple[XY, int, tuple[str, ...]]], list[tuple[LineString, str]]]:
    """Réseau découpé à chaque croisement.

    Renvoie les nœuds (position, nombre de branches, classes des branches) et les tronçons
    continus entre nœuds, avec leur classe. Deux bouts à moins de `snap_m` sont le même nœud :
    OCAD ne raccorde pas toujours les chemins.
    """
    links = list(_gap_links(lines, snap_m))
    noded = shapely.union_all([*lines, *links], grid_size=grid_m)
    edges = [g for g in shapely.get_parts(noded) if g.geom_type == "LineString"]
    if not edges:
        return [], []
    middles = shapely.line_interpolate_point(np.array(edges, dtype=object), 0.5, normalized=True)
    pairs = shapely.STRtree(list(lines)).query_nearest(middles, all_matches=True)
    edge_class = [""] * len(edges)
    for e, k in zip(*pairs):   # chemins superposés : la classe la plus nette
        edge_class[e] = min(edge_class[e], classes[k]) if edge_class[e] else classes[k]

    ends = np.array([xy for e in edges for xy in (e.coords[0], e.coords[-1])])
    group = _cluster(ends, snap_m)
    branches: dict[int, list[int]] = {}
    for i, edge in enumerate(edges):
        a, b = group[2 * i], group[2 * i + 1]
        if a == b and edge.length <= 3 * snap_m:
            continue   # petit raccord à l'intérieur du nœud
        branches.setdefault(a, []).append(i)
        branches.setdefault(b, []).append(i)

    nodes = []
    for g, touching in branches.items():
        members = ends[group == g]
        # Le bout où arrivent le plus de tronçons, puis le plus à l'ouest : toujours le même.
        points, counts = np.unique(members, axis=0, return_counts=True)
        x, y = points[np.argmax(counts)]
        nodes.append(((float(x), float(y)), len(touching), tuple(sorted(edge_class[i] for i in touching))))

    chains = []
    for cls in sorted(set(edge_class)):
        chains += [(c, cls) for c in merge_lines([e for e, k in zip(edges, edge_class) if k == cls])]
    return sorted(nodes), chains


def _gap_links(lines: Sequence[LineString], tol_m: float) -> Iterator[LineString]:
    """Raccords entre un bout de ligne et la ligne voisine qu'il touche presque."""
    tree = shapely.STRtree(list(lines))
    ends = [Point(xy) for line in lines for xy in (line.coords[0], line.coords[-1])]
    best: dict[int, tuple[float, int]] = {}
    for e, k in zip(*tree.query(ends, predicate="dwithin", distance=tol_m)):
        if k != e // 2:
            gap = (ends[e].distance(lines[k]), int(k))
            best[e] = min(best.get(e, gap), gap)
    for e, (gap, k) in sorted(best.items()):
        if gap > 0:
            yield LineString([ends[e], lines[k].interpolate(lines[k].project(ends[e]))])


def _cluster(points: np.ndarray, tol_m: float) -> np.ndarray:
    pairs = cKDTree(points).query_pairs(tol_m, output_type="ndarray")
    n = len(points)
    graph = coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n, n))
    return connected_components(graph, directed=False)[1]
