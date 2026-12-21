"""Tests API v2 — pont v1 : GET /api/v2/maps/{map_id}/v1-inputs (étape 2.8)."""

import json
from io import BytesIO

import pytest

from tests.aitraceur.fixtures.maps import village


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Coordonnées Lambert-93 (EPSG:2154) — Paris NW, village fictif 200m×150m
_L93_X0 = 652000.0
_L93_Y0 = 6862000.0


def _shift_coords(coords, dx: float, dy: float):
    """Décale récursivement des coordonnées GeoJSON [x, y] ou [[x,y],...] etc."""
    if not coords:
        return coords
    if isinstance(coords[0], (int, float)):
        return [coords[0] + dx, coords[1] + dy]
    return [_shift_coords(c, dx, dy) for c in coords]


def _village_geo(standard: str = "ISSPROM2019") -> bytes:
    """Village géoréférencé Lambert-93 (EPSG:2154)."""
    pkg = dict(village(standard))
    pkg["georef"] = {
        **pkg["georef"],
        "georeferenced": True,
        "epsg": 2154,
        "easting": _L93_X0,
        "northing": _L93_Y0,
    }
    pkg["objects"] = [
        {**obj, "c": _shift_coords(obj["c"], _L93_X0, _L93_Y0)}
        for obj in pkg["objects"]
    ]
    b = pkg["bbox"]
    pkg["bbox"] = [b[0] + _L93_X0, b[1] + _L93_Y0, b[2] + _L93_X0, b[3] + _L93_Y0]
    return json.dumps(pkg).encode()


def _village_no_georef() -> bytes:
    return json.dumps(village()).encode()


async def _upload(client, data: bytes) -> str:
    r = await client.post(
        "/api/v2/maps",
        files={"package": ("v.json", BytesIO(data), "application/json")},
    )
    assert r.status_code == 200, r.text
    return r.json()["map_id"]


# ---------------------------------------------------------------------------
# 404 — carte inconnue
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_404_unknown(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    r = await client.get("/api/v2/maps/0000000000000000/v1-inputs")
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# 422 — carte non géoréférencée
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_422_no_georef(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_no_georef())
    r = await client.get(f"/api/v2/maps/{map_id}/v1-inputs")
    assert r.status_code == 422
    assert "géoréférenc" in r.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Structure de la réponse
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_response_structure(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    r = await client.get(f"/api/v2/maps/{map_id}/v1-inputs")
    assert r.status_code == 200
    body = r.json()
    for key in ("forbidden_zones_polygons", "building_polygons", "candidate_points", "line_features"):
        assert key in body, f"clé manquante : {key!r}"


# ---------------------------------------------------------------------------
# Zones interdites (OLIVE → forbidden_zones_polygons)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_forbidden_zones(client, tmp_path, monkeypatch):
    """Le village ISSprOM a 2 zones OLIVE → 2 anneaux forbidden_zones."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    assert len(body["forbidden_zones_polygons"]) >= 1


# ---------------------------------------------------------------------------
# Bâtiments (BATIMENT → building_polygons + coins candidats)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_building_polygons(client, tmp_path, monkeypatch):
    """Le village a 2 bâtiments → 2 anneaux building_polygons."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    assert len(body["building_polygons"]) >= 1


@pytest.mark.asyncio
async def test_v1inputs_building_corner_candidates(client, tmp_path, monkeypatch):
    """Les coins de bâtiments alimentent candidate_points (isom=521)."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    corners = [c for c in body["candidate_points"] if c["isom"] == 521]
    assert len(corners) >= 1


# ---------------------------------------------------------------------------
# Candidats ponctuels (FONTAINE → isom=209)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_fountain_candidates(client, tmp_path, monkeypatch):
    """Les fontaines (eau/ponctuel) → candidats isom=209."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    fountains = [c for c in body["candidate_points"] if c["isom"] == 209]
    assert len(fountains) >= 1


# ---------------------------------------------------------------------------
# Coordonnées WGS84 dans les plages attendues
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_coords_are_wgs84(client, tmp_path, monkeypatch):
    """Les candidats ont des coordonnées WGS84 plausibles (France)."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    for c in body["candidate_points"]:
        assert -180 <= c["x"] <= 180, "longitude hors WGS84"
        assert -90 <= c["y"] <= 90, "latitude hors WGS84"
        # Village Lambert-93 autour de Paris → ~2°E, 49°N
        assert 0 < c["x"] < 10, f"longitude inattendue : {c['x']}"
        assert 46 < c["y"] < 52, f"latitude inattendue : {c['y']}"


# ---------------------------------------------------------------------------
# Mode sprint vs forest — paramètre accepté
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_mode_sprint(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    r = await client.get(f"/api/v2/maps/{map_id}/v1-inputs?mode=sprint")
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_v1inputs_mode_forest(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    r = await client.get(f"/api/v2/maps/{map_id}/v1-inputs?mode=forest")
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_v1inputs_mode_invalid_422(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    r = await client.get(f"/api/v2/maps/{map_id}/v1-inputs?mode=mtb")
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# Attractiveness dans les plages [0, 1]
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_attractiveness_in_range(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    for c in body["candidate_points"]:
        att = c["attractiveness"]
        assert 0.0 <= att <= 1.0, f"attractiveness hors [0,1] : {att}"
