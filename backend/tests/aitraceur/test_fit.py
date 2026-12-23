"""Conformité d'une jambe à un niveau (étape 6.1)."""

import math
from dataclasses import replace

import pytest

from aitraceur.legs.fit import NO_ROUTE, leg_conformity, min_color
from aitraceur.levels.ffco import ORDER, Color, level_spec
from aitraceur.levels.formats import Format
from aitraceur.routes.context import PHYSICAL, build_context
from aitraceur.routes.leg import analyze_leg
from aitraceur.sites.extract import extract_sites
from aitraceur.terrain.reach import compute_reachability
from tests.aitraceur.fixtures.maps import bois, croix, place, village
from tests.aitraceur.fixtures.world import world_of
from tests.aitraceur.test_features import FOREST_MAP, GUIDED, TOWN_MAP
from tests.aitraceur.test_layers import add_object

SPRINT = (Color.BLEU, Color.JAUNE, Color.ORANGE)


class Map:
    """Une carte d'essai, ses emplacements de poste et ses jambes."""

    def __init__(self, pkg, standard=None):
        w = world_of(pkg, standard)
        self.sites = extract_sites(w.pkg, w.reading, w.terrain, compute_reachability(w.terrain))
        self.lines = w.lines
        self.town = w.grid.res_m < 2
        self.ctx = build_context(w.pkg, w.reading, w.terrain, self.sites, guided=None if self.town else GUIDED)

    def site(self, xy):
        """L'emplacement dessiné à cet endroit."""
        found = min(self.sites, key=lambda s: math.dist(s.xy, xy))
        assert math.dist(found.xy, xy) < 3, f"pas d'emplacement en {xy}"
        return found

    def judge(self, start, b, color=None):
        """Verdict d'un niveau, ou de tous ; `start` est un départ, `b` un emplacement ou un point."""
        b = self.site(b) if isinstance(b, tuple) else b
        a = replace(b, id="depart", xy=start, stand_xy=None)
        leg = analyze_leg(start, b.stand_xy or b.xy, self.ctx, guided=[k for k in self.ctx.cost if k != PHYSICAL])
        fmt = Format.SPRINT if self.town else Format.MD
        if color is None:
            return min_color(leg, a, b, fmt, self.lines, a_is_start=True)
        return leg_conformity(leg, a, b, level_spec(color, fmt), self.lines, a_is_start=True)


def params(verdict):
    return {v.param for v in verdict.violations}


@pytest.fixture(scope="module")
def cross():
    return Map(croix(), FOREST_MAP)


@pytest.fixture(scope="module")
def forest():
    return Map(bois())


# --- Forêt ---

@pytest.mark.parametrize("color", [Color.VERT, Color.BLEU, Color.JAUNE, Color.ORANGE])
@pytest.mark.parametrize("b", [(300, 200), (300, 0)])     # tout droit ; un virage sans poste
def test_leg_on_paths_suits_the_easy_levels(cross, b, color):
    verdict = cross.judge((100, 200), b, color)
    assert verdict.ok and verdict.violations == ()
    assert verdict.reference_route == {Color.VERT: "L1", Color.BLEU: "L1L2L3"}.get(color, 0)


def test_easiest_level_of_a_leg_on_paths(cross):
    assert cross.judge((100, 200), (300, 200)) is Color.VERT


@pytest.mark.parametrize("color", [Color.VIOLET, Color.NOIR])
def test_hard_levels_refuse_to_follow_a_path(cross, color):
    verdict = cross.judge((100, 200), (300, 200), color)
    assert params(verdict) == {"handrail_fastest_forbidden"}
    assert "100% de sa longueur" in verdict.violations[0].detail_fr


def test_clearing_corner(forest):
    """95 m en forêt facile, du croisement au coin de la clairière : trop pour le vert, pas pour le bleu."""
    start, corner = (300, 200), (400, 250)
    green = forest.judge(start, corner, Color.VERT)
    assert {"site_on_line", "max_offline_m"} <= params(green)
    for color in (Color.BLEU, Color.JAUNE, Color.ORANGE):
        assert forest.judge(start, corner, color).ok
    assert forest.judge(start, corner) is Color.BLEU


def test_offline_limit_of_the_blue_level(forest):
    """Le même coin, atteint de plus loin en forêt : plus de 100 m sans ligne."""
    verdict = forest.judge((250, 290), (400, 250), Color.BLEU)
    assert "max_offline_m" in params(verdict)
    found = next(v for v in verdict.violations if v.param == "max_offline_m")
    assert found.measured > 100 == found.allowed
    assert found.detail_fr == (
        f"{found.measured:.0f} m sans ligne à suivre, 100 m au plus en bleu (Traçage – Aspects pratiques, p. 9)"
    )


def test_boulder_without_catching_line(forest):
    """ROCHER_2, à 78 m du croisement : assez près d'un point d'attaque dès le jaune, mais rien ne
    l'arrête derrière."""
    start, boulder = (300, 200), (350, 260)
    assert {"site_max_obviousness", "attack_max_m"} <= params(forest.judge(start, boulder, Color.BLEU))
    for color in (Color.JAUNE, Color.ORANGE):
        assert params(forest.judge(start, boulder, color)) == {"catching_max_m"}
    assert forest.judge(start, boulder) is Color.VIOLET


def test_boulder_with_catching_line():
    """Le même rocher, avec un chemin 60 m derrière : permis au jaune."""
    pkg = bois()
    add_object(pkg, 505000, "L", "Chemin", [[330, 330], [450, 270]])
    assert Map(pkg).judge((300, 200), (350, 260)) is Color.JAUNE


def test_boulder_in_slow_ground(forest):
    start, boulder = (20, 390), (150, 300)
    assert "speed_classes_allowed" in params(forest.judge(start, boulder, Color.BLEU))
    assert {"attack_max_m", "catching_max_m"} == params(forest.judge(start, boulder, Color.JAUNE))
    assert {"attack_max_m"} == params(forest.judge(start, boulder, Color.ORANGE))


def test_two_equal_ways_on_paths():
    """Vert : un seul itinéraire. Deux chemins presque aussi rapides ne vont pas."""
    pkg = croix()
    pkg["objects"] = pkg["objects"][:2]
    add_object(pkg, 505000, "L", "Chemin", [[100, 200], [100, 260], [400, 260], [400, 200]])
    m = Map(pkg, FOREST_MAP)
    verdict = m.judge((100, 200), replace(m.sites[0], xy=(400, 200), stand_xy=(400, 200)), Color.VERT)
    assert "route_choice" in params(verdict)
    ratio = next(v for v in verdict.violations if v.param == "route_choice").measured
    assert ratio == pytest.approx(420 / 300, rel=0.05)


def test_start_is_not_judged_as_a_control(forest):
    boulder, corner = forest.site((350, 260)), forest.site((400, 250))
    leg = analyze_leg(boulder.xy, corner.xy, forest.ctx, guided=list(GUIDED))
    spec = level_spec(Color.BLEU, Format.MD)
    as_control = leg_conformity(leg, boulder, corner, spec, forest.lines)
    as_start = leg_conformity(leg, boulder, corner, spec, forest.lines, a_is_start=True)
    assert "poste de départ de la jambe : " in as_control.violations[0].detail_fr
    assert "site_max_obviousness" not in params(as_start)


# --- Sprint ---

def test_one_block_is_easy():
    assert Map(place((50, 10, 70, 70)), TOWN_MAP).judge((20, 40), (70, 10)) is Color.BLEU


def test_too_many_turns():
    """Trois bâtiments en chicane : 6 changements de direction."""
    m = Map(place((40, 0, 60, 65), (80, 15, 100, 80), (120, 0, 140, 65), width=200), TOWN_MAP)
    start, corner = (20, 20), (140, 0)
    for color, limit in ((Color.BLEU, 3), (Color.JAUNE, 5)):
        verdict = m.judge(start, corner, color)
        assert params(verdict) == {"max_turns_leg"}
        assert verdict.violations[0].detail_fr.startswith(f"6 changements de direction, {limit} au plus")
    assert m.judge(start, corner) is Color.ORANGE


def test_control_against_a_wall():
    """Poste collé au mur, coureur du mauvais côté : piège réservé à l'orange."""
    m = Map(place((60, 10, 70, 38), walls=(((0, 40), (100, 40)),)), TOWN_MAP)
    trap = replace(m.site((60, 38)), stand_xy=(55, 39))
    for color in (Color.BLEU, Color.JAUNE):
        assert "barrier_at_control" in params(m.judge((30, 10), trap, color))
    assert m.judge((30, 10), trap, Color.ORANGE).ok


def test_multi_level_place_is_refused():
    m = Map(place((50, 10, 70, 70)), TOWN_MAP)
    b = m.site((70, 10))
    leg = analyze_leg((20, 40), b.stand_xy or b.xy, m.ctx)
    through = replace(leg, multi_level=(True,) + leg.multi_level[1:])
    for color in SPRINT:
        spec = level_spec(color, Format.SPRINT)
        assert leg_conformity(leg, b, b, spec, None, a_is_start=True).ok
        assert params(leg_conformity(through, b, b, spec, None, a_is_start=True)) == {"multi_level"}
    assert through.flags == ("multi_niveaux",)


# --- Tous les refus ---

def test_unreachable_control():
    m = Map(village(gap_m=0))
    b = min(m.sites, key=lambda s: math.dist(s.xy, (40, 30)))
    verdict = m.judge((100, 75), replace(b, xy=(40, 30), stand_xy=(40, 30)), Color.BLEU)
    assert params(verdict) == {NO_ROUTE} and verdict.reference_route is None


def test_every_refusal_gives_its_source(forest):
    for b in ((400, 250), (350, 260), (150, 300)):
        for color in ORDER:
            for v in forest.judge((20, 390), b, color).violations:
                assert v.detail_fr.endswith(")"), v
                assert "p. " in v.detail_fr or "choix du" in v.detail_fr, v
