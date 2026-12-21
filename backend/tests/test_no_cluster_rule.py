"""
1.2 — Vérifier que la règle cluster de désorientation a bien été supprimée.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import subprocess


def test_no_disorientation_cluster_in_src():
    """La chaîne 'disorientation_cluster' n'apparaît plus dans backend/src (hors aitraceur_proto)."""
    src_root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
    found = []
    for dirpath, dirnames, filenames in os.walk(src_root):
        # exclure aitraceur_proto
        dirnames[:] = [d for d in dirnames if d != "aitraceur_proto"]
        for fname in filenames:
            if not fname.endswith((".py", ".json")):
                continue
            fpath = os.path.join(dirpath, fname)
            with open(fpath, encoding="utf-8", errors="ignore") as f:
                for lineno, line in enumerate(f, 1):
                    if "disorientation_cluster" in line:
                        found.append(f"{fpath}:{lineno}: {line.rstrip()}")
    assert not found, (
        "Traces de 'disorientation_cluster' trouvées :\n" + "\n".join(found)
    )


def test_no_c16_in_controleur():
    """ControleurSprint.validate sur un circuit sprint sans amas ne produit aucun problème C16."""
    from src.services.controleur.controleur import ControleurSprint

    ctrl = ControleurSprint(circuit_type="sprint")
    # Circuit sprint sans aucun amas : postes espacés de ~200 m
    controls = [
        {"lat": 49.180, "lng": 5.500, "type": "start",   "order": 0},
        {"lat": 49.182, "lng": 5.502, "type": "control", "order": 1},
        {"lat": 49.184, "lng": 5.504, "type": "control", "order": 2},
        {"lat": 49.186, "lng": 5.506, "type": "control", "order": 3},
        {"lat": 49.188, "lng": 5.508, "type": "control", "order": 4},
        {"lat": 49.190, "lng": 5.510, "type": "control", "order": 5},
        {"lat": 49.192, "lng": 5.512, "type": "finish",  "order": 6},
    ]
    report = ctrl.validate(controls, circuit_config={"td_level": "TD4"})
    c16_issues = [i for i in report.issues if i.code == "C16"]
    assert not c16_issues, f"C16 toujours présent : {c16_issues}"
