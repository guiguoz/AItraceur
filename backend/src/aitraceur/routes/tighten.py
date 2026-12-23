"""Tend un itinéraire comme un fil entre ses points d'appui (étape 5.3).

La grille n'avance que dans huit directions : à 22° de l'une d'elles, elle allonge un trajet de
8 %. C'est l'ordre de grandeur de l'écart entre deux itinéraires qui se valent. On remplace donc
chaque détour en escalier par la ligne droite quand elle ne coûte pas plus cher.
"""

from __future__ import annotations

import numpy as np

from aitraceur.routes.timefield import Route, polyline_length
from aitraceur.terrain.grid import Grid

_CRUMB_CELLS = 1e-6            # source="implementation"
_MAX_PASSES = 6                # source="implementation"
_MIN_GAIN = 1e-3               # source="implementation" : part du temps sous laquelle on s'arrête


def tighten(route: Route, cost: np.ndarray, grid: Grid) -> Route:
    """Même itinéraire sans les escaliers ; temps et longueur mesurés le long du tracé."""
    points = route.xy
    if len(points) < 3:
        return route
    time_s = float(leg_times(points, cost, grid).sum())
    for n in range(_MAX_PASSES):
        dense = densify(points[::-1], grid.res_m)
        shorter = _pull(dense, leg_times(dense, cost, grid), cost, grid)
        new_time = float(leg_times(shorter, cost, grid).sum())
        if new_time > time_s:        # arrondi : le tracé précédent reste le meilleur
            break
        gain, points, time_s = time_s - new_time, shorter, new_time
        # Un aller et un retour au moins : tirer d'un seul côté décale les angles.
        if n % 2 and gain < _MIN_GAIN * time_s:
            break
    if not np.allclose(points[0], route.xy[0]):
        points = points[::-1]
    return Route(points, time_s, polyline_length(points))


def leg_times(xy: np.ndarray, cost: np.ndarray, grid: Grid) -> np.ndarray:
    """Temps de chaque segment d'une ligne brisée, cellule par cellule ; `inf` s'il coupe un obstacle.

    Calcul exact et non par échantillons : un segment coupé en deux garde le même temps, et
    aucun coin de mur ne passe entre deux échantillons.
    """
    rows, cols = (grid.y0 - xy[:, 1]) / grid.res_m, (xy[:, 0] - grid.x0) / grid.res_m
    n_legs = len(xy) - 1
    ends = np.arange(n_legs)
    leg_r, t_r = _line_crossings(rows)
    leg_c, t_c = _line_crossings(cols)
    leg = np.concatenate([ends, ends, leg_r, leg_c])
    t = np.concatenate([np.zeros(n_legs), np.ones(n_legs), t_r, t_c])
    order = np.lexsort((t, leg))
    leg, t = leg[order], t[order]
    piece = (leg[1:] == leg[:-1])
    leg, start, stop = leg[1:][piece], t[:-1][piece], t[1:][piece]
    length = (stop - start) * np.hypot(*np.diff(xy, axis=0).T)[leg]
    # Une diagonale passe par le coin de quatre cellules : l'arrondi y laisse des miettes.
    real = length > _CRUMB_CELLS * grid.res_m
    leg, length, middle = leg[real], length[real], ((start + stop) / 2)[real]
    r = np.clip((rows[leg] + (rows[leg + 1] - rows[leg]) * middle).astype(int), 0, grid.n_rows - 1)
    c = np.clip((cols[leg] + (cols[leg + 1] - cols[leg]) * middle).astype(int), 0, grid.n_cols - 1)
    return np.bincount(leg, weights=cost[r, c] * length, minlength=n_legs)


def _line_crossings(u: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Où chaque segment coupe les limites de cellules : (segment, position de 0 à 1)."""
    low, high = np.minimum(u[:-1], u[1:]), np.maximum(u[:-1], u[1:])
    first = np.floor(low).astype(int) + 1
    n = np.maximum(0, np.ceil(high).astype(int) - first)
    leg = np.repeat(np.arange(len(n)), n)
    line = first[leg] + np.arange(len(leg)) - np.repeat(np.cumsum(n) - n, n)
    return leg, (line - u[leg]) / (u[leg + 1] - u[leg])


def densify(xy: np.ndarray, step_m: float) -> np.ndarray:
    """Points ajoutés sur les segments, à `step_m` au plus l'un de l'autre."""
    lengths = np.hypot(*np.diff(xy, axis=0).T)
    n = np.maximum(1, np.ceil(lengths / step_m)).astype(int)
    leg = np.repeat(np.arange(len(n)), n)
    rank = np.arange(len(leg)) - np.repeat(np.cumsum(n) - n, n)
    pts = xy[leg] + (xy[leg + 1] - xy[leg]) * (rank / n[leg])[:, None]
    return np.vstack([pts, xy[-1:]])


def _pull(xy: np.ndarray, times: np.ndarray, cost: np.ndarray, grid: Grid) -> np.ndarray:
    """Depuis chaque point gardé, saute au point le plus loin que la ligne droite atteint sans
    perdre de temps (recherche par doublement, puis par moitié)."""
    # Un segment infini (arrondi au ras d'un mur) ne compte pas : le tracé paraît plus rapide
    # qu'il n'est, donc aucun raccourci n'est accepté à tort.
    elapsed = np.concatenate([[0.0], np.cumsum(np.where(np.isfinite(times), times, 0.0))])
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
