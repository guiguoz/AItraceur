"""Lignes de la carte, côté par côté : pour savoir laquelle un itinéraire suit ou coupe (étape 5.4)."""

from __future__ import annotations

from collections.abc import Collection, Sequence

import numpy as np
import shapely

from aitraceur.sites.lines import LineRef

_END_DECIMALS = 2     # deux bouts plus proches qu'un centimètre se touchent


class LineSegments:
    """Tous les côtés des lignes porteuses d'une classe, avec l'identité de la ligne.

    Un chemin est souvent dessiné en plusieurs objets mis bout à bout : ils portent la même
    identité tant qu'aucune autre ligne du même symbole ne les rejoint.
    """

    def __init__(self, lines: Sequence[LineRef]) -> None:
        self.lines = tuple(lines)
        self.line_id = _identities(self.lines)
        self.line_class = np.array([int(ref.line_class[1:]) for ref in self.lines], dtype=np.uint8)
        self.is_road = np.array([ref.is_road for ref in self.lines], dtype=bool)
        geoms = np.array([ref.geom for ref in self.lines], dtype=object)
        xy, owner = shapely.get_coordinates(geoms, return_index=True)
        inside = owner[1:] == owner[:-1]
        self.start, self.end = xy[:-1][inside], xy[1:][inside]
        self.owner = owner[:-1][inside]            # rang de la ligne dans `lines`
        delta = self.end - self.start
        self.angle = np.arctan2(delta[:, 1], delta[:, 0])
        self.geoms = shapely.linestrings(np.stack([self.start, self.end], axis=1)) if len(self.start) else np.array([])
        self.tree = shapely.STRtree(self.geoms)

    def followed(
        self, xy: np.ndarray, direction: np.ndarray, corridor_m: float, max_angle_deg: float,
    ) -> np.ndarray:
        """Pour chaque point, la ligne suivie (rang dans `lines`), ou −1.

        La plus nette d'abord, puis la plus proche. Une ligne seulement coupée n'est pas suivie.
        """
        best = np.full(len(xy), -1)
        points = shapely.points(xy)
        p, seg = self.tree.query(points, predicate="dwithin", distance=corridor_m)
        along = undirected_angle(direction[p], self.angle[seg]) < np.radians(max_angle_deg)
        p, seg = p[along], seg[along]
        dist = shapely.distance(points[p], self.geoms[seg])
        owner = self.owner[seg]
        order = np.lexsort((owner, np.round(dist, 2), self.line_class[owner], p))
        first = np.unique(p[order], return_index=True)
        best[first[0]] = owner[order][first[1]]
        return best

    def crossed(self, route: shapely.Geometry, classes: Collection[int]) -> tuple[np.ndarray, np.ndarray]:
        """Lignes que l'itinéraire coupe : (rang de la ligne, abscisse), par abscisse."""
        seg = self.tree.query(route, predicate="intersects")
        seg = seg[np.isin(self.line_class[self.owner[seg]], list(classes))]
        cuts = shapely.intersection(route, self.geoms[seg])
        is_point = shapely.get_type_id(cuts) == 0      # un côté superposé à l'itinéraire est longé
        seg, cuts = seg[is_point], cuts[is_point]
        s_m = shapely.line_locate_point(route, cuts)
        order = np.argsort(s_m, kind="stable")
        return self.owner[seg][order], s_m[order]


def undirected_angle(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Angle entre deux droites, de 0 à π/2."""
    diff = np.abs(a - b) % np.pi
    return np.minimum(diff, np.pi - diff)


def _identities(lines: Sequence[LineRef]) -> np.ndarray:
    parent = list(range(len(lines)))

    def root(k: int) -> int:
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    ends: dict[tuple, list[int]] = {}
    if len(lines):
        geoms = [ref.geom for ref in lines]
        for which in (0, -1):
            xy = np.round(shapely.get_coordinates(shapely.get_point(geoms, which)), _END_DECIMALS)
            for k, (x, y) in enumerate(xy.tolist()):
                ends.setdefault((lines[k].sym_num, lines[k].from_area_edge, x, y), []).append(k)
    for meeting in ends.values():
        if len(meeting) == 2:
            parent[root(meeting[0])] = root(meeting[1])
    return np.array([root(k) for k in range(len(lines))], dtype=np.int32)
