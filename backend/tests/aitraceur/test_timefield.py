"""Champ de temps et tracé (étape 5.2)."""

import math

import numpy as np
import pytest

from aitraceur.routes.tighten import leg_times, tighten
from aitraceur.routes.timefield import time_field, trace
from tests.aitraceur.fixtures.maps import bois, croix, place, village
from tests.aitraceur.fixtures.world import world_of

ON_PATH = 0.24 / 1.10


def route(world, a, b):
    raw = time_field(world.cost, world.grid, a).route_to(b, world.cost)
    return None if raw is None else tighten(raw, world.cost, world.grid)


def distance_to(r, xy):
    """Distance d'un point au tracé, segments compris."""
    a, b = r.xy[:-1], r.xy[1:]
    d = b - a
    t = np.clip(((np.asarray(xy) - a) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0, 1)
    return float(np.hypot(*(a + d * t[:, None] - xy).T).min())


@pytest.fixture(scope="module")
def cross():
    return world_of(croix(), "ISOM2017_2")


@pytest.fixture(scope="module")
def forest():
    return world_of(bois())


def test_follows_the_paths_through_the_crossing(cross):
    r = route(cross, (100, 200), (300, 100))
    assert r.length_m == pytest.approx(300, rel=0.05)
    assert r.time_s == pytest.approx(300 * ON_PATH, rel=0.05)
    assert distance_to(r, (300, 200)) < 4


@pytest.mark.parametrize("scale", [4000, 7500, 10000, 15000])
def test_time_does_not_depend_on_the_scale_of_the_map(scale):
    """Même terrain, même distance réelle : même temps, quelle que soit l'échelle imprimée."""
    pkg = croix()
    pkg["georef"] = pkg["georef"] | {"scale": scale}
    r = route(world_of(pkg, standard="ISOM2017_2"), (50, 200), (300, 350))
    assert r.length_m == pytest.approx(400, rel=0.02)
    assert r.time_s == pytest.approx(400 * 0.24 / 1.10, rel=0.03)


def test_straight_along_a_path(forest):
    r = route(forest, (100, 200), (500, 200))
    assert (r.length_m, r.time_s) == (pytest.approx(400, rel=0.02), pytest.approx(400 * ON_PATH, rel=0.03))


def test_goes_around_the_lake(forest):
    r = route(forest, (400, 100), (580, 100))
    assert r.length_m == pytest.approx(2 * math.hypot(20, 60) + 140, rel=0.03)


def test_passes_through_the_gap():
    town = world_of(village(gap_m=1.5))
    assert distance_to(route(town, (100, 75), (40, 30)), (45, 60)) < 1.5


@pytest.mark.parametrize("gap_m, dest", [(0, (40, 30)), (1.5, (160, 20))])
def test_no_route_through_a_wall(gap_m, dest):
    town = world_of(village(gap_m=gap_m))
    assert route(town, (100, 75), dest) is None


def test_start_must_be_passable(forest):
    with pytest.raises(ValueError, match="non franchissable"):
        time_field(forest.cost, forest.grid, (490, 100))


def test_window(forest):
    whole = time_field(forest.cost, forest.grid, (100, 200))
    near = time_field(forest.cost, forest.grid, (100, 200), radius_m=100)
    assert near.at((180, 200)) == pytest.approx(whole.at((180, 200)))
    assert math.isinf(near.at((210, 200))) and math.isfinite(whole.at((210, 200)))
    # La fenêtre décale les indices, pas les coordonnées.
    a, b = (f.route_to((30, 250), forest.cost) for f in (whole, near))
    assert np.allclose(a.xy, b.xy) and tuple(a.xy[0]) == forest.grid.center_of(*forest.grid.cell_of(100, 200))


def test_trace_gives_the_time_of_the_field(cross, forest):
    """Le tracé relu depuis un champ rangé sur disque vaut le temps que le champ annonce."""
    for world, a, b in ((cross, (120, 330), (480, 90)), (forest, (30, 30), (580, 380))):
        f = time_field(world.cost, world.grid, a)
        r = trace(f.t_s, world.cost, world.grid, f.window, b)
        steps = np.hypot(*np.diff(r.xy, axis=0).T)
        costs = np.array([world.cost[world.grid.cell_of(*p)] for p in r.xy])
        assert r.time_s == pytest.approx(((costs[1:] + costs[:-1]) / 2 * steps).sum(), rel=1e-3)
        assert steps.max() < 1.5 * world.grid.res_m


def test_tighten_removes_the_staircase():
    """Sur une place vide, l'itinéraire est la ligne droite, dans toutes les directions."""
    world = world_of(place(), "ISSPROM2019")
    for angle in range(0, 90, 11):
        a = (10, 10)
        b = (10 + 60 * math.cos(math.radians(angle)), 10 + 60 * math.sin(math.radians(angle)))
        r = route(world, a, b)
        assert r.length_m == pytest.approx(math.dist(r.xy[0], r.xy[-1]), rel=1e-3)
        assert r.time_s == pytest.approx(60 * ON_PATH, rel=0.02)


def test_tighten_never_cuts_a_corner():
    world = world_of(place((40, 25, 80, 55)), "ISSPROM2019")
    r = route(world, (10, 40), (110, 40))
    assert np.isfinite(leg_times(r.xy, world.cost, world.grid)).all()
    assert r.length_m == pytest.approx(2 * math.hypot(30, 15) + 40, rel=0.03)


def test_routes_stay_out_of_buildings_in_a_dense_town():
    """Trente bâtiments au hasard : aucun raccourci à travers un mur, et jamais plus lent que la grille."""
    rng = np.random.default_rng(5)
    corners = rng.uniform((5, 5), (175, 135), size=(30, 2))
    sizes = rng.uniform(4, 25, size=(30, 2))
    world = world_of(place(*(tuple(np.r_[c, c + s]) for c, s in zip(corners, sizes)), width=200, height=160),
                     "ISSPROM2019")
    rows, cols = np.nonzero(np.isfinite(world.cost))
    checked = 0
    for k in rng.integers(len(rows), size=8):
        f = time_field(world.cost, world.grid, world.grid.center_of(rows[k], cols[k]))
        for j in rng.integers(len(rows), size=8):
            raw = f.route_to(world.grid.center_of(rows[j], cols[j]), world.cost)
            if raw is None or raw.length_m < 5:
                continue
            r = tighten(raw, world.cost, world.grid)
            times = leg_times(r.xy, world.cost, world.grid)
            assert np.isfinite(times).all() and times.sum() == pytest.approx(r.time_s)
            assert 0.92 * raw.time_s < r.time_s <= raw.time_s * (1 + 1e-6)
            assert np.allclose(r.xy[[0, -1]], raw.xy[[0, -1]])
            checked += 1
    assert checked > 40


def test_leg_times_do_not_depend_on_the_cuts(cross):
    ends = np.array([(12.3, 45.6), (587.1, 371.9)])
    parts = ends[0] + (ends[1] - ends[0]) * np.linspace(0, 1, 38)[:, None]
    whole, cut = (leg_times(xy, cross.cost, cross.grid).sum() for xy in (ends, parts))
    assert cut == pytest.approx(whole)
