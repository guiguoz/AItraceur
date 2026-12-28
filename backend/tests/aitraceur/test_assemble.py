"""Assemblage et retouche des circuits (étapes 6.6 et 6.7)."""

import math
from dataclasses import replace
from itertools import pairwise, permutations

import numpy as np
import pytest

from aitraceur.courses.assemble import (
    DEFAULT_ASSEMBLE,
    Assembler,
    assemble,
    propose,
    similarity,
)
from aitraceur.courses.constraints import Rulebook
from aitraceur.courses.model import CourseBrief
from aitraceur.courses.polish import alternatives_at, best_legs_from, polish
from aitraceur.legs.catalog import FINISH, START
from aitraceur.levels.ffco import Color, level_spec
from aitraceur.levels.formats import Format
from tests.aitraceur.fixtures.catalogs import catalog
from tests.aitraceur.test_catalog import Forest


def scattered(n, seed, side=900.0, **options):
    """`n` postes au hasard, à 100 m au moins les uns des autres, et des jambes d'intérêt inégal."""
    rng = np.random.default_rng(seed)
    points = [(side / 2, 0.0), (side / 2, 60.0)]
    while len(points) < n + 2:
        xy = tuple(rng.uniform(0, side, 2).tolist())
        if min(math.dist(xy, p) for p in points) > 100:
            points.append(xy)
    changes = {
        (a, b): {"interest": float(rng.uniform())}
        for a in range(n + 2) for b in range(1, n + 2) if a not in (b, FINISH)
    }
    return catalog(points, changes=changes, **options)


def brief(low, high, **options):
    return CourseBrief(Color.JAUNE, Format.MD, distance_km=(low, high), **options)


def test_finds_the_best_course():
    """Sur six postes, tous les circuits s'énumèrent : l'assembleur trouve le meilleur."""
    cat = scattered(6, seed=4)
    ask = brief(1.5, 2.5, n_controls=(3, 5), n_proposals=1)
    book = Rulebook(cat, ask)
    every = [(START, *order, FINISH) for n in (3, 4, 5) for order in permutations(range(2, 8), n)]
    allowed = [stops for stops in every if not book.violations(stops) and not book.n_unwanted(stops)]
    assert len(allowed) > 5

    def value(course):                       # un défaut du tracé se paie pendant la recherche
        return course.score - DEFAULT_ASSEMBLE.drawing_cost * book.n_flaws(course.legs)

    best = max(value(book.course(stops)) for stops in allowed)
    found = assemble(cat, ask).courses
    assert value(found[0]) == pytest.approx(best)
    free = assemble(cat, ask, replace(DEFAULT_ASSEMBLE, drawing_cost=0.0)).courses
    assert free[0].score == pytest.approx(max(book.course(stops).score for stops in allowed))


def test_the_last_leg_does_not_run_past_the_finish():
    """Le meilleur circuit irait au dernier poste 3 en passant devant l'arrivée ; on y va par le 4."""
    points = [(0, 0), (900, 900), (700, 1300), (900, 790), (1200, 500)]
    changes = {(2, 3): {"interest": 0.99}, (START, 2): {"interest": 0.9}}
    cat = catalog(points, changes=changes)
    ask = brief(1.0, 4.0, n_controls=(2, 2), n_proposals=1)
    book = Rulebook(cat, ask)
    stops = assemble(cat, ask).courses[0].stops
    assert stops == (START, 4, 3, FINISH) and book.folds_back(2, 3, FINISH)


@pytest.mark.parametrize("seed", range(4))
def test_proposals_respect_every_rule_and_differ(seed):
    cat = scattered(28, seed, side=1500)
    ask = brief(3.0, 4.0, seed=seed)
    result = assemble(cat, ask)
    assert len(result.courses) == 3 and result.reason_fr is None
    book = Rulebook(cat, ask)
    for course in result.courses:
        assert book.violations(course.stops) == []
    for one, two in ((0, 1), (0, 2), (1, 2)):
        assert similarity(result.courses[one].stops, result.courses[two].stops) <= DEFAULT_ASSEMBLE.max_similarity


def test_spacing_removes_the_forbidden_course():
    """Deux rochers à 45 m, chacun très intéressant : jamais ensemble."""
    points = [(0, 0), (0, 60), (400, 0), (445, 0), (400, 400), (800, 300), (100, 450)]
    changes = {(a, b): {"interest": 0.95} for a in range(7) for b in (2, 3) if a not in (b, FINISH)}
    cat = catalog(points, labels={2: "rocher", 3: "rocher"}, changes=changes)
    result = assemble(cat, brief(1.2, 3.0, n_controls=(3, 5)))
    assert result.courses
    assert all(not {2, 3} <= set(c.stops) for c in result.courses)


def test_required_and_avoided_controls():
    cat = scattered(28, 1, side=1500)
    result = assemble(cat, brief(3.0, 4.5, required_ids=("p9", "p20", "p5"), avoid_ids=("p7", "p8")))
    assert result.courses
    for course in result.courses:
        places = [course.site_ids.index(i) for i in ("p9", "p20", "p5")]
        assert places == sorted(places)
        assert not {"p7", "p8"} & set(course.site_ids)


@pytest.mark.parametrize("temperature", [0.0, 0.3])
def test_same_seed_same_courses(temperature):
    cat, config = scattered(28, 2, side=1500), replace(DEFAULT_ASSEMBLE, temperature=temperature)
    one, two = (assemble(cat, brief(3.0, 4.0, seed=7), config) for _ in range(2))
    assert [c.stops for c in one.courses] == [c.stops for c in two.courses]


def test_winner_time_sets_the_length():
    cat = scattered(40, 3, side=2500)
    slow, fast = (
        assemble(cat, CourseBrief(Color.JAUNE, Format.MD, category=c, minutes=(20, 24), n_controls=(4, 20), n_proposals=1)).courses[0]
        for c in ("D50", "H21")
    )
    assert 20 * 60 <= slow.time_s <= 24 * 60 and 20 * 60 <= fast.time_s <= 24 * 60
    assert fast.length_m > 1.5 * slow.length_m


def _few_open_controls():
    """Violet : un tiers des postes doit être sans ligne d'arrêt. Ici un poste sur quatre, et les jambes
    qui y mènent sont les moins intéressantes."""
    cat = scattered(30, seed=2, side=2000.0, color=Color.VIOLET)
    legs = {
        (a, b): replace(leg, interest=0.1, has_catching=False) if b % 4 == 0 else leg for (a, b), leg in cat.legs.items()
    }
    return replace(cat, legs=legs), CourseBrief(Color.VIOLET, Format.MD, distance_km=(4.5, 5.5), n_controls=(12, 15))


def test_a_scarce_kind_of_control_is_collected_on_the_way():
    cat, ask = _few_open_controls()
    assert not assemble(cat, ask, replace(DEFAULT_ASSEMBLE, open_cost=0.0, beam_width=50)).courses
    found = assemble(cat, ask, replace(DEFAULT_ASSEMBLE, beam_width=50)).courses
    assert found and not Rulebook(cat, ask).violations(found[0].stops)


def test_why_there_is_no_course():
    cat = scattered(6, 4)
    assert "ne quitte le départ" in assemble(replace_legs(cat, lambda a, b: a != START), brief(1, 2)).reason_fr
    too_far = assemble(cat, brief(30, 40))
    assert too_far.courses == ()
    assert too_far.reason_fr.startswith("Longueur minimale hors d'atteinte") and "30,0 km" in too_far.reason_fr


def replace_legs(cat, keep):
    return replace(cat, legs={key: leg for key, leg in cat.legs.items() if keep(*key)})


def test_real_catalogue_gives_a_valid_course():
    """Carte `bois()` en jaune, circuit court : au moins un circuit, sans règle enfreinte."""
    ask = brief(0.8, 1.6, n_controls=(3, 8), max_cluster=3, max_crossings=3)
    cat = Forest(Color.JAUNE).catalog()
    result = assemble(cat, ask)
    assert result.courses, result.reason_fr
    for course in result.courses:
        assert Rulebook(cat, ask).violations(course.stops) == []


# --- Retouches ---

@pytest.fixture(scope="module")
def drawn():
    cat = scattered(28, 5, side=1500)
    book = Rulebook(cat, brief(3.0, 4.0, required_ids=("p6",)))
    return book, propose(book).courses[-1]


def test_polish_never_makes_it_worse(drawn):
    book, course = drawn
    better = polish(course, book)
    assert better.score >= course.score
    assert book.violations(better.stops) == []
    assert "p6" in better.site_ids


def test_alternatives_change_one_control(drawn):
    book, course = drawn
    every = {k: alternatives_at(course, k, book) for k in range(1, len(course.stops) - 1)}
    place, found = max(every.items(), key=lambda item: len(item[1]))
    assert found
    for other in found:
        changed = [k for k, (a, b) in enumerate(zip(course.stops, other.stops, strict=True)) if a != b]
        assert changed == [place]
        assert book.violations(other.stops) == []
    assert [c.score for c in found] == sorted((c.score for c in found), reverse=True)
    assert alternatives_at(course, course.site_ids.index("p6"), book) == []      # poste imposé
    with pytest.raises(ValueError):
        alternatives_at(course, len(course.stops) - 1, book)


def test_step_by_step():
    points = [(0, 0), (0, 60), (400, 0), (420, 0), (400, 400), (800, 300)]
    book = Rulebook(catalog(points), brief(1, 2))
    assert {leg.b for leg in best_legs_from(book, START)} == {2, 3, 4, 5}
    assert {leg.b for leg in best_legs_from(book, 4, placed=(2,))} == {5}        # 3 est à 20 m de 2
    assert len(best_legs_from(book, START, k=2)) == 2


def test_course_totals():
    cat = scattered(28, 6, side=1500)
    course = assemble(cat, brief(3.0, 4.0)).courses[0]
    assert course.run_m == pytest.approx(sum(leg.route_m for leg in course.legs))
    assert course.length_m == pytest.approx(sum(leg.straight_m for leg in course.legs))
    assert [(leg.a, leg.b) for leg in course.legs] == list(pairwise(course.stops))


def test_the_line_never_folds_back_on_itself():
    """Au poste 2, le trait vers le 3 revient sur le départ, mais l'itinéraire part de l'autre côté :
    permis dans un circuit du traceur, jamais proposé."""
    points = [(0, 0), (0, 60), (0, 500), (20, 150), (500, 500), (500, 100)]
    changes = {(2, 3): {"exit_bearing_deg": 0.0, "interest": 0.99}}
    cat = catalog(points, changes=changes)
    ask = brief(1.0, 3.5, n_controls=(3, 4))
    book = Rulebook(cat, ask)
    assert book.folds_back(START, 2, 3) and not book.folds_back(START, 2, 4)
    assert not book.turns_back(cat.legs[START, 2], cat.legs[2, 3])
    result = assemble(cat, ask)
    assert result.courses
    for course in result.courses:
        assert not any(book.folds_back(*three) for three in zip(course.stops, course.stops[1:], course.stops[2:], strict=False))
        for place in range(1, len(course.stops) - 1):
            for new in alternatives_at(course, place, book):
                assert not any(book.folds_back(*three) for three in zip(new.stops, new.stops[1:], new.stops[2:], strict=False))


@pytest.mark.parametrize("seed", range(3))
def test_proposals_have_nothing_unwanted(seed):
    """Beaucoup de postes proches, tous plus intéressants, et des jambes le long d'une route : deux jambes courtes au plus, et la fin le long d'une ligne."""
    rng = np.random.default_rng(seed)
    cat = scattered(40, seed, side=1300)
    legs = {k: replace(leg, interest=0.95 if leg.straight_m < 150 else 0.4) for k, leg in cat.legs.items()}
    legs = {k: replace(leg, interest=1.0, road_m=200.0) if rng.uniform() < 0.1 else leg for k, leg in legs.items()}
    ends = {a: replace(leg, line_share=float(rng.uniform() < 0.4)) for a, leg in cat.to_finish.items()}
    cat = replace(cat, spec=level_spec(Color.NOIR, Format.MD), legs=legs, to_finish=ends)
    corner = frozenset(i for i, s in enumerate(cat.sites) if i > FINISH and max(s.xy) < 450)
    cat = replace(cat, easy=frozenset(rng.choice(range(2, 42), 6, replace=False).tolist()), fine=corner)
    ask = CourseBrief(Color.NOIR, Format.MD, distance_km=(4.0, 5.0), seed=seed)
    book = Rulebook(cat, ask)
    result = propose(book, improve=lambda course: polish(course, book))
    assert result.courses
    for course in result.courses:
        assert book.n_unwanted(course.stops) == 0
        assert sum(leg.straight_m < 150 for leg in course.legs[:-1]) <= 2
        assert course.controls[-1] in book.homes
        assert not book.easy.intersection(course.controls[:-1])
    assert max(book.n_fine(course.controls) for course in result.courses) >= min(2, len(corner - cat.easy))


def test_a_small_map_still_gives_a_course_and_says_why():
    """Que des jambes de 100 m : trop courtes pour ce que l'application préfère, mais il n'y a que cela."""
    points = [(0, 0), (0, 100), *((100 * x, 100 * y) for x in range(1, 5) for y in range(4))]
    legs = [(a, b) for a in range(18) for b in range(2, 18) if a not in (b, FINISH) and math.dist(points[a], points[b]) < 145]
    cat = catalog(points, color=Color.NOIR, legs=legs)
    result = assemble(cat, CourseBrief(Color.NOIR, Format.MD, distance_km=(0.5, 1.0), n_proposals=1))
    assert result.courses and "très courtes" in result.reason_fr


def test_a_weak_leg_is_forgiven_once_before_a_great_one():
    """« Un pré-poste avant de créer le chef d'œuvre », une seule fois en moyenne distance (traceur, 28 décembre 2026)."""
    rng = np.random.default_rng(3)
    points = [(750.0, 0.0), (750.0, 60.0), *(tuple(rng.uniform(0, 1600, 2).tolist()) for _ in range(30))]
    n = len(points)
    changes = {
        (a, b): {"interest": float(rng.uniform()), "easy": bool(rng.uniform() < 0.4), "choice": float(rng.uniform())}
        for a in range(n) for b in range(1, n) if a not in (b, FINISH)
    }
    cat = catalog(points, color=Color.NOIR, changes=changes)
    book = Rulebook(cat, CourseBrief(Color.NOIR, Format.MD, distance_km=(4.0, 6.0)))
    seen = []

    class Watched(Assembler):
        def _keep(self, noted):
            seen.extend(state for *_, state in noted)
            return super()._keep(noted)

    Watched(book).run(np.random.default_rng(0))
    assert all(state.n_flaws == book.n_flaws(state.legs) for state in seen)        # le compte au fil de l'eau est le bon
    assert {state.n_setups for state in seen} == {0, 1}


def test_the_search_goes_and_gets_the_leg_across_the_basin():
    """« Il aurait fallu […] créer un choix qui traverse le bassin » (traceur, 28 décembre 2026, Port-en-Bessin). Cette
    jambe fait un grand détour : sans rien pour l'attirer, la recherche passe à côté."""
    rng = np.random.default_rng(3)
    points = [(0.0, 0.0), (0.0, 60.0)] + [(x + rng.uniform(-20, 20), y + rng.uniform(-20, 20)) for x in range(80, 700, 110) for y in range(0, 500, 110)]
    across = max(((a, b) for a in range(2, len(points)) for b in range(2, len(points)) if a != b and 250 < math.dist(points[a], points[b]) < 300),
                 key=lambda p: points[p[0]][0] + points[p[1]][0])
    # Ailleurs, on tourne dans les rues : une ville où tout va droit n'offrirait que des jambes « qui longent la route ».
    streets = {
        (a, b): {"route_m": 1.25 * math.dist(points[a], points[b])}
        for a in range(len(points)) for b in range(1, len(points)) if a not in (b, 1)
    }
    changes = streets | {across: {"around_m2": 23_000.0, "route_m": 600.0, "interest": 0.5, "choice": 0.8}}
    ask = CourseBrief(Color.ORANGE, Format.SPRINT, distance_km=(2.0, 3.0), n_proposals=1)

    def takes_it(marked):
        cat = catalog(points, color=Color.ORANGE, fmt=Format.SPRINT, changes=changes | {across: changes[across] | ({} if marked else {"around_m2": 0.0})})
        return across in pairwise(assemble(cat, ask).courses[0].stops)

    assert takes_it(True) and not takes_it(False)
