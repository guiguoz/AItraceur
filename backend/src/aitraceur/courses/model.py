"""Ce que le traceur demande, et un circuit (étape 6.4)."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from aitraceur.legs.catalog import LegEntry
from aitraceur.levels.ffco import Color, Levels, LevelSpec, winner_time
from aitraceur.levels.formats import Format
from aitraceur.levels.pace import category_pace
from aitraceur.relief.slope import effort_m
from aitraceur.routes.config import CostConfig

TIME_TOLERANCE = 0.10
"""Écart admis autour d'un temps du vainqueur donné sans fourchette (choix du plan)."""

_FALLBACK = "le circuit suit la distance de sa couleur."


@dataclass(frozen=True)
class CourseBrief:
    """La demande. Avec une catégorie, le temps du vainqueur fixe la longueur ; sans elle, c'est la
    fourchette de distance de la couleur (Guide des circuits de couleur)."""

    color: Color
    fmt: Format
    category: str | None = None                       # « H21 », « D16 »…
    minutes: tuple[float, float] | None = None        # temps du vainqueur demandé ; défaut : règlement
    distance_km: tuple[float, float] | None = None    # sans catégorie ; défaut : fourchette du Guide
    n_controls: tuple[int, int] | None = None
    required_ids: tuple[str, ...] = ()                # à passer dans cet ordre
    avoid_ids: tuple[str, ...] = ()
    max_cluster: int | None = None                    # défaut : règles de circuit
    max_crossings: int | None = None
    n_proposals: int = 3
    seed: int = 0


@dataclass(frozen=True)
class Target:
    """La grandeur qui fixe la longueur du circuit, et sa fourchette."""

    kind: str                    # « temps » (s), « effort » (m, 100 m de montée = 1 km) ou « course » (m)
    low: float
    high: float
    max_length_m: float          # longueur au-delà de laquelle le circuit dépasse sûrement la fourchette
    factor: float                # temps de la catégorie ÷ temps de référence
    source_fr: str
    warnings: tuple[str, ...] = ()

    @property
    def cost(self) -> Callable[[LegEntry], float]:
        """Ce qu'une jambe ajoute au total. Les distances du Guide sont celles que l'on annonce, « sous
        le trait » (traceur, 23 décembre 2026), pas celles que l'on court."""
        if self.kind == "temps":
            return lambda leg: leg.time_s * self.factor
        if self.kind == "effort":
            return lambda leg: effort_m(leg.straight_m, leg.climb_m or 0.0)
        return lambda leg: leg.straight_m

    def show(self, value: float) -> str:
        return f"{value / 60:.0f} min" if self.kind == "temps" else f"{value / 1000:.1f} km".replace(".", ",")


def target_of(brief: CourseBrief, spec: LevelSpec, levels: Levels, cost: CostConfig | None = None) -> Target:
    cost = cost or CostConfig()
    warnings = []
    if brief.category is not None:
        pace = category_pace(brief.fmt, brief.category)
        official = winner_time(levels, brief.fmt, int(brief.category[1:]))
        minutes = brief.minutes or (official and official.minutes)
        if pace is None:
            warnings.append(f"Aucune course relevée ne donne l'allure en {brief.category} : {_FALLBACK}")
        elif minutes is None:
            warnings.append(f"Le règlement ne donne pas de temps du vainqueur en {brief.category} : {_FALLBACK}")
        else:
            low, high = minutes
            if low == high:
                low, high = low * (1 - TIME_TOLERANCE), high * (1 + TIME_TOLERANCE)
            source = "demande du traceur" if brief.minutes else official.citation.ref_fr
            fastest = pace.factor * cost.pace_ref_s_per_m / max(cost.speed_ratio.values())
            return Target("temps", low * 60, high * 60, high * 60 / fastest, pace.factor, source)
    low, high = brief.distance_km or spec.distance_km
    source = "demande du traceur" if brief.distance_km else spec.distance_citation.ref_fr
    return Target(spec.distance_kind, low * 1000, high * 1000, high * 1000, 1.0, source, tuple(warnings))


@dataclass(frozen=True)
class Course:
    stops: tuple[int, ...]               # rangs dans le catalogue : départ, postes, arrivée
    site_ids: tuple[str, ...]
    legs: tuple[LegEntry, ...]           # la dernière, balisée, mène à l'arrivée
    length_m: float                      # annoncée, « sous le trait », arrivée comprise
    run_m: float                         # à courir, par les itinéraires
    climb_m: float | None                # None si le relief n'est pas connu partout
    time_s: float                        # à l'allure de la catégorie, ou de référence sans catégorie
    score: float
    parts: Mapping[str, float]
    warnings: tuple[str, ...] = ()

    @property
    def controls(self) -> tuple[int, ...]:
        return self.stops[1:-1]
