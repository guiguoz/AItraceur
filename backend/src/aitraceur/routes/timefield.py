"""Temps minimal depuis un point, et tracé d'un itinéraire (étape 5.2)."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import numpy as np
from skimage.graph import MCP_Geometric

from aitraceur.terrain.grid import Grid

try:
    from aitraceur.routes import fastfield as fast
except ImportError:      # numba pas encore installé : mêmes résultats, huit fois plus lentement
    logging.getLogger(__name__).warning("numba absent : calcul des itinéraires lent. Relancer `pip install -r requirements.txt`.")
    fast = None

XY = tuple[float, float]
Window = tuple[int, int, int, int]      # r0, r1, c0, c1 dans la grille

_INCOHERENT = "Champ de temps incohérent : aucun voisin plus proche de l'origine."
_STEPS = [(dr, dc, math.hypot(dr, dc)) for dr in (-1, 0, 1) for dc in (-1, 0, 1) if (dr, dc) != (0, 0)]


@dataclass(frozen=True)
class Route:
    xy: np.ndarray            # (n, 2) mètres, de l'origine vers la destination
    time_s: float             # à l'allure de référence
    length_m: float


@dataclass(frozen=True)
class TimeField:
    grid: Grid
    origin_xy: XY
    window: Window
    t_s: np.ndarray           # float32 ; `inf` si le point est inatteignable dans la fenêtre

    def at(self, xy: XY) -> float:
        """Temps depuis l'origine ; `inf` hors de la fenêtre."""
        cell = window_cell(self.grid, self.window, xy)
        return math.inf if cell is None else float(self.t_s[cell])

    def route_to(self, xy: XY, cost: np.ndarray) -> Route | None:
        return trace(self.t_s, cost, self.grid, self.window, xy)


def time_field(cost: np.ndarray, grid: Grid, origin_xy: XY, *, radius_m: float | None = None) -> TimeField:
    """Champ de temps depuis `origin_xy` (la place du coureur), dans un carré de demi-côté
    `radius_m`, ou sur toute la grille."""
    cell = grid.cell_of(*origin_xy)
    if cell is None or not np.isfinite(cost[cell]):
        raise ValueError(f"Point de départ non franchissable : {origin_xy}")
    window = window_around(grid, cell, radius_m)
    r0, r1, c0, c1 = window
    inside, start = cost[r0:r1, c0:c1], (cell[0] - r0, cell[1] - c0)
    t_s = None if fast is None else fast.fast_costs(inside, start, grid.res_m)
    if t_s is None:
        t_s, _ = MCP_Geometric(inside, fully_connected=True, sampling=(grid.res_m, grid.res_m)).find_costs([start])
    return TimeField(grid, origin_xy, window, t_s.astype(np.float32))


def window_around(grid: Grid, cell: tuple[int, int], radius_m: float | None) -> Window:
    if radius_m is None:
        return 0, grid.n_rows, 0, grid.n_cols
    reach = math.ceil(radius_m / grid.res_m)
    row, col = cell
    return max(0, row - reach), min(grid.n_rows, row + reach + 1), max(0, col - reach), min(grid.n_cols, col + reach + 1)


def window_cell(grid: Grid, window: Window, xy: XY) -> tuple[int, int] | None:
    """Cellule du point, comptée depuis le coin de la fenêtre."""
    cell = grid.cell_of(*xy)
    r0, r1, c0, c1 = window
    if cell is None or not (r0 <= cell[0] < r1 and c0 <= cell[1] < c1):
        return None
    return cell[0] - r0, cell[1] - c0


def trace(t_s: np.ndarray, cost: np.ndarray, grid: Grid, window: Window, dest_xy: XY) -> Route | None:
    """Remonte le champ de `dest_xy` à l'origine, sans l'objet qui l'a calculé.

    À chaque pas, le voisin qui minimise son temps plus celui du pas, compté comme le solveur :
    moyenne des deux cellules × distance.
    """
    cell = window_cell(grid, window, dest_xy)
    if cell is None or not np.isfinite(t_s[cell]):
        return None
    xy = cells_xy(grid, trace_cells(t_s, cost, grid, window, (cell[0] + window[0], cell[1] + window[2]))[::-1])
    return Route(xy, float(t_s[cell]), polyline_length(xy))


def trace_cells(
    t_s: np.ndarray, cost: np.ndarray, grid: Grid, window: Window, cell: tuple[int, int],
) -> list[tuple[int, int]]:
    """Cellules de `cell` jusqu'à l'origine du champ. Rangs dans la grille entière."""
    r0, r1, c0, c1 = window
    row, col = cell
    if fast is not None:
        found = fast.fast_trace(np.asarray(t_s), np.asarray(cost[r0:r1, c0:c1]), row - r0, col - c0, grid.res_m)
        if found[-1, 0] < 0:
            raise ValueError(_INCOHERENT)
        return [(r + r0, c + c0) for r, c in found.tolist()]
    here = float(t_s[row - r0, col - c0])
    cells = [cell]
    while here > 0:
        cost_here = float(cost[row, col])
        best, best_total = None, math.inf
        for dr, dc, dist in _STEPS:
            r, c = row + dr, col + dc
            if r0 <= r < r1 and c0 <= c < c1:
                t = float(t_s[r - r0, c - c0])
                if t < here:      # toujours vers l'origine : l'arrondi ne peut pas faire tourner en rond
                    total = t + (float(cost[r, c]) + cost_here) / 2 * dist * grid.res_m
                    if total < best_total:
                        best, best_total = (r, c), total
        if best is None:
            raise ValueError(_INCOHERENT)
        row, col = best
        here = float(t_s[row - r0, col - c0])
        cells.append(best)
    return cells


def cells_xy(grid: Grid, cells: list[tuple[int, int]]) -> np.ndarray:
    """Centres des cellules, en mètres."""
    rc = np.asarray(cells, dtype=float)
    return np.column_stack([grid.x0 + (rc[:, 1] + 0.5) * grid.res_m, grid.y0 - (rc[:, 0] + 0.5) * grid.res_m])


def polyline_length(xy: np.ndarray) -> float:
    return float(np.hypot(*np.diff(xy, axis=0).T).sum())


def resample(xy: np.ndarray, step_m: float) -> np.ndarray:
    """Points à distance égale le long d'une ligne brisée, `step_m` au plus, bouts compris."""
    along = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
    n = max(1, math.ceil(along[-1] / step_m - 1e-9))
    at = np.linspace(0, along[-1], n + 1)
    return np.column_stack([np.interp(at, along, xy[:, 0]), np.interp(at, along, xy[:, 1])])
