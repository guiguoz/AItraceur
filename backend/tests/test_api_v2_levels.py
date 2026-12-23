"""Tests API v2 — niveaux FFCO (étape 4.5)."""

import json

import pytest

from tests.aitraceur.fixtures.maps import bois
from tests.aitraceur.test_layers import add_object
from tests.test_api_v2_terrain import _get, _site, _upload
from tests.test_api_v2_v1bridge import _L93_X0, _L93_Y0, _georeferenced


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    return tmp_path


async def _level(client, path):
    r = await client.get(f"/api/v2/levels/{path}")
    assert r.status_code == 200, r.text
    level = r.json()
    return level, {p["name"]: p for p in level["params"]}


async def _answer(client, fmt, color, name, value):
    return await client.put("/api/v2/levels/params", json={"format": fmt, "color": color, "name": name, "value": value})


@pytest.mark.asyncio
async def test_all_levels(client):
    r = await client.get("/api/v2/levels")
    assert r.status_code == 200
    by_format = {}
    for level in r.json()["levels"]:
        by_format.setdefault(level["format"], []).append(level["color"])
    forest = ["vert", "bleu", "jaune", "orange", "violet", "noir"]
    assert by_format == {"sprint": ["bleu", "jaune", "orange"], "md": forest, "ld": forest}
    ages = r.json()["age_limits"]
    assert ages["rows"][0] == {"max_age": 10, "color": "vert", "color_if_acquired": "bleu", "max_winner_time_min": 30}
    assert ages["source"]["edition"] == "décembre 2025"
    times = r.json()["winner_times"]["ld"]
    assert times["rows"][-1] == {"age": 85, "minutes": [50, 50], "color": "violet"}
    assert times["source"]["ref_fr"] == "Règlement des compétitions 2027, p. 34"


@pytest.mark.asyncio
async def test_v1_settings_do_not_get_easier(client):
    """Correspondance provisoire avec l'échelle du moteur v1."""
    levels = (await client.get("/api/v2/levels")).json()["levels"]
    for fmt in ("sprint", "md", "ld"):
        rows = [(l["v1_technical_level"], l["v1_target_controls"]) for l in levels if l["format"] == fmt]
        assert rows == sorted(rows)


@pytest.mark.asyncio
async def test_level_with_its_quote(client):
    level, params = await _level(client, "ld/orange")
    assert (level["difficulty_fr"], level["distance_km"]) == ("difficile", [5, 8])
    attack = params["attack_max_m"]
    assert attack["value"] == 200
    assert "à moins de 200m du poste" in attack["citation"]["quote"]
    assert attack["citation"]["url"] == "/api/v2/levels/documents/MF#page=7"


@pytest.mark.asyncio
async def test_no_green_sprint(client):
    r = await client.get("/api/v2/levels/sprint/vert")
    assert r.status_code == 404
    assert "bleu, jaune, orange" in r.json()["detail"]


@pytest.mark.asyncio
async def test_document_opens_in_the_browser(client):
    r = await client.get("/api/v2/levels/documents/MF")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"].startswith("inline")
    assert r.content[:4] == b"%PDF"
    for key in ("RTS", "inconnu", "..%2FREADME.md"):   # lu en ligne, inconnu, hors du dossier
        assert (await client.get(f"/api/v2/levels/documents/{key}")).status_code == 404


@pytest.mark.asyncio
async def test_a_ffco_value_cannot_be_changed(client, data_dir):
    r = await _answer(client, "sprint", "bleu", "max_turns_leg", 4)
    assert r.status_code == 409
    assert "Méthode fédérale, p. 10" in r.json()["detail"]
    assert not (data_dir / "levels_overrides.json").exists()


@pytest.mark.asyncio
async def test_an_answer_is_kept(client, data_dir):
    r = await _answer(client, "md", "bleu", "site_max_dist_to_line_m", 20)
    assert r.status_code == 200 and r.json()["value"] == 20
    saved = json.loads((data_dir / "levels_overrides.json").read_text(encoding="utf-8"))
    assert list(saved) == ["forest.bleu.site_max_dist_to_line_m"]
    _, params = await _level(client, "ld/bleu")
    assert params["site_max_dist_to_line_m"]["value"] == 20
    assert params["site_max_dist_to_line_m"]["source"].startswith("traceur, 20")
    # et se corrige encore
    assert (await _answer(client, "ld", "bleu", "site_max_dist_to_line_m", 25)).json()["value"] == 25


@pytest.mark.asyncio
@pytest.mark.parametrize("name, value, status", [
    ("site_max_dist_to_line_m", -5, 422), ("site_max_dist_to_line_m", True, 422),
    ("site_max_dist_to_line_m", [20, 30], 422), ("regle_inventee", 1, 404),
])
async def test_bad_answers(client, data_dir, name, value, status):
    assert (await _answer(client, "md", "bleu", name, value)).status_code == status
    assert not (data_dir / "levels_overrides.json").exists()


@pytest.mark.asyncio
async def test_sites_for_a_color(client):
    """Un arbre à 25 m du chemin : admis en bleu, plus après la réponse du traceur."""
    map_id = await _upload(client, _georeferenced(add_object(bois(), 417000, "P", "Arbre remarquable", [325, 60])))
    assert "allowed" not in await _site(client, map_id, 325, 60)

    async def tree(color):
        sites = (await _get(client, map_id, f"sites?rejected=1&format=md&color={color}"))["sites"]
        assert all(("allowed" in s) == (s["rejected"] is None) for s in sites)
        return next(s for s in sites if s["xy"] == [_L93_X0 + 325, _L93_Y0 + 60])

    assert (await tree("bleu"))["allowed"]
    assert (await tree("vert"))["detail_fr"].startswith("difficulté 3, au plus 2 en vert")
    await _answer(client, "md", "bleu", "site_max_dist_to_line_m", 20)
    assert (await tree("bleu"))["detail_fr"].startswith("à plus de 20 m d'une ligne à suivre (choix du traceur, ")


@pytest.mark.asyncio
async def test_sites_need_both_format_and_color(client):
    map_id = await _upload(client, _georeferenced(bois()))
    for query, status in (("color=vert", 422), ("format=md", 422), ("format=sprint&color=vert", 404)):
        assert (await client.get(f"/api/v2/maps/{map_id}/sites?{query}")).status_code == status
