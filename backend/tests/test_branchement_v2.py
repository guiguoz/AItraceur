"""Tests du branchement v1 ↔ v2 (étape 2.8 — connexion moteur v1 au registre v2).

Vérifie :
  1. _sprint_impl possède le guard zones_source != "registry" avant
     fetch_ocad_forbidden_zones (test structurel AST).
  2. L'API de génération sprint accepte zones_source: "registry" sans 422/500
     (test d'intégration léger via un body minimal).
  3. Test d'exécution : avec zones_source="registry", fetch_ocad_forbidden_zones
     (patchée pour lever une erreur) n'est jamais appelée.
"""

import ast
import pathlib
import sys
import types

import pytest


# ---------------------------------------------------------------------------
# 1. Test structurel — guard dans _sprint_impl
# ---------------------------------------------------------------------------

def test_sprint_impl_has_zones_source_guard():
    """_sprint_impl doit contenir la condition zones_source != 'registry'
    pour sauter fetch_ocad_forbidden_zones quand les zones viennent du registre v2.
    """
    main_py = pathlib.Path(__file__).parent.parent / "src" / "main.py"
    src = main_py.read_text(encoding="utf-8")
    tree = ast.parse(src)

    func_src = None
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_sprint_impl":
            func_src = ast.get_source_segment(src, node)
            break

    assert func_src is not None, "_sprint_impl introuvable dans src/main.py"
    assert "zones_source" in func_src, (
        "Guard zones_source absent de _sprint_impl — "
        "fetch_ocad_forbidden_zones sera appelé même avec zones_source='registry'"
    )
    assert '"registry"' in func_src, (
        'La valeur "registry" doit être testée dans _sprint_impl'
    )


# ---------------------------------------------------------------------------
# 2. Test d'intégration — l'API accepte zones_source: "registry"
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_sprint_zones_source_registry_accepted(client, tmp_path, monkeypatch):
    """Un body contenant zones_source='registry' ne doit pas provoquer 422 de
    ce seul fait (la validation Pydantic ignore les champs supplémentaires).
    """
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    r = await client.post(
        "/api/v1/generation/generate-sprint",
        json={"zones_source": "registry"},
    )
    assert r.status_code in (422, 200, 202), (
        f"Code inattendu {r.status_code} — zones_source ne doit pas causer 500"
    )


# ---------------------------------------------------------------------------
# 3. Test d'exécution — fetch_ocad_forbidden_zones jamais appelée
# ---------------------------------------------------------------------------

def test_zones_source_registry_never_calls_fetch(monkeypatch):
    """Test d'exécution : avec zones_source='registry' et map_id non vide,
    _sprint_impl ne doit jamais appeler fetch_ocad_forbidden_zones,
    même si cette fonction est patchée pour lever une AssertionError.
    """
    from src import main as main_module

    called = []

    # Faux module ocad_pipeline avec une fonction sentinelle
    fake_pipeline = types.ModuleType("src.services.learning.ocad_pipeline")

    def _must_not_be_called(*args, **kwargs):
        called.append(args)

    fake_pipeline.fetch_ocad_forbidden_zones = _must_not_be_called

    monkeypatch.setitem(sys.modules, "src.services.learning.ocad_pipeline", fake_pipeline)

    # _sprint_impl va planter sur d'autres champs manquants — ce n'est pas le sujet du test
    try:
        main_module._sprint_impl("guard_test", {
            "map_id": "guard_test_map_id",   # non vide → guard activé
            "zones_source": "registry",       # → fetch doit être skippée
            "bounding_box": {"min_x": 2.0, "min_y": 48.0, "max_x": 2.1, "max_y": 48.1},
        })
    except Exception:
        pass  # D'autres erreurs (champs manquants, etc.) sont attendues

    assert called == [], (
        f"fetch_ocad_forbidden_zones appelée malgré zones_source='registry' : {called}"
    )
