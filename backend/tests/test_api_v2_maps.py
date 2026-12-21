"""Tests de l'API v2 — routes /api/v2/maps (étape 2.6)."""

import json
from io import BytesIO

import pytest

from tests.aitraceur.fixtures.maps import village


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _pkg_bytes(standard="ISSPROM2019") -> bytes:
    return json.dumps(village(standard)).encode()


# ---------------------------------------------------------------------------
# POST /api/v2/maps — upload
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_upload_village_created(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    data = _pkg_bytes()
    resp = await client.post(
        "/api/v2/maps",
        files={"package": ("village.json", BytesIO(data), "application/json")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["created"] is True
    assert body["n_objects"] == 19


@pytest.mark.asyncio
async def test_upload_idempotent(client, tmp_path, monkeypatch):
    """Second envoi du même paquet → created: false."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    data = _pkg_bytes()
    files = {"package": ("v.json", BytesIO(data), "application/json")}
    r1 = await client.post("/api/v2/maps", files=files)
    assert r1.status_code == 200

    files2 = {"package": ("v.json", BytesIO(data), "application/json")}
    r2 = await client.post("/api/v2/maps", files=files2)
    assert r2.status_code == 200
    assert r2.json()["created"] is False


@pytest.mark.asyncio
async def test_upload_bad_schema_422(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    bad = {**village(), "schema": "bad/schema"}
    data = json.dumps(bad).encode()
    resp = await client.post(
        "/api/v2/maps",
        files={"package": ("bad.json", BytesIO(data), "application/json")},
    )
    assert resp.status_code == 422
    assert "schema" in resp.json()["detail"].lower() or "sch" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# GET /api/v2/maps/{map_id}/reading
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_reading_returns_standard(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    data = _pkg_bytes("ISSPROM2019")
    r = await client.post(
        "/api/v2/maps",
        files={"package": ("v.json", BytesIO(data), "application/json")},
    )
    map_id = r.json()["map_id"]

    r2 = await client.get(f"/api/v2/maps/{map_id}/reading")
    assert r2.status_code == 200
    body = r2.json()
    assert body["detection"]["standard"] == "ISSPROM2019"
    assert len(body["symbols"]) > 0


@pytest.mark.asyncio
async def test_reading_404_unknown(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    r = await client.get("/api/v2/maps/0000000000000000/reading")
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# PUT /api/v2/maps/{map_id}/standard
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_force_standard(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    data = _pkg_bytes()
    r = await client.post(
        "/api/v2/maps",
        files={"package": ("v.json", BytesIO(data), "application/json")},
    )
    map_id = r.json()["map_id"]

    r2 = await client.put(
        f"/api/v2/maps/{map_id}/standard",
        json={"standard": "ISSOM2007"},
    )
    assert r2.status_code == 200

    # La lecture reflète la norme forcée
    r3 = await client.get(f"/api/v2/maps/{map_id}/reading")
    assert r3.json()["detection"]["standard"] == "ISSOM2007"


# ---------------------------------------------------------------------------
# PUT /api/v2/maps/{map_id}/symbols/{sym_num}
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_override_symbol_survives_reload(client, tmp_path, monkeypatch):
    """Un override persiste après rechargement (via /reading)."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    data = _pkg_bytes()
    r = await client.post(
        "/api/v2/maps",
        files={"package": ("v.json", BytesIO(data), "application/json")},
    )
    map_id = r.json()["map_id"]

    # Corriger le symbole 520000 → "auvent"
    r2 = await client.put(
        f"/api/v2/maps/{map_id}/symbols/520000",
        json={"role": "auvent", "remember": False},
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "corrige"

    # Vérifier via /reading
    r3 = await client.get(f"/api/v2/maps/{map_id}/reading")
    syms = {s["sym_num"]: s for s in r3.json()["symbols"]}
    assert syms[520000]["status"] == "corrige"
    assert syms[520000]["passability"] == "libre"


@pytest.mark.asyncio
async def test_override_bad_role_422(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    data = _pkg_bytes()
    r = await client.post(
        "/api/v2/maps",
        files={"package": ("v.json", BytesIO(data), "application/json")},
    )
    map_id = r.json()["map_id"]

    r2 = await client.put(
        f"/api/v2/maps/{map_id}/symbols/520000",
        json={"role": "role_inconnu", "remember": False},
    )
    assert r2.status_code == 422
