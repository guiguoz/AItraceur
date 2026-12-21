"""
1.11 — Vérifier qu'aucune référence à Livelox ne subsiste dans le code source.
"""
import pathlib
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_ROOT = pathlib.Path(__file__).parent.parent.parent
_PATTERNS = ["livelox.com", "LiveloxScraper", "livelox_client", "livelox_importer"]
_DIRS = [
    _ROOT / "backend" / "src",
    _ROOT / "frontend" / "src",
]
_PY_ROOTS = [_ROOT / "backend"]


def _search_files(dirs, suffix=""):
    """Yield .py/.js/.jsx/.ts/.tsx files under dirs."""
    for d in dirs:
        if not d.exists():
            continue
        pattern = f"**/*{suffix}" if suffix else "**/*"
        for f in d.rglob("*"):
            if f.is_file() and f.suffix in (".py", ".js", ".jsx", ".ts", ".tsx"):
                yield f


def test_no_livelox_in_sources():
    """Aucune référence Livelox dans backend/src et frontend/src."""
    hits = []
    for f in _search_files(_DIRS):
        if "__pycache__" in str(f):
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pat in _PATTERNS:
            if pat in text:
                hits.append(f"{f.relative_to(_ROOT)}: {pat!r}")
    assert hits == [], "Références Livelox résiduelles :\n" + "\n".join(hits)


def test_no_livelox_in_backend_root():
    """Aucune référence Livelox dans backend/*.py (ingest_livelox.py supprimé)."""
    hits = []
    for f in (_ROOT / "backend").glob("*.py"):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pat in _PATTERNS:
            if pat in text:
                hits.append(f"{f.name}: {pat!r}")
    assert hits == [], "Références Livelox dans backend/*.py :\n" + "\n".join(hits)
