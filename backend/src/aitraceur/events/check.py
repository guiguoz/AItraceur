"""« Vérifier l'ensemble » : ce que les circuits d'un même événement se font les uns aux autres (étape 12.1).

Chaque circuit est jugé à part par `courses/check.py`. Ici, seulement ce que l'on ne voit pas circuit par circuit :
deux postes trop proches sur deux circuits, des coureurs qui se croisent, un premier poste commun. Une faute est
contraire à un texte ; le reste est à regarder, et ses seuils sont des choix du plan.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from itertools import combinations, pairwise

import shapely
from shapely.geometry import LineString

from aitraceur.courses.constraints import angle
from aitraceur.courses.remarks import SAME_WAY_M, shared_against, track
from aitraceur.events.plan import CategoryFit, asked_colors
from aitraceur.legs.catalog import LegEntry
from aitraceur.levels.ffco import Color, CourseRules, Levels
from aitraceur.levels.formats import Format
from aitraceur.routes.timefield import XY
from aitraceur.sites.model import Site

CLOSE, APART, BOTH_WAYS, OPPOSITE, FIRST, COLORS, LEVELS, TURN = (
    "postes_proches", "poste_en_double", "deux_sens", "approche_opposee", "premier_poste_commun", "couleurs_manquantes",
    "niveaux", "sens_rotation",
)

SAME_PLACE_M = 1.0           # au-delà, l'export vers OCAD donne deux numéros (io/iofxml.py)
MAX_NAMES = 4                # circuits nommés dans une même phrase (implementation)
MIN_COMPACTNESS = 0.15       # 4πA/P² : en dessous, un circuit ne tourne dans aucun sens net (mesuré à Saint-Sever 2026)


@dataclass(frozen=True)
class EventCourse:
    name: str
    color: Color
    fits: tuple[CategoryFit, ...]
    sites: tuple[Site, ...]                  # départ, postes, arrivée
    drawn: tuple[XY, ...]                    # là où le traceur les a posés
    legs: tuple[LegEntry | None, ...]        # entre eux ; None sans itinéraire


@dataclass(frozen=True)
class Stop:
    course: int              # rang du circuit
    place: int               # 0 : départ


@dataclass(frozen=True)
class Finding:
    rule: str
    is_fault: bool
    detail_fr: str
    source_fr: str
    stops: tuple[Stop, ...] = ()
    merge: bool = False      # ces postes gagneraient à n'en faire qu'un


@dataclass(frozen=True)
class SharedPlace:
    """Un poste du terrain et les circuits qui y passent."""

    site: Site
    stops: tuple[Stop, ...]

    @property
    def courses(self) -> frozenset[int]:
        return frozenset(s.course for s in self.stops)


@dataclass(frozen=True)
class EventCheck:
    findings: tuple[Finding, ...]            # les fautes d'abord
    places: tuple[SharedPlace, ...]          # postes à poser, départs et arrivées non compris

    @property
    def n_visits(self) -> int:
        """Postes que l'on poserait si aucun circuit n'en partageait."""
        return sum(len(p.courses) for p in self.places)

    @property
    def n_single(self) -> int:
        return sum(len(p.courses) == 1 for p in self.places)


def check_event(
    courses: Sequence[EventCourse], fmt: Format, levels: Levels, *, color_event: bool = False,
    run_m: Callable[[Site, Site], float] | None = None,
) -> EventCheck:
    """`color_event` : une journée de circuits de couleur, et non un championnat. `run_m` : distance à courir entre deux
    postes, demandée en ville seulement."""
    source = {rule: levels.citations[key].ref_fr for rule, key in levels.events.findings.items()}
    rules = levels.course_rules[fmt]
    places = _places([c.sites[1:-1] for c in courses], first=1)
    starts = _places([c.sites[:1] for c in courses], first=0)
    both_ways, told = _both_ways(courses, source[BOTH_WAYS])
    found = [
        *_apart(courses, places),
        *_close(courses, places, starts, rules, source[CLOSE], run_m),
        *_levels(courses, source[LEVELS]),
        *(_missing_colors(courses, levels, source[COLORS]) if color_event and fmt is not Format.SPRINT else ()),
        *_turn(courses, source[TURN]),
        *both_ways,
        *_opposite(courses, places, rules, source[OPPOSITE], told),
        *_first(courses, places, source[FIRST]),
    ]
    return EventCheck(tuple(sorted(found, key=lambda f: not f.is_fault)), places)


# ---------------------------------------------------------------------------
# Postes
# ---------------------------------------------------------------------------

def _places(sites: Sequence[Sequence[Site]], *, first: int) -> tuple[SharedPlace, ...]:
    """Les mêmes emplacements, réunis ; `sites` par circuit, `first` : place du premier dans son circuit."""
    groups: list[tuple[Site, list[Stop]]] = []
    for c, own in enumerate(sites):
        for k, site in enumerate(own, start=first):
            group = next((g for g in groups if _same(g[0], site)), None)
            if group is None:
                groups.append(group := (site, []))
            group[1].append(Stop(c, k))
    return tuple(SharedPlace(site, tuple(stops)) for site, stops in groups)


def _same(a: Site, b: Site) -> bool:
    """Un point sans élément reconnu (symbole 0) n'a que ses coordonnées : « point-1 » existe dans chaque circuit."""
    return math.dist(a.xy, b.xy) <= SAME_PLACE_M or (a.sym_num != 0 and a.id == b.id)


def _apart(courses, places) -> list[Finding]:
    """Posés sur le même élément, mais pas au même endroit : l'export leur donnerait deux numéros."""
    found = []
    for place in places:
        xy = [courses[s.course].drawn[s.place] for s in place.stops]
        gap = max((math.dist(a, b) for a, b in combinations(xy, 2)), default=0.0)
        if gap > SAME_PLACE_M:
            found.append(Finding(
                APART, True, f"{_where(courses, place.stops)} : le même élément ({place.site.label_fr}), mais des cercles à "
                f"{gap:.0f} m l'un de l'autre. OCAD y verrait plusieurs postes.", "export vers OCAD", place.stops, merge=True,
            ))
    return found


def _close(courses, places, starts, rules: CourseRules, source: str, run_m) -> list[Finding]:
    """Entre circuits différents seulement : dans un même circuit, « Vérifier mon circuit » le dit déjà."""
    found = []
    for a, b in combinations((*starts, *places), 2):
        both_starts = a.stops[0].place == b.stops[0].place == 0
        gap = math.dist(a.site.xy, b.site.xy)
        if both_starts or a.courses & b.courses or gap <= SAME_PLACE_M:       # un poste posé sur la balise de départ
            continue
        similar = rules.min_spacing_similar_m.value
        alike = similar is not None and a.site.label_fr == b.site.label_fr
        if gap < rules.min_spacing_m.value:
            why = f"{gap:.0f} m, il en faut {rules.min_spacing_m.value:g}"
        elif alike and gap < similar:
            why = f"{gap:.0f} m sur deux éléments semblables ({a.site.label_fr}), il en faut {similar:g}"
        elif rules.min_run_m.value is not None and gap < rules.min_run_m.value and run_m is not None \
                and (run := run_m(a.site, b.site)) < rules.min_run_m.value:
            why = f"{run:.0f} m à courir, il en faut {rules.min_run_m.value:g}"
        else:
            continue
        found.append(Finding(
            CLOSE, True, f"{_where(courses, a.stops)}, et {_where(courses, b.stops, start=False)} : {why}. Prenez le même poste pour tous, "
            "ou éloignez-les.", source, (*a.stops, *b.stops), merge=0 not in (a.stops[0].place, b.stops[0].place),
        ))
    return found


def _opposite(courses, places, rules: CourseRules, source: str, told: AbstractSet[frozenset[Stop]]) -> list[Finding]:
    """À un poste commun, un circuit repart par où un autre arrive : le second est guidé vers le poste.
    `told` : jambes déjà signalées comme courues dans les deux sens, ce qui dit la même chose."""
    found = []
    for place in places:
        met = [
            (one, two) for one in place.stops for two in place.stops
            if one.course != two.course and frozenset((Stop(one.course, one.place - 1), two)) not in told
            and _meets(courses[one.course].legs[one.place - 1], courses[two.course].legs[two.place], rules)
        ]
        if met:
            pairs = dict.fromkeys((one.course, two.course) for one, two in met)
            who = " ; ".join(f"« {courses[a].name} » arrive par où « {courses[b].name} » repart" for a, b in list(pairs)[:MAX_NAMES])
            found.append(Finding(
                OPPOSITE, False, f"{_where(courses, place.stops)} : {who}. Un coureur qui sort du poste le montre à celui qui le cherche.",
                f"{source} ; seuil : choix du plan", tuple(dict.fromkeys(s for pair in met for s in pair)),
            ))
    return found


def _meets(arriving: LegEntry | None, leaving: LegEntry | None, rules: CourseRules) -> bool:
    return arriving is not None and leaving is not None \
        and angle(leaving.exit_bearing_deg, arriving.approach_bearing_deg + 180) < rules.min_turn_back_deg.value


def _first(courses, places, source: str) -> list[Finding]:
    found = []
    for place in places:
        stops = tuple(s for s in place.stops if s.place == 1)
        if len(stops) > 1:
            found.append(Finding(
                FIRST, False, f"Premier poste commun à {_names(courses, stops)}. Prévenez l'arbitre et la personne qui fait la "
                "grille des départs : deux coureurs partis à la même minute s'y retrouveraient.", source, stops,
            ))
    return found


# ---------------------------------------------------------------------------
# Itinéraires
# ---------------------------------------------------------------------------

def _both_ways(courses, source: str) -> tuple[list[Finding], set[frozenset[Stop]]]:
    """Même passage couru en sens contraire par deux circuits. Une remarque par passage, avec tous ses circuits ; puis les
    paires de jambes en cause, chacune désignée par son point de départ."""
    groups: dict[tuple, list[Stop]] = {}
    legs: dict[tuple, LegEntry] = {}
    for c, course in enumerate(courses):
        for k, (leg, (a, b)) in enumerate(zip(course.legs, pairwise(course.sites), strict=True)):
            if leg is not None and len(leg.route_xy) > 1:
                key = tuple(round(v) for p in (a.xy, b.xy) for v in p)
                groups.setdefault(key, []).append(Stop(c, k))
                legs.setdefault(key, leg)
    keys = list(groups)
    lines = [LineString(legs[k].route_xy) for k in keys]
    if len(lines) < 2:
        return [], set()
    tracks = [track(legs[k].route_xy) for k in keys]
    near = shapely.STRtree(lines).query(lines, predicate="dwithin", distance=SAME_WAY_M).T
    met = []
    for i, j in sorted((int(i), int(j)) for i, j in near if i < j):
        one, two = groups[keys[i]], groups[keys[j]]
        if len({s.course for s in (*one, *two)}) < 2:
            continue                                   # un seul circuit : « Vérifier mon circuit » le dit déjà
        if shared := shared_against(tracks[i], tracks[j]):
            met.append((shared, one, two))
    met.sort(key=lambda m: -m[0])
    return [
        Finding(
            BOTH_WAYS, False, f"{_legs(courses, one)}, et {_legs(courses, two)} : le même passage dans les deux sens sur "
            f"{10 * round(shared / 10)} m.", f"{source} ; seuil : choix du plan",
            tuple(Stop(s.course, s.place + end) for s in (*one, *two) for end in (0, 1)),
        )
        for shared, one, two in met
    ], {frozenset((a, b)) for _, one, two in met for a in one for b in two}


def turning(course: EventCourse) -> float:
    """4πA/P² du circuit : positif s'il tourne dans le sens inverse des aiguilles d'une montre, près de 0 s'il n'a pas de sens net."""
    xy = [s.xy for s in course.sites]
    ring = [*xy, xy[0]]
    around = sum(math.dist(p, q) for p, q in pairwise(ring))
    area = sum(p[0] * q[1] - q[0] * p[1] for p, q in pairwise(ring)) / 2
    return 4 * math.pi * area / around**2 if around else 0.0


def _turn(courses, source: str) -> list[Finding]:
    left, right = [], []
    for c, course in enumerate(courses):
        if abs(turn := turning(course)) >= MIN_COMPACTNESS:
            (left if turn > 0 else right).append(Stop(c, 0))
    if not left or not right:
        return []
    few, many = sorted((left, right), key=len)
    how = "dans le sens des aiguilles d'une montre" if few is right else "dans le sens inverse des aiguilles d'une montre"
    return [Finding(
        TURN, False, f"{_names(courses, few)} {_verb(few, 'tourne', 'tournent')} {how}, {_names(courses, many)} dans l'autre sens. "
        "Des coureurs se croiseront.", f"{source} ; seuil : choix du plan", tuple(few),
    )]


# ---------------------------------------------------------------------------
# Niveaux
# ---------------------------------------------------------------------------

def _levels(courses, source: str) -> list[Finding]:
    found = []
    for c, course in enumerate(courses):
        asked = asked_colors(course.fits)
        wrong = [f for f in course.fits if f.color is not None and f.color is not course.color]
        if len(asked) > 1:
            text = " ; ".join(f"{_and([f.category for f in course.fits if f.color is color])} en {color.value}" for color in asked)
            detail = f"« {course.name} » réunit des catégories de niveaux différents : {text}."
        elif wrong:
            detail = f"« {course.name} » est {course.color.value} ; le règlement demande {asked[0].value} pour {_and([f.category for f in wrong])}."
        else:
            continue
        found.append(Finding(LEVELS, True, detail, source, (Stop(c, 0),)))
    return found


def _missing_colors(courses, levels: Levels, source: str) -> list[Finding]:
    missing = [c.value for c in levels.events.colors if c not in {course.color for course in courses}]
    if not missing:
        return []
    return [Finding(COLORS, True, f"Il manque un circuit {_and(missing)}.", source)]


# ---------------------------------------------------------------------------
# Textes
# ---------------------------------------------------------------------------

def _where(courses, stops: Sequence[Stop], *, start: bool = True) -> str:
    """« Poste 3 de « H16 » et 5 de « D16 » » ; `start` : en début de phrase."""
    if stops[0].place == 0:
        text = f"départ de {_names(courses, stops)}"
    else:
        text = "poste " + _and([f"{s.place} de « {courses[s.course].name} »" for s in stops])
    return text[0].upper() + text[1:] if start else text


def _legs(courses, stops: Sequence[Stop]) -> str:
    def one(s: Stop) -> str:
        last = len(courses[s.course].sites) - 1
        a = "départ" if s.place == 0 else s.place
        return f"{a} → {'arrivée' if s.place + 1 == last else s.place + 1} de « {courses[s.course].name} »"
    return _and([one(s) for s in stops])


def _names(courses, stops: Sequence[Stop]) -> str:
    return _and([f"« {courses[c].name} »" for c in dict.fromkeys(s.course for s in stops)])


def _verb(stops: Sequence[Stop], one: str, several: str) -> str:
    return several if len({s.course for s in stops}) > 1 else one


def _and(names: Sequence[str]) -> str:
    names = list(names) if len(names) <= MAX_NAMES + 1 else [*names[:MAX_NAMES], f"{len(names) - MAX_NAMES} autres"]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} et {names[-1]}"
