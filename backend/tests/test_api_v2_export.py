"""Tests API v2 — export vers OCAD (étape 11.6)."""

import pytest

from tests.aitraceur.fixtures.maps import bois
from tests.aitraceur.test_layers import add_object
from tests.test_api_v2_terrain import _lnglat, _upload
from tests.test_api_v2_v1bridge import _georeferenced

URL = "/api/v2/courses/export"


def _body(**changes):
    stops = [_lnglat(300, 100), _lnglat(400, 390), _lnglat(200, 201), _lnglat(300, 200)]
    return {"format": "md", "courses": [{"name": "MD jaune", "stops": stops}]} | changes


@pytest.fixture(autouse=True)
def alone(tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))


@pytest.mark.asyncio
async def test_exports_a_course_with_its_numbers_and_what_is_there(client):
    pkg = bois()
    add_object(pkg, 505000, "L", "Chemin", [[400, 0], [400, 400]])
    add_object(pkg, 505000, "L", "Chemin", [[0, 390], [600, 390]])
    map_id = await _upload(client, _georeferenced(pkg))
    r = await client.post(URL, json=_body(map_id=map_id))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["courses"] == [{"name": "MD jaune", "codes": ["S1", "31", "32", "F1"]}]
    assert [c["code"] for c in out["controls"]] == ["31", "32"]
    assert "chemin" in out["controls"][0]["label_fr"].lower()
    assert "<MapPosition " in out["xml"] and 'type="Finish"' in out["xml"]


@pytest.mark.asyncio
async def test_without_a_read_map_only_geographic_positions(client):
    out = (await client.post(URL, json=_body(first_code=50))).json()
    assert out["controls"] == [{"code": "50", "label_fr": None}, {"code": "51", "label_fr": None}]
    assert "<Position " in out["xml"] and "MapPosition" not in out["xml"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("changes", "status"), [
    ({"map_id": "inconnue"}, 404),
    ({"first_code": 12}, 422),
    ({"courses": []}, 422),
    ({"courses": [{"name": "x", "stops": [[0, 0], [1, 1]]}]}, 422),
    ({"courses": [{"name": "x", "stops": [[0, 0], [1, 95], [1, 1]]}]}, 422),
])
async def test_refuses_bad_requests(client, changes, status):
    assert (await client.post(URL, json=_body(**changes))).status_code == status
