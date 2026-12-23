"""Itinéraires qui se valent entre deux points (étape 5.3).

`S = Ta + Tb` vaut en chaque cellule le temps du meilleur itinéraire de A à B qui passe par elle.
Tout itinéraire franchit chaque ligne de niveau de `Ta − Tb` ; sur cette ligne, un creux de `S`
est le point de passage d'une famille d'itinéraires. Trois lignes et non une : deux variantes qui
se rejoignent avant le milieu y passent au même endroit.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from aitraceur.routes.config import RouteConfig
from aitraceur.routes.tighten import densify, tighten
from aitraceur.routes.timefield import (
    Route, TimeField, Window, cells_xy, polyline_length, trace_cells, window_cell,
)

_EIGHT = np.ones((3, 3), dtype=bool)
_MAX_GATES = 10               # par ligne de niveau. source="implementation"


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
        xy = cells_xy(grid, window, [start])
        return RouteSet((Route(xy, 0.0, 0.0),), 0.0)
    best = float(ta[end])

    found: list[Route] = []
    for gate in _gates(ta, tb, best, grid.res_m, config):
        cells = trace_cells(ta, cost, grid, window, gate)[::-1] + trace_cells(tb, cost, grid, window, gate)[1:]
        xy = cells_xy(grid, window, cells)
        raw = Route(xy, float(ta[gate] + tb[gate]), polyline_length(xy))
        found.append(tighten(raw, cost, grid))
    found.sort(key=lambda r: (r.time_s, r.length_m))

    kept: list[Route] = []
    for route in found:
        if route.time_s > (1 + config.eps) * found[0].time_s:
            break
        if not any(same_route(route, other, config) for other in kept):
            kept.append(route)
    kept = kept[:config.max_routes]
    return RouteSet(tuple(kept), kept[0].time_s)


def same_route(a: Route, b: Route, config: RouteConfig) -> bool:
    """Vrai si l'un des deux longe l'autre sur presque toute sa longueur."""
    step = config.sep_m / 5
    pa, pb = densify(a.xy, step), densify(b.xy, step)
    near_b = cKDTree(pb).query(pa)[0] <= config.sep_m
    near_a = cKDTree(pa).query(pb)[0] <= config.sep_m
    return max(near_b.mean(), near_a.mean()) >= config.same_share


def _gates(
    ta: np.ndarray, tb: np.ndarray, best: float, res_m: float, config: RouteConfig,
) -> Iterator[tuple[int, int]]:
    total = ta + tb
    useful = total <= (1 + config.eps) * best
    with np.errstate(invalid="ignore"):
        ahead = ta - tb
    reach = max(1, round(config.sep_m / res_m))
    for band in config.bands:
        # Cellules au-delà de la ligne de niveau dont une voisine est en deçà : aucune faille,
        # quelle que soit la lenteur du terrain.
        beyond = useful & (ahead >= band * best)
        before = useful & (ahead < band * best)
        line = beyond & ndimage.binary_dilation(before, structure=_EIGHT)
        yield from _dips(total, line, reach)


def _dips(total: np.ndarray, line: np.ndarray, reach: int) -> list[tuple[int, int]]:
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
    return [(r, c) for _, r, c in sorted(dips)[:_MAX_GATES]]


def _common(a: Window, b: Window) -> Window:
    r0, r1, c0, c1 = max(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), min(a[3], b[3])
    return r0, max(r0, r1), c0, max(c0, c1)


def _cut(field: TimeField, window: Window) -> np.ndarray:
    r0, _, c0, _ = field.window
    return field.t_s[window[0] - r0:window[1] - r0, window[2] - c0:window[3] - c0]
