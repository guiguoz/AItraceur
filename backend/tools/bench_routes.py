"""Mesure les durées de l'analyse des jambes (étape 5.8, budget K9).

Usage depuis backend/ :
    python tools/bench_routes.py <paquet.json> [<paquet.json> …]

Les paquets viennent de `node frontend/scripts/ocd2package.mjs carte.ocd paquet.json`. Une ligne de
tableau par carte, à recopier dans docs/plan/mesures/P5_budget.md. Ne rien lancer d'autre pendant la mesure.
"""

from __future__ import annotations

import math
import os
import platform
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import numpy as np

from aitraceur.mapmodel.package import load_map_package
from aitraceur.routes.context import FieldStore, build_context, radius_for
from aitraceur.routes.leg import analyze_leg
from aitraceur.sites.extract import extract_sites
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.config import is_sprint
from aitraceur.terrain.layers import build_terrain
from aitraceur.terrain.reach import compute_reachability

N_FIELDS, N_LEGS = 5, 20
LEG_M = {True: (50, 400), False: (100, 900)}   # jambes tirées au hasard : ville, forêt


def bench(path: Path) -> str:
    rng = np.random.default_rng(0)
    start = time.perf_counter()
    pkg = load_map_package(path)
    reading = read_map(pkg)
    terrain = build_terrain(pkg, reading, allow_unresolved=True)
    sites = [s for s in extract_sites(pkg, reading, terrain, compute_reachability(terrain)) if s.rejected is None]
    ctx = build_context(pkg, reading, terrain, sites)
    ready_s = time.perf_counter() - start

    stands = np.array([s.stand_xy or s.xy for s in sites])
    low, high = LEG_M[is_sprint(reading.detection.standard)]
    field_s = []
    for k in rng.choice(len(stands), N_FIELDS):
        start = time.perf_counter()
        ctx.fields.get("libre", tuple(stands[k]), radius_for(high))
        field_s.append(time.perf_counter() - start)

    cold, warm = [], []
    while len(cold) < N_LEGS:
        a, b = stands[rng.choice(len(stands), 2)]
        if not low <= math.dist(a, b) <= high:
            continue
        ctx.fields = FieldStore(ctx.grid, ctx.cost)      # rien en mémoire
        for durations in (cold, warm):
            start = time.perf_counter()
            analyze_leg(tuple(a), tuple(b), ctx)
            durations.append(time.perf_counter() - start)
    all_min = len(sites) * float(np.median(field_s)) / 60
    cores = max(1, (os.cpu_count() or 2) - 1)
    return (
        f"| {path.stem} | {len(sites)} | {ready_s:.1f} s | {np.median(field_s):.2f} s "
        f"| {np.median(cold):.2f} s ({np.quantile(cold, 0.9):.2f}) | {np.median(warm):.2f} s ({np.quantile(warm, 0.9):.2f}) "
        f"| {all_min:.0f} min ; {all_min / cores:.0f} min sur {cores} cœurs |"
    )


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    print(f"{platform.processor() or platform.machine()}, {os.cpu_count()} cœurs, Python {platform.python_version()}\n")
    print("| Carte | Emplacements | Carte prête | Un champ | Jambe à froid (9 sur 10) | Jambe en mémoire (9 sur 10) | Un champ par emplacement |")
    print("|---|---|---|---|---|---|---|")
    for path in sys.argv[1:]:
        print(bench(Path(path)), flush=True)


if __name__ == "__main__":
    main()
