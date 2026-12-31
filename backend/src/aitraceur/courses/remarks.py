"""Ce que le traceur doit regarder sur le terrain avant d'accepter un circuit (phase 7).

Des remarques, jamais des refus : aucune ne rend un circuit « non conforme ». Les textes disent ce qu'il faut éviter ;
les seuils, eux, sont des choix du plan.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace

import numpy as np
import shapely
from scipy import ndimage
from shapely.geometry import LineString, Point

from aitraceur.courses.map_issue import WAITING_M, MapIssue
from aitraceur.legs.catalog import LegEntry
from aitraceur.legs.traps import wrong_side
from aitraceur.levels.ffco import Levels
from aitraceur.mapmodel.package import MapPackage
from aitraceur.routes.context import PHYSICAL, FieldStore, LegContext
from aitraceur.routes.leg import analyze_leg
from aitraceur.routes.timefield import XY
from aitraceur.sites.lines import LineIndex
from aitraceur.sites.model import Site
from aitraceur.symbols.classify import MapReading
from aitraceur.terrain.layers import (
    DECIDABLE_FLAGS,
    FLAG_FREE,
    UNDECIDED_BLOCKS,
    Terrain,
    usable_semantics,
)
from aitraceur.terrain.rasterize import fill_polygons

SHORTCUT, CROSSING, BOTH_WAYS, UNREAD = "raccourci_interdit", "traversee", "deux_sens", "symbole_non_lu"
MEETING, WAITING, THROUGH = "rencontre", "attente", "a_travers"

SHORTCUT_GAIN = 0.20         # part de temps gagnée en coupant (plan, phase 7, R07)
SHORTCUT_M = 5.0             # longueur coupée dans la zone : frôler son coin n'est pas la traverser (implementation)
SHORTCUT_SPEED = "V2"        # allure supposée dans la zone interdite (implementation)
UNREAD_M = 20.0              # d'un poste à un symbole non lu (plan, phase 7, R18)
SAME_WAY_M = 10.0            # deux itinéraires à moins de cela sont au même endroit (implementation)
BOTH_WAYS_M = 100.0         # en dessous, un bout de rue commun ne compte pas (implementation)
BOTH_WAYS_SHARE = 0.5        # part de la jambe la plus courte reprise en sens inverse (implementation)
# Rencontre de coureurs en ville. Le guide FFCO des formats sprint nomme les facteurs (vitesse, largeur de la voie, angle
# mort) sans donner de chiffre : toutes ces valeurs sont des choix du plan.
MEET_M = 4.0                 # deux itinéraires à moins de cela peuvent se toucher
NARROW_M = 8.0               # largeur en dessous de laquelle on ne s'écarte pas à temps, de face
BLIND_NARROW_M = 10.0        # idem quand on ne se voit pas venir
FACING_M = 30.0              # longueur courue de face, dans un passage étroit, à partir de laquelle on le dit
WARNING_M = 12.0             # distance avant la rencontre à laquelle les coureurs devraient se voir, 3 s environ
SAME_DIRECTION_DEG = 60.0    # en dessous, l'un suit ou double l'autre
FACING_DEG = 135.0           # au-dessus, ils sont de face
THROUGH_M = 2.0              # du poste à l'autre côté d'un mur, d'une clôture ou d'une haie (implementation)
WAITING_PASS_M = 10.0       # itinéraire qui passe au milieu des coureurs en attente (implementation)
_STEP_M = 5.0
_LABELS = {"voie_ferree": "une voie ferrée", "circulation": "une route à grande circulation", "saisonnier": "une culture"}


@dataclass(frozen=True)
class Remark:
    rule: str
    detail_fr: str
    source_fr: str
    stops: tuple[int, ...] = ()      # places dans le circuit (0 : départ) des postes en cause


@dataclass(frozen=True)
class Surroundings:
    """Ce que la carte dit autour des itinéraires, et que le calcul des itinéraires ne garde pas."""

    forbidden: shapely.Geometry                  # zones interdites
    ways: shapely.Geometry                       # voies ferrées et grandes routes, fermées tant que rien n'est dit
    closed_cells: np.ndarray                     # leurs cellules, sans les bâtiments ni les murs
    flagged: Mapping[str, shapely.Geometry]      # voie ferrée, grande route, culture
    decisions: Mapping[str, str]                 # ce que le traceur en a dit
    unread: tuple[tuple[str, shapely.Geometry], ...] = field(default=())       # (nom du symbole, élément)

    @classmethod
    def of(
        cls, pkg: MapPackage, reading: MapReading, terrain: Terrain, decisions: Mapping[str, str] | None = None,
    ) -> Surroundings:
        decisions = dict(decisions or {})
        flagged = {flag: terrain.flagged_geom[flag] for flag in DECIDABLE_FLAGS if flag in terrain.flagged_geom}
        undecided = [g for flag, g in flagged.items() if flag in UNDECIDED_BLOCKS and flag not in decisions]
        ways = shapely.union_all(undecided)
        # Une cellule de marge : le bord d'une zone est fermé un peu au-delà du dessin.
        near = 1.5 * terrain.grid.res_m
        cells = fill_polygons(terrain.grid, shapely.buffer(shapely.union_all([terrain.forbidden_geom, ways]), near)) & terrain.mapped & ~terrain.passable
        cells &= ~terrain.impassable | fill_polygons(terrain.grid, shapely.buffer(ways, near))
        _, pending = usable_semantics(reading, allow_unresolved=True)
        names = {r.symbol.sym_num: r.symbol.name or r.symbol.code for r in pending}
        unread = tuple(
            (names[o.sym_num], o.geom) for o in pkg.objects
            if o.sym_num in names and o.geom is not None and not o.geom.is_empty
        )
        return cls(terrain.forbidden_geom, ways, cells, flagged, decisions, unread)

    def closing(self, issue: MapIssue | None) -> Surroundings:
        """La rue de la prise de carte, quand elle est fermée, est une zone interdite comme une autre."""
        if issue is None or issue.closed_cells is None:
            return self
        return replace(
            self, forbidden=shapely.union_all([self.forbidden, issue.closed]), closed_cells=self.closed_cells | issue.closed_cells,
        )


def course_remarks(
    sites: Sequence[Site], legs: Sequence[LegEntry | None], ctx: LegContext, lines: LineIndex, around: Surroundings,
    levels: Levels, radius_of: Callable[[float], float | None] = lambda _: None,
    issue: MapIssue | None = None,
) -> tuple[Remark, ...]:
    """`sites` : départ, postes, arrivée, dans l'ordre du circuit ; `legs` : les jambes entre eux, `None` si
    infaisables. `radius_of` : rayon de recherche d'une jambe selon sa longueur."""
    source = {name: levels.citations[key].ref_fr for name, key in levels.remark_sources.items()}
    both_ways = _both_ways(legs, source[BOTH_WAYS])
    return (
        *_shortcuts(sites, legs, ctx, around, source[SHORTCUT], radius_of),
        *_crossings(legs, lines, around, source[CROSSING]),
        *both_ways,
        *_meetings(legs, ctx, source[MEETING], already={r.stops for r in both_ways}),
        *_waiting(sites, legs, issue, source[WAITING]),
        *_through(sites, ctx, source[THROUGH]),
        *_unread(sites, around),
    )


def _shortcuts(sites, legs, ctx: LegContext, around: Surroundings, source: str, radius_of) -> list[Remark]:
    """Jambes où couper par une zone fermée ferait gagner beaucoup. On ouvre la zone et on cherche de nouveau."""
    closed = shapely.union_all([around.forbidden, around.ways])
    if closed.is_empty:
        return []
    tempting = [
        k for k, leg in enumerate(legs)
        if leg is not None and len(leg.route_xy) > 1 and shapely.MultiPoint(leg.route_xy).convex_hull.intersects(closed)
    ]
    if not tempting:
        return []
    cost = ctx.cost[PHYSICAL].copy()
    cost[around.closed_cells] = ctx.features.cost.pace_ref_s_per_m / ctx.features.cost.speed_ratio[SHORTCUT_SPEED]
    opened = replace(ctx, cost={PHYSICAL: cost}, fields=FieldStore(ctx.grid, {PHYSICAL: cost}), _zones={})
    found = []
    for k in tempting:
        a, b = sites[k].stand_xy, sites[k + 1].stand_xy
        cut = analyze_leg(a, b, opened, radius_m=radius_of(math.dist(a, b))).routes
        gain = 1 - cut[0].time_s / legs[k].time_s if cut else 0.0
        if gain < SHORTCUT_GAIN:
            continue
        way = LineString(cut[0].xy)
        through = "une zone interdite" if way.intersection(around.forbidden).length >= SHORTCUT_M \
            else "une voie ferrée ou une grande route" if way.intersects(around.ways) else None
        if through:
            found.append(Remark(
                SHORTCUT, f"{_leg_name(k, len(legs))} : couper par {through} ferait gagner environ {5 * round(20 * gain)} % du "
                "temps. Un coureur pourrait être tenté.", f"{source} ; seuil : choix du plan", (k, k + 1),
            ))
    return found


def _crossings(legs, lines: LineIndex, around: Surroundings, source: str) -> list[Remark]:
    """Une remarque par sorte de passage, avec toutes ses jambes : la même ligne dix fois ne se lit pas."""
    roads = [ref.geom for ref in lines.lines if ref.is_road]
    kinds = {"une route large": shapely.union_all(roads)} if roads else {}
    kinds |= {
        _LABELS[flag]: geom for flag, geom in around.flagged.items()
        if flag in UNDECIDED_BLOCKS or around.decisions.get(flag) != FLAG_FREE
    }
    found = []
    for label, geom in kinds.items():
        shapely.prepare(geom)
        met = [
            k for k, leg in enumerate(legs)
            if leg is not None and len(leg.route_xy) > 1 and geom.intersects(LineString(leg.route_xy))
        ]
        if not met:
            continue
        crops = label == _LABELS["saisonnier"]
        advice = "Dites si elle est libre ou interdite dans « Lecture de la carte »." if crops \
            else "À voir sur place : visibilité, trafic, signaleur."
        found.append(Remark(
            CROSSING, f"L'itinéraire le plus rapide passe par {label} {_towards(met, len(legs))}. {advice}",
            "choix du plan" if crops else source, tuple(sorted({p for k in met for p in (k, k + 1)})),
        ))
    return found


def _both_ways(legs, source: str) -> list[Remark]:
    """Passage couru dans un sens, puis dans l'autre. Deux jambes qui se suivent relèvent d'une autre règle."""
    tracks = [None if leg is None or len(leg.route_xy) < 2 else _track(leg.route_xy) for leg in legs]
    found = []
    for i, one in enumerate(tracks):
        for j in range(i + 2, len(tracks)):
            two = tracks[j]
            if one is None or two is None:
                continue
            shared = min(_against(one, two), _against(two, one))
            if shared >= max(BOTH_WAYS_M, BOTH_WAYS_SHARE * min(one[2], two[2])):
                n = len(legs)
                found.append(Remark(
                    BOTH_WAYS, f"{_leg_name(i, n)}, puis {_leg_name(j, n)} : le même passage dans les deux sens sur {10 * round(shared / 10)} m.",
                    f"{source} ; seuil : choix du plan", (i, i + 1, j, j + 1),
                ))
    return found


def _meetings(legs, ctx: LegContext, source: str, already: Collection[tuple[int, ...]] = ()) -> list[Remark]:
    """En ville : jambes d'un même circuit dont les coureurs peuvent se heurter, de face dans un passage étroit ou à un
    angle de bâtiment. Seul l'itinéraire le plus rapide compte. Deux jambes qui se suivent relèvent d'une autre règle."""
    if not ctx.sprint:
        return []
    tracks = [None if leg is None or len(leg.route_xy) < 2 else (LineString(leg.route_xy), *_track(leg.route_xy)[:2]) for leg in legs]
    n, found = len(legs), []
    for i, one in enumerate(tracks):
        for j in range(i + 2, n):
            two, stops = tracks[j], (i, i + 1, j, j + 1)
            if one is None or two is None or stops in already or one[0].distance(two[0]) > MEET_M:
                continue
            said = _meeting(one, two, ctx)
            if said:
                found.append(Remark(
                    MEETING, f"{_leg_name(i, n)}, puis {_leg_name(j, n)} : des coureurs peuvent se heurter, {said}.",
                    f"{source} ; seuils : choix du plan", stops,
                ))
    return found


def _waiting(sites, legs, issue: MapIssue | None, source: str) -> list[Remark]:
    """Postes et itinéraires tout près des coureurs qui attendent leur carte ou rejoignent le départ."""
    if issue is None:
        return []
    busy, n, found = issue.busy, len(legs), []
    why = "Ceux qui attendent verraient ce que font les autres."
    near = [k for k, s in enumerate(sites[1:-1], start=1) if busy.distance(Point(s.xy)) < WAITING_M]
    if near:
        found.append(Remark(
            WAITING, f"Poste{'s' if len(near) > 1 else ''} {_and([str(k) for k in near])} à moins de {WAITING_M:.0f} m de la prise de carte "
            f"ou du cheminement jusqu'au départ. {why}", f"{source} ; seuil : choix du plan", tuple(near),
        ))
    met = [
        k for k, leg in enumerate(legs)
        if leg is not None and len(leg.route_xy) > 1 and busy.distance(LineString(leg.route_xy)) < WAITING_PASS_M
    ]
    if met:
        found.append(Remark(
            WAITING, f"L'itinéraire le plus rapide passe par la prise de carte ou le cheminement jusqu'au départ {_towards(met, n)}. {why}",
            f"{source} ; seuil : choix du plan", tuple(sorted({p for k in met for p in (k, k + 1)})),
        ))
    return found


def _through(sites, ctx: LegContext, source: str) -> list[Remark]:
    """En ville : postes contre un obstacle mince dont l'autre côté se rejoint aussi. On pourrait y pointer sans faire le tour."""
    if not ctx.sprint:
        return []
    near = [
        k for k, site in enumerate(sites[1:-1], start=1)
        if site.stand_xy is not None and (other := wrong_side(site.stand_xy, ctx)) is not None and math.dist(site.xy, other) <= THROUGH_M
    ]
    if not near:
        return []
    many = len(near) > 1
    return [Remark(
        THROUGH, f"Poste{'s' if many else ''} {_and([str(k) for k in near])} contre un mur, une clôture ou une haie, qu'on peut approcher de "
        "l'autre côté. À voir sur place : on ne doit pas pouvoir pointer à travers, surtout sans contact. La définition doit dire le côté.",
        f"{source} ; seuil : choix du plan", tuple(near),
    )]


def _meeting(one, two, ctx: LegContext) -> str | None:
    """Comment ces deux jambes se rencontrent, si c'est dangereux."""
    (line, here, way), (other, there, back) = one, two
    gap = np.hypot(*(here[:, None] - there[None]).transpose(2, 0, 1))
    k = gap.argmin(axis=1)
    cos = (way * back[k]).sum(axis=1) / (np.hypot(*way.T) * np.hypot(*back[k].T))
    close = gap.min(axis=1) <= MEET_M
    widths = {}
    for t in np.flatnonzero(close & (cos < math.cos(math.radians(SAME_DIRECTION_DEG)))):
        widths[t] = _width_m(here[t], ctx)
        if widths[t] <= BLIND_NARROW_M and _hidden(line, other, Point(here[t]), ctx):
            return f"à un angle qui les cache l'un à l'autre, dans un passage d'environ {widths[t]:.0f} m"
    facing = [w for t, w in widths.items() if w <= NARROW_M and cos[t] <= math.cos(math.radians(FACING_DEG))]
    length = len(facing) * float(np.hypot(*way.T).mean())
    return f"de face sur {10 * round(length / 10)} m, dans un passage de {min(facing):.0f} à {max(facing):.0f} m" if length >= FACING_M else None


def _hidden(line: LineString, other: LineString, at: Point, ctx: LegContext) -> bool:
    """Un bâtiment les sépare-t-il encore, `WARNING_M` avant de se rejoindre ? Un mur bas ne cache rien : la carte ne dit
    pas sa hauteur, donc les murs ne comptent pas."""
    before = [route.project(at) - WARNING_M for route in (line, other)]
    if min(before) < 0:                                # tout près d'un poste : on y ralentit
        return False
    sight = LineString([route.interpolate(m) for route, m in zip((line, other), before, strict=True)])
    return sight.intersection(ctx.buildings).length > 1.0


def _width_m(xy: XY, ctx: LegContext) -> float:
    """Largeur du passage autour d'un point : le plus grand cercle libre dont le centre est à moins de 2 m, borné à 20 m."""
    grid = ctx.grid
    cell = grid.cell_of(*xy)
    if cell is None:
        return 0.0
    half, near = math.ceil(12.0 / grid.res_m), math.ceil(2.0 / grid.res_m)
    row, col = cell
    top, left = max(0, row - half), max(0, col - half)
    room = ndimage.distance_transform_edt(np.isfinite(ctx.cost[PHYSICAL][top:row + half + 1, left:col + half + 1])) * grid.res_m
    row, col = row - top, col - left
    return min(20.0, 2 * float(room[max(0, row - near):row + near + 1, max(0, col - near):col + near + 1].max()))


def _unread(sites, around: Surroundings) -> list[Remark]:
    if not around.unread:
        return []
    tree = shapely.STRtree([geom for _, geom in around.unread])
    found = []
    for k, site in enumerate(sites[1:-1], start=1):
        near = tree.query(Point(site.xy), predicate="dwithin", distance=UNREAD_M)
        if len(near):
            names = " et ".join(f"« {name} »" for name in sorted({around.unread[i][0] for i in near}))
            found.append(Remark(
                UNREAD, f"Poste {k} : à moins de {UNREAD_M:.0f} m, un symbole que l'application n'est pas sûre d'avoir compris ({names}). "
                "Confirmez-le dans « Lecture de la carte ».", "choix du plan", (k,),
            ))
    return found


def _track(xy: Sequence[XY]) -> tuple[np.ndarray, np.ndarray, float]:
    """Points à distance égale, direction en chacun, longueur."""
    line = LineString(xy)
    n = max(2, math.ceil(line.length / _STEP_M))
    points = shapely.get_coordinates(line.interpolate(np.linspace(0, line.length, n + 1)))
    return (points[:-1] + points[1:]) / 2, np.diff(points, axis=0), line.length


def _against(one, two) -> float:
    """Longueur de `one` courue au même endroit que `two`, en sens contraire."""
    (here, way, length), (there, back, _) = one, two
    gap = np.hypot(*(here[:, None] - there[None]).transpose(2, 0, 1))
    k = gap.argmin(axis=1)
    facing = (way * back[k]).sum(axis=1) < -0.7 * np.hypot(*way.T) * np.hypot(*back[k].T)
    return float((facing & (gap.min(axis=1) <= SAME_WAY_M)).mean() * length)


def _leg_name(k: int, n_legs: int) -> str:
    return f"{'Départ' if k == 0 else k} → {'arrivée' if k == n_legs - 1 else k + 1}"


def _towards(ks: Sequence[int], n_legs: int) -> str:
    """« en allant au poste 3 », « en allant aux postes 3 et 4, et à l'arrivée »."""
    stops, last = [str(k + 1) for k in ks if k < n_legs - 1], n_legs - 1 in ks
    parts = [f"au{'x' if len(stops) > 1 else ''} poste{'s' if len(stops) > 1 else ''} {_and(stops)}"] if stops else []
    return "en allant " + ", et ".join(parts + ["à l'arrivée"] * last)


def _and(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} et {names[-1]}"
