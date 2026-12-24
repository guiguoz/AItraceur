"""Les calculs les plus répétés des itinéraires, compilés par numba. Mêmes résultats que leurs versions lentes
(`MCP_Geometric` de scikit-image, `trace_cells`, `tighten._times`), qui servent encore si numba manque.

Champ de temps : les cellules à traiter sont rangées par tranches de temps au lieu d'être triées une à une. Une tranche ne dure pas
plus que le plus petit pas possible : deux cellules d'une même tranche ne peuvent donc pas s'améliorer l'une l'autre.
"""

from __future__ import annotations

import math

import numpy as np
from numba import njit

_MAX_BUCKETS = 1 << 22      # au-delà, les coûts sont trop inégaux pour des tranches : l'appelant prend l'autre calcul


def fast_costs(cost: np.ndarray, start: tuple[int, int], res_m: float) -> np.ndarray | None:
    """Temps depuis `start`, `inf` où l'on ne passe pas. None si les coûts ne s'y prêtent pas."""
    finite = cost[np.isfinite(cost)]
    low, high = float(finite.min()), float(finite.max())
    if low <= 0 or (n_buckets := math.ceil(math.sqrt(2) * high / low) + 2) > _MAX_BUCKETS:
        return None
    n_rows, n_cols = cost.shape
    around = np.full((n_rows + 2, n_cols + 2), np.inf)      # un bord fermé évite de vérifier les limites
    around[1:-1, 1:-1] = cost
    at = (start[0] + 1) * (n_cols + 2) + start[1] + 1
    time = _solve(around.ravel(), n_cols + 2, at, res_m, low * res_m, n_buckets)
    return time.reshape(around.shape)[1:-1, 1:-1]


@njit(cache=True, nogil=True)
def _solve(cost, width, start, res_m, slice_s, n_buckets):
    """`cost` à plat, lignes de `width` cellules ; `slice_s` : durée d'une tranche. Les tranches tournent : aucun pas
    n'en saute plus de `n_buckets - 2`."""
    time = np.full(cost.size, np.inf)
    half, slant = res_m / 2, res_m / 2 * math.sqrt(2.0)
    move = np.array([-width - 1, -width, -width + 1, -1, 1, width - 1, width, width + 1])
    step = np.array([slant, half, slant, half, half, slant, half, slant])
    first = np.full(n_buckets, -1, np.int32)        # première entrée de chaque tranche
    size = 4096
    following = np.empty(size, np.int32)            # entrée suivante de la même tranche, ou de la réserve
    cell, at = np.empty(size, np.int32), np.empty(size)
    spare, used = -1, 1                             # entrées libérées, et entrées jamais servies

    time[start] = 0.0
    cell[0], at[0], following[0], first[0] = start, 0.0, -1, 0
    waiting, number, place = 1, 0, 0                # tranche en cours : son numéro, et sa place dans `first`
    while waiting:
        k = first[place]
        if k < 0:
            number += 1
            place = place + 1 if place + 1 < n_buckets else 0
            continue
        first[place] = following[k]
        waiting -= 1
        here, i = at[k], cell[k]
        following[k], spare = spare, k
        if here > time[i]:                          # améliorée depuis
            continue
        cost_here = cost[i]
        for way in range(8):
            j = i + move[way]
            then = here + (cost_here + cost[j]) * step[way]
            if not then < time[j]:
                continue
            time[j] = then
            if spare >= 0:
                k = spare
                spare = following[k]
            else:
                if used == size:
                    following = np.concatenate((following, np.empty(size, np.int32)))
                    cell = np.concatenate((cell, np.empty(size, np.int32)))
                    at = np.concatenate((at, np.empty(size)))
                    size *= 2
                k = used
                used += 1
            into = place + max(0, int(then / slice_s) - number)
            if into >= n_buckets:
                into -= n_buckets
            cell[k], at[k], following[k] = j, then, first[into]
            first[into] = k
            waiting += 1
    return time


@njit(cache=True, nogil=True)
def fast_trace(t_s, cost, row, col, res_m):
    """Rangs des cellules, de (`row`, `col`) à l'origine du champ. `t_s` et `cost` couvrent la même fenêtre. La
    dernière ligne est (-1, -1) si aucun voisin n'est plus proche de l'origine."""
    n_rows, n_cols = t_s.shape
    cells = np.empty((256, 2), np.int64)
    cells[0] = row, col
    n = 1
    here = float(t_s[row, col])
    while here > 0:
        cost_here = float(cost[row, col])
        best_row, best_col, best = -1, -1, math.inf
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                r, c = row + dr, col + dc
                if (dr == 0 and dc == 0) or r < 0 or c < 0 or r >= n_rows or c >= n_cols:
                    continue
                t = float(t_s[r, c])
                if t < here:
                    total = t + (float(cost[r, c]) + cost_here) / 2 * math.hypot(dr, dc) * res_m
                    if total < best:
                        best_row, best_col, best = r, c, total
        if n == len(cells):
            cells = np.concatenate((cells, np.empty((n, 2), np.int64)))
        cells[n] = best_row, best_col
        n += 1
        if best_row < 0:
            break
        row, col = best_row, best_col
        here = float(t_s[row, col])
    return cells[:n]


@njit(cache=True, nogil=True)
def fast_times(row0, col0, row1, col1, cost, res_m, crumb):
    """Temps de chaque segment, en rangs de cellules ; `crumb` : longueur négligée, en cellules."""
    times = np.empty(len(row0))
    for k in range(len(row0)):
        times[k] = _straight(row0[k], col0[k], row1[k], col1[k], cost, res_m, crumb)
    return times


@njit(cache=True, nogil=True)
def fast_pull(row, col, elapsed, cost, res_m, crumb, margin):
    """Rangs des points gardés par `tighten._pull` ; `row`, `col` : le tracé, en rangs de cellules."""
    last = len(row) - 1

    def furthest(i, targets, n):
        """Dernière cible atteinte avant le premier échec, et cet échec (`last + 1` si aucun)."""
        for k in range(n):
            j = targets[k]
            if not _straight(row[i], col[i], row[j], col[j], cost, res_m, crumb) <= (elapsed[j] - elapsed[i]) * margin:
                return (targets[k - 1] if k else i + 1), j
        return targets[n - 1], last + 1

    kept = np.empty(last + 1, np.int64)
    kept[0], n_kept, i = 0, 1, 0
    targets = np.empty(64, np.int64)
    while i < last:
        good, bad = i + 1, last + 1
        n, jump = 0, 2
        while good < last:                           # par doublement
            targets[n] = min(i + jump, last)
            n += 1
            if targets[n - 1] == last:
                break
            jump *= 2
        if n:
            good, bad = furthest(i, targets, n)
        while bad - good > 1 and good < last:        # puis entre un succès et un échec
            low, high, n = good, min(bad, last + 1) - 1, 0
            for part in range(1, 9):
                j = high if part == 8 else int(low + part * ((high - low) / 8))
                if n == 0 or j != targets[n - 1]:
                    targets[n] = j
                    n += 1
            good, failed = furthest(i, targets, n)
            if failed > last:
                break
            bad = failed
        kept[n_kept] = good
        n_kept += 1
        i = good
    return kept[:n_kept]


@njit(cache=True, nogil=True)
def _straight(row0, col0, row1, col1, cost, res_m, crumb):
    n_rows, n_cols = cost.shape
    d_row, d_col = row1 - row0, col1 - col0
    length = math.hypot(d_row, d_col)
    line_r, left_r, way_r = _first_line(row0, row1)
    line_c, left_c, way_c = _first_line(col0, col1)
    start = total = 0.0
    while start < 1:
        at_r = (line_r - row0) / d_row if left_r > 0 else 1.0
        at_c = (line_c - col0) / d_col if left_c > 0 else 1.0
        stop = min(at_r, at_c)
        if (stop - start) * length > crumb:
            middle = (start + stop) / 2
            r = min(max(int(row0 + d_row * middle), 0), n_rows - 1)
            c = min(max(int(col0 + d_col * middle), 0), n_cols - 1)
            total += cost[r, c] * ((stop - start) * length * res_m)
        if left_r <= 0 and left_c <= 0:
            break
        if left_r > 0 and at_r <= stop:
            line_r, left_r = line_r + way_r, left_r - 1
        if left_c > 0 and at_c <= stop:
            line_c, left_c = line_c + way_c, left_c - 1
        start = max(start, stop)
    return total


@njit(cache=True, nogil=True)
def _first_line(u0, u1):
    """Limites de cellules coupées de `u0` à `u1` : la première, leur nombre, et le sens."""
    first = math.floor(min(u0, u1)) + 1
    n = max(0, math.ceil(max(u0, u1)) - first)
    return (first, n, 1) if u1 >= u0 else (first + n - 1, n, -1)
