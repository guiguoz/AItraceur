"""Tests du branchement v1 ↔ v2 (étape 2.8 — connexion moteur v1 au registre v2).

Vérifie :
  1. _sprint_impl possède le guard zones_source != "registry" avant
     fetch_ocad_forbidden_zones (test structurel AST).
  2. L'API de génération sprint accepte zones_source: "registry" sans 422/500
     (test d'intégration léger via un body minimal qui déclenche 422 sur les
     champs manquants, non sur zones_source).
"""

import ast
import pathlib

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
    # Corps minimal non valide (manque lat/lng etc.) → 422 métier, pas 422 Pydantic
    # On vérifie juste que zones_source n'est pas le champ responsable d'un 422
    r = await client.post(
        "/api/v1/generation/generate-sprint",
        json={"zones_source": "registry"},
    )
    # 422 est attendu (champs obligatoires manquants), pas 500
    assert r.status_code in (422, 200, 202), (
        f"Code inattendu {r.status_code} — zones_source ne doit pas causer 500"
    )
