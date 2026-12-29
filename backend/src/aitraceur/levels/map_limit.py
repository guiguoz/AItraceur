"""Niveau maximal qu'une carte de forêt permet (V43).

Un circuit noir demande du terrain loin des chemins, ou un relief à lire. Aucun texte de la FFCO
trouvé ne le dit : la règle et le niveau des trois cartes qui fixent les seuils viennent du traceur.
Une carte de ville n'est pas mesurée : ses rues y sont des surfaces, pas des lignes.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
import shapely

from aitraceur.levels.ffco import ORDER, Color, MapLimit
from aitraceur.levels.formats import Format
from aitraceur.mapmodel.package import MapPackage
from aitraceur.symbols.classify import MapReading
from aitraceur.terrain.config import is_sprint
from aitraceur.terrain.layers import Terrain, usable_semantics

_SAMPLE_POINTS = 8000        # assez pour une part à 1 % près


@dataclass(frozen=True)
class MapMeasures:
    share_far: float                 # part du terrain praticable loin de tout chemin
    contours_km_per_km2: float


def measure_map(pkg: MapPackage, reading: MapReading, terrain: Terrain, limit: MapLimit) -> MapMeasures | None:
    """Mesure la carte, dans la zone de course si le traceur en a dessiné une ; `None` en ville."""
    if is_sprint(reading.detection.standard):
        return None
    semantics, _ = usable_semantics(reading, allow_unresolved=True)
    lines = [
        (obj.geom, semantics[obj.sym_num]) for obj in pkg.objects
        if obj.kind == "L" and obj.geom is not None and obj.sym_num in semantics
    ]
    paths = [geom for geom, sem in lines if sem.family == "chemin"]
    contours = [geom for geom, sem in lines if "courbe" in sem.flags]
    return MapMeasures(
        _share_far(terrain, paths, limit.far_m),
        _length_m(contours, terrain.mapped_geom) / 1000 / (terrain.mapped_geom.area / 1e6),
    )


def _share_far(terrain: Terrain, paths: list, far_m: float) -> float:
    if not paths:
        return 1.0
    cells = np.argwhere(terrain.passable)
    cells = cells[::max(1, len(cells) // _SAMPLE_POINTS)]
    points = shapely.points([terrain.grid.center_of(int(row), int(col)) for row, col in cells])
    near = shapely.STRtree(paths).query(points, predicate="dwithin", distance=far_m)[0]
    return 1 - len(np.unique(near)) / len(points)


def _length_m(lines: Iterable, area: shapely.Geometry) -> float:
    shapely.prepare(area)
    return sum(float(shapely.length(shapely.intersection(line, area))) for line in lines)


def max_color(measures: MapMeasures, limit: MapLimit) -> Color:
    """Il faut les deux, des chemins partout et peu de relief, pour que la carte soit limitée."""
    limited = measures.share_far < limit.min_share_far and measures.contours_km_per_km2 < limit.min_contours_km_per_km2
    return limit.color if limited else ORDER[-1]


def capped(color: Color, fmt: Format, highest: Color) -> Color:
    """La couleur demandée, ou la plus difficile que la carte permet. En ville, rien ne change."""
    return min(Color(color), highest, key=ORDER.index) if Format(fmt).domain == "forest" else Color(color)


def reason_fr(measures: MapMeasures, limit: MapLimit) -> str:
    text = (
        f"{measures.share_far:.0%} du terrain est à plus de {limit.far_m:.0f} m d'un chemin, et la carte a "
        f"{measures.contours_km_per_km2:.0f} km de courbes de niveau par km²."
    )
    if max_color(measures, limit) is limit.color:
        text += f" Il en faudrait {limit.min_share_far:.0%}, ou {limit.min_contours_km_per_km2:.0f} km de courbes, pour un circuit noir."
    return text.replace("%", " %")
