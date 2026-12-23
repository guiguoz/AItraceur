"""Mesure le terrain et les emplacements d'une carte réelle (étape 3.10).

Usage depuis backend/ :
    python tools/terrain_report.py "Nom affiché" carte.json

Imprime une ligne de tableau et l'ajoute à docs/plan/mesures/P3_cartes.md (une par carte : la
ligne du même nom est remplacée).
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from aitraceur.mapmodel.package import load_map_package  # noqa: E402
from aitraceur.symbols.classify import read_map  # noqa: E402
from api.v2 import terrain_store  # noqa: E402

OUT = Path(__file__).parents[2] / "docs" / "plan" / "mesures" / "P3_cartes.md"
HEADER = """# Terrain et emplacements des cartes d'essai (étape 3.10)

Une ligne par carte : `python tools/terrain_report.py "Nom" carte.json`, depuis `backend/`.
Le temps comprend la grille, les zones et les emplacements, sans la lecture du paquet.

| Carte | Résolution | Grille | Temps de construction | Composantes | Sites valables | Refusés (par motif) | Passages étroits |
|---|---|---|---|---|---|---|---|
"""


def row(name: str, package_path: Path) -> str:
    pkg = load_map_package(package_path)
    reading = read_map(pkg)
    start = time.perf_counter()
    data = terrain_store.compute(pkg, reading)
    elapsed = time.perf_counter() - start
    summary = data.summary
    rejected = Counter(s.rejected for s in data.sites if s.rejected)
    reasons = ", ".join(f"{reason} {n}" for reason, n in rejected.most_common()) or "aucun"
    n_rows, n_cols = summary["grid"]
    return (
        f"| {name} | {summary['resolution_m']:.2f} m | {n_rows} × {n_cols} | {elapsed:.1f} s "
        f"| {summary['n_components']} | {len(data.sites) - rejected.total()} | {reasons} "
        f"| {len(summary['narrow_access'])} |"
    )


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    name, package_path = sys.argv[1:]
    line = row(name, Path(package_path))
    print(line)
    text = OUT.read_text(encoding="utf-8") if OUT.exists() else HEADER
    kept = [old for old in text.splitlines() if not old.startswith(f"| {name} |")]
    OUT.write_text("\n".join([*kept, line]) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
