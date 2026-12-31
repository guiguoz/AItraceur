"""Les jambes conformes d'une carte à un niveau, prêtes à être assemblées (étape 6.3).

Analyser toutes les paires d'emplacements prendrait des heures (docs/plan/mesures/P5_budget.md). On
garde donc des emplacements bien répartis autour du départ, puis, pour chacun, des destinations dans
toutes les directions et de toutes les longueurs."""

from __future__ import annotations

import logging
import math
import multiprocessing
import os
import shutil
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from itertools import combinations
from pathlib import Path

import numpy as np
import shapely
from scipy.spatial import cKDTree

from aitraceur.legs.fit import leg_conformity, reference_facts
from aitraceur.legs.interest import Interest, leg_interest
from aitraceur.legs.traps import Glance, leg_glances, seeks_traps, wrong_side
from aitraceur.levels.ffco import Color, LevelSpec, course_rules, level_spec
from aitraceur.levels.formats import Format
from aitraceur.levels.sites_filter import site_verdict
from aitraceur.relief.slope import effort_m
from aitraceur.routes.context import (
    PHYSICAL,
    FieldStore,
    LegContext,
    SharedContext,
    guided_key,
)
from aitraceur.routes.features import RouteFacts
from aitraceur.routes.leg import LegFacts, across_basin, analyze_both_ways
from aitraceur.routes.timefield import XY
from aitraceur.sites.lines import LineIndex
from aitraceur.sites.model import Site

log = logging.getLogger(__name__)

START, FINISH = 0, 1
"""Rang du départ et de l'arrivée dans `LegCatalog.sites`."""

NO_ACCESS = "inaccessible"
OFF_MAP = "hors_carte"
"""Refus propres au catalogue : itinéraire trop détourné ; trait qui sort de la carte."""

GATE_M = 60.0
"""Distance au poste où l'on regarde par où un itinéraire arrive et repart. source="implementation" """
NEAR_BEST = 1.05
"""Un itinéraire qui prend moins de 5 % de temps en plus vaut le plus rapide. source="implementation" """
_RUN_IN_LINES = ("L1", "L2")
EASY_PATH_M = 10.0
"""En violet et en noir, un poste à moins de cela d'un chemin net est trop facile : « poste sur un chemin, bof trop
facile » (traceur, 28 décembre 2026, postes à 0 et 5 m d'un chemin). Le Mémento
fédéral range la jonction de chemins parmi les postes faciles du premier niveau (`MF_T1`). La distance est source="implementation"."""
BASIN_M2 = 1000.0
"""En ville, eau infranchissable entre deux itinéraires qui se valent, à partir de laquelle on choisit son côté. La valeur est
source="implementation"."""
TOWN_RADIUS_M, TOWN_BUILT_SHARE = 75.0, 0.05
"""Un poste est en ville si les bâtiments couvrent cette part du sol autour de lui. Calé sur les circuits critiqués par le
traceur le 28 décembre 2026 : 0 à 3 % pour les postes « dans des champs » de Port-en-Bessin, 7 à 32 % pour presque tous
ceux de Bayeux et du Dôme. source="implementation"."""
BY_PATH_M = 25.0
"""Un peu plus loin, le poste n'est trop facile que si le chemin y mène (`Rulebook.led_by_path`). « Poste trop près du
chemin » (traceur, 28 décembre 2026) : 12, 13 et 21 m à Sainte-Anne. source="implementation"."""
PATH_WORTH, PATH_SHARE, OFF_PATH_M = 1.15, 0.35, 35.0
"""Le chemin mène au poste s'il existe un itinéraire, plus lent de 15 % au plus, qui suit un chemin sur au moins 35 % et ne le
quitte qu'à 35 m du poste ou moins. À la même distance d'un chemin, un poste où l'on arrive à travers bois convient. Valeurs
calées sur les jambes jugées par le traceur le 28 décembre 2026 (P6.md). source="implementation"."""
FINE_RADIUS_M, FINE_MIN, FINE_SHARE = 75.0, 15, 0.7
"""La zone la plus riche en petit relief et en rochers : au moins `FINE_MIN` éléments à `FINE_RADIUS_M` à la ronde, et au moins
`FINE_SHARE` du maximum de la carte. « Zone de micro relief […] pas assez exploitée » (traceur, 28 décembre 2026) ; à éviter :
« legs going through the interesting areas without having any controls there » (IOF, Guidelines for Forest Course
Planning, juin 2020, p. 27). Les trois nombres sont source="implementation"."""
_FINE_FAMILIES = ("relief", "roche")


@dataclass(frozen=True)
class CatalogConfig:
    """source="implementation"""

    max_sites: int = 270
    sectors: int = 8
    length_tiers: int = 3
    per_stratum: int = 1
    max_detour: float = 3.0
    max_leg_share: float = 0.18
    """Jambe la plus longue, en part de la longueur du circuit : 1 106 m sur 6,4 km dans un circuit hongrois donné en exemple
    par le traceur (28 décembre 2026). source="implementation"."""
    field_margin: float = 1.25      # rayon des champs de temps ÷ jambe la plus longue ; au-delà, trop grand détour
    reach_share: float = 0.6        # départ → poste → arrivée : au plus cette part de la longueur du circuit
    run_in_sites: int = 8           # postes ajoutés près de l'arrivée, au bord d'une ligne en forêt
    run_in_m: tuple[float, float] = (30.0, 150.0)      # leur distance à l'arrivée
    nests: int = 0                  # petites zones où l'on ajoute de quoi grouper des postes
    nest_sites: int = 5             # postes ajoutés dans chacune
    nest_radius_m: float = 35.0
    nest_gap_m: float = 200.0       # entre deux de ces zones
    fine_sites: int = 16            # postes ajoutés dans la zone la plus riche en petit relief
    landform_sites: int = 30
    """Rentrants, collines, dépressions et pieds de falaise ajoutés en violet et en noir : sans cela, les petits symboles,
    trente fois plus nombreux à Sainte-Anne, prennent presque toutes les places. source="implementation"."""
    ground_share: float = 0.6       # en violet et noir, part des emplacements où le relief et la roche passent d'abord
    run_in_per_stratum: int = 4     # jambes qui y mènent, par direction et par longueur
    from_homes_m: float = 0.0       # distance à garder autour des maisons et de leurs jardins
    basin_pairs: int = 200          # en ville, jambes de plus à essayer d'une rive à l'autre d'un bassin
    basin_reach: float = 1.5        # leur longueur, au plus tant de fois celle des autres
    outside_share: float = 0.1      # en ville, part des emplacements prise loin des maisons
    from_edge_m: float = 20.0
    """Distance à garder du bord de la carte : « mieux vaut éviter les bordures des cartes » (traceur, 28 décembre 2026,
    Dôme 7 → 8). Aucun règlement lu n'en parle ; la valeur est source="implementation"."""
    max_off_map_m: float = 30.0     # longueur du trait hors de la carte
    finish_candidates: int = 40     # postes les plus proches de l'arrivée, seuls derniers postes possibles
    workers: int | None = None      # None : tous les cœurs sauf un, six au plus ; 0 : sans processus à part


TOWN = CatalogConfig(max_sites=140, max_leg_share=0.10, max_detour=2.0, reach_share=0.35, nests=6)
FOREST = CatalogConfig(from_homes_m=50.0)      # choix du plan : aucun texte ne donne de distance
LONG = replace(FOREST, max_leg_share=0.20)     # « can sometimes be 20% if the terrain allows it » (IOF, Guidelines for Forest, p. 12)
_CONFIGS = {Format.SPRINT: TOWN, Format.MD: FOREST, Format.LD: LONG}


@dataclass(frozen=True)
class LegEntry:
    a: int                          # rangs dans LegCatalog.sites
    b: int
    time_s: float                   # à l'allure de référence, montées comprises
    route_m: float
    straight_m: float
    climb_m: float | None           # None si le relief n'est pas connu
    interest: float
    reasons_fr: tuple[str, ...]
    exit_bearing_deg: float
    approach_bearing_deg: float
    n_midleg_line_changes: int
    has_catching: bool
    route_xy: tuple[XY, ...]        # itinéraire de référence du niveau
    line_share: float = 0.0         # vers l'arrivée : part de l'itinéraire le long d'une ligne nette
    choice: float = 0.0             # 0 à 1 : deux itinéraires bien séparés et presque aussi rapides
    road_m: float = 0.0             # le long d'une route large, au plus parmi les itinéraires qui se valent
    path_m: float = 0.0             # le long d'un chemin net ou d'une autre ligne évidente, sur l'itinéraire de référence
    path_ends_near: bool = False    # un itinéraire facile suit un tel chemin et ne le quitte que tout près du poste
    around_m2: float = 0.0          # terrain presque impénétrable à contourner d'un côté ou de l'autre (`LegFacts`)
    climb_gap_m: float = 0.0        # montée de plus ou de moins sur un autre itinéraire qui se vaut (`LegFacts`)
    easy: bool = False              # en violet et en noir : la jambe conviendrait déjà en jaune
    leaves_by: tuple[XY, ...] = ()      # où passent, à `GATE_M` du départ, les itinéraires qui se valent
    arrives_by: tuple[XY, ...] = ()     # et à `GATE_M` de l'arrivée
    glances: tuple[Glance, ...] = ()    # sprint orange : ce que chaque itinéraire paraît et ce qu'il vaut (`legs/traps.py`)

    @property
    def effort_m(self) -> float:
        return effort_m(self.route_m, self.climb_m or 0.0)


@dataclass
class LegCatalog:
    spec: LevelSpec
    sites: tuple[Site, ...]                        # départ, arrivée, postes imposés, puis les autres
    legs: Mapping[tuple[int, int], LegEntry]       # jambes conformes seulement
    to_finish: Mapping[int, LegEntry]              # dernier poste → arrivée : balisé, donc sans conformité
    examined: int                                  # jambes jugées ; un sens compte pour une
    refused: Mapping[str, int]                     # paramètre du niveau → jambes refusées d'abord pour lui
    n_allowed_sites: int                           # emplacements admis à ce niveau, avant tri
    near_run_m: Mapping[tuple[int, int], float] = field(default_factory=dict)
    """En ville, distance à courir entre deux postes trop proches à vol d'oiseau (rangs croissants)."""
    warnings: tuple[str, ...] = ()
    easy: frozenset[int] = frozenset()             # en violet et en noir : postes trop faciles, au bord d'un chemin
    by_path: frozenset[int] = frozenset()          # en violet et en noir : postes que l'on trouve du chemin, s'il y mène
    fine: frozenset[int] = frozenset()             # en violet et en noir : postes de la zone la plus riche en petit relief

    outside: frozenset[int] = frozenset()          # en ville : postes loin des maisons, dans les champs

    def leaving(self, a: int) -> list[LegEntry]:
        return [leg for (i, _), leg in self.legs.items() if i == a]


def place(name: str, label_fr: str, xy: XY) -> Site:
    """Départ ou arrivée : un point que l'on rejoint, pas un poste."""
    return Site(
        id=name, xy=xy, stand_xy=xy, kind=name, family="parcours", label_fr=label_fr, obviousness=1, n_similar=0,
        n_similar_objects=0, line_classes=(), sym_num=0, object_index=None, access_bearing_deg=None, rejected=None,
    )


def guided_for(spec: LevelSpec) -> dict[str, bool]:
    """Coûts « en suivant les lignes » dont ce niveau a besoin, pour `build_context`."""
    if spec.fmt is Format.SPRINT or spec.get("route_choice") not in ("aucun", "sur lignes"):
        return {}
    return {guided_key(spec.get("handrail_classes")): spec.get("open_counts_as_handrail")}


def reach_m(max_length_m: float) -> float:
    """Longueur de circuit pour laquelle le catalogue est fait : la demande, arrondie aux 500 m
    supérieurs. Un circuit un peu plus court ou un peu plus long se trouve dans le même catalogue."""
    return 500.0 * math.ceil(max_length_m / 500)


def leg_window(spec: LevelSpec, max_course_m: float, config: CatalogConfig | None = None) -> tuple[tuple[float, float], float]:
    """Longueurs de jambe cherchées, et rayon des champs de temps, le même pour toutes les jambes.
    La vérification d'un circuit s'en sert aussi : elle retrouve ainsi les mêmes itinéraires."""
    config = config or _CONFIGS[spec.fmt]
    low, high = spec.leg_length_m
    bounds = low, max(2 * low, min(high, config.max_leg_share * max_course_m))
    return bounds, config.field_margin * bounds[1]


def build_catalog(
    ctx: LegContext, lines: LineIndex, sites: Sequence[Site], spec: LevelSpec, *,
    start_xy: XY, finish_xy: XY, max_course_m: float,
    required: Sequence[Site] = (), seed: int = 0, config: CatalogConfig | None = None,
    progress: Callable[[int, int], None] | None = None,
) -> LegCatalog:
    """`ctx` doit contenir les coûts de `guided_for(spec)`. Même graine, même catalogue."""
    config = config or _CONFIGS[spec.fmt]
    rng = np.random.default_rng(seed)
    ends = (place("depart", "départ", start_xy), place("arrivee", "arrivée", finish_xy))
    allowed = [
        s for s in sites if s.rejected is None and s.stand_xy is not None
        and site_verdict(s, spec, lines).allowed and ctx.connected(PHYSICAL, start_xy, s.stand_xy)
    ]
    imposed = {s.id for s in required}
    warnings = tuple(
        f"Poste imposé hors niveau : {verdict.detail_fr}"
        for s in required if not (verdict := site_verdict(s, spec, lines)).allowed
    )
    close = [
        s for s in allowed if s.id not in imposed
        and math.dist(start_xy, s.xy) + math.dist(s.xy, finish_xy) <= config.reach_share * max_course_m
        and not (config.from_homes_m and ctx.homes.distance(shapely.Point(s.xy)) < config.from_homes_m)
    ]
    edge = lines.mapped.boundary
    close = [s for s in close if edge.distance(shapely.Point(s.xy)) >= config.from_edge_m] or close
    fixed = (*ends, *required)
    expert = spec.fmt is not Format.SPRINT and spec.color in (Color.VIOLET, Color.NOIR)
    easy = {s.id for s in close if _on_path(s, lines)} if expert else set()
    hard = [s for s in close if s.id not in easy]
    fine = _finest(hard, sites) if expert else []
    outside = {s.id for s in close if not _in_town(s, ctx)} if spec.fmt is Format.SPRINT else set()
    if outside and len(close) - len(outside) >= config.max_sites / 2:           # sinon, c'est un sprint de parc
        streets, n_out = [s for s in hard if s.id not in outside], min(len(outside), round(config.outside_share * config.max_sites))
        spread = _spread(streets, [s.xy for s in fixed], config.max_sites - n_out, rng)
        spread += _spread([s for s in hard if s.id in outside], [s.xy for s in (*fixed, *spread)], n_out, rng)
    else:
        # En violet et noir, le relief et la roche choisissent leur place d'abord ; les autres postes comblent les vides.
        outside, ground = set(), [s for s in hard if s.family in _FINE_FAMILIES] if expert else []
        rest = [s for s in hard if s.family not in _FINE_FAMILIES] if ground else hard or close
        spread = _spread(ground, [s.xy for s in fixed], max(round(config.ground_share * config.max_sites), config.max_sites - len(rest)), rng)
        spread += _spread(rest, [s.xy for s in (*fixed, *spread)], config.max_sites - len(spread), rng)
    in_fine = _spread(fine, [s.xy for s in fixed], config.fine_sites, rng)
    landforms = _spread([s for s in hard if s.is_landform], [s.xy for s in fixed], config.landform_sites, rng) if expert else []
    run_in = _run_in(close, finish_xy, lines if spec.fmt is not Format.SPRINT else None, config, easy)
    bounds, radius_m = leg_window(spec, max_course_m, config)
    nests = _nests(close, bounds[0], config)
    kept = (*fixed, *{s.id: s for s in (*spread, *in_fine, *landforms, *run_in, *(s for nest in nests for s in nest))}.values())
    rank = {s.id: i for i, s in enumerate(kept) if i >= len(fixed)}
    inside = [tuple(sorted((rank[a.id], rank[b.id]))) for nest in nests for a, b in combinations(nest, 2)]
    inside += [
        tuple(sorted((rank[a.id], rank[b.id]))) for a, b in combinations(in_fine, 2) if bounds[0] <= math.dist(a.xy, b.xy) <= bounds[1]
    ]
    inside += _across(kept, len(fixed), bounds, ctx, config, rng)
    chosen = _pairs(kept, len(fixed), {rank[s.id] for s in run_in}, bounds, config, rng)
    pairs, n_off = _on_map(sorted({*chosen, *inside}), kept, len(fixed), lines, config)
    last = _last_legs(kept, bounds[1], config)

    legs, refused, to_finish = {}, Counter({OFF_MAP: n_off} if n_off else {}), {}
    with _at_work(ctx, lines, spec, kept, radius_m, config) as job:
        for found in _run(job, pairs, last, config, progress):
            legs.update(found.legs)
            refused.update(found.refused)
            to_finish.update(found.to_finish)
        near = near_runs(kept, spec, job.ctx, job.radius_m)
    return LegCatalog(
        spec=spec, sites=kept, legs=dict(sorted(legs.items())), to_finish=dict(sorted(to_finish.items())),
        examined=len(legs) + sum(refused.values()), refused=dict(sorted(refused.items(), key=lambda x: (-x[1], x[0]))),   # sans dépendre de l'ordre des calculs
        n_allowed_sites=len(allowed), near_run_m=near, warnings=warnings,
        easy=frozenset(rank[i] for i in easy & rank.keys()),
        by_path=frozenset(k for s in kept if expert and (k := rank.get(s.id)) and _on_path(s, lines, BY_PATH_M)),
        fine=frozenset(rank[s.id] for s in fine if s.id in rank),
        outside=frozenset(rank[i] for i in outside & rank.keys()),
    )


def widen(
    catalog: LegCatalog, pairs: Collection[tuple[int, int]], ctx: LegContext, lines: LineIndex, *,
    max_course_m: float, config: CatalogConfig | None = None, progress: Callable[[int, int], None] | None = None,
) -> LegCatalog:
    """Le même catalogue avec, en plus, les jambes conformes entre ces paires d'emplacements (rangs) ; celles qu'il a
    déjà ne sont pas refaites. Les emplacements et leurs rangs ne changent pas."""
    config = config or _CONFIGS[catalog.spec.fmt]
    (low, high), radius_m = leg_window(catalog.spec, max_course_m, config)
    sites = catalog.sites
    wanted = {
        (a, b) for a, b in ((min(p), max(p)) for p in pairs)
        if a != FINISH and b != FINISH and (a, b) not in catalog.legs and (b, a) not in catalog.legs
        and low <= math.dist(sites[a].stand_xy, sites[b].stand_xy) <= high
    }
    n_fixed = 2                                      # départ et arrivée
    new, n_off = _on_map(sorted(wanted), sites, n_fixed, lines, config)
    if not new:
        return catalog
    legs, refused = dict(catalog.legs), Counter(catalog.refused)
    refused.update({OFF_MAP: n_off} if n_off else {})
    with _at_work(ctx, lines, catalog.spec, sites, radius_m, config) as job:
        for found in _run(job, new, [], config, progress):
            legs.update(found.legs)
            refused.update(found.refused)
    return replace(
        catalog, legs=dict(sorted(legs.items())), examined=len(legs) + sum(refused.values()),
        refused=dict(sorted(refused.items(), key=lambda x: (-x[1], x[0]))),
    )


@contextmanager
def _at_work(ctx: LegContext, lines: LineIndex, spec: LevelSpec, sites: tuple[Site, ...], radius_m: float, config: CatalogConfig):
    """Un travail d'analyse et son dossier provisoire : les champs de temps, plusieurs Go en ville, passent par le disque."""
    _sweep()
    with tempfile.TemporaryDirectory(prefix=_TEMP_PREFIX) as folder:
        fields = FieldStore(ctx.grid, ctx.cost, Path(folder), ram_mb=2000, disk_mb=math.inf, mmap=True)
        try:
            yield _Job(replace(ctx, fields=fields), lines, spec, sites, radius_m, config.max_detour)
        finally:
            fields.release()


# ---------------------------------------------------------------------------
# Tri des emplacements et des paires
# ---------------------------------------------------------------------------

def _in_town(site: Site, ctx: LegContext) -> bool:
    around = shapely.Point(site.xy).buffer(TOWN_RADIUS_M, quad_segs=4)
    return ctx.buildings.intersection(around).area >= TOWN_BUILT_SHARE * around.area


def _spread(sites: Sequence[Site], around: Sequence[XY], n: int, rng: np.random.Generator) -> list[Site]:
    """`n` emplacements bien répartis : chacun est le plus loin possible des précédents."""
    if len(sites) <= n:
        return list(sites)
    xy = np.array([s.xy for s in sites])
    xy = xy + rng.uniform(-0.5, 0.5, xy.shape)      # départage les ex æquo, et varie avec la graine
    dist = np.min([np.hypot(*(xy - p).T) for p in around], axis=0)
    chosen = []
    for _ in range(n):
        k = int(np.argmax(dist))
        chosen.append(k)
        dist = np.minimum(dist, np.hypot(*(xy - xy[k]).T))
    return [sites[k] for k in sorted(chosen)]


def _pairs(
    sites: Sequence[Site], n_fixed: int, homes: Collection[int], bounds: tuple[float, float], config: CatalogConfig,
    rng: np.random.Generator,
) -> list[tuple[int, int]]:
    """Paires (i < j) à analyser. Départ et postes imposés : toutes leurs destinations possibles ;
    `homes`, derniers postes possibles : davantage que les autres."""
    xy = np.array([s.stand_xy for s in sites])
    low, high = bounds
    found: set[tuple[int, int]] = set()
    for i in range(len(sites)):
        if i == FINISH:
            continue
        delta = xy - xy[i]
        dist = np.hypot(*delta.T)
        inside = (dist >= low) & (dist <= high)
        inside[[START, FINISH]] = False              # on ne revient pas au départ
        rank = np.flatnonzero(inside)
        if i >= n_fixed or len(rank) > 4 * config.max_sites:
            per_stratum = config.run_in_per_stratum if i in homes else config.per_stratum
            rank = _stratified(rank, delta[rank], dist[rank], bounds, config, rng, per_stratum)
        found.update((min(i, j), max(i, j)) for j in rank.tolist())
    return sorted(found)


def _across(
    sites: Sequence[Site], n_fixed: int, bounds: tuple[float, float], ctx: LegContext, config: CatalogConfig, rng: np.random.Generator,
) -> list[tuple[int, int]]:
    """Jambes d'une rive à l'autre d'un bassin : sans elles, un circuit de port reste du même côté."""
    if ctx.basins.is_empty:
        return []
    low, high = max(bounds[0], 80.0), config.basin_reach * bounds[1]
    pairs = [
        (i, j) for i, j in combinations(range(n_fixed, len(sites)), 2)
        if low <= math.dist(sites[i].stand_xy, sites[j].stand_xy) <= high and across_basin(sites[i].stand_xy, sites[j].stand_xy, ctx)
    ]
    return [pairs[k] for k in sorted(rng.permutation(len(pairs))[:config.basin_pairs])]


def _stratified(
    rank: np.ndarray, delta: np.ndarray, dist: np.ndarray, bounds: tuple[float, float],
    config: CatalogConfig, rng: np.random.Generator, per_stratum: int,
) -> np.ndarray:
    """Quelques destinations par secteur de direction et par tranche de longueur. Les tranches sont
    égales en proportion (de 30 à 70 m, de 70 à 160 m…) : un circuit a besoin de jambes courtes."""
    sector = (np.arctan2(delta[:, 1], delta[:, 0]) + math.pi) / (2 * math.pi) * config.sectors
    tier = np.log(dist / bounds[0]) / math.log(bounds[1] / bounds[0]) * config.length_tiers
    stratum = np.minimum(sector.astype(int), config.sectors - 1) * config.length_tiers \
        + np.minimum(tier.astype(int), config.length_tiers - 1)
    order = rng.permutation(len(rank))
    order = order[np.argsort(stratum[order], kind="stable")]
    s = stratum[order]
    first = np.searchsorted(s, s)                    # rang du premier de la même tranche
    return rank[order[np.arange(len(s)) - first < per_stratum]]


def _run_in(
    sites: Sequence[Site], finish: XY, lines: LineIndex | None, config: CatalogConfig, easy: Collection[str] = (),
) -> list[Site]:
    """Derniers postes possibles, près de l'arrivée : au bord d'une ligne nette s'il y en a (`lines`), sinon tous,
    et à défaut les plus proches. Une jonction trop facile (`easy`) ne sert que s'il n'y a rien d'autre."""
    low, high = config.run_in_m
    near = [s for s in sites if low <= math.dist(s.xy, finish) <= high]
    if lines is not None:
        near = [s for s in near if lines.nearest(s.xy, _RUN_IN_LINES, _BESIDE_M) is not None] or near
    near = [s for s in near if s.kind != "jonction" or s.id not in easy] or near
    if not near:
        beyond = [s for s in sites if math.dist(s.xy, finish) > high]
        return sorted(beyond, key=lambda s: (math.dist(s.xy, finish), s.id))[:_NEAREST_HOMES]
    return _spread(near, [finish], config.run_in_sites, np.random.default_rng(0))


def _on_path(site: Site, lines: LineIndex, within_m: float = EASY_PATH_M) -> bool:
    return any(ref.family == "chemin" for ref in lines.within(shapely.Point(site.xy).buffer(within_m), ("L1",)))


def _finest(sites: Sequence[Site], every: Sequence[Site]) -> list[Site]:
    """Ceux des `sites` qui sont dans la zone la plus riche en petit relief ; aucun si la carte n'en a pas."""
    small = np.array([s.xy for s in every if s.rejected is None and s.family in _FINE_FAMILIES])
    if not len(small) or not sites:
        return []
    around = cKDTree(small).query_ball_point([s.xy for s in sites], FINE_RADIUS_M, return_length=True)
    enough = max(FINE_MIN, FINE_SHARE * around.max())
    return [s for s, n in zip(sites, around.tolist(), strict=True) if n >= enough]


def _nests(sites: Sequence[Site], spacing_m: float, config: CatalogConfig) -> list[list[Site]]:
    """Petites zones, un parc par exemple, où plusieurs éléments permettent de grouper des postes. Celles qui
    ont le plus d'éléments différents des coins de bâtiment passent d'abord."""
    if not config.nests or not sites:
        return []
    xy = np.array([s.xy for s in sites])
    found = []
    for i, around in enumerate(cKDTree(xy).query_ball_point(xy, config.nest_radius_m, return_sorted=True)):
        nest: list[Site] = []
        for s in sorted((sites[k] for k in around), key=lambda s: (s.family == "batiment", math.dist(s.xy, sites[i].xy), s.id)):
            if len(nest) < config.nest_sites and all(math.dist(s.xy, t.xy) >= spacing_m for t in nest):
                nest.append(s)
        if len(nest) >= 3:
            found.append((-sum(1 if s.family == "batiment" else 2 for s in nest), sites[i].id, sites[i].xy, nest))
    kept: list[tuple[XY, list[Site]]] = []
    for _, _, center, nest in sorted(found, key=lambda x: x[:2]):
        if len(kept) < config.nests and all(math.dist(center, c) >= config.nest_gap_m for c, _ in kept):
            kept.append((center, nest))
    return [nest for _, nest in kept]


def _on_map(
    pairs: list[tuple[int, int]], sites: Sequence[Site], n_fixed: int, lines: LineIndex, config: CatalogConfig,
) -> tuple[list[tuple[int, int]], int]:
    """Sans les jambes dont le trait sort de la carte, sauf entre deux points imposés. Et combien il y en avait."""
    xy = np.array([s.xy for s in sites])
    drawn = shapely.linestrings(xy[np.array(pairs, int).reshape(-1, 2)])
    outside = np.flatnonzero(~shapely.covers(lines.mapped, drawn))
    far = outside[shapely.length(shapely.difference(drawn[outside], lines.mapped)) > config.max_off_map_m]
    dropped = {k for k in far.tolist() if max(pairs[k]) >= n_fixed}
    return [pair for k, pair in enumerate(pairs) if k not in dropped], len(dropped)


_BESIDE_M = 5.0
_NEAREST_HOMES = 3
"""Derniers postes gardés quand aucun n'est à la distance voulue de l'arrivée. source="implementation" """


def _last_legs(sites: Sequence[Site], max_leg_m: float, config: CatalogConfig) -> list[int]:
    """Postes d'où l'on peut finir."""
    finish = sites[FINISH].stand_xy
    near = sorted((math.dist(s.stand_xy, finish), i) for i, s in enumerate(sites) if i > FINISH)
    return [i for dist, i in near[:config.finish_candidates] if 0 < dist <= max_leg_m]


def near_runs(
    sites: Sequence[Site], spec: LevelSpec, ctx: LegContext, radius_m: float | None = None,
) -> dict[tuple[int, int], float]:
    """En ville, distance à courir entre les emplacements trop proches à vol d'oiseau."""
    min_run_m = course_rules(spec.fmt).min_run_m.value
    if min_run_m is None:
        return {}
    ranks = [i for i in range(len(sites)) if i != FINISH]
    found = {}
    for n, i in enumerate(ranks):
        for j in ranks[n + 1:]:
            a, b = sites[i].stand_xy, sites[j].stand_xy
            if 0 < math.dist(a, b) < min_run_m:
                there, _ = analyze_both_ways(a, b, ctx, radius_m=radius_m)
                found[i, j] = there.routes[0].length_m if there.routes else math.inf
    return found


# ---------------------------------------------------------------------------
# Analyse, répartie entre les cœurs
# ---------------------------------------------------------------------------

@dataclass
class _Job:
    ctx: LegContext | None        # None : lu dans `SharedContext` par chaque processus
    lines: LineIndex
    spec: LevelSpec
    sites: tuple[Site, ...]
    radius_m: float
    max_detour: float
    wrong: dict[int, XY | None] = field(default_factory=dict)      # `wrong_side` de chaque poste, à mesure

    def wrong_side(self, i: int) -> XY | None:
        if i not in self.wrong:
            self.wrong[i] = wrong_side(self.sites[i].stand_xy, self.ctx, self.radius_m)
        return self.wrong[i]


@dataclass
class _Found:
    legs: dict[tuple[int, int], LegEntry]
    refused: Counter
    to_finish: dict[int, LegEntry]


_job: _Job | None = None          # celle de ce processus


def _adopt(job: _Job) -> None:
    global _job
    _job = job


def _follow_parent() -> None:
    """Ce processus s'arrête avec celui qui l'a lancé. Sinon, fermer l'application pendant une
    recherche laisserait tourner des processus de plus d'un Go."""
    parent = multiprocessing.parent_process()

    def follow() -> None:
        parent.join()
        os._exit(1)

    threading.Thread(target=follow, daemon=True).start()


def _start_worker(job: _Job, shared: SharedContext) -> None:
    _follow_parent()
    _adopt(replace(job, ctx=shared.load()))


_TEMP_PREFIX = "aitraceur_catalogue_"
_STALE_S = 24 * 3600


def _sweep() -> None:
    """Efface les champs de temps, plusieurs Go, d'une recherche interrompue depuis plus d'un jour."""
    for folder in Path(tempfile.gettempdir()).glob(f"{_TEMP_PREFIX}*"):
        try:
            if time.time() - folder.stat().st_mtime > _STALE_S:
                shutil.rmtree(folder)
        except OSError as exc:         # encore ouvert ailleurs : au prochain passage
            log.warning("Dossier temporaire %s non effacé : %s", folder, exc)


def _run(job: _Job, pairs, last, config: CatalogConfig, progress):
    """D'abord un champ de temps par poste, puis les jambes, par lots."""
    jobs = [*pairs, *((i, FINISH) for i in last)]
    used = sorted({i for pair in jobs for i in pair})
    batches = [jobs[k:k + _BATCH] for k in range(0, len(jobs), _BATCH)]
    workers = min(6, max(1, (os.cpu_count() or 2) - 1)) if config.workers is None else config.workers
    done, total = 0, _FIELD_WEIGHT * len(used) + len(jobs)

    def tell(n: int) -> None:
        nonlocal done
        done += n
        if progress is not None:
            progress(done, total)

    if not workers:
        _adopt(job)
        for i in used:
            _prepare(i)
            tell(_FIELD_WEIGHT)
        for batch in batches:
            yield _analyze(batch)
            tell(len(batch))
        return
    # « spawn » partout : c'est le seul mode de Windows, et il est sûr dans un serveur à fils.
    context = multiprocessing.get_context("spawn")
    shared = SharedContext.save(job.ctx, job.ctx.fields.folder / "carte")
    given = replace(job, ctx=None), shared
    with ProcessPoolExecutor(workers, mp_context=context, initializer=_start_worker, initargs=given) as pool:
        for _ in pool.map(_prepare, used):
            tell(_FIELD_WEIGHT)
        waiting = {pool.submit(_analyze, batch): batch for batch in batches}
        for future in as_completed(waiting):
            yield future.result()
            tell(len(waiting[future]))


_BATCH = 40
_FIELD_WEIGHT = 3             # dans l'avancement, un champ de temps compte comme trois jambes


def _prepare(i: int) -> None:
    for key, cost in _job.ctx.cost.items():
        xy = _job.sites[i].stand_xy
        if np.isfinite(cost[_job.ctx.grid.cell_of(*xy)]):
            _job.ctx.fields.get(key, xy, _job.radius_m)


def _analyze(batch: list[tuple[int, int]]) -> _Found:
    job = _job
    found = _Found({}, Counter(), {})
    guided = [k for k in job.ctx.cost if k != PHYSICAL]
    eps = job.ctx.routes.choice_eps
    easier = level_spec(Color.JAUNE, job.spec.fmt) if job.spec.color in (Color.VIOLET, Color.NOIR) else None
    for i, j in batch:
        a, b = job.sites[i], job.sites[j]
        there, back = analyze_both_ways(a.stand_xy, b.stand_xy, job.ctx, guided=guided, radius_m=job.radius_m)
        if j == FINISH:
            if there.routes:
                found.to_finish[i] = finish_entry(i, there, job.spec)
            continue
        ways = [(i, j, there)] if i == START else [(i, j, there), (j, i, back)]
        for m, n, leg in ways:
            verdict = leg_conformity(leg, job.sites[m], job.sites[n], job.spec, job.lines, a_is_start=m == START)
            if not verdict.ok:
                found.refused[verdict.violations[0].param] += 1
            elif leg.detour > job.max_detour and not is_basin_choice(leg):
                found.refused[NO_ACCESS] += 1
            else:
                interest = leg_interest(leg, job.sites[n], job.spec, eps)
                easy = easier is not None and leg_conformity(
                    leg, job.sites[m], job.sites[n], easier, job.lines, a_is_start=m == START,
                ).ok
                glances = leg_glances(leg, job.wrong_side(n), job.ctx, job.radius_m) if seeks_traps(job.spec) else ()
                found.legs[m, n] = replace(leg_entry(m, n, leg, job.spec, interest), easy=easy, glances=glances)
    return found


def is_basin_choice(leg: LegFacts) -> bool:
    """Une jambe d'une rive à l'autre fait un grand détour, et c'est voulu : « créer un choix qui traverse le bassin »
    (traceur, 28 décembre 2026, Port-en-Bessin)."""
    return leg.around_m2 >= BASIN_M2


def leg_entry(a: int, b: int, leg: LegFacts, spec: LevelSpec, interest: Interest) -> LegEntry:
    route = reference_facts(leg, spec)
    classes = spec.get("handrail_classes") if spec.fmt is not Format.SPRINT else ("L1",)
    limit = (spec.get("catching_max_m") if spec.fmt is not Format.SPRINT else None) or math.inf
    return LegEntry(
        a=a, b=b, time_s=route.time_s, route_m=route.length_m, straight_m=leg.straight_m, climb_m=route.climb_m,
        interest=interest.score, reasons_fr=interest.reasons_fr, choice=interest.choice,
        exit_bearing_deg=route.exit_bearing_deg, approach_bearing_deg=route.approach_bearing_deg,
        n_midleg_line_changes=route.n_line_changes(classes),
        has_catching=any(s is not None and s.dist_m <= limit for s in leg.catching.values()),
        route_xy=tuple(map(tuple, route.xy.tolist())),
        road_m=max((r.road_m for r in _near_best(leg)), default=0.0),
        path_m=route.on_line_m(("L1",)), path_ends_near=_path_ends_near(leg), around_m2=leg.around_m2, climb_gap_m=leg.climb_gap_m,
        leaves_by=_gates(leg, at_end=False), arrives_by=_gates(leg, at_end=True),
    )


def finish_entry(a: int, leg: LegFacts, spec: LevelSpec) -> LegEntry:
    """Du dernier poste à l'arrivée : un couloir balisé. En forêt, il suit la main courante s'il y en a une."""
    def share(route: RouteFacts) -> float:
        return route.on_line_m(_RUN_IN_LINES) / route.length_m if route.length_m else 0.0

    route = leg.routes[0] if spec.fmt is Format.SPRINT else max(leg.routes, key=lambda r: (round(share(r), 2), -r.time_s))
    entry = leg_entry(a, FINISH, replace(leg, routes=(route,), guided={}), spec, Interest(0.0, {}, ()))
    return replace(entry, line_share=share(route))


def _near_best(leg: LegFacts) -> list[RouteFacts]:
    """Les itinéraires qui valent le plus rapide."""
    return [r for r in leg.routes if r.time_s <= NEAR_BEST * leg.routes[0].time_s and r.length_m > 0]


def _path_ends_near(leg: LegFacts) -> bool:
    return any(
        r.time_s <= PATH_WORTH * leg.routes[0].time_s and r.on_line_m(("L1",)) >= PATH_SHARE * r.length_m
        and r.left_line_m(("L1",)) <= OFF_PATH_M for r in leg.routes
    )


def _gates(leg: LegFacts, *, at_end: bool) -> tuple[XY, ...]:
    """Où passent, à `GATE_M` d'un bout de la jambe, les itinéraires qui valent le plus rapide."""
    found = []
    for route in _near_best(leg):
        s = min(GATE_M, route.length_m) / route.length_m
        point = shapely.line_interpolate_point(shapely.linestrings(route.xy), 1 - s if at_end else s, normalized=True)
        found.append((float(point.x), float(point.y)))
    return tuple(found)
