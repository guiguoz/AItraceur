"""Tests API v2 — pont v1 : GET /api/v2/maps/{map_id}/v1-inputs (étape 2.8)."""

import json
from io import BytesIO

import pytest
from pyproj import Transformer
from shapely.geometry import Point, Polygon

from aitraceur.mapmodel.package import load_map_package
from aitraceur.symbols.roles import Passability, SymbolSemantics
from api.v2.v1_bridge import build_v1_inputs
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


async def _inputs(client, data: bytes, mode: str) -> dict:
    map_id = await _upload(client, data)
    r = await client.get(f"/api/v2/maps/{map_id}/v1-inputs?mode={mode}")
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
@pytest.mark.parametrize("standard", ["ISSPROM2019", "ISSOM2007"])
async def test_v1inputs_what_is_forbidden(client, tmp_path, monkeypatch, standard):
    """Olives et zone fermée interdites ; parcs et rues non ; bâtiments à part."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    body = await _inputs(client, _village_geo(standard), "sprint")
    zones = body["forbidden_zones_polygons"]
    for name, xy in {"OLIVE_NO": (5, 140), "OLIVE_NE": (190, 140), "FERME": (7, 75)}.items():
        assert _zone_at(zones, *xy), f"{name} devrait être interdite"
    for name, xy in {"PARC_O": (45, 20), "PARC_E": (120, 20), "RUE_EO": (60, 75), "RUE_NS": (100, 130)}.items():
        assert not _zone_at(zones, *xy), f"{name} ne devrait pas être interdite"
    assert len(body["building_polygons"]) == 2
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
    body = await _inputs(client, _village_geo(standard), "sprint")
    assert _sites(body, 521) == {
        (130, 90), (170, 90),
        (92, 100), (108, 100), (108, 112), (92, 112), (100, 106),
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("standard", ["ISSPROM2019", "ISSOM2007"])
async def test_v1inputs_no_candidate_inside_blocked_area(client, tmp_path, monkeypatch, standard):
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    body = await _inputs(client, _village_geo(standard), "sprint")
    olives = [Polygon([(0, 90), (90, 90), (90, 150), (0, 150)]),
              Polygon([(110, 90), (200, 90), (200, 150), (110, 150)])]
    for xy in _sites(body):
        assert not any(o.buffer(-0.02).contains(Point(xy)) for o in olives), xy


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
    body = await _inputs(client, _bois_geo(), "forest")
    assert _sites(body, 401) == {(300, 200)}
    assert _sites(body, 118) == {(150, 300), (350, 260)}, "rochers"
    assert _sites(body, 107) == {(540, 300)}, "butte"
    assert _sites(body, 109) == {(60, 100)}, "dépression"
    # Restent les quatre bouts de chemin : rien au centre de FORET, LENT, MARCHE, CLAIRIERE, LAC.
    assert _sites(body, 405) == {(0, 200), (600, 200), (300, 0), (300, 400)}
    assert len(body["candidate_points"]) == 9


@pytest.mark.asyncio
async def test_v1inputs_bois_t_junction(client, tmp_path, monkeypatch):
    """CHEMIN_T se termine au milieu de CHEMIN_EO, en (100, 200)."""
    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    map_id = await _upload(client, _bois_t_geo())
    url = f"/api/v2/maps/{map_id}"

    # Deux symboles ne suffisent pas à reconnaître la norme : le traceur doit la choisir.
    r = await client.get(f"{url}/v1-inputs?mode=forest")
    assert r.status_code == 422
    assert "Lecture de la carte" in r.json()["detail"]

    await client.put(f"{url}/standard", json={"standard": "ISOM2017_2"})
    body = (await client.get(f"{url}/v1-inputs?mode=forest")).json()
    assert _sites(body, 401) == {(100, 200)}


@pytest.mark.asyncio
async def test_v1inputs_bois_line_features(client, tmp_path, monkeypatch):
    """Les deux chemins (505) arrivent au moteur v1 comme des chemins, pas des routes, et
    l'extracteur de segments du moteur les accepte."""
    from src.services.ocad.geojson_extractor import extract_line_segments

    monkeypatch.setenv("AITRACEUR_DATA_DIR", str(tmp_path))
    body = await _inputs(client, _bois_geo(), "forest")
    assert [f["properties"]["sym"] for f in body["line_features"]] == [505, 505]
    segments = extract_line_segments(body["line_features"])
    assert [s["isom_code"] for s in segments] == [505, 505]


# ---------------------------------------------------------------------------
# Géométrie du pont, sur des cartes construites dans le test
# ---------------------------------------------------------------------------

_PATH = {"family": "chemin", "line": "L1", "site": "jonction", "label_fr": "chemin"}


def _run(objects: list[tuple], semantics: dict[int, SymbolSemantics], mode="forest") -> dict:
    """objects : (symbole, type, coordonnées locales)."""
    from tests.aitraceur.fixtures.maps import _make_package, _make_sym
    kinds = {s: k for s, k, _ in objects}
    pkg = _make_package(
        standard="ISOM2017_2", scale=10000,
        symbols=[_make_sym(s, k, "essai") for s, k in kinds.items()],
        objects=[{"oi": i, "s": s, "k": k, "c": c} for i, (s, k, c) in enumerate(objects)],
    )
    return build_v1_inputs(load_map_package(_georeferenced(pkg)), semantics, mode)


def _path_semantics(**changes) -> SymbolSemantics:
    from aitraceur.symbols.roles import LineClass
    return SymbolSemantics(**{**_PATH, "line": LineClass.L1, **changes})


def test_two_pieces_end_to_end_are_not_a_junction():
    """Un chemin dessiné en deux morceaux n'a ni jonction ni bout libre à la couture."""
    out = _run([(505000, "L", [[0, 0], [50, 0]]), (505000, "L", [[50, 0], [100, 0]])],
               {505000: _path_semantics()})
    assert _sites(out) == {(0, 0), (100, 0)}


def test_path_drawn_slightly_short_still_joins():
    """Un bout de chemin arrêté à 0,5 m du chemin voisin forme une jonction."""
    out = _run([(505000, "L", [[0, 0], [100, 0]]), (505000, "L", [[50, 40], [50, 0.5]])],
               {505000: _path_semantics()})
    assert _sites(out, 401) == {(50, 0)}
    assert (50, 0.5) not in _sites(out, 405)


def test_path_bend_kept_once_and_gentle_curve_ignored():
    """Virage à angle droit dessiné en trois sommets → un seul coude ; 30° → aucun."""
    sharp = [[0, 0], [48, 0], [50, 1], [51, 3], [51, 50]]
    gentle = [[200, 0], [250, 0], [293.3, 25]]
    out = _run([(505000, "L", sharp), (505000, "L", gentle)], {505000: _path_semantics()})
    bends = _sites(out, 404)
    assert len(bends) == 1
    assert bends <= {(48, 0), (50, 1), (51, 3)}


@pytest.mark.parametrize("mode, size, kept", [
    ("sprint", 9, True), ("sprint", 12, False), ("forest", 28, True), ("forest", 32, False),
])
def test_small_surface_limit(mode, size, kept):
    sem = SymbolSemantics(family="eau", site="petite_surface", label_fr="marais")
    out = _run([(308000, "A", [[[0, 0], [size, 0], [size, 5], [0, 5], [0, 0]]])], {308000: sem}, mode)
    assert bool(out["candidate_points"]) is kept


def test_hole_in_forbidden_zone_stays_allowed():
    """Une cour publique enclavée dans une propriété privée ne devient pas interdite."""
    outer = [[0, 0], [100, 0], [100, 100], [0, 100], [0, 0]]
    hole = [[40, 40], [60, 40], [60, 60], [40, 60], [40, 40]]
    sem = SymbolSemantics(family="interdit", passability=Passability.FORBIDDEN)
    out = _run([(520000, "A", [outer, hole])], {520000: sem})
    zones = out["forbidden_zones_polygons"]
    assert not _zone_at(zones, 55, 55)
    for xy in ((10, 10), (45, 10), (90, 50), (55, 90)):
        assert _zone_at(zones, *xy)
    area = sum(Polygon([_local(*p) for p in ring]).area for ring in zones)
    assert area == pytest.approx(100 * 100 - 20 * 20, abs=1)


def test_result_does_not_depend_on_object_order():
    objects = [
        (505000, "L", [[0, 0], [100, 0]]), (505000, "L", [[50, -50], [50, 50]]),
        (505000, "L", [[20, 0], [20, 4]]), (505000, "L", [[80, 0], [80, 30]]),
    ]
    runs = [_run(o, {505000: _path_semantics()}) for o in (objects, objects[::-1])]
    assert _sites(runs[0]) == _sites(runs[1])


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
    kind, coords = ("A", [[[150, 20], [170, 20], [170, 40], [150, 40], [150, 20]]]) if forbidden \
        else ("L", [[150, 20], [170, 40]])
    pkg["symbols"].append({**pkg["symbols"][0], "sym_num": 850000, "code": "850.0", "major": 850,
                           "minor": 0, "name": name, "kinds": [kind], "n_objects": 1})
    pkg["objects"].append({"i": 999, "oi": 999, "s": 850000, "k": kind,
                           "c": _shift_coords(coords, _L93_X0, _L93_Y0)})
    body = await _inputs(client, json.dumps(pkg).encode(), "sprint")
    assert _zone_at(body["forbidden_zones_polygons"], 160, 25) is forbidden
    assert not _sites(body) & {(150, 20), (170, 40)}, "ni coin ni bout de chemin non confirmé"
