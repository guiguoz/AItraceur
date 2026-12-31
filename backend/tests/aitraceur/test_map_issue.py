"""Prise de carte à part du départ : cheminement, rue fermée, coureurs qui attendent (demande du traceur, 30 décembre 2026)."""

import math

import numpy as np
import pytest
from shapely.geometry import Point

from aitraceur.courses.check import check_course
from aitraceur.courses.map_issue import (
    WAITING_M,
    away_from_waiting,
    place_issue,
    with_issue,
)
from aitraceur.courses.model import CourseBrief
from aitraceur.courses.remarks import SHORTCUT, WAITING, Surroundings
from aitraceur.levels.ffco import Color, level_spec, load_levels
from aitraceur.levels.formats import Format
from aitraceur.routes.context import PHYSICAL
from aitraceur.routes.leg import analyze_leg
from tests.aitraceur.fixtures.maps import place
from tests.aitraceur.fixtures.world import world_of
from tests.aitraceur.test_features import TOWN_MAP
from tests.aitraceur.test_fit import Map

ISSUE, START, FINISH = (57, 130), (57, 50), (57, 170)


@pytest.fixture(scope="module")
def pkg():
    """Une rue de 14 m entre deux pâtés de maisons, et un passage tout à l'ouest."""
    return place((10, 60, 50, 140), (64, 60, 120, 140), width=120, height=200)


@pytest.fixture(scope="module")
def town(pkg):
    return Map(pkg, TOWN_MAP)


def test_the_way_is_not_closed_unless_asked(town):
    issue = place_issue(ISSUE, START, town.ctx, close=False)
    assert issue.way_m == pytest.approx(80, abs=2) and issue.closed.is_empty
    assert with_issue(town.ctx, issue) is town.ctx


def test_a_closed_street_sends_runners_around(town):
    issue = place_issue(ISSUE, START, town.ctx, close=True)
    closed = with_issue(town.ctx, issue)
    before, after = (analyze_leg(START, FINISH, c).routes[0] for c in (town.ctx, closed))
    assert before.length_m < 125 < after.length_m
    assert not any(issue.closed.buffer(-1).intersects(Point(p)) for p in after.xy)
    assert np.isfinite(town.ctx.cost[PHYSICAL][town.ctx.grid.cell_of(57, 100)])     # l'original ne change pas
    # D'un mur à l'autre, mais pas le passage de l'ouest, ni les abords du triangle.
    cost = closed.cost[PHYSICAL]
    assert not any(np.isfinite(cost[closed.grid.cell_of(x, 100)]) for x in (51, 57, 63))
    assert np.isfinite(cost[closed.grid.cell_of(5, 100)]) and np.isfinite(cost[closed.grid.cell_of(*START)])


def test_a_yard_behind_the_houses_stays_open():
    """À moins de 15 m du cheminement, mais de l'autre côté d'un bâtiment étroit."""
    town = Map(place((44, 60, 50, 140), (64, 60, 120, 140), width=120, height=200), TOWN_MAP)
    closed = with_issue(town.ctx, place_issue(ISSUE, START, town.ctx, close=True))
    assert np.isfinite(closed.cost[PHYSICAL][closed.grid.cell_of(43, 100)])


def test_map_taken_at_the_triangle(town):
    issue = place_issue((58, 52), START, town.ctx, close=True)
    assert issue.way == () and issue.way_m == 0 and with_issue(town.ctx, issue) is town.ctx


def test_no_way_to_the_start():
    town = Map(place((0, 60, 120, 140), width=120, height=200), TOWN_MAP)
    with pytest.raises(ValueError, match="Aucun chemin"):
        place_issue((57, 170), START, town.ctx, close=False)


def test_no_control_next_to_waiting_runners(town):
    issue = place_issue(ISSUE, START, town.ctx, close=False)
    kept = away_from_waiting(town.sites, issue)
    removed = [s for s in town.sites if s not in kept]
    assert removed and all(math.dist(s.xy, (57, min(max(s.xy[1], 62), 130))) < WAITING_M + 1 for s in removed)
    assert removed[0] in away_from_waiting(town.sites, issue, keep=[removed[0].id])
    assert away_from_waiting(town.sites, None) == town.sites


def _check(pkg, town, issue, controls):
    w = world_of(pkg, TOWN_MAP)
    return check_course(
        with_issue(town.ctx, issue), town.lines, level_spec(Color.ORANGE, Format.SPRINT),
        CourseBrief(Color.ORANGE, Format.SPRINT, distance_km=(0.1, 3.0)), load_levels(),
        start_xy=START, finish_xy=FINISH, controls=controls, around=Surroundings.of(w.pkg, w.reading, w.terrain), issue=issue,
    )


def test_what_to_look_at_around_the_map_issue(pkg, town):
    controls = [(100, 20), (100, 170)]
    assert not [r for r in _check(pkg, town, None, controls).remarks if r.rule == WAITING]

    left_open = _check(pkg, town, place_issue(ISSUE, START, town.ctx, close=False), controls)
    (through,) = [r for r in left_open.remarks if r.rule == WAITING]
    assert through.stops == (1, 2) and "Traçage – Principes, p. 8" in through.source_fr

    closed = _check(pkg, town, place_issue(ISSUE, START, town.ctx, close=True), [*controls, (70, 150)])
    (near,) = [r for r in closed.remarks if r.rule == WAITING]
    assert near.stops == (3,) and near.detail_fr.startswith("Poste 3 à moins de 30 m")
    assert [r for r in closed.remarks if r.rule == SHORTCUT]        # la rue fermée reste tentante
