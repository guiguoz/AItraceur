"""Fichier des niveaux (étape 4.1) : complet, sourcé, et citations conformes aux documents."""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

import pymupdf
import pytest

from aitraceur.levels import ffco

DOCS = Path(__file__).parents[3] / "docs"
RAW = json.loads((Path(ffco.__file__).parent / "ffco_levels.json").read_text(encoding="utf-8"))
COLORS = ["vert", "bleu", "jaune", "orange", "violet", "noir"]


def params(raw=RAW):
    """(domaine, couleur, nom, entrée)"""
    return [
        (domain, color, name, entry)
        for domain in ("forest", "sprint")
        for color, level in raw[domain].items()
        for name, entry in level["params"].items()
    ]


def test_colors_and_formats():
    assert list(RAW["forest"]) == COLORS
    assert list(RAW["sprint"]) == ["bleu", "jaune", "orange"]
    assert set(RAW["formats"]) == {"ld", "md", "sprint"}
    for name, f in RAW["formats"].items():
        expected = list(RAW["sprint" if name == "sprint" else "forest"])
        assert list(f["distance_km"]) == list(f["leg_length_m"]) == expected


def test_same_params_at_every_level():
    """Une couleur ne peut pas oublier une règle : « sans objet » s'écrit."""
    for domain in ("forest", "sprint"):
        names = [list(level["params"]) for level in RAW[domain].values()]
        assert all(n == names[0] for n in names)
        assert set(names[0]) <= set(RAW["params"])


def test_every_value_has_a_source():
    known = set(RAW["citations"]) | {"plan"}
    sources = {(d, c, n): e["source"] for d, c, n, e in params()}
    for name, f in RAW["formats"].items():
        for key in ("emphasis_source", "distance_source", "leg_length_source", "mean_leg_source"):
            sources[name, key] = f[key]
    sources["ages"] = RAW["age_limits"]["source"]
    sources["climb"] = RAW["climb_limit"]["source"]
    rules = RAW["course_rules"]
    sources |= {(d, name): e["source"] for d in ("forest", "sprint", "ld") for name, e in rules[d].items()}
    sources |= {f"remarque {name}": key for name, key in RAW["remarks"].items()}
    sources |= {f"motif {name}": key for name, key in rules["why"].items()}
    sources |= {f"temps {fmt}": table["source"] for fmt, table in RAW["winner_times"].items()}
    sources |= {f"événement {name}": key for name, key in RAW["events"]["findings"].items()}
    assert {k: s for k, s in sources.items()
            if s not in known and not re.fullmatch(r"traceur, \d{4}-\d{2}-\d{2}", s)} == {}
    unused = set(RAW["citations"]) - set(sources.values())
    assert unused == {"TAP_COLLE"}   # sert à la question 11 de la revue de calage


def test_values_have_the_declared_kind():
    levels = ffco.load_levels()
    for spec in levels.specs.values():
        for p in spec.params.values():
            assert ffco.check_value(p.info, p.value) is None, (spec.fmt, spec.color, p.name, p.value)


# --- Citations ---

def _plain(text: str) -> str:
    """Sans casse ni espaces, guillemets unifiés, coupures de mots recollées."""
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "").lower()
    return re.sub(r"\s+", "", re.sub("[’‘`]", "'", text))


@lru_cache(maxsize=None)
def _page(file: str, page: int) -> str:
    with pymupdf.open(DOCS / file) as pdf:   # un document absent fait échouer le test
        return _plain(pdf[page - 1].get_text())


@pytest.mark.parametrize("key", [k for k, c in RAW["citations"].items() if "file" in RAW["documents"][c["doc"]]])
def test_quote_is_on_the_page(key):
    c = RAW["citations"][key]
    assert _plain(c["quote"]) in _page(RAW["documents"][c["doc"]]["file"], c["page"])


def test_documents_read_online():
    """Ces textes échappent au contrôle ci-dessus : ils disent où et quand ils ont été lus."""
    online = {k: d for k, d in RAW["documents"].items() if "file" not in d}
    assert set(online) == {"RTS", "RC"}
    for doc in online.values():
        assert doc["url"].startswith("https://www.ffcorientation.fr/")
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", doc["read_on"])


# --- Valeurs témoins ---

def test_witness_values():
    value = {(d, c, n): e["value"] for d, c, n, e in params()}
    assert value["forest", "vert", "max_offline_m"] == 0
    assert value["forest", "bleu", "max_offline_m"] == 100
    assert value["forest", "bleu", "max_offline_open_m"] == 200
    assert value["forest", "orange", "attack_max_m"] == 200
    assert value["sprint", "bleu", "max_turns_leg"] == 3
    assert value["sprint", "jaune", "max_turns_leg"] == 5
    assert RAW["formats"]["ld"]["distance_km"]["orange"] == [5, 8]
    assert RAW["formats"]["sprint"]["distance_km"]["bleu"] == [1, 1.8]
    assert ffco.load_levels().climb_limit.max_share == 0.04
