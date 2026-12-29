"""Tests API v2 — inspecteur de jambe (étape 5.7)."""

import asyncio
import itertools

import pytest
from pyproj import Transformer

from api.v2 import leg_store
from tests.aitraceur.fixtures.maps import bois, village
from tests.test_api_v2_terrain import _lnglat, _put, _upload
from tests.test_api_v2_v1bridge import _georeferenced

_TO_L93 = Transformer.from_crs("EPSG:4326", "EPSG:2154", always_xy=True)


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(leg_store, "_current", None)
    return tmp_path


async def _leg(client, map_id, a, b, status=200, category="H21", fmt="md"):
    a, b = (p if isinstance(p, dict) else {"lnglat": _lnglat(*p)} for p in (a, b))
    r = await client.post(f"/api/v2/maps/{map_id}/leg", json={"a": a, "b": b, "category": category, "format": fmt})
    assert r.status_code == status, r.text
    return r.json()


@pytest.mark.asyncio
async def test_leg_along_two_paths(client):
    """(100, 200) → (300, 100) en sous-bois lent : 200 m de chemin vers l'est, puis 100 m vers le sud."""
    pkg = bois()
    pkg["objects"] = [o | {"s": 406000} if o["s"] == 405000 else o for o in pkg["objects"]]
    leg = await _leg(client, await _upload(client, _georeferenced(pkg)), (100, 200), (300, 100))
    fastest = leg["routes"][0]
    assert fastest["length_m"] == pytest.approx(300, rel=0.05)
    assert fastest["line_share"] > 0.9 and fastest["n_turns"] == 1 and fastest["gap"] == 0 and fastest["natural"]
    assert "L1" in {s["kind"] for s in fastest["segments"]}
    assert leg["straight_m"] == pytest.approx(223.6, abs=3)


@pytest.mark.asyncio
async def test_segments_join_from_a_to_b(client):
    map_id = await _upload(client, _georeferenced(bois()))
    leg = await _leg(client, map_id, (30, 210), (590, 60))
    for route in leg["routes"]:
        parts = [s["coords"] for s in route["segments"]]
        assert parts[0][0] == pytest.approx(leg["a"]) and parts[-1][-1] == pytest.approx(leg["b"])
        for before, after in itertools.pairwise(parts):
            assert before[-1] == pytest.approx(after[0])
        xy = [_TO_L93.transform(*p) for part in parts for p in part]
        length = sum(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 for (x1, y1), (x2, y2) in itertools.pairwise(xy))
        assert length == pytest.approx(route["length_m"], rel=0.01)


@pytest.mark.asyncio
async def test_category_only_changes_the_pace(client):
    map_id = await _upload(client, _georeferenced(bois()))
    men = await _leg(client, map_id, (100, 200), (300, 100))
    girls = await _leg(client, map_id, (100, 200), (300, 100), category="D16")
    assert girls["pace"]["factor"] == 1.38 and girls["pace"]["n_races"] == 6
    for slow, fast in zip(girls["routes"], men["routes"]):
        assert slow["time_s"] == pytest.approx(1.38 * fast["time_s"], abs=0.3)
        assert slow["segments"] == fast["segments"]


@pytest.mark.asyncio
@pytest.mark.parametrize("point, message", [
    ((490, 100), "Départ : on ne peut pas courir à cet endroit. Déplacez ce point."),    # milieu du lac
    ((-200, 100), "Départ : point hors de la carte."),
])
async def test_impossible_start(client, point, message):
    map_id = await _upload(client, _georeferenced(bois()))
    assert (await _leg(client, map_id, point, (300, 100), status=422))["detail"] == message


@pytest.mark.asyncio
async def test_same_leg_uses_the_kept_fields(client):
    map_id = await _upload(client, _georeferenced(bois()))
    first = await _leg(client, map_id, (100, 200), (300, 100))
    fields = leg_store.prepared_map(map_id).ctx.fields
    n = fields.n_computed
    assert n >= 2
    assert await _leg(client, map_id, (100, 200), (300, 100)) == first
    assert fields.n_computed == n


@pytest.mark.asyncio
async def test_from_a_site_in_town(client):
    """Un poste au coin d'un bâtiment part de la place du coureur, à côté."""
    map_id = await _upload(client, _georeferenced(village()))
    r = await client.get(f"/api/v2/maps/{map_id}/sites")
    corner = next(s for s in r.json()["sites"] if s["kind"] == "coin")
    leg = await _leg(client, map_id, {"site_id": corner["id"]}, (100, 75), fmt="sprint")
    assert leg["routes"] and leg["a"] == pytest.approx(corner["stand_lnglat"], abs=2e-5)
    assert leg["choice_eps"] == 0.10


@pytest.mark.asyncio
@pytest.mark.parametrize("a, status", [({}, 422), ({"site_id": "x"}, 404), ({"lnglat": [2.0]}, 422)])
async def test_malformed_point(client, a, status):
    map_id = await _upload(client, _georeferenced(bois()))
    await _leg(client, map_id, a, (300, 100), status=status)


@pytest.mark.asyncio
async def test_category_without_a_race(client):
    map_id = await _upload(client, _georeferenced(village()))
    await _leg(client, map_id, (10, 10), (100, 75), status=404, category="H10", fmt="sprint")


# --- Préparation ---

async def _wait(client, map_id, task):
    for _ in range(200):
        r = await client.get(f"/api/v2/maps/{map_id}/prepare/{task['task_id']}")
        assert r.status_code == 200, r.text
        if r.json()["status"] != "processing":
            return r.json()
        await asyncio.sleep(0.05)
    raise AssertionError("préparation trop longue")


@pytest.mark.asyncio
async def test_prepare_then_ready(client):
    map_id = await _upload(client, _georeferenced(bois()))
    task = (await client.post(f"/api/v2/maps/{map_id}/prepare")).json()
    assert (await _wait(client, map_id, task))["status"] == "done"
    assert leg_store.is_prepared(map_id)
    assert (await client.post(f"/api/v2/maps/{map_id}/prepare")).json()["status"] == "done"


@pytest.mark.asyncio
async def test_prepare_says_what_is_missing(client):
    import json
    map_id = await _upload(client, json.dumps(bois()).encode())    # carte sans coordonnées
    task = (await client.post(f"/api/v2/maps/{map_id}/prepare")).json()
    done = await _wait(client, map_id, task)
    assert done["status"] == "error" and "géoréférencée" in done["error"]
    assert (await client.get(f"/api/v2/maps/{map_id}/prepare/inconnu")).status_code == 404
    assert (await client.post("/api/v2/maps/inconnue/prepare")).status_code == 404


@pytest.mark.asyncio
async def test_a_changed_map_is_prepared_again(client, data_dir):
    """Une zone de course dessinée change le terrain : anciens champs effacés, point refusé."""
    map_id = await _upload(client, _georeferenced(bois()))
    await _leg(client, map_id, (100, 200), (300, 100))
    fields = data_dir / "maps" / map_id / leg_store.FIELDS
    before = list(fields.iterdir())
    ring = [_lnglat(x, y) for x, y in ((0, 0), (250, 0), (250, 400), (0, 400))]
    await _put(client, map_id, "course-area", {"ring": ring})
    assert not leg_store.is_prepared(map_id)
    await _leg(client, map_id, (100, 200), (300, 100), status=422)
    assert not any(folder.exists() for folder in before)
