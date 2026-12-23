"""Itinéraires qui se valent (étape 5.3)."""

import math
from dataclasses import replace

import pytest

from aitraceur.routes.alternatives import route_alternatives
from aitraceur.routes.config import FOREST, TOWN
from aitraceur.routes.timefield import time_field
from tests.aitraceur.fixtures.maps import bois, croix, place, village
from tests.aitraceur.fixtures.world import world_of
from tests.aitraceur.test_layers import add_object

PAVED = "ISSPROM2019"


def routes(world, a, b, config):
    fa, fb = (time_field(world.cost, world.grid, p) for p in (a, b))
    return route_alternatives(fa, fb, world.cost, config).routes


def around(height, half_width=20, reach=60):
    """Longueur autour d'un bâtiment centré, en passant à `height` de l'axe."""
    return 2 * math.hypot(reach - half_width, height) + 2 * half_width


def side(r, y):
    """Nord (+) ou sud (−) de y, au milieu de l'itinéraire."""
    return 1 if r.xy[len(r.xy) // 2][1] > y else -1


def test_both_sides_of_a_block():
    world = world_of(place((40, 25, 80, 55)), PAVED)
    north, south = found = routes(world, (0.3, 40), (119.7, 40), TOWN)
    assert {side(r, 40) for r in found} == {1, -1}
    assert south.time_s == pytest.approx(north.time_s, rel=0.03)
    for r in found:
        assert r.length_m == pytest.approx(around(15), rel=0.03)


def test_the_shorter_side_comes_first():
    world = world_of(place((40, 30, 80, 60)), PAVED)       # décalé de 5 m vers le nord
    first, second = routes(world, (0.3, 40), (119.7, 40), TOWN)
    assert (side(first, 45), side(second, 45)) == (-1, 1)
    assert second.length_m - first.length_m == pytest.approx(around(20) - around(10), abs=1.0)


def test_both_shores_of_the_lake():
    first, second = routes(world_of(bois()), (400, 100), (580, 100), FOREST)
    assert side(first, 100) != side(second, 100)
    assert second.time_s == pytest.approx(first.time_s, rel=0.03)


def test_one_route_along_a_path():
    assert len(routes(world_of(bois()), (100, 200), (500, 200), FOREST)) == 1


def test_two_parallel_paths_in_running_forest():
    """La forêt entre deux chemins se court : rien ne les sépare, et ce sont pourtant deux choix."""
    pkg = croix()
    pkg["objects"] = [
        {**o, "s": 405000} if o["s"] == 408000 else o for o in pkg["objects"] if o["c"][0][0] != 300
    ]
    pkg["symbols"] = [{**s, "sym_num": 405000, "code": "405.0", "major": 405} if s["sym_num"] == 408000 else s
                      for s in pkg["symbols"]]
    add_object(pkg, 505000, "L", "Chemin", [[50, 200], [150, 270], [450, 270], [550, 200]])
    add_object(pkg, 505000, "L", "Chemin", [[50, 200], [150, 130], [450, 130], [550, 200]])
    pkg["objects"] = [o for o in pkg["objects"] if o["c"] != [[0, 200], [600, 200]]]
    found = routes(world_of(pkg, "ISOM2017_2"), (50, 200), (550, 200), FOREST)
    assert sorted(side(r, 200) for r in found) == [-1, 1]


def test_early_split_needs_more_than_the_middle():
    """Premier bâtiment contournable des deux côtés, second d'un seul (un mur ferme le nord)."""
    pkg = place((20, 25, 50, 55), (80, 10, 90, 60), width=120, walls=(((85, 58), (85, 80)),))
    world = world_of(pkg, PAVED)
    a, b = (2, 40), (118, 5)
    config = replace(TOWN, same_share=0.85)
    assert len(routes(world, a, b, config)) == 2
    assert len(routes(world, a, b, replace(config, bands=(0.0,)))) == 1


def test_no_route():
    world = world_of(village(gap_m=0))
    assert routes(world, (100, 75), (40, 30), TOWN) == ()


def test_same_point():
    (only,) = routes(world_of(bois()), (100, 200), (100, 200), FOREST)
    assert (only.time_s, only.length_m) == (0, 0)


def test_a_route_may_leave_the_common_window():
    """Le départ est dans un cul-de-sac ouvert vers l'arrière, là où la fenêtre de l'arrivée ne va pas."""
    walls = (((100, 0), (100, 150)), ((70, 40), (100, 40)), ((70, 80), (100, 80)))
    world = world_of(place(width=300, height=200, walls=walls), PAVED)
    a, b = (90, 60), (240, 60)
    fa, fb = (time_field(world.cost, world.grid, p, radius_m=160) for p in (a, b))
    assert world.grid.x0 + fb.window[2] * world.grid.res_m > 75
    found = route_alternatives(fa, fb, world.cost, TOWN).routes
    expected = math.dist(a, (70, 80)) + math.dist((70, 80), (100, 150)) + math.dist((100, 150), b)
    assert found[0].length_m == pytest.approx(expected, rel=0.03)
