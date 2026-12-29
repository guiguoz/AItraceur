"""Tracé des circuits d'un événement avec des postes communs (étape 12.3).

Un circuit après l'autre, du plus long au plus court : chacun préfère les postes déjà pris, s'interdit un poste trop proche
de l'un d'eux et ne reprend aucune jambe à l'envers. Puis chaque circuit est revu, les autres étant connus. Tous partagent le
même catalogue de jambes, donc la même couleur, le même départ et la même arrivée.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

import numpy as np

from aitraceur.courses.assemble import Assembly, propose
from aitraceur.courses.constraints import Rulebook
from aitraceur.courses.improve import Improver, pairs_around, worth
from aitraceur.courses.model import Course, CourseBrief
from aitraceur.courses.polish import polish
from aitraceur.legs.catalog import FINISH, START, LegCatalog
from aitraceur.levels.ffco import Levels

Widen = Callable[[set[tuple[int, int]]], LegCatalog]


@dataclass(frozen=True)
class TraceConfig:
    """source="implementation" """

    share_gain: float = 0.1          # note ajoutée à un circuit fait seulement de postes déjà pris par un autre
    n_reviews: int = 1               # fois où chaque circuit est revu, les autres étant connus


DEFAULT_TRACE = TraceConfig()


@dataclass(frozen=True)
class EventTrace:
    courses: tuple[Course | None, ...]       # dans l'ordre des demandes ; None si aucun circuit n'est possible
    reasons_fr: tuple[str | None, ...]

    @property
    def n_controls(self) -> int:
        """Postes à poser."""
        return len({i for c in self.courses if c for i in c.controls})

    @property
    def n_visits(self) -> int:
        """Postes qu'il faudrait si aucun circuit n'en partageait."""
        return sum(len(c.controls) for c in self.courses if c)


def trace_event(
    catalog: LegCatalog, briefs: Sequence[CourseBrief], widen: Widen, levels: Levels, *,
    config: TraceConfig = DEFAULT_TRACE, tell: Callable[[int, int], None] = lambda done, total: None,
) -> EventTrace:
    """`widen` ajoute au catalogue de départ les jambes demandées, sans changer les rangs des emplacements."""
    courses: list[Course | None] = [None] * len(briefs)
    reasons: list[str | None] = [None] * len(briefs)
    longest = sorted(range(len(briefs)), key=lambda k: -Rulebook(catalog, briefs[k], levels=levels).target.max_length_m)
    tried: set[tuple[int, int]] = set()
    total, done = len(briefs) * (1 + config.n_reviews), 0
    wide = catalog
    for k in longest:
        others = [c for c in courses if c is not None]
        found = _first_try(wide, briefs[k], others, levels, config)
        if found.courses:
            courses[k], reasons[k] = found.courses[0], found.reason_fr
            tried |= pairs_around(Rulebook(wide, briefs[k], levels=levels), found.courses)
            wide = widen(tried)
            courses[k] = _better(wide, briefs[k], courses[k], others, levels, config)
        else:
            reasons[k] = found.reason_fr
        tell(done := done + 1, total)
    for _ in range(config.n_reviews):
        for k in longest:
            if courses[k] is not None:
                others = [c for j, c in enumerate(courses) if c is not None and j != k]
                courses[k] = _better(wide, briefs[k], courses[k], others, levels, config)
            tell(done := done + 1, total)
    return EventTrace(tuple(courses), tuple(reasons))


def _first_try(wide, brief, others, levels, config) -> Assembly:
    """Un premier poste à soi, si cela ne demande pas de renoncer à ce que l'application évite de proposer."""
    tries = []
    for own_first in (True, False) if others else (False,):
        book = _beside(wide, brief, others, levels, config, own_first=own_first)
        tries.append(propose(book, improve=lambda course, book=book: polish(course, book)))
        if tries[-1].courses and tries[-1].reason_fr is None:
            break
    return next((t for t in tries if t.courses and t.reason_fr is None), next((t for t in tries if t.courses), tries[-1]))


def _better(wide, brief, course: Course, others, levels, config) -> Course:
    """Le circuit retouché ; tel quel s'il ne respecte plus les règles que lui imposent les autres."""
    book = _beside(wide, brief, others, levels, config, own_first=all(c.stops[1] != course.stops[1] for c in others))
    if any(book.leg(a, b) is None for a, b in pairwise(course.stops)):
        return course
    if book.n_unwanted(course.stops):
        book = book.relaxed()
    new = Improver(book)(course)
    return new if worth(book, new.stops) > worth(book, course.stops) else course


def _beside(
    catalog: LegCatalog, brief: CourseBrief, others: Sequence[Course], levels: Levels, config: TraceConfig, *, own_first: bool = False,
) -> Rulebook:
    """Les règles d'un circuit tracé à côté des autres : leurs postes attirent, ce qui en est trop près est écarté, leurs
    jambes ne se prennent pas à l'envers et, avec `own_first`, leur premier poste n'est pas le sien."""
    alone = Rulebook(catalog, brief, levels=levels)
    taken = sorted({i for c in others for i in c.controls})
    near = np.flatnonzero(alone.too_close[taken].any(axis=0)) if taken else []
    avoid = {catalog.sites[i].id for i in near if i not in taken and i not in (START, FINISH) and i not in alone.required}
    closed = {(b, a) for c in others for a, b in pairwise(c.stops)}
    if own_first:
        closed |= {(START, c.stops[1]) for c in others}
    legs = {pair: leg for pair, leg in catalog.legs.items() if pair not in closed}
    return Rulebook(
        replace(catalog, legs=legs), replace(brief, avoid_ids=tuple(sorted({*brief.avoid_ids, *avoid})), n_proposals=1),
        levels=levels, taken=taken, share_gain=config.share_gain,
    )
