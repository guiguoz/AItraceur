"""Tests API v2 — relief : dalles de l'IGN. Aucun test n'appelle le vrai site."""

import asyncio

import httpx
import numpy as np
import pytest

from aitraceur.relief.dtm import TILE_CELLS
from api.v2 import leg_store, relief
from tests.aitraceur.fixtures.maps import bois
from tests.test_api_v2_legs import _leg
from tests.test_api_v2_terrain import _upload
from tests.test_api_v2_v1bridge import _georeferenced

_CLIENT = httpx.Client


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(leg_store, "_current", None)
    return tmp_path


class Ign:
    """Faux serveur : une pente de 10 % vers l'est, ou ce que dit `answer`."""

    def __init__(self, answer=None):
        self.requests, self.answer = [], answer

    def __call__(self, request):
        self.requests.append(request)
        if self.answer is not None:
            return self.answer(request)
        xmin = float(request.url.params["BBOX"].split(",")[0])
        z = (xmin + (np.arange(TILE_CELLS) + 0.5) * 2) % 10_000 * 0.1
        return httpx.Response(200, content=np.tile(z.astype("<f4"), (TILE_CELLS, 1)).tobytes())


@pytest.fixture
def ign(monkeypatch):
    def install(answer=None):
        server = Ign(answer)
        monkeypatch.setattr(relief.httpx, "Client", lambda **kw: _CLIENT(transport=httpx.MockTransport(server), **kw))
        return server
    return install


async def _state(client, map_id, status=200):
    r = await client.get(f"/api/v2/maps/{map_id}/relief")
    assert r.status_code == status, r.text
    return r.json()


async def _download(client, map_id):
    r = await client.post(f"/api/v2/maps/{map_id}/relief/download")
    assert r.status_code == 200, r.text
    for _ in range(200):
        state = await _state(client, map_id)
        if state["status"] != "en_cours":
            return state
        await asyncio.sleep(0.02)
    raise AssertionError("téléchargement trop long")


@pytest.mark.asyncio
async def test_download_once_then_climb(client, ign):
    server = ign()
    map_id = await _upload(client, _georeferenced(bois()))
    before = await _state(client, map_id)
    assert before["status"] == "absent" and before["tiles_present"] == 0 and before["size_mb"] >= 1
    flat = await _leg(client, map_id, (100, 200), (300, 200))
    assert flat["climb_known"] is False and flat["routes"][0]["climb_m"] is None
    assert server.requests == []                       # rien sans l'accord du traceur

    ready = await _download(client, map_id)
    assert ready["status"] == "pret" and ready["coverage"] == 1 and "IGN" in ready["source_fr"]
    assert len(server.requests) == ready["tiles_total"]
    east, west = [await _leg(client, map_id, *p) for p in (((100, 200), (300, 200)), ((300, 200), (100, 200)))]
    assert east["climb_known"] and east["routes"][0]["climb_m"] == pytest.approx(20, abs=1.5)
    assert west["routes"][0]["climb_m"] == 0
    assert east["routes"][0]["time_s"] > west["routes"][0]["time_s"] + 40

    other = await _upload(client, _georeferenced(bois()) + b" ")    # autre fichier, mêmes dalles
    assert (await _state(client, other))["status"] == "pret"


@pytest.mark.asyncio
@pytest.mark.parametrize("answer, message", [
    (lambda r: httpx.Response(503), "ne répond pas"),
    (lambda r: httpx.Response(200, text="<ServiceException/>"), "réponse inattendue"),
])
async def test_failure_is_explained_and_can_be_retried(client, ign, answer, message):
    ign(answer)
    map_id = await _upload(client, _georeferenced(bois()))
    state = await _download(client, map_id)
    assert state["status"] == "erreur" and message in state["error"]
    ign()
    assert (await _download(client, map_id))["status"] == "pret"


def test_gaps_are_filled_by_the_second_source():
    """Le laser manque à l'ouest : l'autre source prend le relais, valeurs mélangées comprises."""
    def answer(request):
        z = np.full((TILE_CELLS, TILE_CELLS), 50.0, dtype="<f4")
        if request.url.params["LAYERS"].startswith("IGNF_LIDAR"):
            z[:, :100], z[:, 100] = -9999, -300
        else:
            z[:] = 51
        return httpx.Response(200, content=z.tobytes())
    with httpx.Client(transport=httpx.MockTransport(Ign(answer))) as client:
        z = relief.fetch_tile(client, (455, 6903))
    assert (z[:, :103] == 51).all() and (z[:, 103:] == 50).all()


def test_no_height_at_sea():
    sea = Ign(lambda r: httpx.Response(200, content=np.full((TILE_CELLS, TILE_CELLS), -9999, dtype="<f4").tobytes()))
    with httpx.Client(transport=httpx.MockTransport(sea)) as client:
        assert np.isnan(relief.fetch_tile(client, (425, 6925))).all()


@pytest.mark.asyncio
async def test_unknown_map(client):
    await _state(client, "inconnue", status=404)
