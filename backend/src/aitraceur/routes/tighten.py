"""Tend un itinéraire comme un fil entre ses points d'appui (étape 5.3).

La grille n'avance que dans huit directions : à 22° de l'une d'elles, elle allonge un trajet de
8 %. C'est l'ordre de grandeur de l'écart entre deux itinéraires qui se valent. On remplace donc
chaque détour en escalier par la ligne droite quand elle ne coûte pas plus cher.
"""

from __future__ import annotations

import numpy as np

from aitraceur.routes import timefield
from aitraceur.routes.timefield import Route, polyline_length
from aitraceur.terrain.grid import Grid

_CRUMB_CELLS = 1e-6            # source="implementation"
_NO_LOSS = 1 + 1e-6            # source="implementation" : l'arrondi ne compte pas pour une perte
_MAX_PASSES = 6                # source="implementation"
_MAX_DOUBLINGS = 24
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
    """Temps de chaque segment d'une ligne brisée ; `inf` s'il coupe un obstacle."""
    return _times(xy[:-1], xy[1:], cost, grid)


def _times(starts: np.ndarray, ends: np.ndarray, cost: np.ndarray, grid: Grid) -> np.ndarray:
    """Temps de `starts[k]` à `ends[k]` en ligne droite, cellule par cellule.

    Calcul exact et non par échantillons : un segment coupé en deux garde le même temps, et
    aucun coin de mur ne passe entre deux échantillons.
    """
    row0, row1 = (grid.y0 - starts[:, 1]) / grid.res_m, (grid.y0 - ends[:, 1]) / grid.res_m
    col0, col1 = (starts[:, 0] - grid.x0) / grid.res_m, (ends[:, 0] - grid.x0) / grid.res_m
    if timefield.fast is not None:
        return timefield.fast.fast_times(row0, col0, row1, col1, np.asarray(cost), grid.res_m, _CRUMB_CELLS)
    d_row, d_col = row1 - row0, col1 - col0
    n_legs = len(starts)
    every = np.arange(n_legs)
    leg_r, t_r = _line_crossings(row0, row1)
    leg_c, t_c = _line_crossings(col0, col1)
    leg = np.concatenate([every, every, leg_r, leg_c])
    t = np.concatenate([np.zeros(n_legs), np.ones(n_legs), t_r, t_c])
    order = np.argsort(2 * leg + t)          # par segment, puis le long du segment
    leg, t = leg[order], t[order]
    piece = (leg[1:] == leg[:-1])
    leg, start, stop = leg[1:][piece], t[:-1][piece], t[1:][piece]
    length = (stop - start) * (np.hypot(d_row, d_col) * grid.res_m)[leg]
    # Une diagonale passe par le coin de quatre cellules : l'arrondi y laisse des miettes.
    real = length > _CRUMB_CELLS * grid.res_m
    leg, length, middle = leg[real], length[real], ((start + stop) / 2)[real]
    r = np.clip((row0[leg] + d_row[leg] * middle).astype(int), 0, grid.n_rows - 1)
    c = np.clip((col0[leg] + d_col[leg] * middle).astype(int), 0, grid.n_cols - 1)
    return np.bincount(leg, weights=cost[r, c] * length, minlength=n_legs)


def _line_crossings(u0: np.ndarray, u1: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Où chaque segment coupe les limites de cellules : (segment, position de 0 à 1)."""
    low, high = np.minimum(u0, u1), np.maximum(u0, u1)
    first = np.floor(low).astype(int) + 1
    n = np.maximum(0, np.ceil(high).astype(int) - first)
    leg = np.repeat(np.arange(len(n)), n)
    line = first[leg] + np.arange(len(leg)) - np.repeat(np.cumsum(n) - n, n)
    return leg, (line - u0[leg]) / (u1 - u0)[leg]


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
    perdre de temps : d'abord par doublement, puis en resserrant entre un succès et un échec."""
    # Un segment infini (arrondi au ras d'un mur) ne compte pas : le tracé paraît plus rapide
    # qu'il n'est, donc aucun raccourci n'est accepté à tort.
    elapsed = np.concatenate([[0.0], np.cumsum(np.where(np.isfinite(times), times, 0.0))])
    if timefield.fast is not None:
        row, col = (grid.y0 - xy[:, 1]) / grid.res_m, (xy[:, 0] - grid.x0) / grid.res_m
        return xy[timefield.fast.fast_pull(row, col, elapsed, np.asarray(cost), grid.res_m, _CRUMB_CELLS, _NO_LOSS)]
    last = len(xy) - 1

    def furthest(i: int, targets: np.ndarray) -> tuple[int, int]:
        """Dernière cible atteinte avant le premier échec, et cet échec (`last + 1` si aucun)."""
        direct = _times(np.broadcast_to(xy[i], (len(targets), 2)), xy[targets], cost, grid)
        failed = np.nonzero(~(direct <= (elapsed[targets] - elapsed[i]) * _NO_LOSS))[0]
        if not len(failed):
            return int(targets[-1]), last + 1
        k = failed[0]
        return (int(targets[k - 1]) if k else i + 1), int(targets[k])

    kept, i = [0], 0
    while i < last:
        doubled = i + 2 ** np.arange(1, _MAX_DOUBLINGS)
        good, bad = i + 1, last + 1
        for part in (doubled[:5], doubled[5:]):      # le plus souvent, l'échec est proche
            part = np.unique(np.minimum(part, last))
            part = part[part > good]
            if bad > last and len(part):
                good, bad = furthest(i, part)
        while bad - good > 1 and good < last:
            good, bad_here = furthest(i, np.unique(np.linspace(good, min(bad, last + 1) - 1, 9).astype(int)[1:]))
            if bad_here > last:
                break
            bad = bad_here
        kept.append(good)
        i = good
    return xy[kept]
