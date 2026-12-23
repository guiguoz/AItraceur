"""Tests du classement de symboles (étape 2.5)."""

import json
from pathlib import Path

import pytest

from aitraceur.symbols.classify import read_map, SymbolReading
from aitraceur.mapmodel.package import load_map_package, MapSymbol
from tests.aitraceur.fixtures.maps import village, bois

FIXTURES_DIR = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Cartes synthétiques — familles cohérentes entre normes
# ---------------------------------------------------------------------------

def _sym_by_role(readings, family: str):
    return [r for r in readings.values() if r.semantics and r.semantics.family == family]


def _reading_for_sym(readings, sym_num: int) -> SymbolReading | None:
    return readings.get(sym_num)


def test_village_issprom_olives_forbidden():
    pkg = load_map_package(village("ISSPROM2019"))
    reading = read_map(pkg)
    # Les deux zones olive = 520000 → interdit
    r = _reading_for_sym(reading.readings, 520000)
    assert r is not None, "520000 absent"
    assert r.semantics is not None
    assert r.semantics.passability.value == "interdit", f"passability={r.semantics.passability}"
    assert r.semantics.family == "interdit"


def test_village_issom_olives_forbidden():
    pkg = load_map_package(village("ISSOM2007"))
    reading = read_map(pkg)
    # ISSOM2007 : 528001 → interdit
    r = _reading_for_sym(reading.readings, 528001)
    assert r is not None, "528001 absent"
    assert r.semantics is not None
    assert r.semantics.passability.value == "interdit"
    assert r.semantics.family == "interdit"


def test_village_issprom_buildings():
    pkg = load_map_package(village("ISSPROM2019"))
    reading = read_map(pkg)
    r = _reading_for_sym(reading.readings, 521000)
    assert r is not None
    assert r.semantics is not None
    assert r.semantics.family == "batiment"
    assert r.semantics.passability.value == "infranchissable"


def test_village_issom_buildings():
    pkg = load_map_package(village("ISSOM2007"))
    reading = read_map(pkg)
    r = _reading_for_sym(reading.readings, 526001)
    assert r is not None
    assert r.semantics is not None
    assert r.semantics.family == "batiment"
    assert r.semantics.passability.value == "infranchissable"


def test_village_issprom_mur_impassable():
    pkg = load_map_package(village("ISSPROM2019"))
    reading = read_map(pkg)
    r = _reading_for_sym(reading.readings, 515000)
    assert r is not None and r.semantics is not None
    assert r.semantics.passability.value == "infranchissable"


def test_village_issom_mur_impassable():
    pkg = load_map_package(village("ISSOM2007"))
    reading = read_map(pkg)
    r = _reading_for_sym(reading.readings, 521001)
    assert r is not None and r.semantics is not None
    assert r.semantics.passability.value == "infranchissable"


def test_village_issprom_cloture_lente():
    pkg = load_map_package(village("ISSPROM2019"))
    reading = read_map(pkg)
    r = _reading_for_sym(reading.readings, 516000)
    assert r is not None and r.semantics is not None
    assert r.semantics.passability.value == "lent"


def test_village_issprom_auvent_libre():
    pkg = load_map_package(village("ISSPROM2019"))
    reading = read_map(pkg)
    r = _reading_for_sym(reading.readings, 522000)
    assert r is not None and r.semantics is not None
    assert r.semantics.passability.value == "libre"


# ---------------------------------------------------------------------------
# Symbole 521.7 (sous-numéro inconnu) → "norme" par le numéro principal
# ---------------------------------------------------------------------------

def test_unknown_subcode_resolved_by_major():
    """521.7 (surface) absent de la table → "norme" via numéro principal 521."""
    pkg_dict = village("ISSPROM2019")
    # Ajouter un symbole 521.007 (hypothétique) avec kind A
    pkg_dict["symbols"].append({
        "sym_num": 521007, "code": "521.7", "major": 521, "minor": 7,
        "name": "Bâtiment (variante)", "sym_type": None,
        "kinds": ["A"], "line_width_mm": None, "n_objects": 1,
    })
    pkg_dict["objects"].append({
        "i": 19, "oi": 20, "s": 521007, "k": "A",
        "c": [[[150, 10], [170, 10], [170, 25], [150, 25], [150, 10]]],
    })
    pkg = load_map_package(pkg_dict)
    reading = read_map(pkg)
    r = reading.readings.get(521007)
    assert r is not None
    assert r.status == "norme", f"status={r.status}"
    assert r.semantics is not None
    assert r.semantics.family == "batiment"


# ---------------------------------------------------------------------------
# Symbole 850.0 nommé "Propriété privée" → statut "nom", sémantique "interdit"
# ---------------------------------------------------------------------------

def test_unknown_code_private_name_forbidden():
    pkg_dict = village("ISSPROM2019")
    pkg_dict["symbols"].append({
        "sym_num": 850000, "code": "850.0", "major": 850, "minor": 0,
        "name": "Propriété privée", "sym_type": None,
        "kinds": ["A"], "line_width_mm": None, "n_objects": 1,
    })
    pkg_dict["objects"].append({
        "i": 20, "oi": 21, "s": 850000, "k": "A",
        "c": [[[0, 0], [5, 0], [5, 5], [0, 5], [0, 0]]],
    })
    pkg = load_map_package(pkg_dict)
    reading = read_map(pkg)
    r = reading.readings.get(850000)
    assert r is not None
    assert r.status == "nom", f"status={r.status}"
    assert r.semantics is not None
    assert r.semantics.passability.value == "interdit"


# ---------------------------------------------------------------------------
# Symbole 406 nommé "Zone interdite" → "conflit"
# ---------------------------------------------------------------------------

def test_conflict_zone_interdite():
    """406 nommé 'Zone interdite' : norme dit 'vegetation', nom dit 'interdit' → conflit."""
    pkg_dict = bois()
    # Remplacer le symbole 406 par un 406 nommé "Zone interdite"
    for s in pkg_dict["symbols"]:
        if s["sym_num"] == 406000:
            s["name"] = "Zone interdite"
    pkg = load_map_package(pkg_dict)
    reading = read_map(pkg)
    r = reading.readings.get(406000)
    assert r is not None
    assert r.status == "conflit", f"status={r.status}"
    # La sémantique la plus restrictive est appliquée (interdit > vegetation)
    assert r.semantics is not None
    assert r.semantics.passability.value == "interdit"


# ---------------------------------------------------------------------------
# Corrections traceur → statut "corrige"
# ---------------------------------------------------------------------------

def test_override_changes_status():
    pkg = load_map_package(village("ISSPROM2019"))
    reading = read_map(pkg, overrides={521000: "auvent"})
    r = reading.readings.get(521000)
    assert r is not None
    assert r.status == "corrige"
    assert r.semantics is not None
    assert r.semantics.family == "batiment"
    assert r.semantics.passability.value == "libre"


# ---------------------------------------------------------------------------
# Noms réels (noms_ffco.json)
# ---------------------------------------------------------------------------

def test_ffco_names_match_expected_group():
    """Les noms réels lidar-o reçoivent un indice cohérent avec leur groupe."""
    from aitraceur.symbols.classify import _apply_hints, _load_hints
    hints = _load_hints()
    fixtures = json.loads((FIXTURES_DIR / "noms_ffco.json").read_text(encoding="utf-8"))

    for entry in fixtures["noms"]:
        name = entry["name"]
        expected_group = entry["expected_group"]
        role = _apply_hints(name, hints, auto_only=False)
        assert role is not None, f"Aucun indice pour '{name}'"

        if expected_group == "infranchissable":
            assert role == "infranchissable", f"'{name}' → {role!r} (attendu 'infranchissable')"
        elif expected_group == "vegetation":
            assert role.startswith("vegetation") or role in ("chemin_net", "chemin_peu_visible", "vegetation_V1", "vegetation_V3", "vegetation_V4", "vegetation_V5"), \
                f"'{name}' → {role!r} (attendu vegetation*)"


# ---------------------------------------------------------------------------
# Statut "ignore" pour symboles hors plage
# ---------------------------------------------------------------------------

def test_technical_symbol_ignored():
    """Symbole de mise en page (600-699) → statut 'ignore'."""
    pkg_dict = village("ISSPROM2019")
    pkg_dict["symbols"].append({
        "sym_num": 650000, "code": "650.0", "major": 650, "minor": 0,
        "name": "Fond de carte", "sym_type": None,
        "kinds": ["A"], "line_width_mm": None, "n_objects": 1,
    })
    pkg_dict["objects"].append({
        "i": 20, "oi": 22, "s": 650000, "k": "A",
        "c": [[[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]],
    })
    pkg = load_map_package(pkg_dict)
    reading = read_map(pkg)
    r = reading.readings.get(650000)
    assert r is not None
    assert r.status == "ignore"
