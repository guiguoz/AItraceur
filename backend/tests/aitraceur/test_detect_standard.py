"""Tests de détection de norme cartographique (étape 2.4)."""

import json
from pathlib import Path

import pytest

from aitraceur.symbols.detect import detect_standard, StandardDetection
from aitraceur.mapmodel.package import MapSymbol, load_map_package
from tests.aitraceur.fixtures.maps import village, bois

STANDARDS_DIR = Path(__file__).parent.parent.parent / "src" / "aitraceur" / "symbols" / "standards"


def _std_file(name: str) -> dict:
    return json.loads((STANDARDS_DIR / name).read_text(encoding="utf-8"))


def _all_syms_as_observed(std_file: dict, scale: int) -> list[MapSymbol]:
    """Fabrique des MapSymbol fictifs depuis la table de référence (tous observés)."""
    syms = []
    seen: dict[int, set[str]] = {}
    for entry in std_file["symbols"]:
        code = entry["code"]
        major = int(code.split(".")[0]) if "." in code else int(code)
        minor_str = code.split(".")[1] if "." in code else "0"
        minor = int(minor_str)
        kind = entry["kind"]
        if major not in seen:
            seen[major] = set()
        seen[major].add(kind)

    for major, kinds in seen.items():
        sym_num = major * 1000
        code_str = f"{major}.0"
        syms.append(MapSymbol(
            sym_num=sym_num,
            code=code_str,
            major=major,
            minor=0,
            name="",
            kinds=frozenset(kinds),
            line_width_mm=None,
            n_objects=1,
        ))
    return syms


# ---------------------------------------------------------------------------
# Auto-reconnaissance : chaque norme se reconnaît elle-même
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("std,fname,scale", [
    ("ISOM2017_2",  "isom2017_2.json",  15000),
    ("ISSPROM2019", "issprom2019.json", 4000),
    ("ISOM2000",    "isom2000.json",    15000),
    ("ISSOM2007",   "issom2007.json",   4000),
])
def test_self_recognition(std, fname, scale):
    syms = _all_syms_as_observed(_std_file(fname), scale)
    det = detect_standard(syms, scale)
    assert det.standard == std, (
        f"{std} non reconnu, scores: {det.scores}, confidence: {det.confidence}"
    )
    assert det.confidence >= 0.25, f"confidence trop faible pour {std}: {det.confidence}"


# ---------------------------------------------------------------------------
# Cartes synthétiques
# ---------------------------------------------------------------------------

def test_village_issprom_detected():
    pkg = load_map_package(village("ISSPROM2019"))
    det = detect_standard(pkg.symbols.values(), pkg.georef.scale)
    assert det.standard == "ISSPROM2019", f"scores: {det.scores}"


def test_village_issom_detected():
    pkg = load_map_package(village("ISSOM2007"))
    det = detect_standard(pkg.symbols.values(), pkg.georef.scale)
    assert det.standard == "ISSOM2007", f"scores: {det.scores}"


def test_bois_detected():
    pkg = load_map_package(bois())
    det = detect_standard(pkg.symbols.values(), pkg.georef.scale)
    assert det.standard == "ISOM2017_2", f"scores: {det.scores}"


# ---------------------------------------------------------------------------
# Carte inconnue → standard=None
# ---------------------------------------------------------------------------

def test_unknown_symbols_no_standard():
    syms = [
        MapSymbol(sym_num=800000, code="800.0", major=800, minor=0,
                  name="Fake", kinds=frozenset(["A"]),
                  line_width_mm=None, n_objects=1),
        MapSymbol(sym_num=801000, code="801.0", major=801, minor=0,
                  name="Fake2", kinds=frozenset(["L"]),
                  line_width_mm=None, n_objects=1),
        MapSymbol(sym_num=802000, code="802.0", major=802, minor=0,
                  name="Fake3", kinds=frozenset(["P"]),
                  line_width_mm=None, n_objects=1),
    ]
    det = detect_standard(syms, scale=10000)
    assert det.standard is None


# ---------------------------------------------------------------------------
# Structure du résultat
# ---------------------------------------------------------------------------

def test_detection_has_all_standards_in_scores():
    syms = _all_syms_as_observed(_std_file("isom2017_2.json"), 15000)
    det = detect_standard(syms, 15000)
    for std in ("ISOM2017_2", "ISSPROM2019", "ISOM2000", "ISSOM2007"):
        assert std in det.scores


def test_detection_evidence_nonempty():
    syms = _all_syms_as_observed(_std_file("issprom2019.json"), 4000)
    det = detect_standard(syms, 4000)
    assert len(det.evidence) > 0
