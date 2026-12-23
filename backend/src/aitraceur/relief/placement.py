"""La carte est-elle à sa place ? Les courbes de niveau dessinées doivent suivre celles du terrain.

Une carte mal géoréférencée recevrait les montées d'un autre endroit. Sur onze cartes françaises, les
dix bien placées donnent au plus 0,60 et la mal placée 1,16 (docs/plan/mesures/P6_relief.md)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from shapely.geometry.base import BaseGeometry

from aitraceur.mapmodel.package import MapPackage
from aitraceur.relief.dtm import Dtm, load_dtm
from aitraceur.routes.timefield import resample
from aitraceur.symbols.classify import MapReading
from aitraceur.terrain.layers import usable_semantics

MISPLACED_RATIO = 0.8
"""source="implementation"""

_SHIFT_M = 100.0
_STEP_M = 10.0
_MIN_LENGTH_M = 100.0       # une courbe plus courte est plate partout
_MIN_CONTOURS = 8           # en dessous, on ne peut rien dire


def contours(pkg: MapPackage, reading: MapReading) -> list[np.ndarray]:
    semantics, _ = usable_semantics(reading, allow_unresolved=True)
    numbers = {num for num, sem in semantics.items() if "courbe" in sem.flags}
    return [
        np.asarray(part.coords)[:, :2]
        for obj in pkg.objects if obj.kind == "L" and obj.sym_num in numbers and obj.geom is not None
        for part in getattr(obj.geom, "geoms", [obj.geom]) if part.length >= _MIN_LENGTH_M
    ]


def placement_ratio(dtm: Dtm, lines: Sequence[np.ndarray]) -> float | None:
    """Variation d'altitude le long des courbes, divisée par ce qu'elle serait avec la carte décalée
    de 100 m : bien moins de 1 si elle est à sa place. `None` s'il y a trop peu de courbes."""
    if len(lines) < _MIN_CONTOURS:
        return None
    points = [resample(line, _STEP_M) for line in lines]
    here = _unevenness(dtm, points, (0.0, 0.0))
    around = [
        _unevenness(dtm, points, (_SHIFT_M * math.cos(a), _SHIFT_M * math.sin(a)))
        for a in np.linspace(0, 2 * math.pi, 8, endpoint=False)
    ]
    reference = np.nanmedian(around) if np.isfinite(around).any() else math.nan
    return here / float(reference) if math.isfinite(here) and reference > 0 else None


def usable_dtm(folder: Path, mapped: BaseGeometry, epsg: int, lines: Sequence[np.ndarray]) -> tuple[Dtm | None, bool]:
    """Relief de la carte, et si on l'écarte parce que la carte n'est pas à sa place."""
    dtm = load_dtm(folder, mapped, epsg)
    ratio = placement_ratio(dtm, lines) if dtm is not None else None
    if ratio is not None and ratio > MISPLACED_RATIO:
        return None, True
    return dtm, False


def _unevenness(dtm: Dtm, points: Sequence[np.ndarray], shift: tuple[float, float]) -> float:
    """Écart-type de l'altitude le long d'une courbe, médiane des courbes."""
    z = dtm.heights(np.concatenate(points) + shift)
    parts = np.split(z, np.cumsum([len(p) for p in points])[:-1])
    spread = [np.std(part) for part in parts if np.isfinite(part).all()]
    return float(np.median(spread)) if spread else math.nan
