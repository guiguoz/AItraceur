"""Altitudes et montées (phase 10 §1 et §2, avancés en phase 6)."""

import math

import numpy as np
import pytest
import shapely
from pyproj import Transformer

from aitraceur.relief.dtm import (
    EPSG,
    RES_M,
    TILE_CELLS,
    TILE_M,
    load_dtm,
    tile_path,
    tiles_covering,
)
from aitraceur.relief.placement import placement_ratio, usable_dtm
from aitraceur.relief.slope import climb_m, effort_m, total_rise
from aitraceur.routes.context import build_context
from aitraceur.routes.leg import analyze_leg
from aitraceur.sites.extract import extract_sites
from aitraceur.terrain.reach import compute_reachability
from tests.aitraceur.fixtures.maps import croix, place
from tests.aitraceur.fixtures.world import world_of

E0, N0 = 455, 6903          # km, près de Caen


def write_tiles(folder, height, tiles=((E0, N0),)):
    """Dalles d'altitude `height(x, y)`, en mètres Lambert-93."""
    at = (np.arange(TILE_CELLS) + 0.5) * RES_M
    for e, n in tiles:
        x, y = np.meshgrid(e * TILE_M + at, (n + 1) * TILE_M - at)
        z = np.broadcast_to(height(x, y), x.shape)
        np.save(tile_path(folder, (e, n)), z.astype(np.float32))


def square(x0=0, y0=0, x1=1000, y1=1000):
    return shapely.box(E0 * 1000 + x0, N0 * 1000 + y0, E0 * 1000 + x1, N0 * 1000 + y1)


def line(*points):
    return np.array([[E0 * 1000 + x, N0 * 1000 + y] for x, y in points], dtype=float)


@pytest.fixture
def slope(tmp_path):
    """Pente régulière de 10 % vers l'est."""
    write_tiles(tmp_path, lambda x, y: 50 + 0.1 * (x - E0 * 1000))
    return load_dtm(tmp_path, square(), EPSG)


# --- Dalles ---

def test_tiles_of_a_map():
    assert tiles_covering(square(), EPSG) == [(E0, N0)]
    assert tiles_covering(square(-10, 0, 1000, 1010), EPSG) == [(E0 - 1, N0), (E0 - 1, N0 + 1), (E0, N0), (E0, N0 + 1)]
    ell = shapely.union(square(0, 0, 2000, 10), square(0, 0, 10, 2000))
    assert (E0 + 1, N0 + 1) not in tiles_covering(ell, EPSG)      # rien de dessiné dans cette dalle


def test_no_tile_outside_france():
    assert tiles_covering(shapely.box(598106, 6436550, 601949, 6441004), 3301) == []      # Estonie


def test_heights_follow_the_map(slope):
    assert slope.coverage == 1
    z = slope.heights(line((100, 900), (500, 20)))
    assert z == pytest.approx([60, 100], abs=0.01)


def test_map_in_another_projection(tmp_path):
    """Carte en UTM 30 : le nord y est tourné de plus d'un degré par rapport au Lambert-93."""
    write_tiles(tmp_path, lambda x, y: 0.1 * (x - E0 * 1000))
    to_utm = Transformer.from_crs(EPSG, 32630, always_xy=True)
    zone = shapely.transform(square(100, 100, 900, 900), lambda xy: np.column_stack(to_utm.transform(*xy.T)))
    dtm = load_dtm(tmp_path, zone, 32630)
    points = np.column_stack(to_utm.transform(*line((200, 200), (200, 800), (700, 500)).T))
    assert dtm.heights(points) == pytest.approx([20, 20, 70], abs=0.05)


def test_missing_relief(tmp_path):
    assert load_dtm(tmp_path, square(), EPSG) is None
    write_tiles(tmp_path, lambda x, y: np.where(x < E0 * 1000 + 500, 10.0, np.nan))
    dtm = load_dtm(tmp_path, square(), EPSG)
    assert dtm.coverage == pytest.approx(0.5, abs=0.05)
    assert climb_m(line((100, 100), (400, 100)), dtm) == 0
    assert climb_m(line((100, 100), (900, 100)), dtm) is None


# --- Carte à sa place ---

def rings(cx, cy, n=10):
    """Courbes de niveau d'une colline ronde."""
    a = np.linspace(0, 2 * math.pi, 60)
    return [np.column_stack([cx + r * np.cos(a), cy + r * np.sin(a)]) for r in np.linspace(60, 250, n)]


def test_contours_tell_if_the_map_is_in_place(tmp_path):
    cx, cy = E0 * 1000 + 500, N0 * 1000 + 500
    write_tiles(tmp_path, lambda x, y: 200 - 0.2 * np.hypot(x - cx, y - cy))
    dtm = load_dtm(tmp_path, square(), EPSG)
    assert placement_ratio(dtm, rings(cx, cy)) < 0.1
    assert placement_ratio(dtm, rings(cx + 20, cy)) < 0.5
    assert placement_ratio(dtm, rings(cx + 200, cy)) > 0.8
    assert placement_ratio(dtm, rings(cx, cy, n=5)) is None       # trop peu de courbes
    assert usable_dtm(tmp_path, square(), EPSG, rings(cx, cy))[0] is not None
    assert usable_dtm(tmp_path, square(), EPSG, rings(cx + 200, cy)) == (None, True)
    assert usable_dtm(tmp_path / "vide", square(), EPSG, rings(cx, cy)) == (None, False)


# --- Montées ---

def test_climb_depends_on_the_direction(slope):
    up, down = line((100, 500), (700, 500)), line((700, 500), (100, 500))
    assert climb_m(up, slope) == pytest.approx(60, abs=1.5)
    assert climb_m(down, slope) == 0


def test_climb_follows_the_route_not_the_straight_line(tmp_path):
    """Une butte de 30 m entre deux points de même altitude."""
    cx, cy = E0 * 1000 + 500, N0 * 1000 + 500
    write_tiles(tmp_path, lambda x, y: 100 + 30 * np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * 80**2)))
    dtm = load_dtm(tmp_path, square(), EPSG)
    over = climb_m(line((100, 500), (900, 500)), dtm)
    around = climb_m(line((100, 500), (100, 100), (900, 100), (900, 500)), dtm)
    assert over == pytest.approx(30, abs=1)
    assert around < 1


def test_noise_is_not_climbing(tmp_path):
    """Terrain plat relevé au décimètre près : pas de dizaines de mètres inventées."""
    noise = np.random.default_rng(0).normal(0, 0.15, (TILE_CELLS, TILE_CELLS))
    write_tiles(tmp_path, lambda x, y: 100 + noise)
    assert climb_m(line((50, 500), (950, 520)), load_dtm(tmp_path, square(), EPSG)) == 0


@pytest.mark.parametrize("z, expected", [
    ([0, 5, 10], 10), ([10, 5, 0], 0), ([0, 5, 4.5, 8], 8), ([0, 5, 2, 8], 11), ([0, 0.6, 0, 0.6], 0),
    ([3, 0, 4, 1], 4), ([7], 0),
])
def test_total_rise(z, expected):
    assert total_rise(np.array(z, dtype=float), 1.0) == pytest.approx(expected)


def test_effort():
    """100 m de montée comptent pour 1 km de plat (Guide des circuits de couleur, p. 4)."""
    assert effort_m(4000, 100) == 5000


# --- Jambe ---

def shifted(pkg):
    """La carte d'essai, posée sur la dalle."""
    for obj in pkg["objects"]:
        obj["c"] = (np.array(obj["c"]) + (E0 * 1000 + 100, N0 * 1000 + 100)).tolist() if obj["k"] == "L" else [
            [[x + E0 * 1000 + 100, y + N0 * 1000 + 100] for x, y in ring] for ring in obj["c"]
        ]
    pkg["bbox"] = [v + d for v, d in zip(pkg["bbox"], (E0 * 1000 + 100, N0 * 1000 + 100) * 2)]
    return pkg


def test_the_flat_way_wins(tmp_path):
    """Bâtiment entre deux points : les deux contours se valent, sauf si l'un passe par une butte."""
    w = world_of(shifted(place((50, 10, 70, 70))), "ISSPROM2019")
    sites = extract_sites(w.pkg, w.reading, w.terrain, compute_reachability(w.terrain))
    a, b = (tuple(p) for p in line((140, 140), (180, 140)))
    south = N0 * 1000 + 100
    write_tiles(tmp_path, lambda x, y: 20 * np.exp(-((y - south) / 12) ** 2))
    dtm = load_dtm(tmp_path, w.terrain.mapped_geom, EPSG)
    flat = analyze_leg(a, b, build_context(w.pkg, w.reading, w.terrain, sites))
    hilly = analyze_leg(a, b, build_context(w.pkg, w.reading, w.terrain, sites, dtm=dtm))
    assert flat.routes[0].climb_m is None and flat.n_choices == 2
    assert hilly.n_choices == 1 and hilly.climb_gap_m == 0             # le détour par la butte n'est pas un choix
    best, other = hilly.routes[:2]
    assert best.climb_m < 1 and other.climb_m > 5
    assert max(best.xy[:, 1]) > south + 70 > max(other.xy[:, 1])
    assert other.time_s == pytest.approx(other.flat_time_s + 2.4 * other.climb_m)
    assert math.isclose(hilly.spread, other.time_s / best.time_s - 1)


def test_staying_level_or_climbing_to_the_path(tmp_path):
    """« Est ce que je continue à flanc ou dois je remonter sur le chemin » (traceur, 28 décembre 2026) : un chemin, plus haut,
    et la forêt à niveau se valent ; la montée d'écart est mesurée."""
    pkg = shifted(croix())                                              # un chemin d'est en ouest, à 200 m du bas
    x0, y0 = E0 * 1000 + 100, N0 * 1000 + 100
    w = world_of(pkg, "ISOM2017_2")
    write_tiles(tmp_path, lambda x, y: 0.06 * np.clip(y - y0 - 80, 0, 120))
    dtm = load_dtm(tmp_path, w.terrain.mapped_geom, EPSG)
    facts = analyze_leg((x0 + 10, y0 + 80), (x0 + 390, y0 + 80), build_context(w.pkg, w.reading, w.terrain, [], dtm=dtm))
    assert facts.n_choices >= 2 and facts.climb_gap_m == pytest.approx(7.2, abs=0.8)
