"""Règles d'un circuit entier (étape 6.5), sur des catalogues dessinés à la main."""

import pytest
from shapely.geometry import LineString

from aitraceur.courses import constraints as c
from aitraceur.courses.constraints import Rulebook, count_crossings
from aitraceur.courses.model import CourseBrief
from aitraceur.legs.catalog import FINISH, START
from aitraceur.levels.ffco import Color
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
    points = [(0, 0), (900, 900), (400, 0), (400, 100), (400, 500), (500, 520), (800, 900)]
    black = CourseBrief(Color.NOIR, Format.MD)
    book = Rulebook(catalog(points, color=Color.NOIR), black)
    assert book.is_short(book.leg(2, 3)) and not book.is_short(book.leg(3, 4))
    assert book.n_unwanted([START, 2, 3, 5, FINISH]) == 0              # courte, mais après une longue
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


def test_the_last_control_leads_home_along_a_line():
    points = [(0, 0), (900, 900), (400, 0), (800, 800), (900, 600), (900, 500)]
    along = {(3, FINISH): {"line_share": 0.9}, (5, FINISH): {"line_share": 1.0}}
    book = Rulebook(catalog(points, color=Color.NOIR, changes=along), CourseBrief(Color.NOIR, Format.MD))
    assert book.homes == {3}                                           # 5 est à 400 m de l'arrivée
    assert book.n_unwanted([START, 2, 4, FINISH]) == 1
    without = Rulebook(catalog(points, color=Color.NOIR), CourseBrief(Color.NOIR, Format.MD))
    assert without.homes == {2, 3, 4, 5}
