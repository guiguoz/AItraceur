"""Niveau maximal qu'une carte permet (V43)."""

import pytest

from aitraceur.levels.ffco import Color, map_limit
from aitraceur.levels.formats import Format
from aitraceur.levels.map_limit import MapMeasures, capped, max_color, measure_map, reason_fr
from aitraceur.mapmodel.package import load_map_package
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.layers import build_terrain
from tests.aitraceur.fixtures.maps import bois, village
from tests.aitraceur.test_layers import add_object

LIMIT = map_limit()


def measures_of(pkg_dict):
    pkg = load_map_package(pkg_dict)
    reading = read_map(pkg)
    return measure_map(pkg, reading, build_terrain(pkg, reading, allow_unresolved=True), LIMIT)


@pytest.mark.parametrize("measures, color", [
    (MapMeasures(0.06, 18.8), Color.VIOLET),       # forêt de Caen
    (MapMeasures(0.28, 23.4), Color.VIOLET),       # Sainte-Anne II
    (MapMeasures(0.47, 41.9), Color.NOIR),         # Kûti
])
def test_the_three_maps_whose_level_the_course_setter_gave(measures, color):
    assert max_color(measures, LIMIT) is color


def test_a_map_is_limited_only_by_both_reasons():
    assert max_color(MapMeasures(0.06, 60), LIMIT) is Color.NOIR       # des chemins partout, mais un vrai relief
    assert max_color(MapMeasures(0.80, 5), LIMIT) is Color.NOIR        # plat, mais presque sans chemins


def test_more_paths_leave_less_ground_far_from_them():
    few, many = bois(), bois()
    for x in range(0, 601, 80):
        add_object(many, 505000, "L", "Chemin", [[x, 0], [x, 400]])
    few, many = measures_of(few), measures_of(many)
    assert many.share_far == pytest.approx(0, abs=0.02)
    assert few.share_far > 0.4
    assert few.contours_km_per_km2 == pytest.approx(many.contours_km_per_km2, rel=0.05)


def test_contours_are_counted_inside_the_map():
    pkg = bois()
    before = measures_of(pkg)
    for y in (100, 200, 300):
        add_object(pkg, 101000, "L", "Courbe de niveau", [[0, y], [600, y]])
    after = measures_of(pkg)
    added_km = 3 * 0.6 / (0.6 * 0.4)
    assert after.contours_km_per_km2 - before.contours_km_per_km2 == pytest.approx(added_km, rel=0.1)


def test_a_town_map_is_not_measured():
    assert measures_of(village()) is None


def test_only_forest_colors_above_the_limit_change():
    assert capped(Color.NOIR, Format.MD, Color.VIOLET) is Color.VIOLET
    assert capped(Color.ORANGE, Format.LD, Color.VIOLET) is Color.ORANGE
    assert capped(Color.ORANGE, Format.SPRINT, Color.JAUNE) is Color.ORANGE


def test_the_reason_gives_the_measures():
    assert reason_fr(MapMeasures(0.06, 18.8), LIMIT) == (
        "6 % du terrain est à plus de 50 m d'un chemin, et la carte a 19 km de courbes de niveau par km². "
        "Il en faudrait 37 %, ou 32 km de courbes, pour un circuit noir.")
    assert "faudrait" not in reason_fr(MapMeasures(0.47, 41.9), LIMIT)
