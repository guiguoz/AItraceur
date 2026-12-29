"""Retouches d'un circuit (étape 6.7) : finition, « un autre poste ici », mode pas à pas."""

from __future__ import annotations

from collections.abc import Collection, Iterator
from itertools import pairwise

from aitraceur.courses.constraints import Rulebook
from aitraceur.courses.model import Course
from aitraceur.legs.catalog import START, LegEntry

_MAX_PASSES = 3


def polish(course: Course, book: Rulebook) -> Course:
    """Remplace un poste à la fois tant que la note monte, que toutes les règles tiennent et que le
    tracé n'a ni plus de défauts (`n_flaws`) ni moins d'atouts (`n_assets`). Un circuit qui enfreint déjà
    une règle est rendu tel quel : ce n'est pas un travail de finition."""
    if book.violations(course.stops):
        return course
    for _ in range(_MAX_PASSES):
        before = course
        for place in range(1, len(course.stops) - 1):
            flaws, assets = book.n_flaws(course.legs), book.n_assets(course.stops)
            better = next(
                (c for c in _replacements(course, place, book)
                 if book.n_flaws(c.legs) <= flaws and book.n_assets(c.stops) >= assets), None,
            )
            if better and better.score + book.shared_gain(better.stops) > course.score + book.shared_gain(course.stops) + 1e-9:
                course = better
        if course is before:
            break
    return course


def alternatives_at(course: Course, place: int, book: Rulebook, k: int = 5) -> list[Course]:
    """Les `k` meilleurs circuits où seul ce poste change. `place` : 1 pour le premier poste."""
    if not 1 <= place < len(course.stops) - 1:
        raise ValueError(f"Pas de poste {place} dans ce circuit.")
    return [new for new, _ in zip(_replacements(course, place, book), range(k), strict=False)]


def _replacements(course: Course, place: int, book: Rulebook) -> Iterator[Course]:
    """Circuits permis où un autre emplacement prend cette place, du mieux noté au moins bien."""
    stops = course.stops
    if stops[place] in book.required:
        return
    before, after = stops[place - 1], stops[place + 1]
    avoided = set(book.brief.avoid_ids)
    tried, unwanted = [], book.n_unwanted(stops)
    for leg in book.catalog.leaving(before):
        if leg.b in stops or book.catalog.sites[leg.b].id in avoided or book.leg(leg.b, after) is None:
            continue
        new = (*stops[:place], leg.b, *stops[place + 1:])
        if any(book.folds_back(*new[k - 1:k + 2]) for k in (place - 1, place, place + 1) if 1 <= k < len(new) - 1):
            continue
        if book.n_unwanted(new) > unwanted:
            continue
        tried.append((-book.total(book.parts([book.leg(a, b) for a, b in pairwise(new[:-1])])), new))
    for _, new in sorted(tried):
        if not book.violations(new):
            yield book.course(new)


def best_legs_from(book: Rulebook, last: int, placed: Collection[int] = (), k: int = 8) -> list[LegEntry]:
    """Mode pas à pas : les jambes les plus intéressantes au départ de `last`, vers des postes assez
    loin de ceux qui sont déjà posés (`placed`, départ compris)."""
    placed = {START, last, *placed}
    avoided = set(book.brief.avoid_ids)
    fit = [
        leg for leg in book.catalog.leaving(last)
        if leg.b not in placed and book.catalog.sites[leg.b].id not in avoided
        and not any(book.too_close[leg.b, i] for i in placed)
    ]
    return sorted(fit, key=lambda leg: (-leg.interest, leg.b))[:k]
