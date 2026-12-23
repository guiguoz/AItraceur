"""Tests API v2 — terrain, sites, observations et choix du traceur (étapes 3.7 et 3.8)."""

import json
import math
from io import BytesIO

import pytest
from pyproj import Transformer
from shapely.geometry import Point, shape

from api.v2 import terrain_store
from tests.aitraceur.fixtures.maps import bois, village
from tests.aitraceur.test_layers import add_object
from tests.test_api_v2_v1bridge import _L93_X0, _L93_Y0, _georeferenced

_TO_WGS84 = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True)


def _lnglat(x, y):
    return _TO_WGS84.transform(_L93_X0 + x, _L93_Y0 + y)


async def _upload(client, package: bytes) -> str:
    r = await client.post("/api/v2/maps", files={"package": ("p.json", BytesIO(package), "application/json")})
    assert r.status_code == 200, r.text
    return r.json()["map_id"]


async def _get(client, map_id, path):
    r = await client.get(f"/api/v2/maps/{map_id}/{path}")
    assert r.status_code == 200, r.text
    return r.json()


async def _put(client, map_id, path, body, status=200):
    r = await client.put(f"/api/v2/maps/{map_id}/{path}", json=body)
    assert r.status_code == status, r.text
    return r.json()


async def _site(client, map_id, x, y):
    """Le site situé en (x, y), refusé ou non."""
    sites = (await _get(client, map_id, "sites?rejected=1"))["sites"]
    found = [s for s in sites if math.dist(s["xy"], (_L93_X0 + x, _L93_Y0 + y)) < 0.1]
    assert len(found) == 1, found
    return found[0]


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))


@pytest.fixture
def builds(monkeypatch):
    """Compte les constructions de terrain."""
    calls = []
    real = terrain_store.build_terrain

    def spy(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(terrain_store, "build_terrain", spy)
    return calls


# --- 3.8 : lecture ---

@pytest.mark.asyncio
async def test_forbidden_layer(client):
    map_id = await _upload(client, _georeferenced(village()))
    layer = await _get(client, map_id, "terrain/layers/forbidden")
    shapes = [shape(f["geometry"]) for f in layer["features"]]
    assert len(shapes) == 2   # la zone fermée touche une olive : un seul contour
    for x, y in ((20, 100), (120, 140), (5, 75)):   # deux olives, zone fermée
        assert sum(s.contains(Point(_lnglat(x, y))) for s in shapes) == 1


@pytest.mark.asyncio
async def test_inaccessible_layer_is_the_closed_yard(client):
    map_id = await _upload(client, _georeferenced(village()))
    features = (await _get(client, map_id, "terrain/layers/inaccessible"))["features"]
    assert len(features) == 1
    yard = shape(features[0]["geometry"])
    assert yard.contains(Point(_lnglat(160, 30)))
    assert not yard.contains(Point(_lnglat(130, 30)))


@pytest.mark.asyncio
@pytest.mark.parametrize("layer", ["impassable", "mapped", "flagged"])
async def test_other_layers_answer(client, layer):
    map_id = await _upload(client, _georeferenced(village()))
    assert (await _get(client, map_id, f"terrain/layers/{layer}"))["type"] == "FeatureCollection"


@pytest.mark.asyncio
async def test_sites_with_and_without_refusals(client):
    map_id = await _upload(client, _georeferenced(village()))
    assert (await _site(client, map_id, 30, 105))["rejected"] == "interdit"   # B1, dans l'olive
    corner = await _site(client, map_id, 130, 90)
    assert corner["rejected"] is None
    assert corner["lnglat"] == pytest.approx(_lnglat(130, 90), abs=1e-7)
    valid = (await _get(client, map_id, "sites"))["sites"]
    assert valid and all(s["rejected"] is None for s in valid)


@pytest.mark.asyncio
async def test_summary(client):
    map_id = await _upload(client, _georeferenced(village()))
    body = await _get(client, map_id, "terrain")
    assert (body["policy"], body["resolution_m"], body["n_components"]) == ("prudente", 0.5, 2)
    assert body["area_m2"]["inaccessible"] == pytest.approx(40 * 30, rel=0.1)
    assert body["n_rejected"] > 0 and body["decisions"] == {}


@pytest.mark.asyncio
async def test_second_call_does_not_compute(client, builds):
    package = _georeferenced(village())
    map_id = await _upload(client, package)
    first = await _get(client, map_id, "sites?rejected=1")
    await _get(client, map_id, "terrain")
    await _upload(client, package)   # la même carte, rouverte
    assert await _get(client, map_id, "sites?rejected=1") == first
    assert len(builds) == 1


@pytest.mark.asyncio
async def test_symbol_correction_computes_again(client, builds):
    map_id = await _upload(client, _georeferenced(village()))
    await _get(client, map_id, "terrain")
    await _put(client, map_id, "symbols/520000", {"role": "zone_pavee"})   # plus rien de privé
    assert (await _site(client, map_id, 30, 105))["rejected"] is None
    assert len(builds) == 2


@pytest.mark.asyncio
async def test_unreadable_map_says_why(client):
    plain = village()   # sans géoréférencement
    map_id = await _upload(client, json.dumps(plain).encode())
    r = await client.get(f"/api/v2/maps/{map_id}/terrain")
    assert r.status_code == 422 and "géoréférencée" in r.json()["detail"]


@pytest.mark.asyncio
async def test_unknown_map(client):
    assert (await client.get("/api/v2/maps/inconnue/terrain")).status_code == 404


# --- 3.7 : observations ---

def _export(fingerprint, *observations):
    return {"_aitraceur_terrain_audit": True, "fingerprint": fingerprint,
            "exportedAt": "2026-12-23T10:00:00Z", "observations": list(observations)}


def _obs(status, object_id=16):   # 16 : FONTAINE_O
    return {"id": "obs_1", "ocadObjectId": object_id, "status": status, "note": "", "date": "2026-12-23"}


@pytest.mark.asyncio
@pytest.mark.parametrize("status, rejected", [
    ("absent", "terrain_absent"), ("inaccessible", "terrain_inaccessible"), ("ok", None), ("to_verify", None),
])
async def test_observation_changes_the_site(client, status, rejected):
    package = village()
    sha256 = "ab" * 32
    package["source"]["sha256"] = sha256
    map_id = await _upload(client, _georeferenced(package))
    assert (await _site(client, map_id, 40, 30))["rejected"] is None
    await _put(client, map_id, "observations", _export(sha256, _obs(status)))
    assert (await _site(client, map_id, 40, 30))["rejected"] == rejected
    await _put(client, map_id, "observations", _export(sha256))   # observation supprimée
    assert (await _site(client, map_id, 40, 30))["rejected"] is None


@pytest.mark.asyncio
async def test_observations_of_another_map(client):
    map_id = await _upload(client, _georeferenced(village()))
    body = await _put(client, map_id, "observations", _export("cd" * 32, _obs("absent")), status=409)
    assert "autre carte" in body["detail"]


# --- Choix du traceur ---

@pytest.mark.asyncio
async def test_course_area_limits_the_terrain(client):
    map_id = await _upload(client, _georeferenced(village()))
    ring = [_lnglat(*p) for p in ((0, 0), (85, 0), (85, 58), (0, 58))]   # le parc ouest
    await _put(client, map_id, "course-area", {"ring": ring})
    assert (await _site(client, map_id, 40, 30))["rejected"] is None
    assert (await _site(client, map_id, 125, 48))["rejected"] == "hors_zone"
    await _put(client, map_id, "course-area", {"ring": None})
    assert (await _site(client, map_id, 125, 48))["rejected"] is None


@pytest.mark.asyncio
async def test_course_area_needs_three_points(client):
    map_id = await _upload(client, _georeferenced(village()))
    await _put(client, map_id, "course-area", {"ring": [_lnglat(0, 0), _lnglat(5, 5)]}, status=422)


@pytest.mark.asyncio
async def test_railway_decision(client):
    """Une voie ferrée coupe la carte tant que le traceur ne la dit pas libre."""
    rail = [[_x, 200] for _x in (0, 600)]
    package = bois()
    package["objects"] = [o for o in package["objects"] if o["s"] != 505000]
    map_id = await _upload(client, _georeferenced(add_object(package, 509000, "L", "Voie ferrée", rail)))
    before = await _get(client, map_id, "terrain")
    assert before["decisions"] == {"voie_ferree": None} and before["n_components"] >= 2
    await _put(client, map_id, "flags/voie_ferree", {"decision": "libre"})
    after = await _get(client, map_id, "terrain")
    assert after["decisions"] == {"voie_ferree": "libre"}
    assert after["n_components"] == before["n_components"] - 1


@pytest.mark.asyncio
async def test_unknown_flag(client):
    map_id = await _upload(client, _georeferenced(village()))
    await _put(client, map_id, "flags/pluie", {"decision": "libre"}, status=404)
    await _put(client, map_id, "flags/voie_ferree", {"decision": "peut-être"}, status=422)
