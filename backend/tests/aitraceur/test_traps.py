"""Jambes pièges d'un sprint orange (demande du traceur, 31 décembre 2026)."""

import math

import numpy as np
import pytest

from aitraceur.courses.constraints import Rulebook
from aitraceur.courses.model import CourseBrief
from aitraceur.legs.catalog import FINISH, START
from aitraceur.legs.traps import (
    AROUND_M,
    LOSS_S,
    Glance,
    leg_glances,
    may_trap,
    reason_fr,
    seeks_traps,
    trap,
    wrong_side,
)
from aitraceur.levels.ffco import Color, level_spec
from aitraceur.levels.formats import Format
from aitraceur.routes.leg import analyze_leg
from tests.aitraceur.fixtures.catalogs import catalog
from tests.aitraceur.fixtures.maps import place
from tests.aitraceur.test_features import TOWN_MAP
from tests.aitraceur.test_fit import Map

NORTH, SOUTH = 0.0, 180.0


def way(seen_m, time_s, exit_deg=NORTH, corners=0, **more):
    return Glance(seen_m, more.pop("run_m", seen_m), time_s, exit_deg, corners, **more)


@pytest.fixture(scope="module")
def walled():
    """Un mur de 100 m en travers de la place, ouvert à l'est seulement."""
    return Map(place((0, 0, 1, 1), width=160, height=80, walls=(((0, 40), (130, 40)),)), TOWN_MAP)


def test_only_the_orange_sprint_seeks_traps():
    assert seeks_traps(level_spec(Color.ORANGE, Format.SPRINT))
    assert not seeks_traps(level_spec(Color.JAUNE, Format.SPRINT))
    assert not seeks_traps(level_spec(Color.ORANGE, Format.MD))


def test_the_shortest_way_is_a_trap_when_corners_slow_it():
    """« On pense que c'est plus court mais finalement, on trouve des angles qui ralentissent. »"""
    short, smooth = way(180, 60, corners=5), way(195, 60 - LOSS_S)
    found = trap((short, smooth), None)
    assert (found.bait, found.best, found.loss_s) == (short, smooth, LOSS_S)
    assert "180 m, 5 angles" in reason_fr(found) and "195 m" in reason_fr(found)
    assert trap((short, way(195, 57)), None) is None           # perte trop petite
    assert trap((way(193, 60), smooth), None) is None           # rien n'attire à l'œil
    assert trap((smooth,), None) is None and trap((), None) is None


def test_a_trap_depends_on_where_one_comes_from():
    """« Naturellement on n'a pas envie de faire demi-tour, on a envie de continuer sur notre lancée. »"""
    ahead, back = way(200, 66, exit_deg=NORTH), way(190, 58, exit_deg=SOUTH)
    assert trap((ahead, back), arriving_deg=NORTH).bait == ahead       # continuer tout droit attire, et coûte
    assert trap((ahead, back), arriving_deg=SOUTH) is None
    assert trap((ahead, back), arriving_deg=None) is None
    assert may_trap((ahead, back)) and not may_trap((ahead, way(190, 65, exit_deg=SOUTH)))


def test_looking_for_the_control_on_the_wrong_side_of_a_wall(walled):
    """« La balise qui se trouve de l'autre côté de la clôture, si on ne lit pas les définitions avant, on se fait avoir. »"""
    north, south, ctx = (60.0, 43.0), (60.0, 37.0), walled.ctx
    other = wrong_side(south, ctx)
    assert other is not None and other[1] > 40 and math.dist(south, other) < 8
    assert wrong_side((60.0, 10.0), ctx) is None                # loin du mur, rien ne prête à confusion
    assert wrong_side((128.0, 37.0), ctx) is None               # au bout du mur, le tour est vite fait
    leg = analyze_leg((150.0, 70.0), south, ctx)
    glances = leg_glances(leg, other, ctx)
    (lost,) = [g for g in glances if g.wrong_side]
    assert lost.run_m > lost.seen_m + AROUND_M
    assert leg_glances(leg, None, ctx) == tuple(g for g in glances if not g.wrong_side)
    found = trap((way(100, 30), way(105, 60, run_m=210, wrong_side=True)), None)
    assert found.bait.wrong_side and "environ 110 m" in reason_fr(found)
    assert trap((way(100, 30), way(120, 60, run_m=210, wrong_side=True)), None) is None     # trop loin : on ne s'y laisse pas prendre
    assert wrong_side(north, ctx)[1] < 40


def test_corners_are_counted_and_cost_time():
    from aitraceur.legs.traps import _glance

    straight = _glance(np.array([(0, 0), (0, 80)], float), 20.0)
    bent = _glance(np.array([(0, 0), (0, 40), (40, 40)], float), 20.0)
    assert (straight.n_corners, straight.time_s, straight.exit_deg) == (0, 20.0, NORTH)
    assert bent.n_corners == 1 and bent.time_s == pytest.approx(21.0)


def _book(glances):
    points = [(0, 0), (0, 400), (0, 100), (0, 200), (0, 300)]
    legs = {(2, 3): {"glances": glances}}
    return Rulebook(catalog(points, color=Color.ORANGE, fmt=Format.SPRINT, changes=legs), CourseBrief(Color.ORANGE, Format.SPRINT, distance_km=(0.1, 5)))


def test_a_trap_is_an_asset_and_not_a_flat_leg():
    baited, plain = _book((way(180, 60, corners=5), way(195, 50))), _book(())
    stops = (START, 2, 3, 4, FINISH)
    legs = [baited.leg(a, b) for a, b in ((START, 2), (2, 3), (3, 4))]
    assert baited.n_traps(legs) == 1 and plain.n_traps([plain.leg(2, 3)]) == 0
    assert baited.n_assets(stops) == plain.n_assets(stops) + 1
    assert baited.flats(legs) == [True, False, True]
    assert plain.is_flat(plain.leg(2, 3), plain.leg(START, 2))


def test_the_bait_of_a_leg_from_the_first_control_depends_on_the_leg_before():
    ahead, back = way(200, 66, exit_deg=NORTH), way(190, 58, exit_deg=SOUTH)
    book = _book((ahead, back))
    assert book.trap(book.leg(START, 2), book.leg(2, 3)) is not None and book.trap(None, book.leg(2, 3)) is None
