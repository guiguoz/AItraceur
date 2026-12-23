"""Itinéraires qui se valent entre deux points (étape 5.3).

`S = Ta + Tb` vaut en chaque cellule le temps du meilleur itinéraire de A à B qui passe par elle.
Tout itinéraire franchit chaque ligne de niveau de `Ta − Tb` ; sur cette ligne, un creux de `S`
est le point de passage d'une famille d'itinéraires. Trois lignes et non une : deux variantes qui
se rejoignent avant le milieu y passent au même endroit.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
import shapely
from scipy import ndimage
from shapely.geometry import LineString

from aitraceur.routes.config import RouteConfig
from aitraceur.routes.tighten import tighten
from aitraceur.routes.timefield import (
    Route,
    TimeField,
    Window,
    cells_xy,
    polyline_length,
    resample,
    trace_cells,
    window_cell,
)

_EIGHT = np.ones((3, 3), dtype=bool)
_MAX_GATES = 10               # par ligne de niveau. source="implementation"
_GRID_ERROR = 0.92            # huit directions : au plus 8 % de trop (1 / 1,082)


@dataclass(frozen=True)
class RouteSet:
    routes: tuple[Route, ...]         # du plus rapide au plus lent
    best_time_s: float                # `inf` s'il n'y a aucun itinéraire


def route_alternatives(fa: TimeField, fb: TimeField, cost: np.ndarray, config: RouteConfig) -> RouteSet:
    """Itinéraires de l'origine de `fa` à celle de `fb`. Les deux champs viennent du même `cost`."""
    grid = fa.grid
    window = _common(fa.window, fb.window)
    ta, tb = _cut(fa, window), _cut(fb, window)
    start, end = (window_cell(grid, window, f.origin_xy) for f in (fa, fb))
    if start is None or end is None or not np.isfinite(ta[end]):
        return RouteSet((), math.inf)
    if start == end:
        xy = np.array([grid.center_of(start[0] + window[0], start[1] + window[2])])
        return RouteSet((Route(xy, 0.0, 0.0),), 0.0)
    best = float(ta[end])

    raw = _raw_routes(fa, fb, cost, window, _gates(ta, tb, best, grid.res_m, config), config)
    kept: list[Route] = []
    for candidate in raw:
        # Tendre ne gagne jamais plus que l'erreur de la grille : les suivants arrivent trop tard.
        if len(kept) == config.max_routes and candidate.time_s * _GRID_ERROR > kept[-1].time_s:
            break
        kept.append(tighten(candidate, cost, grid))
        kept = _distinct(kept, config)[:config.max_routes]
    kept = [r for r in kept if r.time_s <= (1 + config.eps) * kept[0].time_s]
    return RouteSet(tuple(kept), kept[0].time_s)


def _raw_routes(
    fa: TimeField, fb: TimeField, cost: np.ndarray, window: Window, gates: list[tuple[int, int]], config: RouteConfig,
) -> list[Route]:
    """Un tracé par point de passage, sur la grille, sans les doublons ; le plus rapide d'abord."""
    grid, routes = fa.grid, []
    seen: set[tuple[int, int]] = set()
    for row, col in gates:
        gate = row + window[0], col + window[2]
        if gate in seen:
            continue       # un itinéraire déjà tracé franchit chaque ligne de niveau
        # Chaque moitié peut sortir de la fenêtre commune : on la suit dans son propre champ.
        to_a, to_b = (trace_cells(f.t_s, cost, grid, f.window, gate) for f in (fa, fb))
        cells = to_a[::-1] + to_b[1:]
        seen.update(cells)
        xy = cells_xy(grid, cells)
        routes.append(Route(xy, _time_at(fa, gate) + _time_at(fb, gate), polyline_length(xy)))
    return _distinct(routes, config)


def _time_at(field: TimeField, cell: tuple[int, int]) -> float:
    return float(field.t_s[cell[0] - field.window[0], cell[1] - field.window[2]])


def _distinct(routes: list[Route], config: RouteConfig) -> list[Route]:
    """Sans les itinéraires qui en longent un plus rapide."""
    kept: list[tuple[Route, _Outline]] = []
    for route in sorted(routes, key=lambda r: (r.time_s, r.length_m)):
        outline = _outline(route, config.sep_m)
        if not any(_same(outline, other, config) for _, other in kept):
            kept.append((route, outline))
    return [route for route, _ in kept]


class _Outline(NamedTuple):
    line: LineString         # sans les escaliers de la grille : bien moins de sommets
    points: np.ndarray       # à distance égale : un tronçon long compte pour sa longueur


def _outline(route: Route, sep_m: float) -> _Outline:
    line = shapely.simplify(LineString(route.xy), sep_m / 10)
    shapely.prepare(line)
    return _Outline(line, shapely.points(resample(route.xy, sep_m / 5)))


def _same(a: _Outline, b: _Outline, config: RouteConfig) -> bool:
    """Vrai si l'un des deux longe l'autre sur presque toute sa longueur."""
    return any(
        shapely.dwithin(line, points, config.sep_m).mean() >= config.same_share
        for line, points in ((a.line, b.points), (b.line, a.points))
    )


def _gates(
    ta: np.ndarray, tb: np.ndarray, best: float, res_m: float, config: RouteConfig,
) -> list[tuple[int, int]]:
    """Points de passage, le plus rapide d'abord."""
    total = ta + tb
    useful = total <= (1 + config.eps) * best
    # Seule la partie utile de la fenêtre compte, avec une cellule de marge.
    rows, cols = (np.flatnonzero(useful.any(axis=k)) for k in (1, 0))
    r0, c0 = max(0, rows[0] - 1), max(0, cols[0] - 1)
    box = slice(r0, rows[-1] + 2), slice(c0, cols[-1] + 2)
    ta, tb, total, useful = ta[box], tb[box], total[box], useful[box]
    with np.errstate(invalid="ignore"):
        ahead = ta - tb
    reach = max(1, round(config.sep_m / res_m))
    dips: list[tuple[float, int, int]] = []
    for band in config.bands:
        # Cellules au-delà de la ligne de niveau dont une voisine est en deçà : aucune faille,
        # quelle que soit la lenteur du terrain.
        beyond = useful & (ahead >= band * best)
        before = useful & (ahead < band * best)
        line = beyond & ndimage.binary_dilation(before, structure=_EIGHT)
        dips += _dips(total, line, reach)
    return [(int(r + r0), int(c + c0)) for _, r, c in sorted(dips)]


def _dips(total: np.ndarray, line: np.ndarray, reach: int) -> list[tuple[float, int, int]]:
    """Creux de `total` le long de chaque morceau de la ligne, à plus de `reach` cellules l'un de l'autre."""
    labels, _ = ndimage.label(line, structure=_EIGHT)
    dips: list[tuple[float, int, int]] = []
    for k, box in enumerate(ndimage.find_objects(labels), start=1):
        here = np.where(labels[box] == k, total[box], np.inf)
        lowest = ndimage.minimum_filter(here, size=2 * reach + 1, mode="constant", cval=np.inf)
        rows, cols = np.nonzero(np.isfinite(here) & (here <= lowest * (1 + 1e-6)))
        kept: list[tuple[float, int, int]] = []
        for t, r, c in sorted(zip(here[rows, cols].tolist(), rows.tolist(), cols.tolist())):
            if all(max(abs(r - r2), abs(c - c2)) > reach for _, r2, c2 in kept):
                kept.append((t, r, c))
        dips += [(t, r + box[0].start, c + box[1].start) for t, r, c in kept]
    return sorted(dips)[:_MAX_GATES]


def _common(a: Window, b: Window) -> Window:
    r0, r1, c0, c1 = max(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), min(a[3], b[3])
    return r0, max(r0, r1), c0, max(c0, c1)


def _cut(field: TimeField, window: Window) -> np.ndarray:
    r0, _, c0, _ = field.window
    return field.t_s[window[0] - r0:window[1] - r0, window[2] - c0:window[3] - c0]
