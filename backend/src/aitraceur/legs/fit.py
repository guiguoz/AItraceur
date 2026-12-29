"""Conformité d'une jambe à un niveau (étape 6.1) : permise ou non, et sinon quelle règle la refuse."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from aitraceur.levels.ffco import ORDER, Color, LevelSpec, level_spec
from aitraceur.levels.formats import Format
from aitraceur.levels.sites_filter import beside_line, site_verdict
from aitraceur.routes.context import guided_key
from aitraceur.routes.features import RouteFacts
from aitraceur.routes.leg import LegFacts
from aitraceur.sites.lines import LineIndex
from aitraceur.sites.model import Site

NO_ROUTE = "itineraire"
"""Motif de refus sans paramètre de niveau : on ne peut pas aller d'un poste à l'autre."""


@dataclass(frozen=True)
class FitConfig:
    """Tolérances de mesure (implementation) ; les limites elles-mêmes viennent du niveau."""

    offline_slack_m: float = 10.0          # une ligne quittée si peu n'est pas quittée
    slow_max_share: float = 0.10           # part de la jambe tolérée sur un terrain trop lent
    handrail_share: float = 0.80           # au-delà, l'itinéraire « suit » la ligne évidente
    own_attack_max_obviousness: int = 2    # poste évident sur une ligne : son propre point d'attaque
    simple_max_choices: int = 2            # choix « simple »


DEFAULT_FIT = FitConfig()


@dataclass(frozen=True)
class Violation:
    param: str                 # paramètre du niveau en cause, ou NO_ROUTE
    measured: object
    allowed: object
    detail_fr: str             # « 210 m sans ligne à suivre, 100 m au plus en bleu (choix du plan) »


@dataclass(frozen=True)
class Conformity:
    ok: bool
    violations: tuple[Violation, ...]
    reference_route: int | str | None   # rang de l'itinéraire physique, ou lignes suivies ("L1", "L1L2L3")


def leg_conformity(
    leg: LegFacts, a: Site, b: Site, spec: LevelSpec, lines: LineIndex | None,
    *, a_is_start: bool = False, config: FitConfig = DEFAULT_FIT,
) -> Conformity:
    """La jambe est-elle permise à ce niveau ? `lines` ne sert qu'en forêt. Le départ n'est pas un
    poste : `a_is_start` évite de le juger comme tel."""
    if not leg.routes:
        return Conformity(False, (Violation(NO_ROUTE, None, None, "aucun itinéraire entre les deux postes"),), None)
    sites = () if a_is_start else ((a, "poste de départ de la jambe"),)
    found = [v for site, name in (*sites, (b, "poste")) if (v := _site(site, name, spec, lines))]
    if spec.fmt is Format.SPRINT:
        reference = 0
        found += _town(leg, spec)
    else:
        reference = _reference(leg, spec)
        found += _forest(leg, reference_facts(leg, spec), b, spec, lines, config)
    return Conformity(not found, tuple(found), reference)


def reference_facts(leg: LegFacts, spec: LevelSpec) -> RouteFacts:
    """L'itinéraire sur lequel la jambe se juge à ce niveau. Il en faut au moins un."""
    reference = 0 if spec.fmt is Format.SPRINT else _reference(leg, spec)
    return leg.routes[0] if reference == 0 else leg.guided[reference]


def min_color(
    leg: LegFacts, a: Site, b: Site, fmt: Format, lines: LineIndex | None, *, a_is_start: bool = False,
) -> Color | None:
    """Le niveau le plus facile où la jambe est permise."""
    known = [Color.BLEU, Color.JAUNE, Color.ORANGE] if Format(fmt) is Format.SPRINT else ORDER
    return next(
        (c for c in known if leg_conformity(leg, a, b, level_spec(c, fmt), lines, a_is_start=a_is_start).ok), None,
    )


# ---------------------------------------------------------------------------
# Règles
# ---------------------------------------------------------------------------

def _reference(leg: LegFacts, spec: LevelSpec) -> int | str:
    """En vert et en bleu, le coureur reste sur les lignes s'il le peut ; ensuite il va au plus vite."""
    key = guided_key(spec.get("handrail_classes"))
    follows = spec.get("route_choice") in ("aucun", "sur lignes")
    return key if follows and leg.guided.get(key) is not None else 0


def _site(site: Site, name: str, spec: LevelSpec, lines: LineIndex | None) -> Violation | None:
    verdict = site_verdict(site, spec, lines)
    if verdict.allowed:
        return None
    return Violation(verdict.rule, site.id, spec.get(verdict.rule), f"{name} : {verdict.detail_fr}")


def _violation(spec: LevelSpec, name: str, measured: object, text: str) -> Violation:
    param = spec.param(name)
    return Violation(name, measured, param.value, f"{text} ({param.source_fr})")


def _forest(
    leg: LegFacts, route: RouteFacts, b: Site, spec: LevelSpec, lines: LineIndex, config: FitConfig,
) -> list[Violation]:
    color, classes = spec.color.value, spec.get("handrail_classes")
    found: list[Violation | None] = [_too_slow(route, spec, config), _offline(route, spec, config)]

    choice = spec.get("route_choice")
    if choice == "aucun":
        ratio, extra = leg.guided_alt_ratio.get(guided_key(classes)), spec.get("single_route_min_extra")
        if ratio is not None and ratio < 1 + extra:
            found.append(_violation(
                spec, "route_choice", ratio,
                f"un autre itinéraire ne prend que {ratio - 1:.0%} de temps en plus, {extra:.0%} au moins en {color}",
            ))
    elif choice == "sur lignes" and found[-1] is None:
        # Un bon itinéraire hors des lignes tenterait le coureur.
        cuts = [v for r in leg.routes[:leg.n_choices] if (v := _offline(r, spec, config))]
        if cuts:
            worst = max(cuts, key=lambda v: v.measured)
            found.append(_violation(
                spec, "route_choice", worst.measured,
                f"un itinéraire tout aussi rapide quitte les lignes sur {worst.measured:.0f} m",
            ))
    elif choice == "simple" and leg.n_choices > config.simple_max_choices:
        found.append(_violation(
            spec, "route_choice", leg.n_choices,
            f"{leg.n_choices} itinéraires se valent, {config.simple_max_choices} au plus en {color}",
        ))

    turns = spec.get("max_unmarked_turns_leg")
    if turns is not None and route.n_turns > turns:
        found.append(_violation(
            spec, "max_unmarked_turns_leg", route.n_turns,
            f"{route.n_turns} changements de direction sans poste, {turns} au plus en {color}",
        ))
    # Un petit objet collé à une ligne se trouve par elle, comme un poste posé dessus.
    beside = beside_line(b, spec, lines)
    found += [_attack(leg, b, spec, classes, lines, beside, config), _catching(leg, b, spec, classes, lines, beside)]
    if spec.get("handrail_fastest_forbidden"):
        fastest = leg.routes[0]
        share = fastest.on_line_m(("L1",)) / fastest.length_m if fastest.length_m else 0.0
        if share >= config.handrail_share:
            found.append(_violation(
                spec, "handrail_fastest_forbidden", share,
                f"l'itinéraire le plus rapide suit une ligne évidente sur {share:.0%} de sa longueur",
            ))
    return [v for v in found if v is not None]


def _too_slow(route: RouteFacts, spec: LevelSpec, config: FitConfig) -> Violation | None:
    allowed = spec.get("speed_classes_allowed")
    slow_m = route.length_m - route.in_speed_m(allowed)
    if slow_m <= config.slow_max_share * route.length_m:
        return None
    return _violation(
        spec, "speed_classes_allowed", slow_m,
        f"{slow_m:.0f} m sur un terrain trop difficile pour ce niveau, {config.slow_max_share:.0%} de la jambe au plus",
    )


def _offline(route: RouteFacts, spec: LevelSpec, config: FitConfig) -> Violation | None:
    """Le plus long passage sans ligne qui dépasse la limite."""
    limit = spec.get("max_offline_m")
    if limit is None:
        return None
    open_limit = spec.get("max_offline_open_m")
    worst = None
    # En terrain découvert, on voit la ligne suivante : c'est `open_limit` qui compte, s'il y en a un.
    for run in route.offline_runs(spec.get("handrail_classes"), spec.get("open_counts_as_handrail") and open_limit is None):
        seen = open_limit is not None and run.all_open and run.ends_on is not None
        allowed = open_limit if seen else limit
        if run.length_m > max(allowed, config.offline_slack_m) and (worst is None or run.length_m > worst[0]):
            worst = run.length_m, allowed, "max_offline_open_m" if seen else "max_offline_m"
    if worst is None:
        return None
    length, allowed, name = worst
    return _violation(
        spec, name, length, f"{length:.0f} m sans ligne à suivre, {allowed:g} m au plus en {spec.color.value}",
    )


def _on_line(site: Site, classes: Collection[str], lines: LineIndex) -> bool:
    return bool(set(site.line_classes) & set(classes)) or lines.nearest(site.xy, classes, 0.0) is not None


def _attack(
    leg: LegFacts, b: Site, spec: LevelSpec, classes: Collection[str], lines: LineIndex, beside: bool, config: FitConfig,
) -> Violation | None:
    limit = spec.get("attack_max_m")
    if limit is None or beside:
        return None
    if b.obviousness <= config.own_attack_max_obviousness and _on_line(b, classes, lines):
        return None
    point = leg.attack.get(spec.get("attack_max_obviousness"))
    if point is not None and point.dist_m <= limit:
        return None
    if limit == 0:
        text = "le poste n'est pas lui-même un point facile sur une ligne"
    elif point is None:
        text = f"pas de point d'attaque facile avant le poste ; il en faut un à {limit:g} m au plus"
    else:
        text = f"point d'attaque ({point.label_fr}) à {point.dist_m:.0f} m du poste, {limit:g} m au plus"
    return _violation(spec, "attack_max_m", point and point.dist_m, f"{text} en {spec.color.value}")


def _catching(
    leg: LegFacts, b: Site, spec: LevelSpec, classes: Collection[str], lines: LineIndex, beside: bool,
) -> Violation | None:
    # « absente » (violet) est une part des postes du circuit, pas une règle de jambe.
    if spec.get("catching_rule") != "exigée" or beside or _on_line(b, classes, lines):
        return None
    limit = spec.get("catching_max_m")
    dists = [s.dist_m for cls in classes if (s := leg.catching.get(cls)) is not None]
    if dists and min(dists) <= limit:
        return None
    text = f"ligne d'arrêt à {min(dists):.0f} m derrière le poste" if dists else "pas de ligne d'arrêt derrière le poste"
    return _violation(
        spec, "catching_max_m", min(dists, default=None), f"{text}, {limit:g} m au plus en {spec.color.value}",
    )


def _town(leg: LegFacts, spec: LevelSpec) -> list[Violation]:
    found = []
    turns, limit = leg.routes[0].n_turns, spec.get("max_turns_leg")
    if limit is not None and turns > limit:
        found.append(_violation(
            spec, "max_turns_leg", turns, f"{turns} changements de direction, {limit} au plus en {spec.color.value}",
        ))
    if spec.get("barrier_at_control") == "interdit" and leg.barrier_at_control:
        found.append(_violation(
            spec, "barrier_at_control", True, "le poste est collé à un infranchissable qui commande l'itinéraire",
        ))
    if any(leg.multi_level[:leg.n_choices]):
        found.append(_violation(
            spec, "multi_level", True, "un bon itinéraire passe par un endroit à plusieurs niveaux",
        ))
    return found
