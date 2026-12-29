"""Tests API v2 — export vers OCAD (étape 11.6)."""

import base64

import pytest

from tests.aitraceur.fixtures.maps import bois
from tests.aitraceur.fixtures.ocad import empty_project, read_objects, read_strings
from tests.aitraceur.test_layers import add_object
from tests.test_api_v2_terrain import _lnglat, _upload
from tests.test_api_v2_v1bridge import _L93_X0, _L93_Y0, _georeferenced

URL = "/api/v2/courses/export"
HERE = f"m10000.000000\tr1\tx{_L93_X0}\ty{_L93_Y0}\ta0.00000000"


def _body(**changes):
    stops = [_lnglat(300, 100), _lnglat(400, 390), _lnglat(200, 201), _lnglat(300, 200)]
    return {"format": "md", "courses": [{"name": "MD jaune", "stops": stops}]} | changes


def _with_paths():
    pkg = bois()
    add_object(pkg, 505000, "L", "Chemin", [[400, 0], [400, 400]])
    add_object(pkg, 505000, "L", "Chemin", [[0, 390], [600, 390]])
    return pkg


@pytest.fixture(autouse=True)
def alone(tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))


@pytest.mark.asyncio
async def test_exports_a_course_with_its_numbers_and_what_is_there(client):
    map_id = await _upload(client, _georeferenced(_with_paths()))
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
    assert out["controls"] == [{"code": c, "label_fr": None, "note_fr": None} for c in ("50", "51")]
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


def _project_body(map_id, project=None, **changes):
    raw = base64.b64encode(empty_project() if project is None else project).decode()
    return _body(map_id=map_id, project_base64=raw, file_name="MD jaune.ocd") | changes


@pytest.mark.asyncio
async def test_fills_an_empty_ocad_project(client):
    map_id = await _upload(client, _georeferenced(_with_paths()))
    r = await client.post(URL + "-project", json=_project_body(map_id, empty_project(georef=HERE)))
    assert r.status_code == 200, r.text
    out = r.json()
    data = base64.b64decode(out["project_base64"])
    assert read_strings(data, 2) == ["MD jaune\tsS1\tc31\tc32\tfF1"]
    controls = [text for symbol, _, _, text in read_objects(data) if symbol == 703000]
    assert controls[0].startswith("1031\tYc\ta31\td5.002")
    assert out["warnings"] == []
    assert out["controls"][0]["code"] == "31"
    assert "chemin" in out["controls"][0]["label_fr"]
    # Les mêmes postes, au même endroit de la feuille que dans l'export XML.
    xml = (await client.post(URL, json=_body(map_id=map_id))).json()["xml"]
    _, x, y, _ = read_objects(data)[0]
    assert f'<MapPosition x="{x:.2f}" y="{y:.2f}"' in xml


@pytest.mark.asyncio
@pytest.mark.parametrize(("project", "message"), [
    (empty_project(file_type=0), "est une carte"),
    (b"texte", "n'est pas un fichier OCAD"),
])
async def test_says_why_a_file_does_not_suit(client, project, message):
    map_id = await _upload(client, _georeferenced(bois()))
    r = await client.post(URL + "-project", json=_project_body(map_id, project))
    assert r.status_code == 422
    assert message in r.json()["detail"]


@pytest.mark.asyncio
async def test_a_project_needs_a_read_map(client):
    assert (await client.post(URL + "-project", json=_project_body("inconnue"))).status_code == 404
    map_id = await _upload(client, _georeferenced(bois()))
    r = await client.post(URL + "-project", json=_project_body(map_id, project_base64="pas du base64 !"))
    assert r.status_code == 422
