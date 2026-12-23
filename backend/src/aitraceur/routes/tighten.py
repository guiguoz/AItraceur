"""Tend un itinéraire comme un fil entre ses points d'appui (étape 5.3).

La grille n'avance que dans huit directions : à 22° de l'une d'elles, elle allonge un trajet de
8 %. C'est l'ordre de grandeur de l'écart entre deux itinéraires qui se valent. On remplace donc
chaque détour en escalier par la ligne droite quand elle ne coûte pas plus cher.
"""

from __future__ import annotations

import numpy as np

from aitraceur.routes.timefield import Route, polyline_length
from aitraceur.terrain.grid import Grid

_SAMPLES_PER_CELL = 4          # source="implementation"
_MAX_PASSES = 6                # source="implementation"
_MIN_GAIN = 1e-3               # source="implementation" : part du temps sous laquelle on s'arrête


def tighten(route: Route, cost: np.ndarray, grid: Grid) -> Route:
    """Même itinéraire sans les escaliers ; temps et longueur mesurés le long du tracé."""
    points = route.xy
    if len(points) < 3:
        return route
    time_s = float(leg_times(points, cost, grid).sum())
    for n in range(_MAX_PASSES):
        dense = _densify(points[::-1], grid.res_m)
        shorter = _pull(dense, leg_times(dense, cost, grid), cost, grid)
        new_time = float(leg_times(shorter, cost, grid).sum())
        gain = time_s - new_time
        points, time_s = shorter, min(time_s, new_time)
        # Un aller et un retour au moins : tirer d'un seul côté décale les angles.
        if n % 2 and gain < _MIN_GAIN * time_s:
            break
    if not np.allclose(points[0], route.xy[0]):
        points = points[::-1]
    return Route(points, time_s, polyline_length(points))


def leg_times(xy: np.ndarray, cost: np.ndarray, grid: Grid) -> np.ndarray:
    """Temps de chaque segment d'une ligne brisée ; `inf` s'il coupe un obstacle."""
    lengths = np.hypot(*np.diff(xy, axis=0).T)
    n = np.maximum(1, np.ceil(lengths / grid.res_m * _SAMPLES_PER_CELL)).astype(int)
    leg = np.repeat(np.arange(len(n)), n)
    rank = np.arange(len(leg)) - np.repeat(np.cumsum(n) - n, n)
    share = (rank + 0.5) / n[leg]
    pts = xy[leg] + (xy[leg + 1] - xy[leg]) * share[:, None]
    # Bornes : un tracé qui longe le bord de la grille peut tomber dessus exactement.
    rows = np.clip(((grid.y0 - pts[:, 1]) / grid.res_m).astype(int), 0, grid.n_rows - 1)
    cols = np.clip(((pts[:, 0] - grid.x0) / grid.res_m).astype(int), 0, grid.n_cols - 1)
    return np.bincount(leg, weights=cost[rows, cols] * (lengths / n)[leg], minlength=len(n))


def _densify(xy: np.ndarray, step_m: float) -> np.ndarray:
    lengths = np.hypot(*np.diff(xy, axis=0).T)
    n = np.maximum(1, np.ceil(lengths / step_m)).astype(int)
    leg = np.repeat(np.arange(len(n)), n)
    rank = np.arange(len(leg)) - np.repeat(np.cumsum(n) - n, n)
    pts = xy[leg] + (xy[leg + 1] - xy[leg]) * (rank / n[leg])[:, None]
    return np.vstack([pts, xy[-1:]])


def _pull(xy: np.ndarray, times: np.ndarray, cost: np.ndarray, grid: Grid) -> np.ndarray:
    """Depuis chaque point gardé, saute au point le plus loin que la ligne droite atteint sans
    perdre de temps (recherche par doublement, puis par moitié)."""
    elapsed = np.concatenate([[0.0], np.cumsum(times)])
    last = len(xy) - 1

    def straight_is_as_fast(i: int, j: int) -> bool:
        direct = leg_times(xy[[i, j]], cost, grid)[0]
        return direct <= (elapsed[j] - elapsed[i]) * (1 + 1e-6)

    kept, i = [0], 0
    while i < last:
        good, step = i + 1, 2
        while i + step <= last and straight_is_as_fast(i, i + step):
            good, step = i + step, step * 2
        low, high = good, min(i + step, last + 1)
        while high - low > 1:
            mid = (low + high) // 2
            if straight_is_as_fast(i, mid):
                low = mid
            else:
                high = mid
        kept.append(low)
        i = low
    return xy[kept]
