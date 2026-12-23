"""registry_zones — zones du registre v2 (pont de l'étape 2.8) pour le moteur v1.

Le moteur v1 teste « dans la zone » par lancer de rayon : un point posé exactement sur
le bord est compté dedans ou dehors selon l'orientation du contour. Or le bord d'un
bâtiment ou d'une propriété privée porte de vrais emplacements de poste (coins de maison
donnant sur la rue). On resserre donc chaque contour de quelques centimètres avant de le
confier au moteur : l'intérieur reste interdit, le bord devient sûrement permis.
"""
from __future__ import annotations

import math

import shapely
from shapely.geometry import Polygon

from src.services.generation.geo_utils import M_PER_DEG_LAT, m_per_deg_lng

# Retrait du contour. source="implementation" : bien au-dessus de l'arrondi WGS84,
# bien en dessous de la précision du dessin (0,1 mm = 40 cm au 1:4 000).
EDGE_MARGIN_M = 0.10


def is_registry(body: dict) -> bool:
    """Vrai si les zones de la requête viennent du registre de symboles v2."""
    return body.get("zones_source") == "registry"


def shrink_rings(rings: list, margin_m: float = EDGE_MARGIN_M) -> list[list[list[float]]]:
    """Resserre des anneaux [[lng, lat], …] de `margin_m` mètres vers l'intérieur.

    Un anneau plus étroit que deux fois la marge disparaît ; un anneau étranglé peut en
    donner plusieurs.
    """
    usable = [r for r in rings if isinstance(r, list) and len(r) >= 3]
    if not usable:
        return []
    lng0, lat0 = usable[0][0][0], usable[0][0][1]
    kx, ky = m_per_deg_lng(lat0), M_PER_DEG_LAT

    shrunk: list[list[list[float]]] = []
    for ring in usable:
        poly = Polygon([((p[0] - lng0) * kx, (p[1] - lat0) * ky) for p in ring])
        if not poly.is_valid:
            poly = shapely.make_valid(poly)
        inner = poly.buffer(-margin_m, join_style="mitre")
        for part in shapely.get_parts(inner):
            if part.geom_type == "Polygon" and not part.is_empty:
                shrunk.append(
                    [[lng0 + x / kx, lat0 + y / ky] for x, y in part.exterior.coords]
                )
    return shrunk


class ZoneIndex:
    """Présélection des zones par boîte englobante.

    Ne change aucun résultat : une zone écartée ne pouvait pas contenir le point. Une
    carte de ville a plusieurs milliers de contours, testés à chaque évaluation.
    """

    CELLS_PER_SIDE = 64

    def __init__(self, zones: list) -> None:
        self._zones = zones
        self._boxes = [_zone_bounds(z) for z in zones]
        known = [b for b in self._boxes if b is not None]
        self._cells: dict[tuple[int, int], list[int]] = {}
        if not known:
            return
        self._x0 = min(b[0] for b in known)
        self._y0 = min(b[1] for b in known)
        self._dx = (max(b[2] for b in known) - self._x0) / self.CELLS_PER_SIDE or 1.0
        self._dy = (max(b[3] for b in known) - self._y0) / self.CELLS_PER_SIDE or 1.0
        for i, b in enumerate(self._boxes):
            if b is None:
                continue
            for col in range(self._col(b[0]), self._col(b[2]) + 1):
                for row in range(self._row(b[1]), self._row(b[3]) + 1):
                    self._cells.setdefault((col, row), []).append(i)

    def _col(self, x: float) -> int:
        return math.floor((x - self._x0) / self._dx)

    def _row(self, y: float) -> int:
        return math.floor((y - self._y0) / self._dy)

    def near(self, x: float, y: float) -> list:
        """Zones dont la boîte englobante contient (x, y), dans l'ordre d'origine."""
        if not self._cells:
            return []
        found = []
        for i in self._cells.get((self._col(x), self._row(y)), ()):
            b = self._boxes[i]
            if b[0] <= x <= b[2] and b[1] <= y <= b[3]:
                found.append(self._zones[i])
        return found


def _zone_bounds(zone) -> tuple[float, float, float, float] | None:
    ring = zone if isinstance(zone, list) else zone.get("coordinates")
    if ring:
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        return min(xs), min(ys), max(xs), max(ys)
    if not isinstance(zone, list) and "radius" in zone:
        x, y, r = zone.get("x", 0), zone.get("y", 0), zone.get("radius", 0)
        return x - r, y - r, x + r, y + r
    return None
