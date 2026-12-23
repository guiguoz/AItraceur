"""Du terrain au temps de course (étape 5.1)."""

import math

import numpy as np
import pytest

from aitraceur.routes.config import FOREST, TOWN, corridor_for, route_config
from aitraceur.routes.cost import guided_mask, open_mask
from aitraceur.routes.tighten import leg_times
from tests.aitraceur.fixtures.maps import bois, village
from tests.aitraceur.fixtures.world import world_of
from tests.aitraceur.test_layers import add_object


@pytest.fixture(scope="module")
def forest():
    return world_of(bois())


@pytest.fixture(scope="module")
def town():
    return world_of(village())


def _at(world, layer, xy):
    return layer[world.grid.cell_of(*xy)]


@pytest.mark.parametrize("xy, ratio", [
    ((300, 200), 1.10), ((20, 390), 0.90), ((150, 300), 0.70), ((150, 100), 0.40),
])
def test_cost_per_class(forest, xy, ratio):
    assert _at(forest, forest.cost, xy) == pytest.approx(0.24 / ratio, rel=1e-6)


def test_no_one_runs_in_the_lake(forest):
    assert math.isinf(_at(forest, forest.cost, (490, 100)))
    assert np.isinf(forest.cost).sum() == (~forest.terrain.passable).sum()


def test_crossing_a_fence_costs_its_penalty(town):
    """De (125, 20) à (125, 40), la clôture basse est en travers, à y = 30."""
    straight = leg_times(np.array([(125, 20), (125, 40)], dtype=float), town.cost, town.grid)[0]
    penalty = float(town.terrain.cross_penalty_s.max())
    lawn = 20 * 0.24 / 1.10
    assert penalty > 0
    assert abs(straight - lawn - penalty) < 0.4 * penalty


def test_a_bridge_has_nothing_to_cross():
    """Un ruisseau franchissable coûte du temps ; pas là où une passerelle l'enjambe."""
    pkg = bois()
    add_object(pkg, 304000, "L", "Ruisseau", [[50, 0], [50, 200]])
    add_object(pkg, 512000, "L", "Passerelle", [[44, 100], [56, 100]])
    world = world_of(pkg)
    assert _at(world, world.terrain.cross_penalty_s, (50, 60)) > 0
    assert _at(world, world.terrain.cross_penalty_s, (50, 100)) == 0


@pytest.mark.parametrize("open_counts, xy, inside", [
    (False, (300, 100), True), (False, (310, 100), False), (False, (450, 300), False), (True, (450, 300), True),
])
def test_guided_mask(forest, open_counts, xy, inside):
    is_open = open_mask(forest.terrain, forest.pkg, forest.reading)
    mask = guided_mask(forest.terrain, forest.lines, {"L1"}, open_counts=open_counts, open_mask=is_open, corridor_m=6.0)
    assert _at(forest, mask, xy) == inside


def test_corridor_never_breaks_between_cells(forest):
    with pytest.raises(ValueError, match="Couloir trop étroit"):
        guided_mask(forest.terrain, forest.lines, {"L1"}, open_counts=False,
                    open_mask=np.zeros(forest.grid.shape, dtype=bool), corridor_m=4.0)
    assert corridor_for(FOREST, 2.0) == 6.0 and corridor_for(FOREST, 3.0) == 7.5
    assert route_config("ISSPROM2019") is TOWN and route_config("ISOM2017_2") is FOREST
