"""Tracé des circuits d'un événement avec des postes communs (étape 12.3)."""

from dataclasses import replace
from itertools import pairwise

import pytest

from aitraceur.courses.assemble import propose
from aitraceur.courses.constraints import Rulebook
from aitraceur.events.trace import TraceConfig, trace_event
from aitraceur.legs.catalog import FINISH, START
from aitraceur.levels.ffco import load_levels
from tests.aitraceur.fixtures.catalogs import catalog
from tests.aitraceur.test_assemble import brief, scattered

LEVELS = load_levels()


def trace(cat, briefs, **config):
    return trace_event(cat, briefs, lambda pairs: cat, LEVELS, config=TraceConfig(**config))


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_circuits_share_controls_and_respect_the_rules(seed):
    cat, briefs = scattered(30, seed, side=1100), [brief(1.4, 2.0), brief(2.4, 3.0)]
    alone, together = trace(cat, briefs, share_gain=0.0), trace(cat, briefs, share_gain=0.3)
    assert None not in together.courses
    assert together.n_controls / together.n_visits < alone.n_controls / alone.n_visits
    for ask, course in zip(briefs, together.courses, strict=True):            # dans l'ordre des demandes
        assert not Rulebook(cat, ask, levels=LEVELS).violations(course.stops)
    short, long = ({*pairwise(c.stops)} for c in together.courses)
    assert not {(b, a) for a, b in short} & long                              # aucune jambe à l'envers
    assert together == trace(cat, briefs, share_gain=0.3)                     # même demande, mêmes circuits


def test_no_control_too_close_to_another_circuit():
    """Chaque poste a un voisin à 20 m : deux circuits prennent le même, jamais l'un et l'autre."""
    base = scattered(9, 2)
    points = [s.xy for s in base.sites]
    points += [(x + 20, y) for x, y in points[2:]]                            # à 20 m : trop près, quel que soit l'élément
    cat, briefs = catalog(points), [brief(1.4, 2.4), brief(1.2, 2.0)]
    found = trace(cat, briefs, share_gain=0.0)
    one, two = found.courses
    close = Rulebook(cat, briefs[0], levels=LEVELS).too_close
    assert not any(close[a, b] for a in one.controls for b in two.controls if a != b)


def test_the_gain_counts_only_shared_controls():
    cat = scattered(8, 1)
    book = Rulebook(cat, brief(1, 3), levels=LEVELS, taken=[2, 3], share_gain=0.2)
    assert book.shared_gain((START, 2, 4, 3, 5, FINISH)) == pytest.approx(0.1)
    assert book.relaxed().shared_gain((START, 2, FINISH)) == pytest.approx(0.2)
    assert Rulebook(cat, brief(1, 3), levels=LEVELS).shared_gain((START, 2, FINISH)) == 0


def test_an_impossible_circuit_does_not_stop_the_others():
    found = trace(scattered(20, 1), [brief(2.0, 3.0), brief(90.0, 100.0)])
    assert found.courses[0] is not None and found.courses[1] is None and "hors d'atteinte" in found.reasons_fr[1]
    assert found.n_visits == len(found.courses[0].controls)


def test_a_first_control_of_its_own():
    cat = scattered(30, 1, side=1100)
    a, b = trace(cat, [brief(2.0, 3.0), brief(1.6, 2.4)], share_gain=0.3).courses
    assert a.stops[1] != b.stops[1]
    # Un seul premier poste possible : on le partage plutôt que de renoncer.
    (first,) = {propose(Rulebook(cat, brief(2.0, 3.0, n_proposals=1), levels=LEVELS)).courses[0].stops[1]}
    narrow = replace(cat, legs={k: leg for k, leg in cat.legs.items() if k[0] != START or k[1] == first})
    assert {c.stops[1] for c in trace(narrow, [brief(2.0, 3.0), brief(1.6, 2.4)]).courses} == {first}
