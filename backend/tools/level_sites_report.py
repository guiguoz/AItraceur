"""Compte les emplacements admis à chaque couleur sur une carte réelle (critère 4 de la phase 4).

Usage depuis backend/ :
    python tools/level_sites_report.py "Nom affiché" carte.json

Imprime une ligne de tableau et l'ajoute à docs/plan/mesures/P4_sites_par_niveau.md (une par
carte : la ligne du même nom est remplacée).
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from aitraceur.levels.ffco import ORDER, level_spec  # noqa: E402
from aitraceur.levels.formats import Format  # noqa: E402
from aitraceur.levels.sites_filter import site_verdict  # noqa: E402
from aitraceur.mapmodel.package import load_map_package  # noqa: E402
from aitraceur.sites.lines import LineIndex  # noqa: E402
from aitraceur.symbols.classify import read_map  # noqa: E402
from aitraceur.terrain.config import is_sprint  # noqa: E402
from api.v2 import terrain_store  # noqa: E402

OUT = Path(__file__).parents[2] / "docs" / "plan" / "mesures" / "P4_sites_par_niveau.md"
HEADER = """# Emplacements admis à chaque couleur (étape 4.4)

Une ligne par carte : `python tools/level_sites_report.py "Nom" carte.json`, depuis `backend/`.
Carte de ville : règles du sprint ; carte de forêt : règles de la moyenne et de la longue distance.
« — » : cette couleur n'existe pas dans ce format. Valeurs livrées, avec les réponses du traceur du 23 décembre 2026.

| Carte | Format | Emplacements | vert | bleu | jaune | orange | violet | noir | Refus en vert | Refus en bleu | Temps |
|---|---|---|---|---|---|---|---|---|---|---|---|
"""


def row(name: str, package_path: Path) -> str:
    pkg = load_map_package(package_path)
    reading = read_map(pkg)
    data = terrain_store.compute(pkg, reading)
    sites = [s for s in data.sites if s.rejected is None]
    fmt = Format.SPRINT if is_sprint(reading.detection.standard) else Format.LD
    start = time.perf_counter()
    lines = LineIndex(pkg, reading, data.geoms["mapped"]) if fmt.domain == "forest" else None
    counts, refused = [], {}
    for color in ORDER:
        try:
            spec = level_spec(color, fmt)
        except ValueError:
            counts.append("—")
            continue
        verdicts = [site_verdict(s, spec, lines) for s in sites]
        counts.append(str(sum(v.allowed for v in verdicts)))
        rules = Counter(v.rule for v in verdicts if not v.allowed)
        refused[color.value] = ", ".join(f"{rule} {n}" for rule, n in rules.most_common())
    elapsed = time.perf_counter() - start
    return (
        f"| {name} | {fmt.value} | {len(sites)} | {' | '.join(counts)} "
        f"| {refused.get('vert') or '—'} | {refused.get('bleu') or '—'} | {elapsed:.1f} s |"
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
