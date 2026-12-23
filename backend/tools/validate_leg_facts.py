"""Compare les mesures de jambe au jugement du traceur (étape 5.6).

Usage depuis backend/ :
    python tools/validate_leg_facts.py mesurer <annotations> <paquet.json>   # une carte
    python tools/validate_leg_facts.py rapport                               # toutes les cartes mesurées
    python tools/validate_leg_facts.py planche <annotations> [rang …]        # images des jambes

`<annotations>` est le nom de `output/annotations_<nom>.csv`. Le paquet vient de
`node frontend/scripts/ocd2package.mjs carte.ocd paquet.json`. Les mesures par jambe et les images
restent hors du dépôt, dans le dossier `AITRACEUR_MAPS_DIR` ; seul le rapport y entre
(docs/plan/mesures/P5_validation_jambes.md).
"""

from __future__ import annotations

import csv
import json
import math
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

import numpy as np  # noqa: E402
from pyproj import Transformer  # noqa: E402

from aitraceur.mapmodel.package import load_map_package  # noqa: E402
from aitraceur.routes.context import build_context  # noqa: E402
from aitraceur.routes.leg import LegFacts, analyze_leg  # noqa: E402
from aitraceur.sites.extract import extract_sites  # noqa: E402
from aitraceur.symbols.classify import read_map  # noqa: E402
from aitraceur.terrain.layers import build_terrain  # noqa: E402
from aitraceur.terrain.reach import compute_reachability, nearest_passable  # noqa: E402

ROOT = Path(__file__).parents[2]
REPORT = ROOT / "docs" / "plan" / "mesures" / "P5_validation_jambes.md"
SNAP_M = 15.0            # au-delà, le bout de la jambe n'est pas sur le terrain dessiné


def work_dir() -> Path:
    folder = os.environ.get("AITRACEUR_MAPS_DIR")
    if not folder:
        sys.exit("Indiquez un dossier hors du dépôt dans la variable AITRACEUR_MAPS_DIR.")
    return Path(folder)


def annotated_legs(name: str) -> list[dict]:
    """Jambes annotées, la dernière étiquette de chacune, sans les « uncertain »."""
    with (ROOT / "output" / f"annotations_{name}.csv").open(encoding="utf-8") as f:
        rows = sorted(csv.DictReader(f), key=lambda r: r["timestamp"])
    labels = {(r["map"], r["circuit_id"], int(r["leg_index"])): r["label"] for r in rows}
    with (ROOT / "output" / f"intent_legs_{name}.csv").open(encoding="utf-8") as f:
        legs = {(r["map_name"], r["circuit_id"], int(r["leg_index"])): r for r in csv.DictReader(f)}
    return [
        {"key": key, "label": label, **{k: float(legs[key][k]) for k in ("start_lat", "start_lon", "end_lat", "end_lon")}}
        for key, label in sorted(labels.items()) if label != "uncertain" and key in legs
    ]


def measure(name: str, package_path: Path) -> None:
    pkg = load_map_package(package_path)
    reading = read_map(pkg)
    start = time.perf_counter()
    terrain = build_terrain(pkg, reading, allow_unresolved=True)
    sites = extract_sites(pkg, reading, terrain, compute_reachability(terrain))
    ctx = build_context(pkg, reading, terrain, sites)
    print(f"{name} : carte prête en {time.perf_counter() - start:.1f} s", flush=True)
    to_map = Transformer.from_crs("EPSG:4326", f"EPSG:{pkg.georef.epsg}", always_xy=True)
    out = []
    for leg in annotated_legs(name):
        ends = []
        for side in ("start", "end"):
            cell = nearest_passable(terrain.grid, terrain.passable, to_map.transform(leg[f"{side}_lon"], leg[f"{side}_lat"]), SNAP_M)
            ends.append(None if cell is None else terrain.grid.center_of(*cell))
        row = {"key": leg["key"], "label": leg["label"], "sprint": ctx.sprint}
        if None not in ends:
            start = time.perf_counter()
            row |= summary(analyze_leg(*ends, ctx))
            row["seconds"] = round(time.perf_counter() - start, 2)
        out.append(row)
        print(row["key"][1:], row["label"], {k: v for k, v in row.items() if k not in ("key", "label", "sprint", "routes", "ends")}, flush=True)
    (work_dir() / f"legs_{name}.json").write_text(json.dumps(out), encoding="utf-8")


def summary(facts: LegFacts) -> dict:
    if not facts.routes:
        return {"ends": [facts.a_xy, facts.b_xy], "straight_m": facts.straight_m, "routes": []}
    best = facts.routes[0]
    runs = best.offline_runs(("L1", "L2", "L3"), open_counts=False)
    return {
        "ends": [facts.a_xy, facts.b_xy], "straight_m": round(facts.straight_m, 1),
        "routes": [np.round(r.xy, 1).tolist() for r in facts.routes],
        "times_s": [round(r.time_s, 1) for r in facts.routes],
        "length_m": round(best.length_m, 1),
        **{f"on_{n}": round(best.on_line_m(cls) / max(best.length_m, 1e-9), 3)
           for n, cls in (("L1", ("L1",)), ("L12", ("L1", "L2")), ("L123", ("L1", "L2", "L3")))},
        "max_offline_m": round(max((r.length_m for r in runs), default=0.0), 1),
        "last_offline_m": round(runs[-1].length_m if runs and runs[-1].ends_on is None else 0.0, 1),
        "attack_m": {str(k): v and round(v, 1) for k, v in facts.attack_dist_m.items()},
        "n_choices": facts.n_choices, "spread": facts.spread and round(facts.spread, 3),
        "n_turns": best.n_turns,
    }


# ---------------------------------------------------------------------------
# Rapport
# ---------------------------------------------------------------------------

def auc(positive: list[float], negative: list[float]) -> float:
    """Aire sous la courbe ROC : chance qu'une jambe positive dépasse une jambe négative."""
    p, n = np.array(positive)[:, None], np.array(negative)[None, :]
    return float(((p > n) + 0.5 * (p == n)).mean())


def spearman(a: list[float], b: list[float]) -> float:
    from scipy.stats import spearmanr
    return float(spearmanr(a, b).statistic)


def main() -> None:
    match sys.argv[1:]:
        case ["mesurer", name, path]:
            measure(name, Path(path))
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
