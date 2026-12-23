"""Tests du classement de symboles (étape 2.5)."""

import json
import os
import subprocess
import sys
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


@pytest.mark.parametrize("standard, major, kind, name, status", [
    ("ISSPROM2019", 701, "P", "Départ", "ignore"),
    ("ISSPROM2019", 703, "P", "Poste", "ignore"),
    ("ISOM2000", 706, "P", "Arrivée", "ignore"),
    ("ISOM2017_2", 2, "P", "TITRE", "ignore"),
    ("ISOM2017_2", 3, "L", "Contour  Bleu FFCO", "ignore"),
    ("ISSPROM2019", 709, "A", "Zone hors limites", "norme"),
    ("ISSOM2007", 707, "L", "Limite infranchissable", "norme"),
    ("ISSPROM2019", 707, "A", "Zone interdite club", "nom"),
    ("ISSPROM2019", 850, "A", "Dalle zébrée", "inconnu"),
])
def test_course_symbols_ignored_unless_they_change_terrain(standard, major, kind, name, status):
    """Départ, postes, arrivée ne sont pas « à confirmer » ; une interdiction, si."""
    from aitraceur.symbols.classify import _classify_symbol, _load_hints, _load_semantics
    sym = MapSymbol(sym_num=major * 1000, code=f"{major}.0", major=major, minor=0, name=name,
                    kinds=frozenset({kind}), line_width_mm=None, n_objects=3)
    r = _classify_symbol(sym, standard, _load_semantics(standard), _load_hints(), {}, {})
    assert r.status == status, r.note
    if status in ("norme", "nom"):
        assert r.semantics.passability.value == "interdit"


def _classify(standard, major, kind, name, width=None):
    from aitraceur.symbols.classify import _classify_symbol, _load_hints, _load_semantics
    sym = MapSymbol(sym_num=major * 1000, code=f"{major}.0", major=major, minor=0, name=name,
                    kinds=frozenset({kind}), line_width_mm=width, n_objects=3)
    return _classify_symbol(sym, standard, _load_semantics(standard), _load_hints(), {}, {})


@pytest.mark.parametrize("standard, major, kind, name", [
    ("ISOM2017_2", 201, "L", "Falaise infranchissable"),
    ("ISOM2017_2", 301, "A", "Etendue d'eau infranchissable (S"),
    ("ISOM2017_2", 310, "A", "Marais peu visible"),
    ("ISOM2017_2", 416, "L", "Limite franche de végétation"),
    ("ISOM2017_2", 508, "L", "Trace étroite ou Layon"),
    ("ISOM2017_2", 101, "P", "Tiret de pente (courbe de niveau"),
    ("ISSPROM2019", 213, "A", "Terrain sablonneux découvert"),
    ("ISSPROM2019", 301, "L", "Etendue d'eau infranchissable (R"),
    ("ISSPROM2019", 520, "L", "Zone interdite d'accès, Contour"),
])
def test_official_names_are_not_conflicts(standard, major, kind, name):
    """Noms relevés sur les cartes du traceur : rien à lui demander."""
    r = _classify(standard, major, kind, name)
    assert r.status == "norme", r.note


def test_railway_named_forbidden_is_a_conflict():
    r = _classify("ISSPROM2019", 509, "L", "Voie de chemin de fer, Zone inte")
    assert r.status == "conflit"
    assert r.semantics.passability.value == "interdit"


@pytest.mark.parametrize("standard, major, width, site", [
    ("ISSPROM2019", 501, 0.62, "jonction"), ("ISSPROM2019", 501, 0.12, None),
    ("ISOM2017_2", 501, 0.30, "jonction"), ("ISOM2017_2", 501, 0.14, None),
    ("ISSOM2007", 529, 0.31, "jonction"), ("ISSOM2007", 529, 0.06, None),
    ("ISOM2000", 529, 0.31, "jonction"), ("ISOM2000", 529, 0.06, None),
])
def test_paved_path_or_edge_by_line_width(standard, major, width, site):
    """Annexe A1 §2.5 : chemin pavé à partir de 0,30 mm, simple bord sinon."""
    sem = _classify(standard, major, "L", "essai", width).semantics
    assert (sem.family, sem.site) == ("chemin", site)


def test_line_width_does_not_touch_other_meanings_of_501_and_529():
    assert _classify("ISSPROM2019", 529, "L", "Conduite", 0.5).semantics.family == "ouvrage"
    motorway = _classify("ISOM2000", 501, "L", "Autoroute", 0.9).semantics
    assert motorway.label_fr != "chemin pavé"


# ---------------------------------------------------------------------------
# Symboles hors norme confirmés par le traceur (étape 2.10)
# ---------------------------------------------------------------------------

def _read_club_symbol(standard, code, kind, name, overrides=None):
    major, minor = (int(part) for part in code.split("."))
    sym_num = major * 1000 + minor
    pkg_dict = village(standard)
    pkg_dict["symbols"].append({
        "sym_num": sym_num, "code": code, "major": major, "minor": minor,
        "name": name, "sym_type": None,
        "kinds": [kind], "line_width_mm": None, "n_objects": 1,
    })
    return read_map(load_map_package(pkg_dict), overrides=overrides or {}).readings[sym_num]


@pytest.mark.parametrize("code,kind,name,passability,site", [
    ("509.101", "L", "Voie de chemin de fer, Zone inte", "interdit", None),
    ("411.2", "L", "Végétation infranchissable, Haie", "infranchissable", None),
    ("413.1", "P", "Verger (point unique)", "libre", None),
    ("512.101", "P", "Pont ou entrée de tunnel (un seu", "ouvre", "ponctuel"),
    ("114.2", "P", "Kivihunnik", "libre", "ponctuel"),
])
def test_confirmed_symbol(code, kind, name, passability, site):
    r = _read_club_symbol("ISSPROM2019", code, kind, name)
    assert r.status == "confirme"
    assert (r.semantics.passability.value, r.semantics.site) == (passability, site)


def test_confirmed_symbol_needs_the_same_name():
    """Même numéro, autre nom : la confirmation ne s'applique pas."""
    assert _read_club_symbol("ISSPROM2019", "413.1", "P", "Autre chose").status == "herite"


def test_override_wins_over_confirmed():
    r = _read_club_symbol(
        "ISSPROM2019", "413.1", "P", "Verger (point unique)", {413001: "ponctuel_fin"},
    )
    assert r.status == "corrige"


def test_symbol_drawn_as_area_and_line_is_read_as_area():
    """Étang de Bayeux (301.2, surfaces et traits) : son sens dépendait du démarrage."""
    script = (
        "from aitraceur.mapmodel.package import MapSymbol\n"
        "from aitraceur.symbols.classify import _lookup_semantics, _load_semantics\n"
        "sym = MapSymbol(sym_num=301002, code='301.2', major=301, minor=2, name='Etendue',\n"
        "                kinds=frozenset('AL'), line_width_mm=None, n_objects=3)\n"
        "print(_lookup_semantics(sym, _load_semantics('ISSPROM2019'), 'ISSPROM2019')[0].passability.value)"
    )
    src = Path(__file__).parents[2] / "src"
    seen = {
        subprocess.run(
            [sys.executable, "-c", script], capture_output=True, text=True, check=True,
            env={**os.environ, "PYTHONPATH": str(src), "PYTHONHASHSEED": str(seed)},
        ).stdout.strip()
        for seed in range(4)
    }
    assert seen == {"infranchissable"}
