"""Tests des tables de sémantique des symboles (étape 2.2)."""

import json
from pathlib import Path

STANDARDS_DIR = Path(__file__).parent.parent.parent / "src" / "aitraceur" / "symbols" / "standards"
SEMANTICS_DIR = Path(__file__).parent.parent.parent / "src" / "aitraceur" / "symbols" / "semantics"

NORM_FILES = {
    "ISOM2017_2": ("isom2017_2.json", "isom2017_2.json"),
    "ISSPROM2019": ("issprom2019.json", "issprom2019.json"),
    "ISOM2000": ("isom2000.json", "isom2000.json"),
    "ISSOM2007": ("issom2007.json", "issom2007.json"),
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
