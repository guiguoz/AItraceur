"""Emplacements admis à un niveau (étape 4.4)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from aitraceur.levels.ffco import LevelSpec
from aitraceur.levels.formats import Format
from aitraceur.sites.lines import LineIndex
from aitraceur.sites.model import Site

_LINE_NAMES = {"L1": "ligne nette (chemin, mur, clôture, rivière…)"}


@dataclass(frozen=True)
class SiteVerdict:
    allowed: bool
    rule: str | None = None       # paramètre qui refuse
    detail_fr: str = ""           # « difficulté 4, au plus 2 en vert (Méthode fédérale, p. 4) »


_ALLOWED = SiteVerdict(True)


def site_verdict(site: Site, spec: LevelSpec, lines: LineIndex | None) -> SiteVerdict:
    """Le site convient-il à ce niveau ? Sinon, la première règle qui le refuse, et sa source.
    `lines` ne sert qu'en forêt."""
    rules = _SPRINT_RULES if spec.fmt is Format.SPRINT else _FOREST_RULES
    beside = rules is _FOREST_RULES and beside_line(site, spec, lines)
    for name, check in rules:
        param = spec.param(name)
        if param.value is None or (beside and name in _WAIVED_BESIDE_LINE):
            continue
        problem = check(site, param.value, spec, lines)
        if problem:
            return SiteVerdict(False, name, f"{problem} ({param.source_fr})")
    return _ALLOWED


def beside_line(site: Site, spec: LevelSpec, lines: LineIndex | None) -> bool:
    """Objet isolé (arbre, rocher…) collé à une ligne que ce niveau sait suivre : elle y mène."""
    dist = spec.get("site_beside_line_m")
    return dist is not None and site.kind == "ponctuel" and lines.nearest(site.xy, spec.get("handrail_classes"), dist) is not None


_WAIVED_BESIDE_LINE = ("site_max_obviousness", "site_on_line", "site_max_dist_to_line_m")


def _too_hard(site: Site, limit: int, spec: LevelSpec, lines: LineIndex | None) -> str | None:
    if site.obviousness > limit:
        return f"difficulté {site.obviousness}, au plus {limit} en {spec.color.value}"
    return None


def _off_line(site: Site, cls: str, spec: LevelSpec, lines: LineIndex | None) -> str | None:
    # « Choisir des postes faciles : bâtiment, jonction ou croisement de chemins »
    if cls in site.line_classes or (site.family == "batiment" and site.kind == "coin"):
        return None
    return f"pas sur une {_LINE_NAMES.get(cls, f'ligne {cls}')}"


def _far_from_line(site: Site, limit_m: float, spec: LevelSpec, lines: LineIndex | None) -> str | None:
    classes = spec.get("handrail_classes")
    # Une jonction est sur ses lignes : son point est la moyenne de bouts de chemin proches.
    if set(site.line_classes) & set(classes) or lines.nearest(site.xy, classes, limit_m) is not None:
        return None
    return f"à plus de {limit_m:g} m d'une ligne à suivre" if limit_m else "pas sur une ligne à suivre"


def _in_reentrant(site: Site, rule: str, spec: LevelSpec, lines: LineIndex | None) -> str | None:
    return f"rentrant : trop fin à lire en {spec.color.value}" if rule == "écartés" and site.kind == "rentrant" else None


def _look_alikes(site: Site, limit: int, spec: LevelSpec, lines: LineIndex | None) -> str | None:
    if site.n_similar_objects > limit:
        return f"{site.n_similar_objects} éléments semblables tout près, au plus {limit} en {spec.color.value}"
    return None


def _on_two_levels(site: Site, rule: str, spec: LevelSpec, lines: LineIndex | None) -> str | None:
    return "passage sur deux niveaux" if site.rejected == "multi_niveaux" else None


_Check = Callable[[Site, object, LevelSpec, LineIndex | None], "str | None"]

_FOREST_RULES: tuple[tuple[str, _Check], ...] = (
    ("site_max_obviousness", _too_hard),
    ("site_on_line", _off_line),
    ("site_max_dist_to_line_m", _far_from_line),
    ("site_reentrants", _in_reentrant),
)
_SPRINT_RULES: tuple[tuple[str, _Check], ...] = (
    ("site_max_obviousness", _too_hard),
    ("site_max_similar_nearby", _look_alikes),
    ("multi_level", _on_two_levels),
)

