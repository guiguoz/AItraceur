"""Temps du vainqueur par catégorie, par rapport à H21, à distance et dénivelé égaux.

Coefficients tirés de courses réelles (docs/plan/mesures/P6_temps_par_categorie.md). La couleur d'un
circuit ne dit rien de l'allure : la catégorie, si."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from aitraceur.levels.formats import Format

_FILE = Path(__file__).with_name("category_times.json")


@dataclass(frozen=True)
class CategoryPace:
    category: str              # « D16 »
    factor: float              # 1 pour H21
    n_races: int
    reliability: str           # « bonne », « moyenne », « faible » ou « référence »
    source_fr: str


@lru_cache(maxsize=1)
def _paces() -> Mapping[str, tuple[CategoryPace, ...]]:
    raw = json.loads(_FILE.read_text(encoding="utf-8"))
    return {
        domain: tuple(CategoryPace(source_fr=raw["source_fr"], **row) for row in raw[domain])
        for domain in ("forest", "sprint")
    }


def category_paces(fmt: Format) -> tuple[CategoryPace, ...]:
    """Les catégories connues, des plus jeunes aux plus âgées."""
    return _paces()[Format(fmt).domain]


def category_pace(fmt: Format, category: str) -> CategoryPace | None:
    """`None` si aucune course relevée ne renseigne cette catégorie (D/H10, par exemple)."""
    return next((p for p in category_paces(fmt) if p.category == category), None)
