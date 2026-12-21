"""
1.10 — Corpus RAG : le document hors sujet (contrôleur de combustion suisse)
       doit être absent de pdf_knowledge.jsonl.
"""
import pathlib
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_JSONL = pathlib.Path(__file__).parent.parent / "data" / "pdf_knowledge.jsonl"
_BAD_TOKEN = "Feuerung"


def test_no_feuerung_in_corpus():
    """Aucune ligne de pdf_knowledge.jsonl ne référence le document Feuerungskontrolleur."""
    assert _JSONL.exists(), f"Fichier introuvable : {_JSONL}"
    lines = _JSONL.read_text(encoding="utf-8").splitlines()
    hits = [i + 1 for i, l in enumerate(lines) if _BAD_TOKEN in l]
    assert hits == [], (
        f"{len(hits)} ligne(s) contiennent encore '{_BAD_TOKEN}' : lignes {hits[:5]}"
    )


def test_corpus_line_count():
    """pdf_knowledge.jsonl contient exactement 2 256 lignes non vides après nettoyage."""
    assert _JSONL.exists(), f"Fichier introuvable : {_JSONL}"
    lines = [l for l in _JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 2256, f"Attendu 2256 lignes, obtenu {len(lines)}"
