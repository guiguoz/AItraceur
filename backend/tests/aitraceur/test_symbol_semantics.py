"""Tests des tables de sémantique des symboles (étape 2.2)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

STANDARDS_DIR = Path(__file__).parent.parent.parent / "src" / "aitraceur" / "symbols" / "standards"
SEMANTICS_DIR = Path(__file__).parent.parent.parent / "src" / "aitraceur" / "symbols" / "semantics"

NORM_FILES = {
    "ISOM2017_2": ("isom2017_2.json", "isom2017_2.json"),
    "ISSPROM2019": ("issprom2019.json", "issprom2019.json"),
    "ISOM2000": ("isom2000.json", "isom2000.json"),
    "ISSOM2007": ("issom2007.json", "issom2007.json"),
}


# Symboles plus récents que les fichiers de référence d'OpenOrienteering Mapper.
ADDED_SINCE = {
    "issprom2019.json": {"533/A"},   # ISSprOM 2019-2, révision du 1er février 2024
}


def _load_std(name: str) -> dict:
    return json.loads((STANDARDS_DIR / name).read_text(encoding="utf-8"))


def _load_sem(name: str) -> dict:
    return json.loads((SEMANTICS_DIR / name).read_text(encoding="utf-8"))


def _code_to_major(code: str) -> str:
    """'521.3' → '521', '526.2' → '526'."""
    return code.split(".")[0]


class TestNoOrphanEntry:
    """Chaque clé sémantique doit correspondre à un (numéro principal, type) présent dans la référence."""

    def _check_no_orphan(self, std_file: str, sem_file: str) -> None:
        std = _load_std(std_file)
        sem = _load_sem(sem_file)
        # Construire l'ensemble des (major, kind_set) disponibles
        # Un symbole C compte pour A et L
        available: dict[str, set[str]] = {}
        for s in std["symbols"]:
            major = _code_to_major(s["code"])
            kind = s["kind"]
            if major not in available:
                available[major] = set()
            if kind == "C":
                available[major].update(["A", "L", "C"])
            else:
                available[major].add(kind)
        orphans = []
        for key in sem:
            parts = key.rsplit("/", 1)
            if len(parts) != 2:
                continue
            code_part, kind = parts
            major = _code_to_major(code_part)
            if major not in available or kind not in available.get(major, set()):
                orphans.append(key)
        orphans = sorted(set(orphans) - ADDED_SINCE.get(sem_file, set()))
        assert not orphans, f"Entrées orphelines dans {sem_file}: {orphans}"

    def test_isom2017_2_no_orphan(self):
        self._check_no_orphan("isom2017_2.json", "isom2017_2.json")

    def test_issprom2019_no_orphan(self):
        self._check_no_orphan("issprom2019.json", "issprom2019.json")

    def test_isom2000_no_orphan(self):
        self._check_no_orphan("isom2000.json", "isom2000.json")

    def test_issom2007_no_orphan(self):
        self._check_no_orphan("issom2007.json", "issom2007.json")


class TestFullCoverage:
    """Chaque symbole P/L/A/C des codes 101-599 doit avoir une sémantique."""

    def _check_coverage(self, std_file: str, sem_file: str) -> None:
        std = _load_std(std_file)
        sem = _load_sem(sem_file)
        # Construire index sémantique par (major, kind)
        sem_majors: dict[str, set[str]] = {}
        for key in sem:
            parts = key.rsplit("/", 1)
            if len(parts) != 2:
                continue
            code_part, kind = parts
            major = _code_to_major(code_part)
            if major not in sem_majors:
                sem_majors[major] = set()
            sem_majors[major].add(kind)
        missing = []
        seen_pairs: set[tuple[str, str]] = set()
        for s in std["symbols"]:
            major = _code_to_major(s["code"])
            if not (100 <= int(major) <= 599):
                continue
            kind = s["kind"]
            # Combined C compte pour A et L
            kinds = ["A", "L"] if kind == "C" else [kind]
            if kind == "T":
                continue
            for k in kinds:
                pair = (major, k)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                has = major in sem_majors and k in sem_majors[major]
                if not has:
                    missing.append(f"{major}/{k}")
        assert not missing, f"Symboles sans sémantique dans {sem_file}: {missing}"

    def test_isom2017_2_full_coverage(self):
        self._check_coverage("isom2017_2.json", "isom2017_2.json")

    def test_issprom2019_full_coverage(self):
        self._check_coverage("issprom2019.json", "issprom2019.json")

    def test_isom2000_full_coverage(self):
        self._check_coverage("isom2000.json", "isom2000.json")

    def test_issom2007_full_coverage(self):
        self._check_coverage("issom2007.json", "issom2007.json")


class TestTargetedChecks:
    def test_issprom_520_interdit(self):
        sem = _load_sem("issprom2019.json")
        assert sem["520/A"]["passability"] == "interdit"

    def test_issprom_410_infranchissable(self):
        sem = _load_sem("issprom2019.json")
        assert sem["410/A"]["passability"] == "infranchissable"

    def test_isom17_410_libre_v5(self):
        sem = _load_sem("isom2017_2.json")
        assert sem["410/A"]["passability"] == "libre"
        assert sem["410/A"]["speed"] == "V5"

    def test_isom17_406_407_v3(self):
        sem = _load_sem("isom2017_2.json")
        assert sem["406/A"]["speed"] == "V3"
        assert sem["407/A"]["speed"] == "V3"

    def test_isom17_412_not_interdit(self):
        sem = _load_sem("isom2017_2.json")
        assert sem["412/A"]["passability"] != "interdit"
        assert "saisonnier" in sem["412/A"]["flags"]

    def test_issom_528_interdit(self):
        sem = _load_sem("issom2007.json")
        assert sem["528/A"]["passability"] == "interdit"

    def test_issom_526_batiment_infranchissable(self):
        sem = _load_sem("issom2007.json")
        assert sem["526/A"]["family"] == "batiment"
        assert sem["526/A"]["passability"] == "infranchissable"

    def test_isom00_527_528_interdits(self):
        sem = _load_sem("isom2000.json")
        assert sem["527/A"]["passability"] == "interdit"
        assert sem["528/A"]["passability"] == "interdit"


class TestStructure:
    def test_all_entries_have_required_fields(self):
        required = {"family", "passability", "speed", "cross_penalty_s", "line",
                    "site", "obviousness", "label_fr", "flags", "source"}
        valid_families = {
            "batiment", "interdit", "chemin", "vegetation", "eau",
            "relief", "roche", "ouvrage", "mise_en_page", "parcours",
        }
        for sem_file in ("isom2017_2.json", "issprom2019.json", "isom2000.json", "issom2007.json"):
            sem = _load_sem(sem_file)
            for key, entry in sem.items():
                missing = required - set(entry.keys())
                assert not missing, f"{sem_file} {key} manque: {missing}"
                assert entry["family"] in valid_families, f"{sem_file} {key} famille invalide"
                assert entry["passability"] in {
                    "libre", "lent", "infranchissable", "interdit", "ouvre"
                }, f"{sem_file} {key} passability invalide"


class TestSurimpressionSymbols:
    """Un test par ligne du tableau §2.7 (symboles de surimpression 700-799).

    Chaque test vérifie la passabilité selon la norme.  Les clés sémantiques
    s'appuient sur le code principal (major key) pour couvrir les variants mineurs
    (ex.  "710/P" couvre "710.1/P" par le mécanisme de fallback de _lookup_semantics).
    """

    # ── ISOM 2017-2 + ISSprOM 2019 ───────────────────────────────────────────

    def test_708_line_interdit_post2017(self):
        """708/L : limite hors-limites → interdit dans ISOM 2017-2 et ISSprOM 2019."""
        for f in ("isom2017_2.json", "issprom2019.json"):
            sem = _load_sem(f)
            assert sem["708/L"]["passability"] == "interdit", f"{f} 708/L"
            assert sem["708/L"]["family"] == "interdit", f"{f} 708/L family"

    def test_709_area_interdit_post2017(self):
        """709/A : zone hors-limites → interdit dans ISOM 2017-2 et ISSprOM 2019."""
        for f in ("isom2017_2.json", "issprom2019.json"):
            sem = _load_sem(f)
            assert sem["709/A"]["passability"] == "interdit", f"{f} 709/A"

    def test_710_crossing_ouvre_post2017(self):
        """710/P (et 710/L pour ISSprOM) : point/section de passage → ouvre."""
        sem17 = _load_sem("isom2017_2.json")
        assert sem17["710/P"]["passability"] == "ouvre"
        assert sem17["710/P"]["family"] == "ouvrage"

        sem_sp = _load_sem("issprom2019.json")
        assert sem_sp["710/P"]["passability"] == "ouvre"
        assert sem_sp["710/L"]["passability"] == "ouvre"

    def test_711_forbidden_route_isom2017(self):
        """711/L et 711/P : itinéraire interdit → interdit dans ISOM 2017-2 uniquement."""
        sem = _load_sem("isom2017_2.json")
        assert sem["711/L"]["passability"] == "interdit"
        assert sem["711/P"]["passability"] == "interdit"
        # ISOM 2000 ne connaît pas 711/L
        sem00 = _load_sem("isom2000.json")
        assert "711/L" not in sem00

    def test_714_temp_closed_issprom(self):
        """714/A et 714/P : zone temporairement fermée → interdit dans ISSprOM 2019 uniquement."""
        sem = _load_sem("issprom2019.json")
        assert sem["714/A"]["passability"] == "interdit"
        assert sem["714/P"]["passability"] == "interdit"
        # ISOM 2017-2 ne connaît pas 714
        sem17 = _load_sem("isom2017_2.json")
        assert "714/A" not in sem17

    # ── ISOM 2000 + ISSOM 2007 ───────────────────────────────────────────────

    def test_707_line_interdit_old_norms(self):
        """707/L : limite infranchissable → interdit dans ISOM 2000 et ISSOM 2007."""
        for f in ("isom2000.json", "issom2007.json"):
            sem = _load_sem(f)
            assert sem["707/L"]["passability"] == "interdit", f"{f} 707/L"
        # Absent des normes post-2017
        for f in ("isom2017_2.json", "issprom2019.json"):
            assert "707/L" not in _load_sem(f), f"{f} ne devrait pas contenir 707/L"

    def test_708_crossing_ouvre_old_norms(self):
        """708/P (et 708/L pour ISSOM 2007) : point/section de passage → ouvre dans ISOM 2000 / ISSOM 2007."""
        sem00 = _load_sem("isom2000.json")
        assert sem00["708/P"]["passability"] == "ouvre"
        assert sem00["708/P"]["family"] == "ouvrage"

        sem07 = _load_sem("issom2007.json")
        assert sem07["708/P"]["passability"] == "ouvre"
        assert sem07["708/L"]["passability"] == "ouvre"

    def test_709_area_interdit_old_norms(self):
        """709/A : zone hors-limites → interdit dans ISOM 2000 et ISSOM 2007."""
        for f in ("isom2000.json", "issom2007.json"):
            sem = _load_sem(f)
            assert sem["709/A"]["passability"] == "interdit", f"{f} 709/A"

    def test_710_dangerous_interdit_isom2000(self):
        """710/A : zone dangereuse → interdit dans ISOM 2000 uniquement."""
        sem = _load_sem("isom2000.json")
        assert sem["710/A"]["passability"] == "interdit"
        # Absent de ISSOM 2007
        assert "710/A" not in _load_sem("issom2007.json")

    def test_711_forbidden_route_isom2000(self):
        """711/P : itinéraire interdit → interdit dans ISOM 2000 uniquement."""
        sem = _load_sem("isom2000.json")
        assert sem["711/P"]["passability"] == "interdit"
        assert "711/P" not in _load_sem("issom2007.json")

    def test_714_temp_closed_issom2007(self):
        """714/A : zone temporairement fermée → interdit dans ISSOM 2007 uniquement (normes anciennes)."""
        sem = _load_sem("issom2007.json")
        assert sem["714/A"]["passability"] == "interdit"
        # Absent de ISOM 2000
        assert "714/A" not in _load_sem("isom2000.json")

    # ── Cohérence inter-normes ────────────────────────────────────────────────

    def test_708_semantics_differ_between_norm_generations(self):
        """708 a des sémantiques opposées : interdit (post-2017) vs ouvre (pré-2017)."""
        assert _load_sem("isom2017_2.json")["708/L"]["passability"] == "interdit"
        assert _load_sem("issprom2019.json")["708/L"]["passability"] == "interdit"
        assert _load_sem("isom2000.json")["708/P"]["passability"] == "ouvre"
        assert _load_sem("issom2007.json")["708/P"]["passability"] == "ouvre"


def test_the_colour_of_a_ride_gives_its_speed():
    """« Yellow 100%: easy running […] Green 30%: slow running. Green 60%: walk » (ISOM 2017-2, 508)."""
    table = _load_sem("isom2017_2.json")
    speeds = {code: table[f"{code}/L"]["speed"] for code in ("508", "508.1", "508.2", "508.3", "508.6", "508.7", "508.8", "508.10")}
    assert list(speeds.values()) == ["V2", "V1", "V3", "V4", "V1", "V3", "V4", "V1"]


@pytest.mark.parametrize("name", ["isom2017_2", "issprom2019", "isom2000", "issom2007"])
def test_files_are_what_the_tool_writes(name, tmp_path):
    """Relancer l'outil ne doit rien perdre : il oubliait les zones hors limites (708, 709, 714)."""
    tool = Path(__file__).resolve().parents[2] / "tools" / "build_semantics.py"
    subprocess.run([sys.executable, str(tool), "--out", str(tmp_path)], check=True, capture_output=True)
    assert _load_sem(f"{name}.json") == json.loads((tmp_path / f"{name}.json").read_text(encoding="utf-8"))


def test_area_with_obstacles_slows_down():
    """ISSprOM 2019-2, révision de février 2024 : « cannot be crossed at full speed »."""
    sem = _load_sem("issprom2019.json")["533/A"]
    assert (sem["passability"], sem["speed"]) == ("libre", "V3")
