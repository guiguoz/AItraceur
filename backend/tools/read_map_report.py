"""
Outil de diagnostic 2.10 — rapport de lecture d'une carte.

Usage :
    python backend/tools/read_map_report.py <carte.json|carte.json.gz>

Affiche :
  - Norme détectée (confiance, preuves)
  - Synthèse des symboles (passés / inconnus / ignorés)
  - Tableau des symboles classifiés (code, label, passabilité, statut)
  - Symboles inconnus à classer manuellement
"""

from __future__ import annotations

import sys
import pathlib

# Résolution des imports depuis backend/src/
_REPO_ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def _load(path: pathlib.Path):
    from aitraceur.mapmodel.package import load_map_package
    if path.suffix == ".gz":
        import gzip, json
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return load_map_package(json.load(fh))
    else:
        import json
        return load_map_package(json.loads(path.read_text(encoding="utf-8")))


def report(path: pathlib.Path) -> None:
    from aitraceur.symbols.classify import read_map

    pkg = _load(path)
    reading = read_map(pkg)

    det = reading.detection
    print(f"\n{'='*60}")
    print(f"Carte   : {path.name}")
    print(f"{'='*60}")
    print(f"Norme   : {det.standard or '(non détectée)'}")
    print(f"Confiance: {det.confidence:.2f}  (seuil 0.25)")
    if det.evidence:
        print("Preuves :")
        for ev in det.evidence[:8]:
            print(f"  {ev}")
    print()

    # Compteurs (status "inconnu" = non classifié ; "ignore" = ignoré)
    n_ignore  = sum(1 for r in reading.readings.values() if r.status == "ignore")
    n_unknown = sum(1 for r in reading.readings.values() if r.status == "inconnu")
    n_known   = sum(1 for r in reading.readings.values() if r.status not in ("inconnu", "ignore"))
    print(f"Symboles classifiés : {n_known}  |  inconnus : {n_unknown}  |  ignorés : {n_ignore}")
    print()

    # Tableau des symboles classifiés
    print(f"{'Code':<10} {'Nom':<35} {'Passabilite':<18} {'Famille':<15} Statut")
    print("-" * 90)
    for sym_num, r in sorted(reading.readings.items()):
        if r.status == "ignore":
            continue
        code = str(sym_num // 1000) + "." + str(sym_num % 1000) if sym_num else "?"
        name = (r.symbol.name or "")[:34] if r.symbol else ""
        if r.semantics:
            passab = r.semantics.passability.value if r.semantics.passability else "-"
            family = r.semantics.family or "-"
        else:
            passab = "-"
            family = "-"
        status = r.status or "?"
        print(f"{code:<10} {name:<35} {passab:<18} {family:<15} {status}")

    if n_unknown:
        print()
        print(f"Symboles INCONNUS ({n_unknown}) — à classer manuellement :")
        for sym_num, r in sorted(reading.readings.items()):
            if r.status == "inconnu":
                code = str(sym_num // 1000) + "." + str(sym_num % 1000)
                sname = r.symbol.name if r.symbol else "(sans nom)"
                print(f"  {code:<10}  {sname}")

    print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage : python backend/tools/read_map_report.py <carte.json|.json.gz>")
        sys.exit(1)
    report(pathlib.Path(sys.argv[1]))
