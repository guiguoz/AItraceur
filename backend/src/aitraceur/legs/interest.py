"""Intérêt d'une jambe conforme (étape 6.2) : une note de 0 à 1, ses composantes et ses raisons.

Les poids sont un point de départ gelé pour toute la phase 6 ; la phase 9 les remplacera par un
modèle appris. Ils ne se règlent pas à l'œil (règles de travail §6)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

import shapely
from shapely.geometry import LineString

from aitraceur.legs.fit import reference_facts
from aitraceur.levels.ffco import Color, LevelSpec
from aitraceur.levels.formats import Format
from aitraceur.routes.features import RouteFacts
from aitraceur.routes.leg import LegFacts
from aitraceur.sites.model import Site

GREEN, BLUE, HARD_CHOICE, HARD_SEARCH, TOWN = "vert", "bleu", "choix", "recherche_de_postes", "sprint"


@dataclass(frozen=True)
class InterestConfig:
    """source="implementation" ; fondements dans le plan §6.2."""

    weights: Mapping[str, Mapping[str, float]] = MappingProxyType({
        GREEN: {"clarte": 0.6, "variete": 0.4},
        BLUE: {"choix": 0.2, "clarte": 0.4, "variete": 0.4},
        HARD_CHOICE: {"choix": 0.5, "lecture": 0.3, "approche": 0.2},
        HARD_SEARCH: {"choix": 0.2, "lecture": 0.3, "approche": 0.5},
        TOWN: {"choix": 0.6, "virages": 0.2, "obstacles": 0.2},
    })
    full_separation: float = 0.15       # écart entre deux itinéraires, en part de la jambe
    town_apart_m: tuple[float, float] = (25.0, 50.0)     # en ville, écart où le choix commence à compter, puis compte en entier
    town_off_share: tuple[float, float] = (0.3, 0.6)     # et part de l'itinéraire courue ailleurs que sur le plus rapide
    town_beside_m: float = 8.0          # plus près, on court au même endroit
    default_attack_m: float = 200.0     # quand le niveau ne limite pas le point d'attaque
    default_attack_obviousness: int = 3
    hardest_obviousness: int = 4
    full_turns: int = 6                 # quand le niveau ne limite pas les virages
    full_obstacles: int = 2
    full_variety: int = 3
    min_kind_share: float = 0.10        # part de la jambe en dessous de laquelle un terrain ne compte pas


DEFAULT_INTEREST = InterestConfig()


@dataclass(frozen=True)
class Interest:
    score: float                    # 0 à 1
    parts: Mapping[str, float]      # chaque composante, 0 à 1
    reasons_fr: tuple[str, ...]     # de la plus importante à la moins importante, jamais vide
    choice: float = 0.0             # vrai choix d'itinéraire, 0 à 1, même aux niveaux où il ne compte pas


def leg_interest(
    leg: LegFacts, b: Site, spec: LevelSpec, choice_eps: float, config: InterestConfig = DEFAULT_INTEREST,
) -> Interest:
    """Intérêt d'une jambe qui a au moins un itinéraire. `choice_eps` : écart de temps sous lequel un
    itinéraire est un choix (`RouteConfig`)."""
    route = reference_facts(leg, spec)
    weights = config.weights[_profile(spec)]

    def choice() -> Part:
        return (_town_choice if spec.fmt is Format.SPRINT else _choice)(leg, choice_eps, config)

    measure = {
        "choix": choice,
        "lecture": lambda: _reading(route),
        "approche": lambda: _approach(leg, b, spec, config),
        "clarte": lambda: _clarity(b),
        "variete": lambda: _variety(route, config),
        "virages": lambda: _turns(route, spec, config),
        "obstacles": lambda: _obstacles(leg, route, spec, config),
    }
    found = {name: measure[name]() for name in weights}
    parts = {name: value for name, (value, _) in found.items()}
    order = sorted(weights, key=lambda name: -weights[name] * parts[name])
    reasons = tuple(found[name][1] for name in order if parts[name] >= 0.5 and found[name][1])
    return Interest(
        score=sum(weights[name] * parts[name] for name in weights), parts=parts,
        reasons_fr=reasons or ("jambe de liaison",), choice=choice()[0],
    )


def _profile(spec: LevelSpec) -> str:
    if spec.fmt is Format.SPRINT:
        return TOWN
    return {Color.VERT: GREEN, Color.BLEU: BLUE}.get(spec.color, spec.emphasis)


# ---------------------------------------------------------------------------
# Composantes : (valeur de 0 à 1, raison à afficher si elle est forte)
# ---------------------------------------------------------------------------

Part = tuple[float, str]


def _choice(leg: LegFacts, choice_eps: float, config: InterestConfig) -> Part:
    best = leg.routes[0]
    if leg.n_choices < 2 or best.length_m <= 0:
        return 0.0, ""
    path, value, text = LineString(best.xy), 0.0, ""
    for other in leg.routes[1:leg.n_choices]:
        apart = float(shapely.distance(shapely.points(other.sample_xy), path).max())
        gap = other.time_s / best.time_s - 1
        mine = max(0.0, 1 - gap / choice_eps) * min(1.0, apart / (config.full_separation * leg.straight_m))
        if mine > value:
            value, text = mine, f"deux itinéraires à {gap * 100:.0f} % d'écart, séparés de {apart:.0f} m"
    return value, text


def _town_choice(leg: LegFacts, choice_eps: float, config: InterestConfig) -> Part:
    """En ville, deux rues vraiment différentes. Sur une jambe de 150 m, la mesure de la forêt prenait 25 m d'écart, un
    simple contournement, pour un grand choix : « où sont les choix ? » (traceur, 30 décembre 2026, Sées)."""
    best = leg.routes[0]
    if leg.n_choices < 2 or best.length_m <= 0:
        return 0.0, ""
    path, value, text = LineString(best.xy), 0.0, ""
    for other in leg.routes[1:leg.n_choices]:
        gaps = shapely.distance(shapely.points(other.sample_xy), path)
        apart, off = float(gaps.max()), float((gaps > config.town_beside_m).mean())
        gap = other.time_s / best.time_s - 1
        mine = max(0.0, 1 - gap / choice_eps) ** 0.5 * _ramp(apart, config.town_apart_m) * _ramp(off, config.town_off_share)
        if mine > value:
            value, text = mine, f"deux itinéraires à {gap * 100:.0f} % d'écart, séparés de {apart:.0f} m"
    return value, text


def _ramp(value: float, bounds: tuple[float, float]) -> float:
    low, high = bounds
    return min(1.0, max(0.0, (value - low) / (high - low)))


def _reading(route: RouteFacts) -> Part:
    longest = route.longest_same_line_m(("L1",))
    value = 1 - longest / route.length_m if route.length_m > 0 else 0.0
    return max(0.0, value), "il faut lire la carte jusqu'au poste"


def _approach(leg: LegFacts, b: Site, spec: LevelSpec, config: InterestConfig) -> Part:
    limit = spec.get("attack_max_m") or config.default_attack_m
    point = leg.attack.get(spec.get("attack_max_obviousness") or config.default_attack_obviousness)
    hardest = spec.get("site_max_obviousness") or config.hardest_obviousness
    far = 1.0 if point is None else min(1.0, point.dist_m / limit)
    text = "poste à chercher, sans point d'attaque proche" if point is None \
        else f"poste à chercher, à {point.dist_m:.0f} m du point d'attaque"
    return (min(1.0, b.obviousness / hardest) + far) / 2, text


def _clarity(b: Site) -> Part:
    decision = b.kind in ("jonction", "croisement")
    return (1.0, f"poste à un point de décision ({b.label_fr})") if decision else (0.5, "")


def _variety(route: RouteFacts, config: InterestConfig) -> Part:
    n = route.n_ground_kinds(config.min_kind_share)
    return min(1.0, n / config.full_variety), "terrain et lignes variés" if n >= config.full_variety else ""


def _turns(route: RouteFacts, spec: LevelSpec, config: InterestConfig) -> Part:
    limit = spec.get("max_turns_leg") or config.full_turns
    return min(1.0, route.n_turns / limit), f"{route.n_turns} changements de direction"


def _obstacles(leg: LegFacts, route: RouteFacts, spec: LevelSpec, config: InterestConfig) -> Part:
    if spec.color is Color.BLEU:
        return 0.0, ""                 # au niveau bleu, les obstacles sont à éviter (Méthode fédérale, p. 10)
    n = leg.n_obstacles + sum(route.crossings.values())
    return min(1.0, n / config.full_obstacles), f"{n} obstacle{'s' if n > 1 else ''} à contourner ou à franchir"
