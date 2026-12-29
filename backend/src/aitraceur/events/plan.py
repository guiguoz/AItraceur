"""Les circuits d'un événement avant le tracé : quelles catégories ensemble, et avec quels temps (étape 12.1)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from aitraceur.courses.model import TIME_TOLERANCE
from aitraceur.levels.ffco import Color, Levels, winner_time
from aitraceur.levels.formats import Format
from aitraceur.levels.pace import category_pace


@dataclass(frozen=True)
class CategoryFit:
    """Une catégorie sur un circuit : le temps que le règlement demande à son vainqueur, et celui qu'il ferait."""

    category: str
    asked_min: tuple[float, float] | None    # None : le règlement n'en dit rien
    color: Color | None                      # couleur demandée par le règlement
    estimated_min: float | None              # None : aucune course relevée ne donne son allure
    reliability: str | None

    @property
    def gap_min(self) -> float:
        """Minutes de trop (plus) ou de moins (moins) ; 0 dans la tolérance, ou si l'on ne sait pas."""
        if self.asked_min is None or self.estimated_min is None:
            return 0.0
        low, high = self.asked_min
        if (1 - TIME_TOLERANCE) * low <= self.estimated_min <= (1 + TIME_TOLERANCE) * high:
            return 0.0
        return self.estimated_min - (low if self.estimated_min < low else high)


def category_fits(
    levels: Levels, fmt: Format, categories: Sequence[str], reference_min: float | None = None,
) -> tuple[CategoryFit, ...]:
    """`reference_min` : durée du circuit à l'allure de référence. Sans elle, celle qui partage le mieux l'écart
    entre les catégories : si même celle-là ne convient pas, aucun circuit ne conviendra à toutes."""
    rows = [
        (c, winner_time(levels, fmt, int(c[1:])), category_pace(fmt, c)) for c in dict.fromkeys(categories)
    ]
    if reference_min is None:
        wanted = [sum(asked.minutes) / 2 / pace.factor for _, asked, pace in rows if asked and pace]
        reference_min = math.sqrt(min(wanted) * max(wanted)) if wanted else None
    return tuple(
        CategoryFit(
            category, asked and asked.minutes, asked and asked.color,
            reference_min * pace.factor if pace and reference_min is not None else None, pace and pace.reliability,
        )
        for category, asked, pace in rows
    )


def asked_colors(fits: Sequence[CategoryFit]) -> tuple[Color, ...]:
    """Couleurs que le règlement demande à ces catégories. Plus d'une : elles ne vont pas ensemble."""
    return tuple(dict.fromkeys(f.color for f in fits if f.color is not None))
