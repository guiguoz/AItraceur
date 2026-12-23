"""Tests du branchement v1 ↔ v2 (étape 2.8) : le registre est la seule source de zones.

Les tests qui vérifiaient que fetch_ocad_forbidden_zones était sautée avec
zones_source="registry" ont disparu avec cette fonction. Ce que reçoit le moteur est vérifié
dans test_registry_zones.py.
"""

import pathlib

import pytest

BACKEND = pathlib.Path(__file__).parent.parent


@pytest.mark.asyncio
async def test_sprint_zones_source_registry_accepted(client, tmp_path, monkeypatch):
    """Un body contenant zones_source='registry' ne doit pas provoquer d'erreur serveur."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    r = await client.post(
        "/api/v1/generation/generate-sprint",
        json={"zones_source": "registry"},
    )
    assert r.status_code in (422, 200, 202)


def test_old_forbidden_zone_tables_are_gone():
    """Critère 5 de la phase 2 : plus de table de symboles dans le service de tuiles, et
    plus d'appel à son ancienne route."""
    server = (BACKEND / "tile-service" / "server.js").read_text(encoding="utf-8")
    for name in ("FORBIDDEN_SYMS", "BUILDING_SYMS", "forbidden-zones"):
        assert name not in server
    for path in (BACKEND / "src").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "fetch_ocad_forbidden_zones" not in source, path
        assert "/forbidden-zones" not in source, path
