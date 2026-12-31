"""Seconde recherche (étape 6.10) : l'assembleur pose les postes l'un après l'autre et ne revient jamais en arrière.
Ici, on reprend un circuit fini, on en retire quelques postes qui se suivent et on cherche mieux entre les deux bouts."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise

import numpy as np

from aitraceur.courses.assemble import (
    DEFAULT_ASSEMBLE,
    AssembleConfig,
    Assembly,
    similarity,
)
from aitraceur.courses.constraints import FINE_WANTED, Rulebook
from aitraceur.courses.model import Course
from aitraceur.legs.catalog import FINISH, START, LegCatalog


@dataclass(frozen=True)
class ImproveConfig:
    """source="implementation" """

    max_removed: int = 3             # postes qui se suivent, retirés d'un coup
    tried: int = 40                  # remplacements essayés à chaque endroit, les plus prometteurs d'abord
    max_rounds: int = 6              # tours complets du circuit
    around_m: float = 220.0          # où chercher un autre poste, autour de chaque poste d'un circuit
    neighbours: int = 8              # emplacements regardés autour de chaque poste, lui compris


DEFAULT_IMPROVE = ImproveConfig()


def worth(book: Rulebook, stops: Sequence[int], config: AssembleConfig = DEFAULT_ASSEMBLE) -> float:
    """La valeur que l'assembleur donne à un circuit fini : sa note, ses atouts, ses défauts."""
    legs = [book.leg(a, b) for a, b in pairwise(stops)]
    asked = frozenset().union(*map(book.questions, legs[:-1]))
    n_fine = min(book.n_fine(stops[1:-1]), FINE_WANTED)
    others = book.n_assets(stops) - book.n_fine(stops[1:-1]) - ("bassin" in asked) - book.n_traps(legs[:-1])
    return (
        book.total(book.parts(legs[:-1])) + config.asset_gain * others + config.basin_gain * ("bassin" in asked)
        + config.fine_gain * n_fine + config.trap_gain * book.n_traps(legs[:-1]) - config.drawing_cost * book.n_flaws(legs)
        - config.shared_cost * book.shared_total(legs) / sum(leg.route_m for leg in legs)
    )


def pairs_around(book: Rulebook, courses: Sequence[Course], config: ImproveConfig = DEFAULT_IMPROVE) -> set[tuple[int, int]]:
    """Les jambes qui manquent au catalogue autour de ces circuits : d'un poste, ou d'un voisin, au suivant ou à un voisin
    du suivant, et de même en sautant un poste. Le catalogue n'en a qu'une sur quatre environ."""
    avoided = {i for i, s in enumerate(book.catalog.sites) if s.id in set(book.brief.avoid_ids)}
    out = np.array(sorted({START, FINISH} | avoided | book.easy), int)
    found: set[tuple[int, int]] = set()
    for course in courses:
        around = []
        for stop in course.stops[:-1]:
            dist = book.dist[stop].copy()
            dist[out] = math.inf
            dist[stop] = 0.0
            near = np.argsort(dist, kind="stable")[:config.neighbours]
            around.append([stop] if stop == START else [int(i) for i in near if dist[i] <= config.around_m])
        for gap, n in ((1, config.neighbours), (2, config.neighbours // 2)):
            for here, there in zip(around, around[gap:], strict=False):
                found.update((min(a, b), max(a, b)) for a in here[:n] for b in there[:n] if a != b)
    return {pair for pair in found if pair not in book.catalog.legs and pair[::-1] not in book.catalog.legs}


class Improver:
    def __init__(self, book: Rulebook, config: ImproveConfig = DEFAULT_IMPROVE) -> None:
        self.book, self.config = book, config
        avoided = set(book.brief.avoid_ids)
        out = {i for i, s in enumerate(book.catalog.sites) if s.id in avoided} | (book.easy - book.homes) | {START, FINISH}
        n = len(book.catalog.sites)
        self.pull = np.full((n, n), -math.inf)       # ce que promet chaque jambe ; -∞ si elle n'existe pas ou ne convient pas
        for (a, b), leg in book.catalog.legs.items():
            if b not in out and not book.follows_road(leg) and not book.follows_street(leg) and not book.passes_finish(leg):
                sought = book.is_strategic(leg) + len(book.questions(leg)) + book.may_trap(leg)
                self.pull[a, b] = leg.interest + DEFAULT_ASSEMBLE.asset_pull / 2 * sought
        for a, leg in book.catalog.to_finish.items():
            if a in book.homes:
                self.pull[a, FINISH] = leg.interest

    def __call__(self, course: Course) -> Course:
        """Le circuit, retouché tant que sa valeur monte sans enfreindre une règle ni prendre un défaut que l'application
        évite. Même circuit, même résultat."""
        book, stops = self.book, tuple(course.stops)
        if book.violations(stops):
            return course
        value, unwanted = worth(book, stops), book.n_unwanted(stops)
        for _ in range(self.config.max_rounds):
            before = stops
            for removed in range(self.config.max_removed + 1):
                for place in range(1, len(stops)):
                    if place + removed < len(stops):             # le circuit peut raccourcir en route
                        stops, value = self._better(stops, value, unwanted, place, removed)
            if stops == before:
                break
        return course if stops == tuple(course.stops) else book.course(stops)

    def _better(
        self, stops: tuple[int, ...], value: float, unwanted: int, place: int, removed: int,
    ) -> tuple[tuple[int, ...], float]:
        """Le meilleur circuit où les `removed` postes à partir de `place` laissent la place à autant, un de moins ou un de plus."""
        gone, best = stops[place:place + removed], (stops, value)
        if set(gone) & set(self.book.required):
            return best
        free = np.ones(len(self.pull), bool)
        free[[i for i in stops if i not in gone]] = False
        for n in range(max(0, removed - 1), min(removed + 1, self.config.max_removed) + 1):
            for way in self._ways(stops[place - 1], stops[place + removed], n, free):
                new = (*stops[:place], *way, *stops[place + removed:])
                if way == gone or (note := worth(self.book, new)) <= best[1] + 1e-9:
                    continue
                if self.book.n_unwanted(new) <= unwanted and not self.book.violations(new):
                    best = new, note
        return best

    def _ways(self, a: int, b: int, n: int, free: np.ndarray) -> list[tuple[int, ...]]:
        """Suites de `n` postes libres de `a` à `b`, toutes jambes connues : celles qui promettent le plus d'intérêt."""
        pull = self.pull
        if n == 0:
            return [()] if pull[a, b] > -math.inf else []
        firsts, lasts = (np.flatnonzero(free & (p > -math.inf)) for p in (pull[a], pull[:, b]))
        if n == 1:
            both = np.intersect1d(firsts, lasts)
            return [(int(both[k]),) for k in self._top(pull[a, both] + pull[both, b])]
        if not len(firsts) or not len(lasts):
            return []
        middle = None
        if n == 2:
            between = pull[np.ix_(firsts, lasts)].copy()
        else:                                        # trois postes : entre les deux bouts, le meilleur seulement
            inner = np.flatnonzero(free)
            via = pull[np.ix_(firsts, inner)][:, None, :] + pull[np.ix_(inner, lasts)].T[None, :, :]
            middle = inner[via.argmax(axis=2)]
            between = via.max(axis=2)
        between[self.book.too_close[np.ix_(firsts, lasts)]] = -math.inf
        total = between + pull[a, firsts][:, None] + pull[lasts, b][None, :]
        found = []
        for k in self._top(total.ravel()):
            i, j = divmod(int(k), len(lasts))
            inside = () if middle is None else (int(middle[i, j]),)
            found.append((int(firsts[i]), *inside, int(lasts[j])))
        return found

    def _top(self, value: np.ndarray) -> np.ndarray:
        order = np.argsort(-value, kind="stable")[:self.config.tried]
        return order[value[order] > -math.inf]


def second_look(
    book: Rulebook, found: Assembly, widen: Callable[[set[tuple[int, int]]], LegCatalog],
    max_similarity: float = DEFAULT_ASSEMBLE.max_similarity,
) -> tuple[Rulebook, Assembly]:
    """Cherche mieux autour de chaque circuit proposé. `widen` ajoute au catalogue les jambes demandées, sans changer les
    rangs des emplacements. Un circuit devenu trop semblable à un autre reste comme il était."""
    if not found.courses:
        return book, found
    wider = Rulebook(widen(pairs_around(book, found.courses)), book.brief, levels=book.levels, score=book.score, picky=book.picky, varied=book.varied)
    improver, courses = Improver(wider), list(found.courses)
    for k, course in enumerate(courses):
        better = improver(course)
        if all(similarity(better.stops, other.stops) <= max_similarity for m, other in enumerate(courses) if m != k):
            courses[k] = better
    return wider, replace(found, courses=tuple(sorted(courses, key=lambda c: (-c.score, c.stops))))
