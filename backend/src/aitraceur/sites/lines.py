"""Index des lignes que le coureur peut suivre (étape 4.3)."""

from __future__ import annotations

from collections.abc import Collection, Iterator
from dataclasses import dataclass

import numpy as np
import shapely
from shapely.geometry import LineString, Point

from aitraceur.mapmodel.package import MapPackage
from aitraceur.sites.model import XY
from aitraceur.symbols.classify import MapReading
from aitraceur.symbols.roles import SymbolSemantics
from aitraceur.terrain.config import DEFAULT_CONFIG
from aitraceur.terrain.layers import usable_semantics
from aitraceur.terrain.rasterize import iter_polygons


@dataclass(frozen=True)
class LineRef:
    geom: LineString
    line_class: str               # "L1" | "L2" | "L3"
    family: str
    label_fr: str
    sym_num: int
    from_area_edge: bool
    is_road: bool = False         # route large : on ne fait pas courir le long en forêt


class LineIndex:
    """Lignes porteuses d'une classe : objets linéaires, et bords des surfaces qui en ont une.

    `mapped` est la zone cartographiée : là où la carte s'arrête, le bord d'un champ n'est pas
    une lisière, et n'est pas gardé.
    """

    def __init__(self, pkg: MapPackage, reading: MapReading, mapped: shapely.Geometry) -> None:
        self.mapped = mapped
        semantics, _ = usable_semantics(reading, allow_unresolved=True)
        self.lines: tuple[LineRef, ...] = (*_line_objects(pkg, semantics), *_area_edges(pkg, semantics, mapped))
        self._by_class: dict[str, tuple[np.ndarray, shapely.STRtree]] = {}
        classes = np.array([ref.line_class for ref in self.lines])
        for cls in sorted(set(classes.tolist())):
            indices = np.nonzero(classes == cls)[0]
            self._by_class[cls] = indices, shapely.STRtree([self.lines[i].geom for i in indices])

    def nearest(self, xy: XY, classes: Collection[str], max_dist_m: float) -> tuple[LineRef, float] | None:
        """Ligne la plus proche d'une des classes, et sa distance ; `None` au-delà de `max_dist_m`."""
        point, best = Point(xy), None
        for cls in sorted(set(classes) & self._by_class.keys()):
            indices, tree = self._by_class[cls]
            # `max_distance` doit être positif ; on filtre ensuite à la distance demandée.
            hits, dists = tree.query_nearest(
                point, max_distance=max_dist_m + 1e-6, return_distance=True, all_matches=False,
            )
            if len(hits) and (best is None or dists[0] < best[1]):
                best = self.lines[indices[hits[0]]], float(dists[0])
        return best

    def within(self, geom: shapely.Geometry, classes: Collection[str]) -> list[LineRef]:
        """Lignes d'une des classes qui touchent `geom`."""
        found = [
            indices[k]
            for cls in set(classes) & self._by_class.keys()
            for indices, tree in (self._by_class[cls],)
            for k in tree.query(geom, predicate="intersects")
        ]
        return [self.lines[i] for i in sorted(found)]


def _line_objects(pkg: MapPackage, semantics: dict[int, SymbolSemantics]) -> Iterator[LineRef]:
    for obj in pkg.objects:
        sem = semantics.get(obj.sym_num)
        if obj.kind != "L" or sem is None or sem.line is None or obj.geom is None:
            continue
        for part in shapely.get_parts(obj.geom):
            if part.length > 0:
                yield LineRef(part, sem.line.value, sem.family, sem.label_fr, obj.sym_num, False, "route" in sem.flags)


def _area_edges(
    pkg: MapPackage, semantics: dict[int, SymbolSemantics], mapped: shapely.Geometry,
) -> Iterator[LineRef]:
    """Un segment par côté. Les morceaux d'un même élément sont réunis d'abord : la limite entre
    deux moitiés d'un champ n'existe pas sur le terrain."""
    groups: dict[int, list] = {}
    for obj in pkg.objects:
        sem = semantics.get(obj.sym_num)
        if obj.kind == "A" and sem is not None and sem.line is not None:
            groups.setdefault(obj.sym_num, []).extend(iter_polygons(obj.geom))
    # La zone cartographiée est connue à la maille grossière près.
    border = mapped.boundary.buffer(DEFAULT_CONFIG.coarse_res_m)
    shapely.prepare(border)
    for sym_num, polys in sorted(groups.items()):
        sem = semantics[sym_num]
        edges = shapely.get_parts(shapely.boundary(shapely.union_all(polys)))
        for ring in edges:
            xy = shapely.get_coordinates(ring)
            segments = shapely.linestrings(np.stack([xy[:-1], xy[1:]], axis=1))
            near = shapely.intersects(border, segments)   # dans cet ordre, `prepare` sert
            for segment, cut in zip(segments, near):
                parts = shapely.get_parts(segment.difference(border)) if cut else [segment]
                for part in parts:
                    if part.length > 0:
                        yield LineRef(part, sem.line.value, sem.family, sem.label_fr, sym_num, True)
