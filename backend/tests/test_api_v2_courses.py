"""Tests API v2 — circuits (étape 6.8)."""

import asyncio

import pytest

from aitraceur.learn.prefs import read_choices
from aitraceur.legs import catalog as catalog_module
from aitraceur.levels.formats import Format
from api.v2 import course_store, leg_store, storage
from api.v2.levels import cited_url, current_levels
from tests.aitraceur.fixtures.maps import bois, village
from tests.aitraceur.test_layers import add_object
from tests.test_api_v2_terrain import _lnglat, _upload
from tests.test_api_v2_v1bridge import _georeferenced

START, FINISH = (300, 100), (300, 200)
SHORT = {
    "color": "jaune", "format": "md", "distance_km": [0.8, 1.6], "n_controls": [3, 8],
    "max_cluster": 3, "max_crossings": 3,
}


def _brief(**changes):
    ends = {"start": {"lnglat": _lnglat(*START)}, "finish": {"lnglat": _lnglat(*FINISH)}}
    return ends | SHORT | changes


@pytest.fixture(autouse=True)
def alone(tmp_path, monkeypatch):
    """Données à part, et pas de processus supplémentaires : la carte d'essai est minuscule."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(leg_store, "_current", None)
    monkeypatch.setattr(course_store, "_context", None)
    course_store._catalogs.clear()
    monkeypatch.setitem(catalog_module._CONFIGS, Format.MD, catalog_module.CatalogConfig(workers=0))


@pytest.fixture
async def map_id(client):
    pkg = bois()
    add_object(pkg, 505000, "L", "Chemin", [[400, 0], [400, 400]])
    add_object(pkg, 505000, "L", "Chemin", [[0, 390], [600, 390]])
    return await _upload(client, _georeferenced(pkg))


async def _run(client, map_id, path, body, status="done"):
    r = await client.post(f"/api/v2/maps/{map_id}/{path}", json=body)
    assert r.status_code == 200, r.text
    task = r.json()
    for _ in range(600):
        task = (await client.get(f"/api/v2/maps/{map_id}/course-tasks/{task['task_id']}")).json()
        if task["status"] != "processing":
            break
        await asyncio.sleep(0.05)
    assert task["status"] == status, task["error"]
    return task


@pytest.mark.asyncio
async def test_catalogue_then_courses(client, map_id):
    catalog = (await _run(client, map_id, "catalog", _brief()))["result"]
    assert catalog["conform"] > 0
    assert catalog["examined"] == catalog["conform"] + sum(r["n"] for r in catalog["refused"])
    assert all(r["label_fr"] and r["label_fr"] != r["rule"] for r in catalog["refused"])

    result = (await _run(client, map_id, "courses", _brief()))["result"]
    assert result["catalog"]["catalog_id"] == catalog["catalog_id"]     # pas recalculé
    assert result["target"]["text_fr"] == "0,8 km à 1,6 km"
    course = result["courses"][0]
    assert course["controls"][0]["site_id"] == "depart" and course["controls"][-1]["site_id"] == "arrivee"
    assert len(course["legs"]) == len(course["controls"]) - 1 == course["n_controls"] + 1
    assert course["length_m"] <= course["run_m"]
    for leg, before, after in zip(course["legs"], course["controls"], course["controls"][1:], strict=False):
        assert leg["to"]["site_id"] == after["site_id"]
        assert leg["route"][0] == pytest.approx(before["lnglat"], abs=2e-4)


@pytest.mark.asyncio
async def test_the_same_request_gives_the_same_courses(client, map_id, monkeypatch):
    """Le catalogue s'élargit autour des circuits proposés ; une autre demande entre-temps n'y change rien, et rien n'est refait."""
    first = (await _run(client, map_id, "courses", _brief()))["result"]
    kept = first["courses"][0]["controls"][1]["site_id"]
    await _run(client, map_id, "courses", _brief(avoid=[kept]))
    (stored,) = course_store._catalogs.values()
    assert stored.tried and len(stored.wide.legs) >= len(stored.catalog.legs)

    def again(*_args, **_options):
        raise AssertionError("ces jambes sont déjà connues")

    monkeypatch.setattr(course_store, "widen", again)
    second = (await _run(client, map_id, "courses", _brief()))["result"]
    assert second["courses"] == first["courses"] and first["courses"]


@pytest.mark.asyncio
async def test_keeping_a_control_reuses_the_catalogue(client, map_id):
    first = (await _run(client, map_id, "courses", _brief()))["result"]
    kept = first["courses"][0]["controls"][1]["site_id"]
    again = (await _run(client, map_id, "courses", _brief(required=[kept])))["result"]
    assert again["catalog"]["catalog_id"] == first["catalog"]["catalog_id"]
    assert all(kept in [c["site_id"] for c in course["controls"]] for course in again["courses"]) and again["courses"]


@pytest.mark.asyncio
async def test_a_proposed_course_passes_the_check(client, map_id):
    course = (await _run(client, map_id, "courses", _brief()))["result"]["courses"][0]
    drawn = [{"site_id": c["site_id"], "lnglat": c["lnglat"]} for c in course["controls"][1:-1]]
    drawn[0]["site_id"] = "disparu"          # l'emplacement se retrouve par ses coordonnées
    checked = (await _run(client, map_id, "courses/check", {"brief": _brief(), "controls": drawn}))["result"]
    assert checked["ok"], checked
    assert checked["totals"]["length_m"] == pytest.approx(course["length_m"], abs=2)
    assert checked["totals"]["time_s"] == pytest.approx(course["time_s"], rel=0.02)


@pytest.mark.asyncio
async def test_drawn_course_with_a_bad_leg(client, map_id):
    """Une jambe vers un rocher en forêt lente, sans ligne d'arrêt : signalée avec sa règle."""
    body = {
        "brief": _brief(start={"lnglat": _lnglat(20, 380)}),
        "controls": [{"lnglat": _lnglat(150, 300)}, {"lnglat": _lnglat(300, 200)}, {"lnglat": _lnglat(340, 320)}],
    }
    result = (await _run(client, map_id, "courses/check", body))["result"]
    assert not result["ok"]
    first, second, third, last = result["legs"]
    assert not first["ok"] and first["problems_fr"] and first["route"]
    assert "Le poste n'est sur aucun élément reconnu de la carte." not in second["problems_fr"]
    assert "Le poste n'est sur aucun élément reconnu de la carte." in third["problems_fr"]
    assert last["ok"]
    assert result["controls"][1]["label_fr"] != "aucun élément"
    assert all(v["source_fr"] for v in result["violations"])
    assert len(first["problem_urls"]) == len(first["problems_fr"])


@pytest.mark.asyncio
async def test_a_tempting_shortcut_is_a_remark_with_its_page(client):
    pkg = bois()
    add_object(pkg, 520000, "A", "Zone interdite d'accès", [[[290, 50], [310, 50], [310, 350], [290, 350], [290, 50]]])
    map_id = await _upload(client, _georeferenced(pkg))
    body = {
        "brief": _brief(start={"lnglat": _lnglat(100, 200)}, finish={"lnglat": _lnglat(500, 200)}),
        "controls": [{"lnglat": _lnglat(250, 200)}, {"lnglat": _lnglat(350, 200)}],
    }
    result = (await _run(client, map_id, "courses/check", body))["result"]
    (remark,) = [r for r in result["remarks"] if r["rule"] == "raccourci_interdit"]
    assert remark["stops"] == [1, 2] and remark["source_url"].endswith("/documents/TP#page=8")
    assert (await client.get(remark["source_url"].split("#")[0])).status_code == 200
    assert result["ok"] == (not result["violations"] and all(leg["ok"] for leg in result["legs"]))


def test_the_page_of_a_quoted_rule():
    levels = current_levels()
    assert cited_url("120 m sans ligne (Méthode fédérale, p. 5)", levels).endswith("/documents/MF#page=5")
    assert cited_url("Traçage – Principes, p. 1", levels) is None          # la page 17 n'est pas la page 1
    assert cited_url("choix du plan", levels) is None


@pytest.mark.asyncio
async def test_step_by_step_and_another_control_here(client, map_id):
    result = (await _run(client, map_id, "courses", _brief()))["result"]
    base = f"/api/v2/maps/{map_id}/catalogs/{result['catalog']['catalog_id']}"
    first = (await client.post(f"{base}/next-legs", json={"brief": _brief()})).json()
    assert 0 < len(first["legs"]) <= 8 and first["to_finish"] is None
    chosen = first["legs"][0]["to"]["site_id"]
    after = (await client.post(f"{base}/next-legs", json={"brief": _brief(), "placed": [chosen]})).json()
    assert chosen not in [leg["to"]["site_id"] for leg in after["legs"]]

    ids = [c["site_id"] for c in result["courses"][0]["controls"]]
    r = await client.post(f"{base}/alternatives", json={"brief": _brief(), "site_ids": ids, "place": 1})
    assert r.status_code == 200, r.text
    for other in r.json()["courses"]:
        assert [c["site_id"] for c in other["controls"]][2:] == ids[2:]


@pytest.mark.asyncio
async def test_clear_errors(client, map_id):
    url = f"/api/v2/maps/{map_id}"
    assert (await client.post(f"{url}/courses", json=_brief(color="vert", format="sprint"))).status_code == 404
    assert (await client.post(f"{url}/courses", json=_brief(minutes=[20, 10]))).status_code == 422
    assert (await client.post("/api/v2/maps/inconnue/courses", json=_brief())).status_code == 404
    assert (await client.get(f"{url}/course-tasks/inconnu")).status_code == 404
    gone = await client.post(f"{url}/catalogs/inconnu/next-legs", json={"brief": _brief()})
    assert gone.status_code == 409 and "relancez" in gone.json()["detail"]
    lake = await _run(client, map_id, "courses", _brief(start={"lnglat": _lnglat(490, 100)}), status="error")
    assert lake["error"] == "Départ : on ne peut pas courir à cet endroit. Déplacez ce point."
    unknown = await _run(client, map_id, "courses", _brief(required=["rien"]), status="error")
    assert "rien" in unknown["error"]


@pytest.mark.asyncio
async def test_choices_are_kept(client, map_id):
    body = {"kind": "leg_chosen", "color": "jaune", "format": "md", "site_ids": ["depart", "a"], "offered": [["depart", "b"]]}
    for _ in range(2):
        assert (await client.post(f"/api/v2/maps/{map_id}/choices", json=body)).status_code == 200
    rows = read_choices(storage.choices_file())
    assert len(rows) == 2
    assert rows[0] | {"map_id": map_id, "fmt": "md", "color": "jaune", "site_ids": ["depart", "a"], "offered": [["depart", "b"]]} == rows[0]
    assert rows[0]["engine"] and rows[0]["at"]
    assert (await client.post(f"/api/v2/maps/{map_id}/choices", json={**body, "kind": "autre"})).status_code == 422


@pytest.fixture
async def easy_map_id(client):
    """Des chemins tous les 80 m, presque pas de courbes : violet au mieux."""
    pkg = bois()
    for x in range(0, 601, 80):
        add_object(pkg, 505000, "L", "Chemin", [[x, 0], [x, 400]])
    return await _upload(client, _georeferenced(pkg))


@pytest.mark.asyncio
async def test_a_black_course_on_an_easy_map_is_set_as_violet(client, easy_map_id):
    level = (await client.get(f"/api/v2/maps/{easy_map_id}/terrain")).json()["map_level"]
    assert (level["max_color"], level["measured"], level["chosen"]) == ("violet", "violet", None)

    catalog = (await _run(client, easy_map_id, "catalog", _brief(color="noir")))["result"]
    assert (catalog["level"]["asked"], catalog["level"]["color"]) == ("noir", "violet")
    assert "chemin" in catalog["level"]["reason_fr"]
    violet = (await _run(client, easy_map_id, "catalog", _brief(color="violet")))["result"]
    assert violet["catalog_id"] == catalog["catalog_id"] and violet["level"]["asked"] == "violet"

    drawn = {"brief": _brief(color="noir"), "controls": [{"lnglat": _lnglat(300, 150)}]}
    assert (await _run(client, easy_map_id, "courses/check", drawn))["result"]["level"]["color"] == "violet"


@pytest.mark.asyncio
async def test_the_course_setter_has_the_last_word(client, easy_map_id):
    url = f"/api/v2/maps/{easy_map_id}/max-color"
    assert (await client.put(url, json={"color": "noir"})).json()["max_color"] == "noir"
    catalog = (await _run(client, easy_map_id, "catalog", _brief(color="noir")))["result"]
    assert catalog["level"]["color"] == "noir"
    back = (await client.put(url, json={"color": None})).json()
    assert (back["max_color"], back["chosen"]) == ("violet", None)


@pytest.mark.asyncio
async def test_a_town_map_has_no_highest_color(client):
    map_id = await _upload(client, _georeferenced(village()))
    assert (await client.get(f"/api/v2/maps/{map_id}/terrain")).json()["map_level"] is None
    assert (await client.put(f"/api/v2/maps/{map_id}/max-color", json={"color": "noir"})).status_code == 422


@pytest.mark.asyncio
async def test_map_issue_apart_from_the_start(client, map_id):
    """La prise de carte écarte les postes voisins ; sa rue fermée n'est plus dans aucun itinéraire."""
    issue = {"lnglat": _lnglat(300, 30)}
    r = await client.post(f"/api/v2/maps/{map_id}/map-issue", json={"start": _brief()["start"], "map_issue": issue, "close_way": True})
    shown = r.json()
    assert r.status_code == 200 and shown["way_m"] == pytest.approx(70, abs=4) and shown["closed"]
    assert shown["way"][-1] == pytest.approx(_lnglat(*START), abs=1e-4) and "p. 8" in shown["source_fr"]

    plain = (await _run(client, map_id, "courses", _brief()))["result"]
    apart = (await _run(client, map_id, "courses", _brief(map_issue=issue, close_way=True)))["result"]
    assert apart["catalog"]["catalog_id"] != plain["catalog"]["catalog_id"] and apart["courses"]
    drawn = [{"site_id": c["site_id"], "lnglat": c["lnglat"]} for c in apart["courses"][0]["controls"][1:-1]]
    body = {"brief": _brief(map_issue=issue, close_way=True), "controls": drawn}
    checked = (await _run(client, map_id, "courses/check", body))["result"]
    assert checked["ok"] and "attente" not in [r["rule"] for r in checked["remarks"]]


@pytest.mark.asyncio
async def test_map_issue_outside_the_map(client, map_id):
    body = {"start": _brief()["start"], "map_issue": {"lnglat": _lnglat(5000, 30)}}
    assert (await client.post(f"/api/v2/maps/{map_id}/map-issue", json=body)).status_code == 422
