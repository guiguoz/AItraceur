"""Combien de jambes changeraient d'itinéraire si la recherche tenait compte de la pente (phase 10, §2, V38) ?

    python tools/slope_routes.py carte.json --dtm dossier_des_dalles --legs 50

La recherche normale se fait à plat, puis compte les montées. Ici, un calcul de référence, lent, cherche
l'itinéraire le plus rapide en comptant chaque montée dans le sens de la marche. Les deux itinéraires sont
ensuite mesurés de la même façon. Une jambe « change » si le nouveau fait gagner plus de `--gain` et ne longe
aucun de ceux déjà trouvés.
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import numpy as np
from scipy import ndimage, sparse
from scipy.sparse.csgraph import dijkstra

from aitraceur.mapmodel.package import load_map_package
from aitraceur.relief.placement import contours, usable_dtm
from aitraceur.relief.slope import EFFORT_M_PER_CLIMB_M
from aitraceur.routes.alternatives import _outline, _same
from aitraceur.routes.context import PHYSICAL, build_context
from aitraceur.routes.features import route_facts
from aitraceur.routes.leg import analyze_leg
from aitraceur.routes.tighten import tighten
from aitraceur.routes.timefield import Route, cells_xy, polyline_length, window_around
from aitraceur.sites.extract import extract_sites
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.layers import build_terrain
from aitraceur.terrain.reach import compute_reachability

_STEPS = [(dr, dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1) if (dr, dc) != (0, 0)]


def slope_route(ctx, a, b, smooth_m: float = 20.0) -> Route | None:
    """L'itinéraire le plus rapide de A à B, montées comprises, sur la grille."""
    grid = ctx.grid
    middle = grid.cell_of((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    r0, r1, c0, c1 = window_around(grid, middle, 1.1 * math.dist(a, b) + 50)
    cost = ctx.cost[PHYSICAL][r0:r1, c0:c1]
    rows, cols = np.mgrid[r0:r1, c0:c1]
    xy = np.column_stack([grid.x0 + (cols.ravel() + 0.5) * grid.res_m, grid.y0 - (rows.ravel() + 0.5) * grid.res_m])
    z = ctx.features.dtm.heights(xy).reshape(cost.shape)
    z = np.where(np.isfinite(z), z, np.nanmedian(z))
    z = ndimage.uniform_filter(z, max(1, round(smooth_m / grid.res_m)))
    n_rows, n_cols = cost.shape
    rank = np.arange(cost.size).reshape(cost.shape)
    starts, ends, weights = [], [], []
    for dr, dc in _STEPS:
        here = slice(max(0, -dr), n_rows - max(0, dr)), slice(max(0, -dc), n_cols - max(0, dc))
        there = slice(max(0, dr), n_rows + min(0, dr)), slice(max(0, dc), n_cols + min(0, dc))
        flat = (cost[here] + cost[there]) / 2 * grid.res_m * math.hypot(dr, dc)
        rise = np.maximum(0.0, z[there] - z[here]) * EFFORT_M_PER_CLIMB_M * ctx.features.cost.pace_ref_s_per_m
        ok = np.isfinite(flat)
        starts.append(rank[here][ok])
        ends.append(rank[there][ok])
        weights.append((flat + rise)[ok])
    graph = sparse.csr_matrix((np.concatenate(weights), (np.concatenate(starts), np.concatenate(ends))), (cost.size,) * 2)
    first, last = (rank[grid.cell_of(*p)[0] - r0, grid.cell_of(*p)[1] - c0] for p in (a, b))
    _, before = dijkstra(graph, indices=first, return_predecessors=True)
    if before[last] < 0:
        return None
    cells = [last]
    while cells[-1] != first:
        cells.append(before[cells[-1]])
    points = cells_xy(grid, [(int(k // n_cols) + r0, int(k % n_cols) + c0) for k in reversed(cells)])
    return Route(points, 0.0, polyline_length(points))


def pieces(route: Route, cost, grid, step: int) -> Route:
    """Sans les escaliers, morceau par morceau : tendre tout l'itinéraire le ferait passer par le sommet."""
    n = len(route.xy)
    parts = [tighten(Route(route.xy[k:k + step + 1], 0.0, 0.0), cost, grid) for k in range(0, max(1, n - 1), step)]
    points = np.vstack([parts[0].xy, *(p.xy[1:] for p in parts[1:])])
    return Route(points, sum(p.time_s for p in parts), polyline_length(points))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("package", type=Path)
    parser.add_argument("--dtm", type=Path, required=True)
    parser.add_argument("--legs", type=int, default=50)
    parser.add_argument("--length", type=float, nargs=2, default=(200.0, 900.0))
    parser.add_argument("--gain", type=float, default=0.03)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    pkg = load_map_package(args.package)
    reading = read_map(pkg)
    terrain = build_terrain(pkg, reading, allow_unresolved=True)
    sites = extract_sites(pkg, reading, terrain, compute_reachability(terrain))
    dtm, misplaced = usable_dtm(args.dtm, terrain.mapped_geom, pkg.georef.epsg, contours(pkg, reading))
    if dtm is None:
        sys.exit(f"Pas de relief utilisable : {misplaced or 'dalles absentes'}.")
    ctx = build_context(pkg, reading, terrain, sites, dtm=dtm)
    places = [s.stand_xy for s in sites if s.rejected is None and s.stand_xy is not None]
    rng, gains, changed, t0 = np.random.default_rng(args.seed), [], 0, time.monotonic()
    while len(gains) < args.legs:
        a, b = (places[k] for k in rng.integers(len(places), size=2))
        if not args.length[0] <= math.dist(a, b) <= args.length[1] or not ctx.connected(PHYSICAL, a, b):
            continue
        usual = analyze_leg(a, b, ctx).routes
        found = slope_route(ctx, a, b)
        if not usual or found is None:
            continue
        found = pieces(found, ctx.cost[PHYSICAL], ctx.grid, max(2, round(40 / ctx.grid.res_m)))
        facts = route_facts(found, ctx.features)
        gain = 1 - facts.time_s / usual[0].time_s
        mine = _outline(found, ctx.routes.sep_m)
        new = not any(
            _same(mine, _outline(Route(r.xy, 0.0, r.length_m), ctx.routes.sep_m), ctx.routes) for r in usual
        )
        gains.append(gain)
        changed += gain > args.gain and new
        print(f"{math.dist(a, b):4.0f} m : {usual[0].time_s:4.0f} s, {usual[0].climb_m:3.0f} m de montée → "
              f"{facts.time_s:4.0f} s, {facts.climb_m:3.0f} m{'  nouvel itinéraire' if new else ''}", flush=True)
    print(f"{changed} jambes sur {len(gains)} changent ; gain médian {100 * median(gains):.1f} %, "
          f"le plus grand {100 * max(gains):.0f} % ; {time.monotonic() - t0:.0f} s")


if __name__ == "__main__":
    main()
