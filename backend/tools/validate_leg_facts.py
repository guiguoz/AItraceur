"""Compare les mesures de jambe au jugement du traceur (étape 5.6).

Usage depuis backend/ :
    python tools/validate_leg_facts.py mesurer <annotations> <paquet.json>   # une carte
    python tools/validate_leg_facts.py rapport                               # toutes les cartes mesurées
    python tools/validate_leg_facts.py planche <annotations> <paquet.json> <rang> …   # images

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

import numpy as np
import shapely
from pyproj import Transformer

from aitraceur.mapmodel.package import load_map_package
from aitraceur.routes.context import build_context
from aitraceur.routes.leg import LegFacts, analyze_leg
from aitraceur.sites.extract import extract_sites
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.layers import build_terrain
from aitraceur.terrain.reach import compute_reachability, nearest_passable

ROOT = Path(__file__).parents[2]
REPORT = ROOT / "docs" / "plan" / "mesures" / "P5_validation_jambes.md"
CLASSES = {"L1": ("L1",), "L12": ("L1", "L2"), "L123": ("L1", "L2", "L3")}
CLASSES_FR = {"L1": "nettes (L1)", "L12": "nettes et moins nettes (L1, L2)", "L123": "toutes (L1 à L3)"}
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
            xy = to_map.transform(leg[f"{side}_lon"], leg[f"{side}_lat"])
            cell = nearest_passable(terrain.grid, terrain.passable, xy, SNAP_M)
            # Un point hors du dessin serait ramené au hasard d'un côté ou de l'autre d'une clôture.
            on_map = terrain.mapped_geom.contains(shapely.Point(xy))
            ends.append(terrain.grid.center_of(*cell) if on_map and cell else None)
        row = {"key": leg["key"], "label": leg["label"], "sprint": ctx.sprint}
        if None not in ends:
            start = time.perf_counter()
            row |= summary(analyze_leg(*ends, ctx))
            row["seconds"] = round(time.perf_counter() - start, 2)
        out.append(row)
        print(row["key"][1:], row["label"], {k: v for k, v in row.items() if k not in ("key", "label", "sprint", "routes", "ends")}, flush=True)
    (work_dir() / f"legs_{name}.json").write_text(json.dumps(out), encoding="utf-8")


def summary(facts: LegFacts) -> dict:
    out = {"ends": [facts.a_xy, facts.b_xy], "straight_m": round(facts.straight_m, 1),
           "routes": [np.round(r.xy, 1).tolist() for r in facts.routes]}
    if not facts.routes:
        return out
    best = facts.routes[0]
    return out | {
        "times_s": [round(r.time_s, 1) for r in facts.routes],
        "length_m": round(best.length_m, 1),
        **{f"fastest_{name}": round(best.on_line_m(cls) / max(best.length_m, 1e-9), 3) for name, cls in CLASSES.items()},
        **{f"share_{name}": round(facts.line_share(cls) or 0.0, 3) for name, cls in CLASSES.items()},
        **{f"last_{name}_m": round(_last_offline(best, cls), 1) for name, cls in CLASSES.items()},
        "n_choices": facts.n_choices, "spread": facts.spread and round(facts.spread, 3), "n_turns": best.n_turns,
    }


def _last_offline(route, classes: tuple[str, ...]) -> float:
    """Longueur courue sans ligne juste avant le poste."""
    runs = route.offline_runs(classes, open_counts=False)
    return runs[-1].length_m if runs and runs[-1].start_s_m + runs[-1].length_m > route.length_m - 6 else 0.0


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


def report() -> None:
    rows = []
    for path in sorted(work_dir().glob("legs_*.json")):
        rows += [{**r, "map": path.stem.removeprefix("legs_")} for r in json.loads(path.read_text(encoding="utf-8"))]
    usable = [r for r in rows if r.get("routes")]
    follow, attack = ([r for r in usable if r["label"] == label] for label in ("suivi", "attaque"))
    town = [r for r in usable if r["label"][0].isdigit()]
    rng = np.random.default_rng(0)

    def column(group: list[dict], key: str) -> list[float]:
        return [r[key] for r in group]

    def interval(key: str) -> str:
        a, b = np.array(column(follow, key)), np.array(column(attack, key))
        draws = [auc(rng.choice(a, len(a)), rng.choice(b, len(b))) for _ in range(1000)]
        return " à ".join(f"{v:.2f}" for v in np.percentile(draws, (2.5, 97.5)))

    lines = [
        "# Jambes annotées par le traceur : ce que mesure le moteur (étape 5.6)", "",
        "`python tools/validate_leg_facts.py mesurer <annotations> <paquet.json>` pour chaque carte, puis `rapport`.",
        f"{len(rows)} jambes annotées, {len(rows) - len(usable)} écartées (un bout est hors du terrain dessiné, ou pas d'itinéraire). "
        f"Forêt : {len(follow)} « suivi », {len(attack)} « attaque ». Ville (Caen, Folie-Couvrechef) : {len(town)}.", "",
        "## Forêt : « suivi » ou « attaque » ?", "",
        "Aire sous la courbe ROC de la part courue le long d'une ligne, et intervalle à 95 %.",
        "0,5 = hasard, 1 = sans erreur ; seuil 0,75.", "",
        "| Lignes comptées | Itinéraire le plus rapide | Meilleur des itinéraires qui se valent |", "|---|---|---|",
    ]
    for name, label in CLASSES_FR.items():
        cells = [f"{auc(column(follow, k), column(attack, k)):.2f} ({interval(k)})" for k in (f"fastest_{name}", f"share_{name}")]
        lines.append(f"| {label} | {cells[0]} | {cells[1]} |")
    lines += ["", "Par carte, lignes L1 et L2, meilleur des itinéraires qui se valent :", "",
              "| Carte | suivi | attaque | Aire |", "|---|---|---|---|"]
    for name in sorted({r["map"] for r in follow}):
        a, b = ([r for r in group if r["map"] == name] for group in (follow, attack))
        lines.append(f"| {name} | {len(a)} | {len(b)} | {f'{auc(column(a, 'share_L12'), column(b, 'share_L12')):.2f}' if a and b else '—'} |")
    lines += ["", "Dernier passage sans ligne avant le poste, plus de 50 m (seuil : 70 % des « attaque ») :", "",
              "| Lignes comptées | « attaque » | « suivi » |", "|---|---|---|"]
    for name, label in CLASSES_FR.items():
        shares = [np.mean(np.array(column(g, f"last_{name}_m")) > 50) for g in (attack, follow)]
        lines.append(f"| {label} | {shares[0]:.0%} | {shares[1]:.0%} |")
    n_said = [int(r["label"][0]) for r in town]
    n_found = [min(r["n_choices"], 3) for r in town]
    both = [r for r in town if r["spread"] is not None]
    lines += [
        "", "## Ville : combien de choix ?", "",
        f"Corrélation de rang entre le nombre dit par le traceur et `n_choices` : **{spearman(n_said, n_found):.2f}** (seuil 0,5).", "",
        "| Le traceur dit | 1 trouvé | 2 trouvés | 3 ou plus |", "|---|---|---|---|",
    ]
    for said, label in enumerate(("évident", "deux variantes", "plusieurs")):
        counts = [sum(s == said and f == k for s, f in zip(n_said, n_found)) for k in (1, 2, 3)]
        lines.append(f"| {label} | {counts[0]} | {counts[1]} | {counts[2]} |")
    impact = spearman([int(r["label"][2]) for r in both], [-r["spread"] for r in both])
    lines += ["", f"Importance du choix selon le traceur et faible écart de temps : {impact:.2f} sur {len(both)} jambes (sans seuil).", ""]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(REPORT.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Planche des désaccords
# ---------------------------------------------------------------------------

_GROUND = np.array([[90, 90, 90], [255, 233, 168], [255, 255, 255], [215, 238, 215], [160, 214, 160], [90, 170, 90]], np.uint8)
_LINE_STYLE = {"L1": ((0, 0, 0), 3), "L2": ((150, 70, 0), 2), "L3": ((120, 120, 200), 1)}
_ROUTE_COLORS = ("red", "blue", "magenta", "darkcyan")


def board(name: str, package_path: Path, ranks: list[int], size: int = 640) -> None:
    from PIL import Image, ImageDraw

    from aitraceur.sites.lines import LineIndex

    rows = json.loads((work_dir() / f"legs_{name}.json").read_text(encoding="utf-8"))
    pkg = load_map_package(package_path)
    reading = read_map(pkg)
    terrain = build_terrain(pkg, reading, allow_unresolved=True)
    lines, grid = LineIndex(pkg, reading, terrain.mapped_geom).lines, terrain.grid
    sheet = Image.new("RGB", (size * min(3, len(ranks)), (size + 18) * math.ceil(len(ranks) / 3)), "white")
    for k, rank in enumerate(ranks):
        row = rows[rank]
        xy = np.vstack([np.array(r) for r in row["routes"]])
        low, high = xy.min(axis=0), xy.max(axis=0)
        center, half = (low + high) / 2, max(float((high - low).max()) / 2 + 40, 80)
        west, north, zoom = center[0] - half, center[1] + half, size / (2 * half)
        r = np.clip(((grid.y0 - north + np.arange(size) / zoom) / grid.res_m).astype(int), 0, grid.n_rows - 1)
        c = np.clip(((west - grid.x0 + np.arange(size) / zoom) / grid.res_m).astype(int), 0, grid.n_cols - 1)
        tile = Image.fromarray(_GROUND[terrain.speed_class[np.ix_(r, c)]])
        draw = ImageDraw.Draw(tile)

        def to_px(points, west=west, north=north, zoom=zoom) -> list:
            return [((x - west) * zoom, (north - y) * zoom) for x, y in points]

        for ref in lines:
            x0, y0, x1, y1 = ref.geom.bounds
            if x0 < west + 2 * half and x1 > west and y0 < north and y1 > north - 2 * half:
                color, width = _LINE_STYLE[ref.line_class]
                draw.line(to_px(ref.geom.coords), fill=color, width=width)
        for route, color in reversed(list(zip(row["routes"], _ROUTE_COLORS))):
            draw.line(to_px(route), fill=color, width=3)
        for (x, y), color in zip(to_px(row["ends"]), ("green", "red")):
            draw.ellipse((x - 9, y - 9, x + 9, y + 9), outline=color, width=4)
        corner = ((k % 3) * size, (k // 3) * (size + 18))
        sheet.paste(tile, (corner[0], corner[1] + 18))
        ImageDraw.Draw(sheet).text((corner[0] + 4, corner[1] + 3), f"{name} {rank} : {row['label']}, {row['straight_m']:.0f} m", fill="black")
    out = work_dir() / f"planche_{name}.png"
    sheet.save(out)
    print(out)


def main() -> None:
    match sys.argv[1:]:
        case ["mesurer", name, path]:
            measure(name, Path(path))
        case ["rapport"]:
            report()
        case ["planche", name, path, *ranks]:
            board(name, Path(path), [int(r) for r in ranks])
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
