"""Zones du registre v2 dans le moteur v1 : intérieur interdit, bord permis (étape 2.8)."""
import math
import random

import pytest

from src.services.controleur.controleur import _point_in_polygon as controleur_pip
from src.services.generation.genetic_algo import GenerationConfig, GeneticAlgorithm
from src.services.generation.geo_utils import M_PER_DEG_LAT, m_per_deg_lng
from src.services.generation.registry_zones import ZoneIndex, shrink_rings

LNG0, LAT0 = -0.70, 49.27


def lnglat(x, y):
    return [LNG0 + x / m_per_deg_lng(LAT0), LAT0 + y / M_PER_DEG_LAT]


def house(cx, cy, w, h, angle):
    """Maison rectangulaire tournée ; renvoie l'anneau et ses quatre coins, en mètres."""
    c, s = math.cos(angle), math.sin(angle)
    return [(cx + dx * c - dy * s, cy + dx * s + dy * c)
            for dx, dy in ((0, 0), (w, 0), (w, h), (0, h))]


def ring(corners):
    return [lnglat(*p) for p in corners + corners[:1]]


def engine():
    return GeneticAlgorithm(GenerationConfig())


def test_corners_and_walls_allowed_inside_refused():
    rng = random.Random(0)
    ga = engine()
    for _ in range(200):
        corners = house(rng.uniform(0, 500), rng.uniform(0, 500), rng.uniform(6, 30),
                        rng.uniform(6, 30), rng.uniform(0, math.pi))
        zones = shrink_rings([ring(corners)])
        walls = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
                 for a, b in zip(corners, corners[1:] + corners[:1])]
        for xy in corners + walls:
            lng, lat = lnglat(*xy)
            assert not ga._is_in_forbidden_zone(lng, lat, zones)
            assert not any(controleur_pip(lat, lng, z) for z in zones)
        centre = lnglat(sum(p[0] for p in corners) / 4, sum(p[1] for p in corners) / 4)
        assert ga._is_in_forbidden_zone(*centre, zones)


def test_raw_outline_would_refuse_some_corners():
    """Pourquoi le retrait existe : sur le contour brut, des coins comptent comme dedans."""
    rng = random.Random(0)
    ga = engine()
    refused = 0
    for _ in range(200):
        corners = house(rng.uniform(0, 500), rng.uniform(0, 500), 12, 9, rng.uniform(0, math.pi))
        zones = [ring(corners)]
        refused += sum(ga._is_in_forbidden_zone(*lnglat(*xy), zones) for xy in corners)
    assert refused > 0


def test_index_gives_same_answer_as_full_scan():
    rng = random.Random(1)
    ga = engine()
    zones = [ring(house(rng.uniform(0, 800), rng.uniform(0, 800), rng.uniform(5, 120),
                        rng.uniform(5, 60), rng.uniform(0, math.pi))) for _ in range(300)]
    zones[::3] = [{"coordinates": z} for z in zones[::3]]
    zones.append({"x": LNG0 + 0.002, "y": LAT0 + 0.002, "radius": 0.001})
    zones.append({"polygon": "format inconnu"})

    def full_scan(x, y):
        for z in zones:
            r = z if isinstance(z, list) else z.get("coordinates")
            if r and ga._point_in_polygon(x, y, r):
                return True
            if isinstance(z, dict) and "radius" in z and math.hypot(x - z["x"], y - z["y"]) < z["radius"]:
                return True
        return False

    points = [lnglat(rng.uniform(-50, 950), rng.uniform(-50, 950)) for _ in range(3000)]
    answers = [ga._is_in_forbidden_zone(x, y, zones) for x, y in points]
    assert answers == [full_scan(x, y) for x, y in points]
    assert 0 < sum(answers) < len(points)


@pytest.mark.parametrize("zones", [[], [{"radius": 0.1, "x": 0, "y": 0}], [[[0, 0], [0, 0], [0, 0]]]])
def test_index_accepts_degenerate_lists(zones):
    ZoneIndex(zones).near(0, 0)


def test_index_follows_a_new_list():
    ga = engine()
    centre = lnglat(5, 5)
    square = ring([(0, 0), (10, 0), (10, 10), (0, 10)])
    assert ga._is_in_forbidden_zone(*centre, [square])
    assert not ga._is_in_forbidden_zone(*centre, [])


# ── Requête complète : ce que reçoivent le masque raster, le moteur et le contrôleur ──

@pytest.fixture
def spy(monkeypatch):
    """Arrête la génération juste avant le moteur et garde la requête."""
    from src import main

    class Stop(Exception):
        pass

    seen = {}

    def fake_generate(self, request, *a, **k):
        seen["request"] = request
        raise Stop

    monkeypatch.setattr(main.AIGenerator, "generate", fake_generate, raising=False)
    monkeypatch.setattr(main.settings, "AITRACEUR_ONLINE", False)
    seen["Stop"] = Stop
    return seen


def _body(**extra):
    olive = ring([(0, 0), (40, 0), (40, 40), (0, 40)])
    building = ring([(60, 0), (80, 0), (80, 20), (60, 20)])
    (x0, y0), (x1, y1) = lnglat(-20, -20), lnglat(200, 200)
    return {
        "bounding_box": {"min_x": x0, "min_y": y0, "max_x": x1, "max_y": y1},
        "candidate_points": [{"x": lnglat(80, 0)[0], "y": lnglat(80, 0)[1], "isom": 521, "attractiveness": 0.5}],
        "target_controls": 5,
        "forbidden_zones_polygons": [olive],
        "building_polygons": [building],
        "zones_source": "registry",
        **extra,
    }


@pytest.mark.parametrize("impl", ["sprint", "forest"])
def test_engine_receives_zones_and_buildings(spy, impl):
    from src import main

    try:
        if impl == "sprint":
            main._sprint_impl("essai", _body())
        else:
            main._circuit_impl(_body(circuit_type="md", method="genetic"))
    except Exception:
        pass  # l'arrêt volontaire remonte, ou est converti en erreur HTTP par l'appelant
    zones = spy["request"].forbidden_zones
    ga = engine()
    assert len(zones) == 2
    assert ga._is_in_forbidden_zone(*lnglat(20, 20), zones), "intérieur de l'olive"
    assert ga._is_in_forbidden_zone(*lnglat(70, 10), zones), "intérieur du bâtiment"
    for corner in ((60, 0), (80, 0), (80, 20), (60, 20)):
        assert not ga._is_in_forbidden_zone(*lnglat(*corner), zones), corner
