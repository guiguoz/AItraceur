"""Tests API v2 — circuits d'un événement (étape 12.1)."""

import pytest

from aitraceur.legs import catalog as catalog_module
from aitraceur.levels.formats import Format
from tests.aitraceur.fixtures.maps import bois
from tests.aitraceur.test_layers import add_object
from tests.test_api_v2_courses import (  # noqa: F401 (« alone » s'applique à chaque test)
    _brief,
    _run,
    alone,
    map_id,
)
from tests.test_api_v2_terrain import _lnglat, _upload
from tests.test_api_v2_v1bridge import _georeferenced


def _circuit(name, *points, categories=(), **brief):
    return {
        "name": name, "categories": list(categories), "brief": _brief(**brief),
        "controls": [{"lnglat": _lnglat(*p)} for p in points],
    }


@pytest.mark.asyncio
async def test_templates(client):
    templates = {t["id"]: t for t in (await client.get("/api/v2/events/templates")).json()["templates"]}
    assert set(templates) == {"championnat_ld", "championnat_md", "championnat_sprint", "couleur_ld", "couleur_md"}
    ld = {c["name"]: c for c in templates["championnat_ld"]["circuits"]}
    assert ld["M"] == {"name": "M", "categories": ["H60", "H65"], "color": "violet", "outside": False}
    assert ld["V"]["outside"] and ld["C-E"]["categories"] == ["H20", "H35"]
    assert templates["championnat_ld"]["source_fr"] == "Règlement des compétitions 2027, p. 34"
    assert [c["color"] for c in templates["couleur_md"]["circuits"]] == ["vert", "bleu", "jaune", "orange", "violet"]


@pytest.mark.asyncio
async def test_fit_before_tracing(client):
    rows = [{"format": "ld", "categories": ["H70", "H80"]}, {"format": "ld", "categories": ["H16", "H18"]}, {"format": "ld", "categories": []}]
    old, mixed, none = (await client.post("/api/v2/events/fit", json={"circuits": rows})).json()["circuits"]
    assert old["fits"][0]["gap_min"] < 0 < old["fits"][1]["gap_min"] and old["fits"][0]["asked_min"] == [50, 50]
    assert mixed["colors"] == ["violet", "noir"]
    assert none == {"fits": [], "colors": []}
    bad = await client.post("/api/v2/events/fit", json={"circuits": [{"format": "ld", "categories": ["Hommes"]}]})
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_check_two_circuits(client, map_id):  # noqa: F811
    body = {"circuits": [
        _circuit("H14", (400, 100), (400, 300), (200, 300), categories=["H14"]),
        _circuit("D14", (400, 100), (420, 300), (200, 300), categories=["D14"], color="jaune"),
    ]}
    result = (await _run(client, map_id, "events/check", body))["result"]
    one, _ = result["circuits"]
    assert one["name"] == "H14" and one["n_controls"] == 3 and one["length_m"] > 0
    assert one["fits"][0]["asked_min"] == [25, 25] and one["fits"][0]["gap_min"] < 0        # trois postes : bien trop court
    assert result["places"] == {"n": 4, "n_visits": 6, "n_single": 2}
    by_rule = {f["rule"]: f for f in result["findings"]}
    close = by_rule["postes_proches"]
    assert close["fault"] and close["merge"] and "20 m" in close["detail_fr"]
    assert [(s["circuit"], s["place"]) for s in close["stops"]] == [(0, 2), (1, 2)]
    assert close["stops"][0]["lnglat"] == pytest.approx(_lnglat(400, 300), abs=2e-4)
    assert close["source_url"].endswith("/documents/TP#page=10")
    assert not by_rule["premier_poste_commun"]["fault"]
    page = by_rule["premier_poste_commun"]["source_url"].split("#")[0]
    assert (await client.get(page)).status_code == 200                 # hors de `docs/`, mais dans le dépôt


@pytest.mark.asyncio
async def test_formats_do_not_mix(client, map_id):  # noqa: F811
    body = {"circuits": [_circuit("A", (400, 100)), _circuit("B", (400, 100), format="ld")]}
    task = await _run(client, map_id, "events/check", body, status="error")
    assert "même format" in task["error"]


@pytest.mark.asyncio
async def test_the_faulty_circuit_is_named(client):
    pkg = bois()
    add_object(pkg, 520000, "A", "Zone interdite d'accès", [[[290, 50], [450, 50], [450, 350], [290, 350], [290, 50]]])
    closed = await _upload(client, _georeferenced(pkg))
    ends = {"start": {"lnglat": _lnglat(100, 200)}, "finish": {"lnglat": _lnglat(500, 200)}}
    body = {"circuits": [_circuit("H16", (200, 100), **ends), _circuit("D16", (370, 200), **ends)]}
    task = await _run(client, closed, "events/check", body, status="error")
    assert task["error"].startswith("« D16 » : ")


@pytest.mark.asyncio
async def test_unknown_map(client):
    r = await client.post("/api/v2/maps/inconnue/events/check", json={"circuits": [_circuit("A", (400, 100))]})
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_one_search_for_circuits_traced_together(client, map_id, monkeypatch):  # noqa: F811
    """H16 et D16 : même couleur, même départ, une seule recherche. H16 et D80 : trop différents, chacun la sienne."""
    monkeypatch.setitem(catalog_module._CONFIGS, Format.LD, catalog_module.CatalogConfig(workers=0))

    async def searched(category, alongside):
        changes = {"color": "violet", "format": "ld", "category": category, "alongside": alongside, "distance_km": None}
        return (await _run(client, map_id, "catalog", _brief(**changes)))["result"]["catalog_id"]

    assert await searched("H16", ["D16"]) == await searched("D16", ["H16"])
    assert await searched("D16", []) != await searched("H16", [])
    assert await searched("D80", ["H16"]) == await searched("D80", [])
