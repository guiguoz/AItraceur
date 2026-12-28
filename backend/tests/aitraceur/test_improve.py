"""Seconde recherche autour des circuits proposés (étape 6.10)."""

from collections import Counter
from dataclasses import replace

import numpy as np
import pytest

from aitraceur.courses.assemble import DEFAULT_ASSEMBLE, Assembler, propose, similarity
from aitraceur.courses.constraints import Rulebook
from aitraceur.courses.improve import Improver, pairs_around, second_look, worth
from aitraceur.legs.catalog import FINISH, START
from tests.aitraceur.test_assemble import brief, scattered


def sparse(cat, seed, share=0.3):
    """Le même catalogue avec une partie des jambes seulement, comme le vrai."""
    rng = np.random.default_rng(seed)
    return replace(cat, legs={k: leg for k, leg in cat.legs.items() if rng.uniform() < share or k[0] == START})


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_finished_course_is_worth_what_the_assembler_says(seed):
    book = Rulebook(scattered(20, seed), brief(2.0, 3.0))
    search = Assembler(book)
    found = search.run(np.random.default_rng(0), Counter())
    exact = 0
    for value, stops in found[:20]:
        legs = book.course(stops).legs[:-1]
        if sum(leg.route_m for leg in legs) / len(legs) <= search.max_mean_leg_m:
            assert worth(book, stops) == pytest.approx(value)
            exact += 1
        else:                    # l'assembleur se méfie des jambes longues en cours de route ; le circuit fini, lui, est permis
            assert worth(book, stops) > value
    assert exact > 5


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_second_look_is_better_and_breaks_no_rule(seed):
    whole = scattered(30, seed, side=1100)
    small = Rulebook(sparse(whole, seed), brief(2.0, 3.0, seed=seed))
    found = propose(small)
    asked = []

    def widen(pairs):
        asked.append(pairs)
        wanted = pairs | {pair[::-1] for pair in pairs}
        return replace(whole, legs={k: leg for k, leg in whole.legs.items() if k in small.catalog.legs or k in wanted})

    book, better = second_look(small, found, widen)
    assert len(better.courses) == len(found.courses) > 1
    before, after = ([worth(book, c.stops) for c in result.courses] for result in (found, better))
    assert max(after) >= max(before) and sum(after) > sum(before)
    for k, course in enumerate(better.courses):
        assert not book.violations(course.stops) and not book.n_unwanted(course.stops)
        assert all(similarity(course.stops, other.stops) <= DEFAULT_ASSEMBLE.max_similarity for other in better.courses[k + 1:])
    assert second_look(small, found, widen)[1] == better
    assert asked[0] and all(a < b and FINISH not in (a, b) and (a, b) not in small.catalog.legs for a, b in asked[0])


def test_required_and_avoided_controls_are_respected():
    cat = scattered(30, 5, side=1100)
    kept, unwanted = cat.sites[7].id, cat.sites[9].id
    ask = brief(2.0, 3.0, required_ids=(kept,), avoid_ids=(unwanted,), n_proposals=1)
    book = Rulebook(sparse(cat, 5), ask)
    found = propose(book)
    wide, better = second_look(book, found, lambda pairs: cat)
    assert kept in better.courses[0].site_ids and unwanted not in better.courses[0].site_ids
    assert worth(wide, better.courses[0].stops) > worth(wide, found.courses[0].stops)
    assert not {9} & {i for pair in pairs_around(book, found.courses) for i in pair}


def test_a_course_that_breaks_a_rule_is_left_alone():
    cat = scattered(20, 1)
    book = Rulebook(cat, brief(2.0, 3.0))
    short = book.course((START, 2, FINISH))
    assert book.violations(short.stops) and Improver(book)(short) is short
