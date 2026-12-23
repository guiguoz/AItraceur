"""Tests des tables de référence des quatre normes (étape 2.1)."""

import json
from pathlib import Path

STANDARDS_DIR = Path(__file__).parent.parent.parent / "src" / "aitraceur" / "symbols" / "standards"


def _load(name: str) -> dict:
    return json.loads((STANDARDS_DIR / name).read_text(encoding="utf-8"))


def _sym_index(data: dict) -> dict[str, dict]:
    """Retourne un dict code → entrée."""
    return {s["code"]: s for s in data["symbols"]}


class TestCounts:
    def test_isom2017_2_count(self):
        assert len(_load("isom2017_2.json")["symbols"]) == 191

    def test_issprom2019_count(self):
        assert len(_load("issprom2019.json")["symbols"]) == 185

    def test_isom2000_count(self):
        assert len(_load("isom2000.json")["symbols"]) == 157

    def test_issom2007_count(self):
        assert len(_load("issom2007.json")["symbols"]) == 169


class TestIsom2017_2:
    def test_521_building_area(self):
        s = _sym_index(_load("isom2017_2.json"))
        assert s["521"]["kind"] == "A"
        assert "Building" in s["521"]["name_en"]

    def test_520_area(self):
        assert _sym_index(_load("isom2017_2.json"))["520"]["kind"] == "A"

    def test_109_point(self):
        s = _sym_index(_load("isom2017_2.json"))
        assert s["109"]["kind"] == "P"
        assert "knoll" in s["109"]["name_en"].lower()


class TestIssprom2019:
    def test_410_impassable_vegetation_area(self):
        s = _sym_index(_load("issprom2019.json"))
        assert s["410"]["kind"] == "A"
        assert "Impassable vegetation" in s["410"]["name_en"]

    def test_501_1_line(self):
        assert _sym_index(_load("issprom2019.json"))["501.1"]["kind"] == "L"


class TestIsom2000:
    def test_526_building_area(self):
        s = _sym_index(_load("isom2000.json"))
        assert s["526"]["kind"] == "A"
        assert "Building" in s["526"]["name_en"]

    def test_521_high_stone_wall_line(self):
        s = _sym_index(_load("isom2000.json"))
        assert s["521"]["kind"] == "L"

    def test_528_area(self):
        assert _sym_index(_load("isom2000.json"))["528"]["kind"] == "A"


class TestIssom2007:
    def test_528_1_area(self):
        assert _sym_index(_load("issom2007.json"))["528.1"]["kind"] == "A"

    def test_526_1_combined(self):
        assert _sym_index(_load("issom2007.json"))["526.1"]["kind"] == "C"

    def test_421_area(self):
        assert _sym_index(_load("issom2007.json"))["421"]["kind"] == "A"


class TestCrossrefs:
    def test_isom2000_526_to_521(self):
        cr = _load("crossref_isom2000.json")
        assert cr["526"] == "521"

    def test_issom2007_528_1_to_520(self):
        cr = _load("crossref_issom2007.json")
        assert cr["528.1"] == "520"

    def test_crossref_isom2000_nonempty(self):
        assert len(_load("crossref_isom2000.json")) > 50

    def test_crossref_issom2007_nonempty(self):
        assert len(_load("crossref_issom2007.json")) > 50


class TestStructure:
    def test_all_entries_have_required_fields(self):
        for name in ("isom2017_2.json", "issprom2019.json", "isom2000.json", "issom2007.json"):
            data = _load(name)
            assert "standard" in data
            assert "source" in data
            assert "symbols" in data
            for s in data["symbols"]:
                assert "code" in s, f"'code' manquant dans {name}: {s}"
                assert "kind" in s, f"'kind' manquant dans {name}: {s}"
                assert "name_en" in s, f"'name_en' manquant dans {name}: {s}"
                assert s["kind"] in ("P", "L", "A", "T", "C")

    def test_no_html_in_names(self):
        for name in ("isom2017_2.json", "issprom2019.json", "isom2000.json", "issom2007.json"):
            for s in _load(name)["symbols"]:
                assert "<" not in s["name_en"], f"HTML dans {name}: {s}"
