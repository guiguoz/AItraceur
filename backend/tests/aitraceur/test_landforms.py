"""Rentrants et éperons lus sur les courbes de niveau (phase 10, §3, avancé à la demande du traceur)."""

import math

import numpy as np
import pytest

from aitraceur.relief.dtm import Dtm
from aitraceur.relief.landforms import landforms
from aitraceur.terrain.grid import Grid

LAMBERT = 2154


def bend(y=0.0, half_deg=35.0, arm=80.0, x=0.0):
    """Courbe en V renversé, pointe au nord en (x, y) ; `half_deg` : demi-ouverture."""
    dx, dy = arm * math.sin(math.radians(half_deg)), arm * math.cos(math.radians(half_deg))
    return np.array([[x - dx, y - dy], [x, y], [x + dx, y - dy]])


def slope(rise_north):
    """Plan incliné : monte vers le nord si `rise_north` est positif."""
    grid = Grid(x0=-200.0, y0=200.0, res_m=2.0, n_rows=200, n_cols=200)
    y = grid.y0 - (np.arange(200) + 0.5) * 2.0
    return Dtm(grid, np.repeat((100 + rise_north * y)[:, None], 200, axis=1).astype(np.float32), 1.0, LAMBERT)


@pytest.mark.parametrize(("rise", "kind"), [(0.2, "rentrant"), (-0.2, "éperon")])
def test_a_contour_that_points_uphill_draws_a_reentrant(rise, kind):
    [form] = landforms([bend()], dtm=slope(rise))
    assert form.kind == kind and math.dist(form.xy, (0, 0)) < 3
    assert (form.points_deg + 5) % 360 < 10 and form.turn_deg == pytest.approx(110, abs=3)


def test_the_slope_tick_of_the_map_wins_over_the_terrain():
    """« Ça c'est un rentrant » (traceur, 28 décembre 2026, Kûti) : le tiret, à la pointe, donne l'aval. Où que soit le
    tiret sur la courbe, il vaut pour toute la courbe."""
    south, north = [(0.0, -1.0, 180.0)], [(0.0, 1.0, 0.0)]
    assert landforms([bend()], south)[0].kind == "rentrant" == landforms([bend()], south, slope(-0.2))[0].kind
    assert landforms([bend()], north)[0].kind == "éperon"
    far = [(-40.0, -57.0, 125.0)]                               # au bout de la branche gauche, vers le dedans
    assert landforms([bend()], far)[0].kind == "rentrant"
    assert landforms([bend()[::-1]], far)[0].kind == "rentrant"          # le sens du dessin ne compte pas


def test_nothing_is_said_when_nothing_tells_the_slope():
    assert landforms([bend()]) == [] == landforms([bend()], [(0.0, 50.0, 180.0)], slope(0.0))


def test_a_gentle_curve_or_a_wrinkle_is_no_landform():
    assert landforms([bend(half_deg=65)], dtm=slope(0.2)) == []                      # tourne de 50° seulement
    x = np.arange(-100.0, 101.0, 5.0)
    wavy = np.column_stack([x, 4 * np.sin(x / 5)])
    assert landforms([wavy], dtm=slope(0.2)) == []


def test_the_same_form_on_several_contours_is_counted():
    three = [bend(y) for y in (0.0, -20.0, -40.0)]
    assert [f.n_contours for f in landforms(three, dtm=slope(0.2))] == [3, 3, 3]
    apart = [bend(), bend(x=130.0)]
    assert [f.n_contours for f in landforms(apart, dtm=slope(0.2))] == [1, 1]


def test_a_contour_drawn_in_two_pieces_is_one_contour():
    whole = bend()
    assert len(landforms([whole[:2], whole[1:]], dtm=slope(0.2))) == 1


def test_closed_contours():
    """Une grande courbe fermée sans tiret est une colline, ses pointes sont des éperons ; une petite, une butte."""
    def lens(size):
        return np.array([[-0.35 * size, 0], [0, size], [0.35 * size, 0], [0, -size], [-0.35 * size, 0]], float)

    assert [f.kind for f in landforms([lens(100)])] == ["éperon", "éperon"]
    assert {f.kind for f in landforms([lens(100)], [(0.0, 99.0, 180.0)])} == {"rentrant"}     # une dépression
    assert landforms([lens(50)]) == []
