"""Tests API v2 — pont v1 : GET /api/v2/maps/{map_id}/v1-inputs (étape 2.8)."""

import json
import math
from io import BytesIO

import pytest
from pyproj import Transformer
from shapely.geometry import Point, Polygon

from tests.aitraceur.fixtures.maps import bois, bois_t, village
from tests.aitraceur.test_layers import add_object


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


def _georeferenced(pkg: dict) -> bytes:
    """Pose une carte synthétique en Lambert-93 (EPSG:2154)."""
    pkg = dict(pkg)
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


def _village_geo(standard: str = "ISSPROM2019") -> bytes:
    return _georeferenced(village(standard))


def _bois_t_geo() -> bytes:
    """CHEMIN_EO + CHEMIN_T (jonction en T)."""
    return _georeferenced(bois_t())


def _bois_geo() -> bytes:
    return _georeferenced(bois())


_TO_L93 = Transformer.from_crs("EPSG:4326", "EPSG:2154", always_xy=True)


def _local(lng: float, lat: float) -> tuple[float, float]:
    """WGS84 → mètres de la carte synthétique, au centimètre."""
    x, y = _TO_L93.transform(lng, lat)
    return round(x - _L93_X0, 2) + 0.0, round(y - _L93_Y0, 2) + 0.0


def _sites(body: dict, isom: int | None = None) -> set[tuple[float, float]]:
    """Positions des candidats en mètres, éventuellement pour un seul code v1."""
    return {
        _local(c["x"], c["y"]) for c in body["candidate_points"]
        if isom is None or c["isom"] == isom
    }


def _zone_at(rings: list, x: float, y: float) -> bool:
    return any(Polygon([_local(*p) for p in ring]).contains(Point(x, y)) for ring in rings)


async def _inputs(client, data: bytes) -> dict:
    map_id = await _upload(client, data)
    r = await client.get(f"/api/v2/maps/{map_id}/v1-inputs")
    assert r.status_code == 200, r.text
    return r.json()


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
    zones = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()["forbidden_zones_polygons"]
    assert _zone_at(zones, 5, 140) and _zone_at(zones, 190, 140)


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
@pytest.mark.parametrize("standard", ["ISSPROM2019", "ISSOM2007"])
async def test_v1inputs_what_is_forbidden(client, tmp_path, monkeypatch, standard):
    """Olives, zone fermée, murs et enclos sans accès interdits ; parcs et rues non ;
    bâtiments à part."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    body = await _inputs(client, _village_geo(standard))
    zones = body["forbidden_zones_polygons"]
    for name, xy in {"OLIVE_NO": (5, 140), "OLIVE_NE": (190, 140), "FERME": (7, 75),
                     "ENCLOS": (160, 30), "MUR_3": (90, 30)}.items():
        assert _zone_at(zones, *xy), f"{name} devrait être interdite"
    for name, xy in {"PARC_O": (45, 20), "PARC_E": (120, 20), "RUE_EO": (60, 75), "RUE_NS": (100, 130),
                     "brèche du mur": (45, 60)}.items():
        assert not _zone_at(zones, *xy), f"{name} ne devrait pas être interdite"
    assert len(body["building_polygons"]) == 3   # B1, B2, et le pilier de l'auvent
    assert _zone_at(body["building_polygons"], 45, 120)
    assert _zone_at(body["building_polygons"], 150, 110)


# ---------------------------------------------------------------------------
# Village — coins de bâtiment
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("standard", ["ISSPROM2019", "ISSOM2007"])
async def test_v1inputs_building_corners(client, tmp_path, monkeypatch, standard):
    """B1 (au fond d'un jardin privé) : aucun coin. B2 (sur rue) : ses coins sud.
    AUVENT (franchissable) : ses quatre coins, et son pilier (définitions de postes 2024, 5.11)."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    body = await _inputs(client, _village_geo(standard))
    corners = _sites(body, 521)
    expected = [(130, 90), (170, 90), (92, 100), (108, 100), (108, 112), (92, 112), (100, 106)]
    assert len(corners) == len(expected)
    for xy in expected:   # la place du coureur, au pied du coin
        assert min(math.dist(xy, c) for c in corners) <= 1.5, xy


@pytest.mark.asyncio
@pytest.mark.parametrize("standard", ["ISSPROM2019", "ISSOM2007"])
async def test_v1inputs_no_candidate_inside_blocked_area(client, tmp_path, monkeypatch, standard):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    body = await _inputs(client, _village_geo(standard))
    olives = [Polygon([(0, 90), (90, 90), (90, 150), (0, 150)]),
              Polygon([(110, 90), (200, 90), (200, 150), (110, 150)])]
    for xy in _sites(body):
        assert not any(o.contains(Point(xy)) for o in olives), xy


@pytest.mark.asyncio
async def test_v1inputs_no_candidate_out_of_reach(client, tmp_path, monkeypatch):
    """La fontaine derrière la clôture n'est pas proposée ; celle du parc, si."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    body = await _inputs(client, _village_geo())
    yard = Polygon([(140, 15), (180, 15), (180, 45), (140, 45)])
    assert not any(yard.contains(Point(xy)) for xy in _sites(body))
    assert (40, 30) in _sites(body, 209)


@pytest.mark.asyncio
async def test_v1inputs_outside_the_map_is_forbidden(client, tmp_path, monkeypatch):
    """Sans quoi le moteur v1 pose des postes dans la marge blanche (Ste Anne II, étape 3.10)."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    zones = (await _inputs(client, _village_geo()))["forbidden_zones_polygons"]
    for xy in [(-30, 75), (230, 75), (95, -40), (95, 380), (-250, -250)]:
        assert _zone_at(zones, *xy), f"{xy} est hors de la carte"
    for xy in [(100, 5), (100, 145), (100, 75)]:
        assert not _zone_at(zones, *xy), f"{xy} est sur la carte"


@pytest.mark.asyncio
async def test_v1inputs_candidates_are_outside_every_zone(client, tmp_path, monkeypatch):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    body = await _inputs(client, _village_geo())
    for xy in _sites(body):
        assert not _zone_at(body["forbidden_zones_polygons"] + body["building_polygons"], *xy), xy


# ---------------------------------------------------------------------------
# Village — mêmes candidats dans les deux normes
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_same_candidates_both_norms(client, tmp_path, monkeypatch):
    """Mêmes positions (0,01 m), codes et rôles, sur deux cartes réellement distinctes."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    ids = [await _upload(client, _village_geo(s)) for s in ("ISSPROM2019", "ISSOM2007")]
    assert ids[0] != ids[1], "les deux cartes d'essai ne doivent pas se recouvrir"
    found = []
    for map_id in ids:
        body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
        found.append(sorted(
            (*_local(c["x"], c["y"]), c["isom"], c["role"]) for c in body["candidate_points"]
        ))
    assert found[0] == found[1]
    assert len(found[0]) >= 5


# ---------------------------------------------------------------------------
# Bois
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_v1inputs_bois_sites(client, tmp_path, monkeypatch):
    """Croisement sans sommet commun → une jonction, au bon endroit ; quatre éléments
    ponctuels ; aucun centre de grande surface."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    body = await _inputs(client, _bois_geo())
    assert _sites(body, 401) == {(300, 200)}
    assert _sites(body, 118) == {(150, 300), (350, 260)}, "rochers"
    assert _sites(body, 107) == {(540, 300)}, "butte"
    assert _sites(body, 109) == {(60, 100)}, "dépression"
    # Les bouts de chemin sont au bord de la carte : refusés. Rien au centre des surfaces.
    assert _sites(body, 405) == set()
    assert _sites(body) & {(300, 50), (150, 300), (450, 300), (490, 100)} == {(150, 300)}


@pytest.mark.asyncio
async def test_v1inputs_without_reentrants(client, tmp_path, monkeypatch):
    """Le moteur v1 ne trie pas les emplacements par niveau : un débutant recevrait un rentrant."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    pkg = add_object(bois(), 101000, "L", "Courbe de niveau", [[310, 310], [350, 370], [390, 310]])
    add_object(pkg, 101001, "P", "Tiret de pente", [350, 368])["objects"][-1]["a"] = 180.0
    map_id = await _upload(client, _georeferenced(pkg))
    sites = (await client.get(f"/api/v2/maps/{map_id}/sites")).json()
    assert '"rentrant"' in json.dumps(sites)
    body = (await client.get(f"/api/v2/maps/{map_id}/v1-inputs")).json()
    assert "rentrant" not in {c["role"] for c in body["candidate_points"]}


@pytest.mark.asyncio
async def test_v1inputs_bois_t_junction(client, tmp_path, monkeypatch):
    """CHEMIN_T se termine au milieu de CHEMIN_EO, en (100, 200)."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _bois_t_geo())
    url = f"/api/v2/maps/{map_id}"

    # Deux symboles ne suffisent pas à reconnaître la norme : le traceur doit la choisir.
    r = await client.get(f"{url}/v1-inputs")
    assert r.status_code == 422
    assert "Lecture de la carte" in r.json()["detail"]

    await client.put(f"{url}/standard", json={"standard": "ISOM2017_2"})
    body = (await client.get(f"{url}/v1-inputs")).json()
    assert _sites(body, 401) == {(100, 200)}


@pytest.mark.asyncio
async def test_v1inputs_bois_line_features(client, tmp_path, monkeypatch):
    """Les deux chemins (505) arrivent au moteur v1 comme des chemins, pas des routes, et
    l'extracteur de segments du moteur les accepte."""
    from src.services.ocad.geojson_extractor import extract_line_segments

    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    body = await _inputs(client, _bois_geo())
    assert [f["properties"]["sym"] for f in body["line_features"]] == [505, 505]
    segments = extract_line_segments(body["line_features"])
    assert [s["isom_code"] for s in segments] == [505, 505]


# ---------------------------------------------------------------------------
# Détails de la traduction
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_hole_in_forbidden_zone_stays_allowed(client, tmp_path, monkeypatch):
    """Une cour publique dans une propriété privée, reliée par un passage, reste permise.

    Le moteur v1 ne connaît que des contours pleins : la zone est découpée autour du trou."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    pkg = json.loads(_village_geo())
    outer = [[10, 5], [80, 5], [80, 55], [10, 55], [10, 5]]
    hole = [[30, 20], [50, 20], [50, 40], [30, 40], [30, 20]]
    pkg["objects"].append({"i": 99, "oi": 99, "s": 520000, "k": "A",
                           "c": _shift_coords([outer, hole], _L93_X0, _L93_Y0)})
    body = await _inputs(client, json.dumps(pkg).encode())
    zones = [Polygon([_local(*p) for p in ring]) for ring in body["forbidden_zones_polygons"]]
    around = [z for z in zones if z.within(Polygon(outer).buffer(0.1)) and not z.within(Polygon(hole).buffer(1))]
    assert sum(z.area for z in around) == pytest.approx(70 * 50 - 20 * 20, abs=1)


def test_every_path_of_every_standard_has_a_v1_code():
    """Un chemin sans traduction disparaîtrait en silence du modèle de lignes."""
    from aitraceur.symbols.classify import _load_semantics
    from api.v2.v1_bridge import _LINE_CODE_BY_LABEL
    for standard in ("ISOM2017_2", "ISSPROM2019", "ISOM2000", "ISSOM2007"):
        for key, sem in _load_semantics(standard).items():
            if key.endswith("/L") and sem.get("family") == "chemin" and sem.get("line"):
                assert ("chemin", sem["label_fr"]) in _LINE_CODE_BY_LABEL, (standard, key)


@pytest.mark.asyncio
@pytest.mark.parametrize("name, forbidden", [
    ("Propriété privée", True),   # prudence : interdit sans attendre
    ("Sentier du club", False),   # attend la confirmation du traceur
])
async def test_symbol_known_only_by_name(client, tmp_path, monkeypatch, name, forbidden):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    pkg = json.loads(_village_geo())
    kind, coords = ("A", [[[115, 5], [130, 5], [130, 25], [115, 25], [115, 5]]]) if forbidden \
        else ("L", [[115, 5], [130, 25]])
    pkg["symbols"].append({**pkg["symbols"][0], "sym_num": 850000, "code": "850.0", "major": 850,
                           "minor": 0, "name": name, "kinds": [kind], "n_objects": 1})
    pkg["objects"].append({"i": 999, "oi": 999, "s": 850000, "k": kind,
                           "c": _shift_coords(coords, _L93_X0, _L93_Y0)})
    body = await _inputs(client, json.dumps(pkg).encode())
    assert _zone_at(body["forbidden_zones_polygons"], 122, 10) is forbidden
    assert not _sites(body) & {(115, 5), (130, 25)}, "ni coin ni bout de chemin non confirmé"
