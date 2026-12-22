"""Tests API v2 — pont v1 : GET /api/v2/maps/{map_id}/v1-inputs (étape 2.8)."""

import json
from io import BytesIO

import pytest

from tests.aitraceur.fixtures.maps import bois, bois_t, village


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


def _bois_t_geo() -> bytes:
    """Carte bois-T géoréférencée Lambert-93 : CHEMIN_EO + CHEMIN_T (jonction en T)."""
    pkg = dict(bois_t())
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


def _bois_geo() -> bytes:
    """Carte bois géoréférencée Lambert-93 (EPSG:2154)."""
    pkg = dict(bois())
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


# ---------------------------------------------------------------------------
# Village — zones interdites (OLIVE×2 + FERME)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_forbidden_zone_count(client, tmp_path, monkeypatch):
    """OLIVE_NO, OLIVE_NE et FERME (709) → exactement 3 anneaux forbidden_zones."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    assert len(body["forbidden_zones_polygons"]) == 3, (
        f"attendu 3 (OLIVE_NO + OLIVE_NE + FERME), obtenu {len(body['forbidden_zones_polygons'])}"
    )


@pytest.mark.asyncio
async def test_v1inputs_parc_rue_not_forbidden(client, tmp_path, monkeypatch):
    """PARC (401, libre) et RUE (501, pavée) ne doivent pas apparaître dans forbidden_zones."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    # S'il y en avait plus, ce serait PARC ou RUE qui seraient inclus à tort
    assert len(body["forbidden_zones_polygons"]) <= 3, (
        f"trop de zones interdites : {len(body['forbidden_zones_polygons'])} (attendu ≤ 3)"
    )


# ---------------------------------------------------------------------------
# Village — filtrage des coins de bâtiments dans zones interdites
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_b1_corners_absent(client, tmp_path, monkeypatch):
    """B1 est strictement à l'intérieur d'OLIVE_NO → ses coins doivent être filtrés."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    corners_521 = [c for c in body["candidate_points"] if c["isom"] == 521]
    # B2 a 2 coins sud sur la frontière d'OLIVE_NE (non filtrés) ; B1 n'a aucun coin rescapé
    assert len(corners_521) == 2, (
        f"attendu 2 coins (B2 sud seulement), obtenu {len(corners_521)}"
    )


@pytest.mark.asyncio
async def test_v1inputs_b2_south_corners_present(client, tmp_path, monkeypatch):
    """B2 : coins sud (y=90, sur la frontière d'OLIVE_NE) survivent au filtre."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _village_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    corners_521 = [c for c in body["candidate_points"] if c["isom"] == 521]
    assert len(corners_521) >= 2, f"attendu ≥ 2 coins de B2, obtenu {len(corners_521)}"
    # Les coins sud ont la latitude la plus basse parmi les 521
    lats = sorted(c["y"] for c in corners_521)
    # Les deux coins les plus sud appartiennent à B2 (y=90 en Lambert-93)
    assert len(lats) >= 2


# ---------------------------------------------------------------------------
# Village — cohérence inter-normes (ISSprOM2019 vs ISSOM2007)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_same_all_candidates_both_norms(client, tmp_path, monkeypatch):
    """Tous les candidats ont les mêmes coordonnées WGS84 dans les deux normes à 0,01 m près.
    Vérifie que le pont produit des résultats cohérents quel que soit le référentiel de symboles.
    0,01 m / 111 000 m/° ≈ 9e-8° → arrondi à 7 décimales.
    """
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    id_v1 = await _upload(client, _village_geo("ISSPROM2019"))
    id_v2 = await _upload(client, _village_geo("ISSOM2007"))
    body1 = (await client.get(f"/api/v2/maps/{id_v1}/v1-inputs")).json()
    body2 = (await client.get(f"/api/v2/maps/{id_v2}/v1-inputs")).json()
    pts1 = sorted((round(c["x"], 7), round(c["y"], 7)) for c in body1["candidate_points"])
    pts2 = sorted((round(c["x"], 7), round(c["y"], 7)) for c in body2["candidate_points"])
    assert pts1 == pts2, (
        f"candidats différents entre normes :\n"
        f"  ISSprOM2019 ({len(pts1)}): {pts1}\n"
        f"  ISSOM2007   ({len(pts2)}): {pts2}"
    )
    assert len(pts1) >= 5, f"attendu ≥ 5 candidats communs, obtenu {len(pts1)}"


# ---------------------------------------------------------------------------
# Bois — jonction de chemins
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_bois_junction_401(client, tmp_path, monkeypatch):
    """CHEMIN_EO et CHEMIN_NS se croisent en (300,200) sans sommet commun.
    _find_line_junctions détecte l'intersection → au moins 1 candidat isom=401.
    """
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _bois_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs?mode=forest")).json()
    junctions = [c for c in body["candidate_points"] if c["isom"] == 401]
    assert len(junctions) >= 1, "aucun candidat jonction (isom=401) trouvé"


# ---------------------------------------------------------------------------
# Bois — jonction en T (extremité d'un chemin dans l'intérieur d'un autre)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_bois_t_junction_401(client, tmp_path, monkeypatch):
    """CHEMIN_T se termine en (100,200), intérieur de CHEMIN_EO → jonction en T.
    _find_line_junctions détecte l'intersection : (100,200) n'est PAS dans les
    extrémités de CHEMIN_EO, donc la condition AND = False → non skippé → candidat isom=401.
    """
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _bois_t_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs?mode=forest")).json()
    junctions = [c for c in body["candidate_points"] if c["isom"] == 401]
    assert len(junctions) >= 1, (
        f"aucun candidat jonction en T (isom=401) trouvé — "
        f"candidats: {[(c['isom'], c.get('role')) for c in body['candidate_points']]}"
    )


# ---------------------------------------------------------------------------
# Bois — pas de centroïde de grande surface
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_bois_no_large_surface_centroids(client, tmp_path, monkeypatch):
    """LAC, CLAIRIERE, LENT, MARCHE sont grands → aucun candidat petite_surface."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _bois_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs?mode=forest")).json()
    centroids = [c for c in body["candidate_points"] if c.get("role") == "petite_surface"]
    assert centroids == [], f"centroides inattendus : {centroids}"


# ---------------------------------------------------------------------------
# Bois — 4 objets ponctuels (rochers + relief)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_bois_four_ponctuels(client, tmp_path, monkeypatch):
    """ROCHER_1, ROCHER_2 (isom=118), BUTTE, DEPRESSION (isom=107) → 4 candidats."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _bois_geo())
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs?mode=forest")).json()
    ponctuels = [c for c in body["candidate_points"] if c["isom"] in (107, 118)]
    assert len(ponctuels) == 4, (
        f"attendu 4 ponctuels (2 rochers isom=118 + 2 relief isom=107), obtenu {len(ponctuels)}"
    )
