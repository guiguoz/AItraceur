"""Règles d'un circuit entier (étape 6.5), sur des catalogues dessinés à la main."""

from dataclasses import replace
from itertools import pairwise

import pytest
from shapely.geometry import LineString

from aitraceur.courses import constraints as c
from aitraceur.courses.constraints import Rulebook, count_crossings
from aitraceur.courses.model import CourseBrief
from aitraceur.legs.catalog import FINISH, START
from aitraceur.levels.ffco import Color, level_spec
from aitraceur.levels.formats import Format
from tests.aitraceur.fixtures.catalogs import catalog


def broken(cat, stops, **brief):
    """Règles enfreintes, longueur et nombre de postes mis à part."""
    brief = {"distance_km": (0.01, 100), "n_controls": (1, 99)} | brief
    book = Rulebook(cat, CourseBrief(cat.spec.color, cat.spec.fmt, **brief))
    return {v.rule for v in book.violations(stops)}


SQUARE = [(0, 0), (0, 50), (400, 0), (400, 400), (0, 400)]


def test_good_course_breaks_nothing():
    assert broken(catalog(SQUARE), [START, 2, 3, 4, FINISH]) == set()


def test_unknown_leg_is_refused():
    cat = catalog(SQUARE, legs=[(0, 2), (3, 4)])
    assert broken(cat, [START, 2, 3, 4, FINISH]) == {c.LEG}


@pytest.mark.parametrize(("gap", "label", "expected"), [
    (20, "jonction", {c.SPACING}), (45, "jonction", set()), (45, "rocher", {c.SPACING}), (61, "rocher", set()),
])
def test_forest_spacing(gap, label, expected):
    points = [(0, 0), (0, 50), (400, 0), (400, 400), (400 + gap, 0), (800, 400)]
    cat = catalog(points, labels={2: "rocher", 4: label})
    assert broken(cat, [START, 2, 3, 5, 4, FINISH], max_crossings=9) == expected


def test_start_flag_counts_for_spacing():
    """La balise de départ compte (règlement des compétitions 2027, p. 22), pas l'arrivée."""
    cat = catalog([(0, 0), (400, 20), (20, 0), (400, 0)])
    assert broken(cat, [START, 2, 3, FINISH]) == {c.SPACING}


@pytest.mark.parametrize(("run", "expected"), [(120, set()), (18, {c.RUN})])
def test_town_spacing_counts_the_run(run, expected):
    points = [(0, 0), (0, 50), (300, 0), (300, 300), (318, 0), (600, 300)]
    cat = catalog(points, color=Color.ORANGE, fmt=Format.SPRINT, near_run={(2, 4): run})
    assert broken(cat, [START, 2, 3, 5, 4, FINISH], max_crossings=9) == expected


def test_same_way_in_and_out_is_refused():
    assert c.TURN_BACK in broken(catalog([(0, 0), (0, 50), (0, 400), (10, 100)]), [START, 2, 3, FINISH])


def test_obtuse_angle_with_the_same_exit_is_refused():
    """Le cas du manuel (TP p. 10) : l'angle des jambes est ouvert, mais les itinéraires se confondent."""
    points = [(0, 0), (0, 50), (400, 0), (800, 0)]
    around = {(0, 2): [(400, 100)], (2, 3): [(400, 100), (800, 100)]}
    assert broken(catalog(points), [START, 2, 3, FINISH]) == set()
    assert c.TURN_BACK in broken(catalog(points, routes=around), [START, 2, 3, FINISH])


def test_cluster():
    points = [(0, 0), (900, 0), (400, 0), (440, 0), (400, 45), (440, 45), (400, 400)]
    cat = catalog(points)
    assert c.CLUSTER in broken(cat, [START, 2, 3, 4, 5, FINISH])
    assert c.CLUSTER not in broken(cat, [START, 2, 6, 3, FINISH])
    assert c.CLUSTER not in broken(cat, [START, 2, 6, 3, 5, FINISH], max_cluster=3)


def test_crossings_between_distant_legs():
    # Départ → 2 → 3 → 4 : la troisième jambe coupe la première.
    points = [(0, 0), (900, 0), (400, 0), (400, 300), (200, -300), (600, 300), (100, 300)]
    cat = catalog(points, color=Color.JAUNE)
    assert c.CROSSINGS not in broken(cat, [START, 2, 3, 4, FINISH])
    assert c.CROSSINGS in broken(cat, [START, 2, 3, 4, FINISH], max_crossings=0)


@pytest.mark.parametrize(("two", "expected"), [
    ([(50, -50), (50, 50)], 1),                                  # en croix
    ([(50, 50), (50, 0)], 0),                                    # touche seulement
    ([(20, 50), (30, 0), (70, 0), (80, 50)], 0),                 # chemin partagé, même côté
    ([(20, 50), (30, 0), (70, 0), (80, -50)], 1),                # chemin partagé, d'un côté à l'autre
    ([(20, 50), (20, -50), (80, -50), (80, 50)], 2),
    ([(0, 30), (100, 30)], 0),
])
def test_what_a_crossing_is(two, expected):
    one = LineString([(0, 0), (100, 0)])
    assert count_crossings(one, LineString(two)) == count_crossings(LineString(two), one) == expected


def test_length_and_number_of_controls():
    cat = catalog(SQUARE)
    book = Rulebook(cat, CourseBrief(Color.JAUNE, Format.MD))
    found = {v.rule: v for v in book.violations([START, 2, 3, 4, FINISH])}
    assert found.keys() == {c.LENGTH, c.COUNT}
    assert found[c.LENGTH].detail_fr == "Le circuit fait 1,6 km : il faut 2,0 km à 4,0 km."
    assert "Guide des circuits de couleur" in found[c.LENGTH].source_fr


def test_the_length_message_says_when_climbs_are_counted():
    """Caen jaune, 28 décembre 2026 : 2,8 km sous le trait, annoncés « 3,5 km » sans dire que la montée comptait."""
    cat = catalog(SQUARE, changes={(2, 3): {"climb_m": 20.0}})
    found = {v.rule: v for v in Rulebook(cat, CourseBrief(Color.JAUNE, Format.MD)).violations([START, 2, 3, 4, FINISH])}
    text = "Le circuit fait 1,8 km, montées comprises (100 m de montée comptent comme 1 km) : il faut 2,0 km à 4,0 km."
    assert found[c.LENGTH].detail_fr == text


def test_the_guide_distance_is_the_announced_one():
    """Un détour allonge la course, pas la longueur annoncée ; une montée compte dix fois."""
    detour = {(0, 2): [(0, -400), (400, -400)]}
    stops = [START, 2, 3, 4, FINISH]
    cat = catalog(SQUARE, routes=detour)
    course = Rulebook(cat, CourseBrief(Color.JAUNE, Format.MD)).course(stops)
    assert (course.length_m, course.run_m) == (1550, 2350)
    assert c.LENGTH not in broken(cat, stops, distance_km=(1.5, 1.6))
    hilly = catalog(SQUARE, changes={(2, 3): {"climb_m": 50.0}})
    assert c.LENGTH not in broken(hilly, stops, distance_km=(2.0, 2.1))


def test_winner_time_prevails_over_the_distance():
    """16 km à 4 min/km en D21 : 84 min ; H21 : 64 min. Le règlement demande 80 min en longue distance."""
    far = [(0, 0), (0, 500), (4000, 0), (4000, 4000), (0, 4000)]
    cat = catalog(far, color=Color.NOIR, fmt=Format.LD, changes={
        (a, b): {"has_catching": False} for a in range(5) for b in range(2, 5)
    })
    stops = [START, 2, 3, 4, FINISH]
    assert c.LENGTH not in broken(cat, stops, category="D21", distance_km=None)
    assert c.LENGTH in broken(cat, stops, category="H21", distance_km=None)


def test_unknown_category_falls_back_on_the_distance():
    book = Rulebook(catalog(SQUARE), CourseBrief(Color.VERT, Format.MD, category="H10"))
    assert book.target.kind == "effort"
    assert "H10" in book.target.warnings[0]


def test_green_line_changes_and_young_runners_time():
    changes = {(0, 2): {"n_midleg_line_changes": 2}, (2, 3): {"n_midleg_line_changes": 1, "time_s": 1900.0}}
    cat = catalog(SQUARE, color=Color.VERT, changes=changes)
    assert broken(cat, [START, 2, 3, 4, FINISH]) == {c.LINE_CHANGES, c.MAX_TIME}


def test_violet_needs_controls_without_catching_line():
    stops = [START, 2, 3, 4, FINISH]
    assert broken(catalog(SQUARE, color=Color.VIOLET), stops) == {c.CATCHING}
    some = catalog(SQUARE, color=Color.VIOLET, changes={(2, 3): {"has_catching": False}})
    assert broken(some, stops) == set()


def test_required_controls_in_order():
    cat = catalog(SQUARE)
    assert broken(cat, [START, 2, 3, 4, FINISH], required_ids=("p2", "p4")) == set()
    assert broken(cat, [START, 4, 3, 2, FINISH], required_ids=("p2", "p4")) == {c.REQUIRED}
    assert broken(cat, [START, 2, 3, FINISH], required_ids=("p2", "p4")) == {c.REQUIRED}
    with pytest.raises(ValueError, match="p99"):
        broken(cat, [START, 2, FINISH], required_ids=("p99",))


def test_score_parts():
    changes = {(0, 2): {"interest": 0.9}, (2, 3): {"interest": 0.3}, (3, 4): {"interest": 0.3}}
    book = Rulebook(catalog(SQUARE, changes=changes), CourseBrief(Color.JAUNE, Format.MD))
    course = book.course([START, 2, 3, 4, FINISH])
    assert course.parts["sommet"] == pytest.approx(0.9)
    assert course.parts["fond"] == pytest.approx(0.5)
    assert course.parts["variete"] == pytest.approx(0.5)          # jambes égales, deux virages nets
    assert course.parts["couverture"] == 1.0
    assert course.score == pytest.approx(0.45 * 0.9 + 0.2 * 0.5 + 0.2 * 0.5 + 0.15)


@pytest.mark.parametrize(("climb", "n"), [(10.0, 0), (30.0, 1), (None, 1)])
def test_climb_is_a_warning_not_a_refusal(climb, n):
    changes = {(a, b): {"climb_m": climb} for a in range(5) for b in range(1, 5)}
    cat = catalog(SQUARE, changes=changes)
    course = Rulebook(cat, CourseBrief(Color.JAUNE, Format.MD)).course([START, 2, 3, 4, FINISH])
    assert len(course.warnings) == n
    if climb == 30.0:
        assert "4% au plus" in course.warnings[0] and "p. 21" in course.warnings[0]
    assert broken(cat, [START, 2, 3, 4, FINISH]) == set()


def test_every_refusal_gives_its_source():
    points = [(0, 0), (900, 0), (400, 0), (420, 0), (400, 25), (420, 25)]
    book = Rulebook(catalog(points, color=Color.VIOLET), CourseBrief(Color.VIOLET, Format.MD))
    found = book.violations([START, 2, 3, 4, 5, FINISH])
    assert len({v.rule for v in found}) >= 4
    assert all(v.source_fr and v.detail_fr.endswith(".") for v in found)


def test_flaws_of_the_drawn_line():
    points = [(0, 0), (0, 50), (100, 100), (100, 0), (0, 100), (300, 300)]
    book = Rulebook(catalog(points), CourseBrief(Color.JAUNE, Format.MD))
    legs = [book.leg(START, 2), book.leg(2, 3), book.leg(3, 4), book.leg(4, 5)]
    assert book.lines_cross(legs[0], legs[2])
    assert not book.lines_cross(legs[0], legs[1])          # elles se suivent
    assert book.n_flaws(legs[:3]) == 1


def test_a_control_should_change_the_direction():
    points = [(0, 0), (0, 900), (0, 100), (10, 200), (200, 200)]
    book = Rulebook(catalog(points), CourseBrief(Color.JAUNE, Format.MD))
    assert book.goes_straight(START, 2, 3) and not book.goes_straight(2, 3, 4)
    assert not book.goes_straight(START, 2, FINISH)        # le balisage impose la sortie
    assert book.n_flaws([book.leg(START, 2), book.leg(2, 3), book.leg(3, 4)]) == 1
    refused = {v.rule for v in book.violations([START, 2, 3, 4, FINISH])}
    assert refused <= {c.LENGTH, c.COUNT}                  # un défaut, pas un refus


def test_what_the_app_avoids_proposing():
    """Jambes très courtes, retour par un chemin presque aussi rapide, dernier poste loin d'une ligne."""
    points = [(0, 0), (800, 1040), (400, 0), (400, 100), (400, 500), (500, 520), (700, 950)]
    black = CourseBrief(Color.NOIR, Format.MD)
    book = Rulebook(catalog(points, color=Color.NOIR), black)
    assert book.is_short(book.leg(2, 3)) and not book.is_short(book.leg(3, 4))
    assert book.n_unwanted([START, 2, 3, 4, 6, FINISH]) == 0           # courte, mais après une longue
    assert book.n_unwanted([START, 4, 5, 6, FINISH]) == 0
    near = [(0, 0), (900, 900), (0, 100), (100, 100), (100, 200), (600, 200)]
    crowded = Rulebook(catalog(near, color=Color.NOIR), black)
    assert crowded.n_unwanted([START, 2, 3, 4, 5, FINISH]) == 1 + 2    # trois au lieu de deux, dont deux à la suite d'une courte
    green = Rulebook(catalog(near, color=Color.VERT), CourseBrief(Color.VERT, Format.MD))
    assert green.n_unwanted([START, 2, 3, 4, 5, FINISH]) == 0
    asked = Rulebook(catalog(near, color=Color.NOIR), CourseBrief(Color.NOIR, Format.MD, n_controls=(4, 4)))
    assert asked.n_unwanted([START, 2, 3, 4, 5, FINISH]) == 0


def test_coming_back_by_a_route_that_is_almost_as_fast():
    points = [(0, 0), (0, 900), (400, 0), (400, 400)]
    same = {(START, 2): {"arrives_by": ((340, 0), (400, 60))}, (2, 3): {"leaves_by": ((400, 55),)}}
    book = Rulebook(catalog(points, color=Color.NOIR, changes=same), CourseBrief(Color.NOIR, Format.MD))
    assert not book.turns_back(book.leg(START, 2), book.leg(2, 3))
    assert book.comes_back(book.leg(START, 2), book.leg(2, 3))
    assert book.n_unwanted([START, 2, 3, FINISH]) == 1


def black(points, **options):
    return Rulebook(catalog(points, color=Color.NOIR, **options), CourseBrief(Color.NOIR, Format.MD, distance_km=(6.0, 8.0)))


def test_the_last_control_leads_home_along_a_line():
    points = [(0, 0), (900, 900), (400, 0), (800, 820), (900, 780), (900, 500)]
    along = {(3, FINISH): {"line_share": 0.9}, (5, FINISH): {"line_share": 1.0}}
    book = black(points, changes=along)
    assert book.homes == {3}                                           # 5 est à 400 m de l'arrivée
    assert book.n_unwanted([START, 4, FINISH]) - book.n_unwanted([START, 3, FINISH]) == 1
    assert black(points).homes == {3, 4}                               # sans ligne : ceux qui sont assez près


def test_the_run_in_is_never_longer_than_needed():
    """Aucun poste à moins de 150 m de l'arrivée : seulement les trois plus proches, même si un plus lointain suit un chemin."""
    points = [(0, 0), (900, 900), (400, 0), (700, 900), (900, 690), (680, 900), (900, 500)]
    assert black(points, changes={(6, FINISH): {"line_share": 1.0}}).homes == {3, 4, 5}


def test_a_sprint_run_in_is_short_too():
    points = [(0, 0), (900, 900), (400, 0), (900, 800), (900, 600)]
    cat = catalog(points, color=Color.ORANGE, fmt=Format.SPRINT)
    assert Rulebook(cat, CourseBrief(Color.ORANGE, Format.SPRINT)).homes == {3}


def test_the_run_in_counts_the_way_around_the_block():
    """Bug du 24 décembre 2026 : 100 m à vol d'oiseau, mais tout un pâté de maisons à contourner."""
    points = [(0, 0), (900, 900), (400, 0), (900, 850), (900, 810)]
    cat = catalog(points, color=Color.ORANGE, fmt=Format.SPRINT, changes={(3, FINISH): {"route_m": 260.0}})
    assert Rulebook(cat, CourseBrief(Color.ORANGE, Format.SPRINT)).homes == {4}


def test_the_course_does_not_pass_the_finish_before_the_last_control():
    """Vu à la forêt de Caen le 24 décembre 2026 : du nord vers un dernier poste au sud de l'arrivée, puis retour."""
    points = [(0, 0), (900, 900), (890, 1200), (900, 800), (1200, 800)]
    book = black(points)
    assert book.folds_back(2, 3, FINISH) and not book.folds_back(4, 3, FINISH)
    assert not book.relaxed().folds_back(2, 3, FINISH)
    assert book.n_unwanted([START, 2, 3, FINISH]) - book.n_unwanted([START, 4, 3, FINISH]) == 1
    same = {(4, 3): {"arrives_by": ((905, 850),)}, (3, FINISH): {"leaves_by": ((900, 850),)}}
    assert black(points, changes=same).n_unwanted([START, 4, 3, FINISH]) == book.n_unwanted([START, 4, 3, FINISH]) + 1


def test_a_leg_does_not_pass_by_another_control():
    """Forêt de Caen, jaune : « 5 → 6, on repasse près de la 4, on a donc l'impression de faire un aller et retour »."""
    points = [(0, 0), (900, 900), (400, 0), (400, 300), (300, 280), (700, 250)]
    straight = black(points)
    assert not straight.passes_by([straight.leg(2, 3)], straight.leg(3, 5))
    book = black(points, routes={(4, 5): [(400, 268)]})
    assert book.passes_by([book.leg(3, 4)], book.leg(4, 5))                    # l'itinéraire passe à 32 m du poste 3
    assert not book.relaxed().passes_by([book.leg(3, 4)], book.leg(4, 5))
    later = [(0, 0), (900, 900), (400, 0), (400, 600), (800, 600), (430, 300)]
    book = black(later)
    assert book.passes_by([book.leg(2, 3), book.leg(3, 4)], book.leg(4, 5))    # le 5 est au bord du trait 2 → 3
    kept = Rulebook(book.catalog, CourseBrief(Color.NOIR, Format.MD, distance_km=(6.0, 8.0), required_ids=("p5",)))
    assert not kept.passes_by([kept.leg(2, 3), kept.leg(3, 4)], kept.leg(4, 5))


def test_a_complex_leg_may_use_another_control():
    """« Sur un interposte très complexe, passer par une balise (déjà prise ou à prendre plus tard) »."""
    points = [(0, 0), (900, 900), (500, 0), (500, 400), (0, 800), (1000, 800), (900, 300)]
    through = {(4, 5): [(500, 440)]}                                           # l'itinéraire passe à 40 m du poste 3, le trait à 400 m
    done = [(2, 3), (3, 6), (6, 4)]
    plain = black(points, routes=through)
    assert plain.passes_by([plain.leg(*k) for k in done], plain.leg(4, 5))
    book = black(points, routes=through, changes={(4, 5): {"choice": 0.8}})
    assert book.is_strategic(book.leg(4, 5))
    assert not book.passes_by([book.leg(*k) for k in done], book.leg(4, 5))    # déjà pris
    assert not book.passes_by([book.leg(4, 5), book.leg(5, 6)], book.leg(6, 3))   # à prendre plus tard
    assert book.passes_by([book.leg(3, 4)], book.leg(4, 5))                    # le poste d'avant : un aller et retour
    assert book.passes_by([book.leg(4, 5)], book.leg(5, 3))                    # celui d'après aussi
    stops = (0, 2, 3, 6, 4, 5, 1)
    assert book.landmarks(stops, 4) == (2,) and plain.landmarks(stops, 4) == ()
    assert book.reasons_fr(stops, 4)[0].startswith("passe près du poste 2, déjà pris")
    under = black([*points[:3], (500, 790), *points[4:]], changes={(4, 5): {"choice": 0.8}})
    assert under.passes_by([under.leg(*k) for k in done], under.leg(4, 5))     # un poste sous le trait reste refusé


def test_a_town_leg_does_not_run_straight_along_a_street():
    """« Sans intérêt, on longe la route » (traceur, 28 décembre 2026, Port-en-Bessin 8 → 9)."""
    points = [(0, 0), (900, 900), (400, 0), (400, 229), (800, 229), (800, 100)]
    changes = {(2, 3): {"route_m": 253.0, "choice": 0.0}, (3, 4): {"route_m": 440.0, "choice": 0.6}, (4, 5): {"route_m": 131.0, "choice": 0.0}}

    def town(**options):
        return Rulebook(catalog(points, color=Color.ORANGE, fmt=Format.SPRINT, **options), CourseBrief(Color.ORANGE, Format.SPRINT))

    book = town(changes=changes)
    assert book.follows_street(book.leg(2, 3))
    assert not book.follows_street(book.leg(3, 4))                             # un vrai choix
    assert not book.follows_street(book.leg(4, 5))                             # courte
    winding = town(changes=changes | {(2, 3): {"route_m": 300.0, "choice": 0.0}})
    assert not winding.follows_street(winding.leg(2, 3))                       # on tourne dans les rues
    assert book.n_unwanted([0, 2, 3, 4, 1]) == winding.n_unwanted([0, 2, 3, 4, 1]) + 1
    assert not book.relaxed().follows_street(book.leg(2, 3))
    kept = Rulebook(book.catalog, CourseBrief(Color.ORANGE, Format.SPRINT, required_ids=("p3",)))
    assert not kept.follows_street(kept.leg(2, 3))
    forest = black(points, changes=changes)
    assert not forest.follows_street(forest.leg(2, 3))


def test_a_leg_does_not_follow_a_road():
    """« 6-7 la route, non » (traceur, 28 décembre 2026)."""
    points = [(0, 0), (900, 900), (400, 0), (400, 500), (800, 500)]
    book = black(points, changes={(2, 3): {"road_m": 245.0}, (3, 4): {"road_m": 90.0}})
    assert book.follows_road(book.leg(2, 3)) and not book.follows_road(book.leg(3, 4))      # 90 m sur 400
    assert black(points).n_unwanted([0, 2, 3, 4, 1]) == book.n_unwanted([0, 2, 3, 4, 1]) - 1
    assert not book.relaxed().follows_road(book.leg(2, 3))
    assert book.reasons_fr([0, 2, 3, 4, 1], 1)[0] == "suit une route sur 245 m"
    kept = Rulebook(book.catalog, CourseBrief(Color.NOIR, Format.MD, distance_km=(6.0, 8.0), required_ids=("p3",)))
    assert not kept.follows_road(kept.leg(2, 3))
    town = catalog(points, color=Color.ORANGE, fmt=Format.SPRINT, changes={(2, 3): {"road_m": 245.0}})
    town = Rulebook(town, CourseBrief(Color.ORANGE, Format.SPRINT))
    assert not town.follows_road(town.leg(2, 3))


def test_an_easy_control_only_ends_the_course():
    """« Poste 17 sur un chemin, en violet bof » (traceur, 28 décembre 2026)."""
    points = [(0, 0), (900, 900), (400, 0), (400, 500), (800, 820)]
    cat = replace(black(points).catalog, easy=frozenset({3, 4}), fine=frozenset({2, 3}))
    ask = CourseBrief(Color.NOIR, Format.MD, distance_km=(6.0, 8.0))
    book, plain = Rulebook(cat, ask), black(points)
    stops = [START, 2, 3, 4, FINISH]
    assert book.n_unwanted(stops) == plain.n_unwanted(stops) + 1               # le 3 seulement : le 4 mène à l'arrivée
    assert book.relaxed().easy == frozenset()
    assert Rulebook(cat, replace(ask, required_ids=("p3",))).easy == {4}
    assert book.n_assets(stops) == plain.n_assets(stops) + 2                   # deux postes dans la zone la plus riche


def test_a_path_that_leads_to_the_control_makes_it_too_easy():
    """« Poste 12 trop près du chemin », « trop facile pour du violet » (traceur, 28 décembre 2026, Sainte-Anne)."""
    points = [(0, 0), (900, 900), (400, 0), (400, 500), (800, 820)]
    along = {(2, 3): {"path_ends_near": True}, (3, 4): {"path_ends_near": True}}
    cat = replace(black(points, changes=along).catalog, by_path=frozenset({3, 4}))
    ask = CourseBrief(Color.NOIR, Format.MD, distance_km=(6.0, 8.0))
    book, plain = Rulebook(cat, ask), black(points)
    stops = [START, 2, 3, 4, FINISH]
    assert book.n_unwanted(stops) == plain.n_unwanted(stops) + 1               # le 4 mène à l'arrivée
    assert not book.led_by_path(replace(book.leg(2, 3), path_ends_near=False))    # on arrive à travers bois
    assert not Rulebook(cat, replace(ask, required_ids=("p3",))).led_by_path(book.leg(2, 3))


def test_a_control_beside_the_finish_only_ends_the_course():
    """« 14 pas trop proche de l'arrivée ? » (traceur, 28 décembre 2026, Sainte-Anne)."""
    points = [(0, 0), (900, 900), (400, 0), (850, 830), (500, 700), (860, 900)]
    book = black(points)
    assert book.at_finish == {3, 5}
    beside, away = [START, 2, 3, 4, 5, FINISH], [START, 2, 4, 5, FINISH]
    near = [stops for stops in (beside, away) if book.at_finish.intersection(stops[2:-2])]
    assert near == [beside]
    assert book.n_unwanted(beside) == 1 + _without(book, "at_finish").n_unwanted(beside)
    assert Rulebook(book.catalog, replace(book.brief, required_ids=("p3",))).at_finish == {5}
    town = Rulebook(catalog(points, color=Color.ORANGE, fmt=Format.SPRINT), CourseBrief(Color.ORANGE, Format.SPRINT))
    assert town.at_finish == {5}                                       # en ville : 60 m


def town(points, color=Color.ORANGE, **options):
    return Rulebook(catalog(points, color=color, fmt=Format.SPRINT, **options), CourseBrief(color, Format.SPRINT))


def test_a_town_course_keeps_away_from_the_finish():
    """« Le risque c'est de pointer l'arrivée » (traceur, 30 décembre 2026, Sées : postes à 16 et 20 m)."""
    points = [(0, 0), (900, 900), (400, 0), (890, 885), (800, 500), (840, 850)]
    book = town(points, routes={(2, 4): [(900, 890)]})
    assert book.passes_finish(book.leg(2, 4)) and not book.passes_finish(book.leg(4, 5))
    assert not town(points, routes={(2, 4): [(900, 860)]}).passes_finish(book.leg(2, 4))
    beside = [START, 3, 4, 5, FINISH]                                  # en premier poste aussi : on ne part pas de là
    assert not book.first_at_finish and book.at_finish == {3}
    assert book.n_unwanted(beside) == 1 + _without(book, "at_finish").n_unwanted(beside)
    assert not Rulebook(book.catalog, replace(book.brief, required_ids=("p4",))).passes_finish(book.leg(2, 4))
    assert not Rulebook(book.catalog, book.brief, picky=False).at_finish


def test_a_town_course_does_not_pile_up_legs_without_choice():
    """L'orange moyen de Sées finissait par cinq jambes sans choix (30 décembre 2026)."""
    points = [(0, 0), (900, 900), (300, 0), (300, 300), (600, 300), (600, 600), (850, 850)]
    choice = {"choice": 0.9}
    book = town(points, changes={(4, 5): choice, (5, 6): choice})
    legs = [book.leg(a, b) for a, b in pairwise([START, 2, 3, 4, 5, 6, FINISH])]
    assert book.n_flat_runs(legs) == 1                                 # départ, 2, 3, 4 : trois jambes de suite
    assert book.n_flat_runs([book.leg(a, b) for a, b in pairwise([START, 2, 3, 6, FINISH])]) == 2       # et la dernière
    assert town(points, color=Color.BLEU).n_flat_runs(legs) == 0


def test_a_town_course_does_not_run_the_same_street_twice():
    """« On a l'impression de tourner en rond » (traceur, 30 décembre 2026)."""
    points = [(0, 0), (900, 900), (400, 0), (400, 300), (0, 300), (500, 0)]
    book = town(points, routes={(4, 5): [(0, 4), (400, 4)]})
    assert book.shared_m(book.leg(START, 2), book.leg(4, 5)) == pytest.approx(400, abs=12)
    assert book.goes_round([book.leg(START, 2)], book.leg(4, 5)) and not book.goes_round([book.leg(START, 2)], book.leg(2, 3))
    assert book.shared_total([book.leg(START, 2), book.leg(2, 3)]) == 0


def test_running_a_street_again_stays_very_rare():
    """« Ça doit rester très rare sinon c'est pénible à courir » (traceur, 30 décembre 2026, jaune de Sées : 148 m en deux tronçons)."""
    points = [(0, 0), (900, 900), (100, 0), (100, 300), (200, 300), (200, 0), (300, 0), (300, 300), (0, 300)]
    book = town(points, routes={(7, 8): [(300, 4), (0, 4)]})
    first, second, back = book.leg(START, 2), book.leg(5, 6), book.leg(7, 8)
    one, two = book.shared_m(first, back), book.shared_m(second, back)
    assert one >= 90 and two >= 90 and book.goes_round([first, second], back)
    legs = [first, book.leg(2, 3), book.leg(3, 4), book.leg(4, 5), second, book.leg(6, 7), back]
    assert book.reruns_too_much(legs) and not book.reruns_too_much(legs[:-1])
    kept = Rulebook(book.catalog, replace(book.brief, required_ids=("p8",)))
    assert not kept.goes_round([first, second], back) and not kept.reruns_too_much(legs)


def _without(book, name):
    """Le même livre de règles, sans celle-ci."""
    other = Rulebook(book.catalog, book.brief)
    other.__dict__[name] = frozenset()
    return other


def test_a_leg_along_a_path_without_choice_is_dull():
    """« Trop de chemin sur cet interposte » (traceur, 28 décembre 2026, Sainte-Anne)."""
    points = [(0, 0), (900, 900), (400, 0), (400, 300)]
    book = black(points, changes={(2, 3): {"path_m": 150.0}})
    leg = book.leg(2, 3)
    assert book.is_dull(leg) and not book.is_dull(replace(leg, choice=0.5)) and not book.is_dull(replace(leg, path_m=100.0))


def test_left_or_right_of_a_big_mass_is_sought():
    """« Je passe à l'ouest ou je passe à l'est » ; « à flanc ou […] remonter sur le chemin » (traceur, 28 décembre 2026)."""
    points = [(0, 0), (900, 900), (400, 0), (400, 500), (800, 820)]
    asks = {(START, 2): {"around_m2": 70_000.0}, (2, 3): {"around_m2": 20_000.0}, (3, 4): {"climb_gap_m": 12.0, "around_m2": 50_000.0}}
    book, plain = black(points, changes=asks), black(points)
    stops = [START, 2, 3, 4, FINISH]
    assert [sorted(book.questions(book.leg(a, b))) for a, b in pairwise(stops)] == [["masse"], [], ["masse", "relief"], []]
    assert book.n_assets(stops) == plain.n_assets(stops) + 2                   # chaque question compte une fois
    assert any("d'un côté ou de l'autre" in told for told in book.reasons_fr(stops, 0))
    assert any("12 m de montée" in told for told in book.reasons_fr(stops, 2))
    yellow = Rulebook(replace(book.catalog, spec=level_spec(Color.JAUNE, Format.MD)), CourseBrief(Color.JAUNE, Format.MD))
    assert not yellow.questions(book.leg(START, 2))                            # trop tôt : un choix simple suffit


def test_in_town_only_the_control_before_counts():
    points = [(0, 0), (900, 900), (400, 0), (400, 300), (700, 300), (410, 150)]
    book = Rulebook(catalog(points, color=Color.ORANGE, fmt=Format.SPRINT), CourseBrief(Color.ORANGE, Format.SPRINT))
    assert book.passes_by([book.leg(2, 3)], book.leg(3, 5))
    assert not book.passes_by([book.leg(2, 3), book.leg(3, 4)], book.leg(4, 5))


LONG = [(0, 0), (0, 1200), (300, 0), (300, 900), (0, 900), (0, 1100), (900, 900)]


def test_the_long_leg_needs_a_real_choice():
    """« Ce n'est que si la carte s'y prête » : sans vrai choix d'itinéraire, la longue jambe est à éviter."""
    stops = [START, 2, 3, 4, 5, FINISH]
    plain, rich = black(LONG), black(LONG, changes={(2, 3): {"choice": 0.8}})
    assert plain.is_long(plain.leg(2, 3)) and not plain.is_long(plain.leg(3, 4))
    assert plain.n_assets(stops) == 0 and plain.n_unwanted(stops) == 1
    assert rich.n_assets(stops) == 1 and rich.n_unwanted(stops) == 0
    road = black(LONG, changes={(2, 3): {"choice": 0.8, "easy": True}})      # suivre un chemin n'est pas un vrai choix
    assert road.n_assets(stops) == 0 and road.n_unwanted(stops) == 1


def test_the_long_leg_breaks_the_rhythm():
    """Une seule, pas au départ, et suivie d'une jambe deux fois plus courte."""
    choice = {(a, b): {"choice": 0.8} for a in range(7) for b in range(2, 7)}
    book = black(LONG, changes=choice)
    legs = [book.leg(a, b) for a, b in ((START, 2), (2, 3), (3, 4))]
    assert book.misplaced_long(legs) == 0
    assert book.misplaced_long(legs[1:]) == 1                                # dès le départ
    assert book.misplaced_long([legs[0], legs[1], book.leg(3, 6)]) == 1      # 600 m après 900 m
    assert book.misplaced_long([*legs, book.leg(4, 6), book.leg(6, 3)]) >= 1 # une deuxième


def test_a_long_distance_race_wants_two_long_legs():
    points = [(0, 0), (0, 300), (100, 0), (1700, 0), (1700, 400), (100, 400)]
    choice = {(a, b): {"choice": 0.8} for a in range(6) for b in range(2, 6)}
    cat = catalog(points, color=Color.NOIR, fmt=Format.LD, changes=choice)
    book = Rulebook(cat, CourseBrief(Color.NOIR, Format.LD, distance_km=(10, 14)))
    stops = [START, 2, 3, 4, 5, FINISH]
    assert book.n_assets(stops) == 2 and book.misplaced_long([book.leg(a, b) for a, b in pairwise(stops)]) == 0


def test_a_tenth_of_a_long_distance_race_is_already_a_long_leg():
    """10 à 15 % du circuit (guide IOF forêt, p. 12) ; sur 10 km, une jambe de 1 000 m compte, une de 900 m non."""
    cat = catalog([(0, 0), (0, 300), (100, 0), (1150, 0), (1150, 900)], color=Color.NOIR, fmt=Format.LD)
    book = Rulebook(cat, CourseBrief(Color.NOIR, Format.LD, distance_km=(8, 10)))
    assert book.is_long(book.leg(2, 3)) and not book.is_long(book.leg(3, 4))


def _long_race(points, km, **changes):
    choice = {(a, b): {"choice": 0.8} for a in range(len(points)) for b in range(2, len(points))}
    cat = catalog(points, color=Color.NOIR, fmt=Format.LD, changes=choice | changes)
    return Rulebook(cat, CourseBrief(Color.NOIR, Format.LD, distance_km=km))


def test_one_very_long_leg_is_worth_two():
    """« Plusieurs grands interpostes ou parfois un très grand interposte décisif » (traceur, 29 décembre 2026)."""
    book = _long_race([(0, 0), (0, 300), (100, 0), (1300, 0), (1300, 2000)], (9, 10))
    assert [book.long_weight(book.leg(a, b)) for a, b in ((START, 2), (2, 3), (3, 4))] == [0, 1, 2]
    short = _long_race([(0, 0), (0, 300), (100, 0), (1300, 0), (1300, 2000)], (8, 9))
    assert short.is_long(short.leg(3, 4)) and short.long_weight(short.leg(3, 4)) == 0      # plus de 20 % du circuit
    middle = black(LONG, changes={(2, 3): {"choice": 0.8}})
    assert middle.long_weight(middle.leg(2, 3)) == 1                        # une seule grande jambe en moyenne distance


def test_a_long_race_looks_for_a_choice_near_the_end():
    points = [(0, 0), (0, 300), (100, 0), (1300, 0), (1300, 500), (1300, -2500), (100, -2500)]
    book = _long_race(points, (6.0, 7.0))
    early, late = [START, 2, 3, FINISH], [START, 4, 5, 6, FINISH]
    assert book.is_strategic(book.leg(2, 3)) and book.is_strategic(book.leg(5, 6))
    assert not book.is_late_choice(book.leg(2, 3), 1300) and book.is_late_choice(book.leg(5, 6), 5600)
    assert book.n_assets(early) == 2 and book.n_assets(late) >= 3
    middle = Rulebook(replace(book.catalog, spec=level_spec(Color.NOIR, Format.MD)), CourseBrief(Color.NOIR, Format.MD, distance_km=(6.0, 7.0)))
    assert not middle.is_late_choice(middle.leg(5, 6), 5600)


def test_with_a_category_the_long_leg_is_a_share_of_the_likely_length():
    """Violet, 50 min : au plus 14 km si l'on ne courait que sur la route, mais 5,5 km à 10 min/km."""
    slow = {(a, b): {"time_s": 0.6 * d} for a, b, d in ((2, 3, 850.0), (3, 4, 400.0), (0, 2, 316.0))}
    cat = catalog([(0, 0), (0, 300), (100, 0), (950, 0), (950, 400)], color=Color.VIOLET, fmt=Format.LD, changes=slow)
    kept = {k: leg for k, leg in cat.legs.items() if k in slow}
    book = Rulebook(replace(cat, legs=kept), CourseBrief(Color.VIOLET, Format.LD, category="H16"))
    assert book.target.max_length_m > 12_000 and 4_000 < book.likely_length_m < 6_000
    assert book.is_long(book.leg(2, 3)) and not book.is_long(book.leg(3, 4))


def test_easy_levels_and_sprint_have_no_long_leg():
    green = Rulebook(catalog(LONG, color=Color.VERT), CourseBrief(Color.VERT, Format.MD))
    town = Rulebook(catalog(LONG, color=Color.ORANGE, fmt=Format.SPRINT), CourseBrief(Color.ORANGE, Format.SPRINT))
    assert not green.is_long(green.leg(2, 3)) and not town.is_long(town.leg(2, 3))


PARK = [(0, 0), (900, 0), (300, 0), (400, 300), (430, 300), (400, 330), (430, 330), (415, 260), (600, 0), (630, 0), (600, 30)]


def test_one_small_group_of_controls_is_allowed_in_sprint():
    """« Un petit amas de postes rapprochés (3 voire 4) dans une zone assez petite » : une fois, et à la suite."""
    town = catalog(PARK, color=Color.ORANGE, fmt=Format.SPRINT)
    assert c.CLUSTER not in broken(town, [START, 2, 3, 4, 6, 5, 8, FINISH], max_crossings=9)
    assert c.CLUSTER in broken(town, [START, 2, 7, 3, 4, 6, 5, 8, FINISH], max_crossings=9)               # cinq
    assert c.CLUSTER in broken(town, [START, 3, 4, 2, 8, 6, 5, FINISH], max_crossings=9)                  # pas à la suite
    assert c.CLUSTER in broken(town, [START, 3, 4, 6, 8, 9, 10, FINISH], max_crossings=9)                 # deux groupes
    assert c.CLUSTER in broken(town, [START, 2, 3, 4, 6, 8, FINISH], max_crossings=9, max_cluster=2)      # limite du traceur
    forest = catalog([(2 * x, 2 * y) for x, y in PARK])
    assert c.CLUSTER in broken(forest, [START, 2, 3, 4, 6, 8, FINISH], max_crossings=9)
    book = Rulebook(town, CourseBrief(Color.ORANGE, Format.SPRINT))
    assert book.n_assets([START, 2, 3, 4, 8, FINISH]) == 0


def test_the_small_group_should_confuse_the_runner():
    """Bayeux, 5-6-7 : « je les aurais fait se croiser afin de déboussoler le coureur » (traceur, 28 décembre 2026)."""
    sprint = CourseBrief(Color.ORANGE, Format.SPRINT)
    book = Rulebook(catalog(PARK, color=Color.ORANGE, fmt=Format.SPRINT), sprint)
    crossed, around = [START, 2, 3, 6, 4, 5, 8, FINISH], [START, 2, 3, 5, 6, 4, 8, FINISH]
    assert book.tangles(crossed) and book.n_assets(crossed) == 1
    assert not book.tangles(around) and book.n_assets(around) == 0
    assert book.loose_group(around) and not book.loose_group(crossed)
    legs = [book.leg(a, b) for a, b in pairwise(around)]
    assert book.n_flaws(legs) == 1 + sum(map(book.is_dull, legs)) + sum(book.goes_straight(a.a, a.b, b.b) for a, b in pairwise(legs))
    behind_a_hedge = catalog(PARK, color=Color.ORANGE, fmt=Format.SPRINT, routes={(3, 6): [(380, 360)]})
    assert not Rulebook(behind_a_hedge, sprint).tangles(crossed)


def test_town_and_forest_do_not_share_the_same_spirit():
    """En ville : un angle serré et des boucles qui se croisent vont bien ; une jambe sans question, non."""
    points = [(0, 0), (0, 50), (100, 100), (100, 0), (0, 100), (15, 0)]
    town = Rulebook(catalog(points, color=Color.ORANGE, fmt=Format.SPRINT), CourseBrief(Color.ORANGE, Format.SPRINT))
    forest = Rulebook(catalog(points), CourseBrief(Color.JAUNE, Format.MD))
    assert forest.folds_back(3, 4, 5) and not town.folds_back(3, 4, 5)
    one, two = town.leg(START, 2), town.leg(3, 4)
    assert forest.untidy(one, two) and not town.untidy(one, two)
    assert town.is_dull(one)
    assert not town.is_dull(replace(one, choice=0.5))
    assert not town.is_dull(replace(one, exit_bearing_deg=200.0))            # il faut sortir dans l'autre sens


def test_a_weak_short_leg_may_set_up_the_great_one():
    """« Une sorte de pré-poste avant de créer le chef d'œuvre », mais « le mieux étant d'avoir le max d'interpostes top »
    (traceur, 28 décembre 2026)."""
    points = [(0, 0), (900, 900), (300, 0), (500, 100), (500, 1000), (700, 1100), (700, 200)]
    weak = {k: {"easy": True} for k in ((2, 3), (4, 5))}
    great = {(3, 4): {"choice": 0.8}, (5, 6): {"choice": 0.8}}
    book = black(points, changes=weak | great)
    pre, big = book.leg(2, 3), book.leg(3, 4)
    assert book.is_dull(pre) and book.is_strategic(big) and book.sets_up(pre, big)
    assert not book.sets_up(replace(pre, straight_m=0.6 * big.straight_m), big)          # une liaison reste courte
    assert not book.sets_up(pre, replace(big, choice=0.1))                               # rien à préparer
    first = book.leg(START, 2)
    alone = black(points, changes=great)
    assert book.n_flaws([first, pre, big]) == alone.n_flaws([first, pre, big])
    twice = [first, pre, big, book.leg(4, 5), book.leg(5, 6)]
    clean = [alone.leg(leg.a, leg.b) for leg in twice]
    assert book.n_flaws(twice) == alone.n_flaws(clean) + 1                               # une seule fois en moyenne distance
    assert "prépare le grand choix qui suit" in book.reasons_fr([START, 2, 3, 4, FINISH], 1)
    assert "prépare le grand choix qui suit" not in alone.reasons_fr([START, 2, 3, 4, FINISH], 1)


def test_a_half_long_leg_without_choice_is_dull():
    book = black([(0, 0), (900, 0), (0, 350), (450, 350)])
    assert book.is_dull(book.leg(2, 3)) and not book.is_dull(book.leg(START, 2))
    assert not book.is_dull(replace(book.leg(2, 3), choice=0.4))
    assert book.is_dull(replace(book.leg(START, 2), easy=True))


def test_coming_back_the_same_way_is_avoided_in_town_too():
    points = [(0, 0), (0, 900), (400, 0), (400, 400)]
    same = {(START, 2): {"arrives_by": ((340, 0),)}, (2, 3): {"leaves_by": ((345, 5),)}}
    cat = catalog(points, color=Color.ORANGE, fmt=Format.SPRINT, changes=same)
    book = Rulebook(cat, CourseBrief(Color.ORANGE, Format.SPRINT))
    assert book.comes_back(book.leg(START, 2), book.leg(2, 3))


def test_only_two_controls_away_from_the_houses():
    """« Trop de postes dans des champs » (traceur, 28 décembre 2026, Port-en-Bessin)."""
    points = [(0, 0), (900, 0), (0, 300), (300, 500), (600, 500), (900, 300)]
    town = catalog(points, color=Color.ORANGE, fmt=Format.SPRINT)
    ask, stops = CourseBrief(Color.ORANGE, Format.SPRINT), [START, 2, 3, 4, 5, FINISH]
    base = Rulebook(town, ask).n_unwanted(stops)
    assert Rulebook(replace(town, outside=frozenset({2, 3})), ask).n_unwanted(stops) == base
    fields = replace(town, outside=frozenset({2, 3, 4, 5}))
    assert Rulebook(fields, ask).n_unwanted(stops) == base + 2
    chosen = replace(ask, required_ids=("p2", "p3"))                      # le traceur les a voulus
    assert Rulebook(fields, chosen).n_unwanted(stops) == Rulebook(town, chosen).n_unwanted(stops)


def test_a_basin_to_go_around_is_an_asset_in_town():
    points = [(0, 0), (900, 0), (0, 300), (300, 500), (600, 500)]
    around = {(2, 3): {"around_m2": 23_000.0}}
    ask, stops = CourseBrief(Color.ORANGE, Format.SPRINT), [START, 2, 3, 4, FINISH]
    port, town = (Rulebook(catalog(points, color=Color.ORANGE, fmt=Format.SPRINT, changes=x), ask) for x in (around, {}))
    assert port.n_assets(stops) == town.n_assets(stops) + 1
    assert "un bassin à passer d'un côté ou de l'autre" in port.reasons_fr(stops, 1)


def test_in_town_too_a_weak_leg_may_set_up_the_next():
    """« Si le poste 13 est là pour améliorer la qualité du futur 13-14 pourquoi pas, sinon bof » (traceur, 28 décembre 2026)."""
    points = [(0, 0), (900, 0), (0, 100), (0, 300), (100, 300)]
    great = catalog(points, color=Color.ORANGE, fmt=Format.SPRINT, changes={(2, 3): {"choice": 0.9}})
    book = Rulebook(great, CourseBrief(Color.ORANGE, Format.SPRINT))
    one, two, weak = book.leg(START, 2), book.leg(2, 3), book.leg(3, 4)
    assert book.is_dull(one) and book.sets_up(one, two) and book.max_setups == 1
    assert not book.sets_up(one, weak) and not book.sets_up(replace(one, straight_m=150.0), two)


def test_a_great_leg_may_be_crossed():
    """Dans trois des sept grandes jambes données en exemple par le traceur (28 décembre 2026), un autre trait la coupe."""
    points = [(0, 0), (900, 900), (300, 0), (300, 900), (0, 500), (600, 500)]
    great = black(points, changes={(2, 3): {"choice": 0.8}})
    one, two = great.leg(2, 3), great.leg(4, 5)
    assert great.lines_cross(one, two) and great.is_strategic(one) and not great.untidy(one, two)
    assert great.untidy(replace(one, choice=0.1), two)


def test_legs_without_choice_are_the_first_rule_to_give_way():
    """Sinon, faute de circuit, l'application laissait tomber aussi la distance à l'arrivée."""
    points = [(0, 0), (900, 900), (300, 0), (300, 300), (600, 300), (890, 885)]
    book = town(points)
    plainer = book.less_varied()
    legs = [book.leg(a, b) for a, b in pairwise([START, 2, 3, 4, FINISH])]
    assert book.n_flat_runs(legs) and not plainer.n_flat_runs(legs)
    assert plainer.at_finish == book.at_finish == {5} and not book.relaxed().at_finish
