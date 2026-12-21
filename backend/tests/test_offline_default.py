"""
1.9 — Hors ligne par défaut : vérifier que AITRACEUR_ONLINE vaut False par défaut
      et que les pipelines retournent une erreur explicite sans appel réseau externe
      quand la carte OCAD est absente.
"""
import sys
import os
import ast
import pathlib
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

try:
    from src.core.config import settings
    from src.main import _sprint_impl, _circuit_impl
    _IMPORT_OK = True
except ImportError:
    _IMPORT_OK = False

pytestmark = pytest.mark.skipif(not _IMPORT_OK, reason="src.main non disponible")

_OFFLINE_MSG = "Génération hors ligne"
_TASK_ID = "test-offline-00"


def test_config_default_is_false():
    """Le code source de config.py déclare AITRACEUR_ONLINE: bool = False."""
    src = pathlib.Path(__file__).parent.parent / "src" / "core" / "config.py"
    tree = ast.parse(src.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == "AITRACEUR_ONLINE":
                assert isinstance(node.value, ast.Constant) and node.value.value is False, (
                    f"Défaut AITRACEUR_ONLINE attendu False, trouvé {ast.unparse(node.value)}"
                )
                return
    pytest.fail("AITRACEUR_ONLINE introuvable dans config.py")


def test_sprint_offline_no_candidates_error(monkeypatch):
    """_sprint_impl hors ligne sans candidats → erreur explicite, pas d'appel réseau."""
    monkeypatch.setattr(settings, "AITRACEUR_ONLINE", False)
    spy_get = MagicMock()
    spy_post = MagicMock()
    with patch("requests.get", spy_get), patch("requests.post", spy_post):
        result = _sprint_impl(_TASK_ID, {
            "bounding_box": {"min_x": 2.30, "min_y": 48.85, "max_x": 2.40, "max_y": 48.90},
            "candidate_points": [],
        })
    assert isinstance(result, dict), f"Attendu dict, obtenu {type(result)}"
    assert "error" in result, f"Champ 'error' absent : {result}"
    assert _OFFLINE_MSG in result["error"], f"Message inattendu : {result['error']}"
    spy_get.assert_not_called()
    spy_post.assert_not_called()


def test_circuit_offline_no_candidates_error(monkeypatch):
    """_circuit_impl hors ligne sans candidats → erreur explicite, pas d'appel réseau."""
    monkeypatch.setattr(settings, "AITRACEUR_ONLINE", False)
    spy_get = MagicMock()
    spy_post = MagicMock()
    with patch("requests.get", spy_get), patch("requests.post", spy_post):
        result = _circuit_impl({
            "bounding_box": {"min_x": 2.30, "min_y": 48.85, "max_x": 2.40, "max_y": 48.90},
            "candidate_points": [],
        })
    assert isinstance(result, dict), f"Attendu dict, obtenu {type(result)}"
    assert "error" in result, f"Champ 'error' absent : {result}"
    assert _OFFLINE_MSG in result["error"], f"Message inattendu : {result['error']}"
    spy_get.assert_not_called()
    spy_post.assert_not_called()
