"""
1.7 — Vérifier l'ordre et les contraintes du bloc couleur FFCO.
"""
import sys
import os
import json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_DATA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "ffco_categories.json"
)
TD_ORDER = {"TD1": 1, "TD2": 2, "TD3": 3, "TD4": 4, "TD5": 5}
COULEUR_ORDER = ["Vert", "Bleu", "Jaune", "Orange", "Violet", "Noir"]


def _load_couleur():
    with open(_DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return data["couleur"]


def test_couleur_td_non_decreasing():
    """En parcourant Vert → Noir, td ne décroît jamais."""
    couleur = _load_couleur()
    tds = [TD_ORDER[couleur[c]["td"]] for c in COULEUR_ORDER]
    for i in range(len(tds) - 1):
        assert tds[i] <= tds[i + 1], (
            f"td décroît entre {COULEUR_ORDER[i]} ({tds[i]}) et {COULEUR_ORDER[i+1]} ({tds[i+1]})"
        )


def test_couleur_max_m_non_decreasing():
    """En parcourant Vert → Noir, max_m ne décroît jamais."""
    couleur = _load_couleur()
    maxs = [couleur[c]["max_m"] for c in COULEUR_ORDER]
    for i in range(len(maxs) - 1):
        assert maxs[i] <= maxs[i + 1], (
            f"max_m décroît entre {COULEUR_ORDER[i]} ({maxs[i]}) et {COULEUR_ORDER[i+1]} ({maxs[i+1]})"
        )


def test_couleur_max_climb_pct():
    """max_climb_pct <= 4 pour toutes les couleurs."""
    couleur = _load_couleur()
    for name in COULEUR_ORDER:
        pct = couleur[name]["max_climb_pct"]
        assert pct <= 4, f"{name} : max_climb_pct={pct} > 4"
