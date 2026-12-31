"""Intérêt d'une jambe (étape 6.2) : l'ordre des notes compte, pas leur valeur."""

from dataclasses import replace

import numpy as np
import pytest

from aitraceur.legs.interest import DEFAULT_INTEREST, leg_interest
from aitraceur.levels.ffco import ORDER, Color, level_spec
from aitraceur.levels.formats import Format
from aitraceur.routes.features import Support
from aitraceur.routes.leg import analyze_leg
from tests.aitraceur.fixtures.maps import bois, croix, place
from tests.aitraceur.test_features import FOREST_MAP, TOWN_MAP
from tests.aitraceur.test_fit import Map

EPS = 0.15


@pytest.fixture(scope="module")
def town():
    return Map(place((50, 10, 70, 70)), TOWN_MAP)


@pytest.fixture(scope="module")
def two_ways(town):
    """Un bâtiment entre les deux postes : deux contours de même longueur."""
    return analyze_leg((40, 40), (80, 40), town.ctx)


def slower(leg, gap):
    """La même jambe, avec un second itinéraire en retard de `gap`."""
    first, second = leg.routes[:2]
    second = replace(second, flat_time_s=first.time_s * (1 + gap))
    return replace(leg, routes=(first, second), n_choices=2, spread=gap)


@pytest.mark.parametrize("name", list(DEFAULT_INTEREST.weights))
def test_weights_add_up_to_one(name):
    assert sum(DEFAULT_INTEREST.weights[name].values()) == pytest.approx(1)


def test_every_level_has_weights(town, two_ways):
    b = town.sites[0]
    for fmt in Format:
        for color in ORDER if fmt is not Format.SPRINT else (Color.BLEU, Color.JAUNE, Color.ORANGE):
            leg = replace(two_ways, guided={})
            found = leg_interest(leg, b, level_spec(color, fmt), EPS)
            assert 0 <= found.score <= 1 and all(0 <= v <= 1 for v in found.parts.values())
            assert found.reasons_fr and all(found.reasons_fr)


def test_two_close_routes_beat_one(town, two_ways):
    spec, b = level_spec(Color.ORANGE, Format.SPRINT), town.sites[0]
    alone = replace(two_ways, routes=two_ways.routes[:1], n_choices=1, spread=None)
    both = leg_interest(two_ways, b, spec, EPS)
    assert both.parts["choix"] > 0.4 and leg_interest(alone, b, spec, EPS).parts["choix"] == 0


def test_choice_fades_with_the_gap(town, two_ways):
    spec, b = level_spec(Color.ORANGE, Format.SPRINT), town.sites[0]
    values = [leg_interest(slower(two_ways, gap), b, spec, EPS).parts["choix"] for gap in (0, 0.05, 0.10, 0.15)]
    assert values == sorted(values, reverse=True) and values[0] > values[1]
    assert values[-1] == pytest.approx(0, abs=1e-6)


def test_routes_side_by_side_are_not_a_real_choice(town, two_ways):
    """En forêt, l'écart se juge à la longueur de la jambe."""
    spec, b = level_spec(Color.ORANGE, Format.MD), town.sites[0]
    far = replace(two_ways, straight_m=10 * two_ways.straight_m)      # même écart, jambe dix fois plus longue
    assert leg_interest(far, b, spec, EPS).parts["choix"] < leg_interest(two_ways, b, spec, EPS).parts["choix"]


def test_control_to_search_for(town, two_ways):
    """En moyenne distance : poste difficile loin du point d'attaque, contre poste évident tout près."""
    spec, b = level_spec(Color.ORANGE, Format.MD), town.sites[0]
    hard = replace(two_ways, attack={2: Support(180, "carrefour"), 3: Support(180, "carrefour")})
    easy = replace(two_ways, attack={2: Support(20, "carrefour"), 3: Support(20, "carrefour")})
    searched = leg_interest(hard, replace(b, obviousness=4), spec, EPS)
    found = leg_interest(easy, replace(b, obviousness=2), spec, EPS)
    assert searched.parts["approche"] > found.parts["approche"]
    assert "poste à chercher, à 180 m du point d'attaque" in searched.reasons_fr


def test_following_one_path_needs_no_map():
    """Le long d'un chemin, rien à lire ; à travers la forêt, si."""
    spec = level_spec(Color.JAUNE, Format.LD)
    m = Map(croix(), FOREST_MAP)
    on_path = analyze_leg((100, 200), (280, 200), m.ctx)
    wood = Map(bois())
    off_path = analyze_leg((300, 200), (400, 250), wood.ctx)
    reading = [leg_interest(leg, m.sites[0], spec, EPS).parts["lecture"] for leg in (on_path, off_path)]
    assert reading[0] < 0.1 and reading[1] > 0.8


def test_obstacles_count_from_the_yellow_level(town, two_ways):
    assert two_ways.n_obstacles == 1
    b = town.sites[0]
    blue, yellow = (leg_interest(two_ways, b, level_spec(c, Format.SPRINT), EPS) for c in (Color.BLEU, Color.JAUNE))
    assert blue.parts["obstacles"] == 0 and yellow.parts["obstacles"] == 0.5


def test_a_facade_along_the_leg_is_no_obstacle(town):
    """La droite qui rase le bâtiment y entre et en ressort à chaque cellule : rien à contourner."""
    for x in (49.8, 50.0, 50.2):
        assert analyze_leg((x - 0.3, 6), (x, 76), town.ctx).n_obstacles == 0


def test_a_small_way_around_is_not_a_choice_in_town(town, two_ways):
    """« Où sont les choix ? » (traceur, 30 décembre 2026, Sées) : 25 à 40 m d'écart sur un tiers de la jambe."""
    spec, b = level_spec(Color.ORANGE, Format.SPRINT), town.sites[0]
    first, second = two_ways.routes[:2]

    def beside(apart, share):
        """Un second itinéraire à `apart` mètres du premier, sur cette part de sa longueur."""
        x = np.linspace(0, 100, 101)
        one = replace(first, xy=((0.0, 0.0), (100.0, 0.0)))
        two = replace(second, sample_xy=np.column_stack([x, np.where(x < 100 * share, float(apart), 0.0)]), flat_time_s=first.time_s)
        return leg_interest(replace(two_ways, routes=(one, two), n_choices=2, spread=0.0), b, spec, EPS)

    assert beside(24, 0.9).choice == beside(90, 0.25).choice == 0
    assert beside(32, 0.4).choice < 0.2
    assert beside(60, 0.7).choice == pytest.approx(1)
    assert "deux itinéraires à 0 % d'écart, séparés de 60 m" in beside(60, 0.7).reasons_fr
