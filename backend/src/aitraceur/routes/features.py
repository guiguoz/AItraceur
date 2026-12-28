"""Mesures d'un itinéraire et d'une jambe (étape 5.4). Des nombres, aucun jugement."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from itertools import pairwise

import numpy as np
import shapely
from shapely.geometry import LineString

from aitraceur.relief.dtm import Dtm
from aitraceur.relief.slope import climb_m, climb_time_s
from aitraceur.routes.config import DEFAULT_COST, CostConfig, FeatureConfig
from aitraceur.routes.segments import LineSegments, undirected_angle
from aitraceur.routes.timefield import Route, resample

XY = tuple[float, float]


@dataclass(frozen=True)
class OfflineRun:
    start_s_m: float
    length_m: float
    all_open: bool                  # tout le tronçon est en terrain ouvert
    ends_on: str | None             # classe de la ligne qui le termine ; None si c'est le poste


@dataclass(frozen=True)
class Support:
    """Élément qui aide à trouver le poste : point d'attaque ou ligne d'arrêt."""

    dist_m: float
    label_fr: str


@dataclass(frozen=True)
class RouteFacts:
    xy: np.ndarray                  # l'itinéraire tendu, (n, 2)
    flat_time_s: float              # à l'allure de référence, sans les montées
    climb_m: float | None           # somme des montées ; None si le relief n'est pas connu
    climb_time_s: float
    length_m: float
    sample_xy: np.ndarray           # points à distance égale
    s_m: np.ndarray                 # leur abscisse
    line_class: np.ndarray          # uint8 : 0 aucune, 1 à 3 = L1 à L3 suivie
    line_id: np.ndarray             # int32 : identité de la ligne suivie, −1 si aucune
    line_family: tuple[str, ...]    # famille de la ligne suivie, "" si aucune
    on_road: np.ndarray             # bool : le long d'une route large
    in_open: np.ndarray             # bool
    speed_class: np.ndarray         # uint8
    n_turns: int
    crossings: Mapping[str, int]    # lignes « lentes » franchies, par famille
    n_collecting: int               # points d'appui : lignes L1 et L2 coupées, éléments évidents frôlés
    exit_bearing_deg: float
    approach_bearing_deg: float
    follow_angle_deg: float
    line_gap_m: float

    @property
    def time_s(self) -> float:
        """À l'allure de référence, montées comprises."""
        return self.flat_time_s + self.climb_time_s

    @property
    def _share_m(self) -> np.ndarray:
        """Longueur que représente chaque échantillon : la moitié aux deux bouts."""
        n = len(self.s_m)
        if n < 2:
            return np.zeros(n)
        share = np.full(n, self.length_m / (n - 1))
        share[[0, -1]] /= 2
        return share

    def on_line_m(self, classes: Collection[str]) -> float:
        """Longueur parcourue le long d'une ligne de ces classes."""
        return float(self._share_m[np.isin(self.line_class, _ranks(classes))].sum())

    def left_line_m(self, classes: Collection[str]) -> float:
        """Distance courue après avoir quitté la dernière ligne de ces classes ; tout l'itinéraire s'il n'en suit pas."""
        followed = np.flatnonzero(np.isin(self.line_class, _ranks(classes)))
        return self.length_m - float(self.s_m[followed[-1]]) if len(followed) else self.length_m

    @property
    def road_m(self) -> float:
        """Longueur parcourue le long d'une route large."""
        return float(self._share_m[self.on_road].sum())

    def in_speed_m(self, classes: Collection[str]) -> float:
        """Longueur parcourue sur un terrain de ces classes de vitesse (« V1 » à « V5 »)."""
        return float(self._share_m[np.isin(self.speed_class, _ranks(classes))].sum())

    def longest_same_line_m(self, classes: Collection[str]) -> float:
        """Plus long passage d'une traite le long d'une même ligne de ces classes."""
        on = np.isin(self.line_class, _ranks(classes))
        share = self._share_m
        return max((
            float(share[first:stop].sum()) for first, stop in _runs_of(np.where(on, self.line_id, -1)) if on[first]
        ), default=0.0)

    def n_ground_kinds(self, min_share: float) -> int:
        """Familles de lignes suivies et classes de vitesse qui tiennent au moins cette part de l'itinéraire."""
        if self.length_m <= 0:
            return 0
        share, family = self._share_m / self.length_m, np.array(self.line_family)
        lines = sum(share[family == f].sum() >= min_share for f in set(self.line_family) - {""})
        speeds = sum(share[self.speed_class == v].sum() >= min_share for v in np.unique(self.speed_class))
        return int(lines + speeds)

    def offline_runs(self, classes: Collection[str], open_counts: bool) -> list[OfflineRun]:
        """Passages sans ligne de ces classes ni, si `open_counts`, terrain ouvert."""
        guided = np.isin(self.line_class, _ranks(classes))
        if open_counts:
            guided = guided | self.in_open
        share, found = self._share_m, []
        for first, stop in _runs(~guided):
            after = int(self.line_class[stop]) if stop < len(guided) else 0
            found.append(OfflineRun(
                start_s_m=float(self.s_m[first]),
                length_m=float(share[first:stop].sum()),
                all_open=bool(self.in_open[first:stop].all()),
                ends_on=f"L{after}" if after else None,
            ))
        return found

    def n_line_changes(self, classes: Collection[str]) -> int:
        """Fois où le coureur quitte une ligne pour une autre. Aller tout droit à un carrefour,
        sur un chemin de même famille, n'en est pas une."""
        on = np.isin(self.line_class, _ranks(classes))
        step = self.s_m[1] if len(self.s_m) > 1 else 1.0
        stretches = []
        for first, stop in _runs_of(np.where(on, self.line_id, -1)):
            if on[first] and self.s_m[stop - 1] - self.s_m[first] + step >= self.line_gap_m:
                stretches.append((first, stop))
        changes = 0
        for (f1, l1), (f2, l2) in pairwise(stretches):
            if self.line_id[f1] == self.line_id[f2]:
                continue
            turned = _angle_between(self._heading(f1, l1, at_end=True), self._heading(f2, l2, at_end=False))
            changes += self.line_family[f1] != self.line_family[f2] or turned > self.follow_angle_deg
        return changes

    def _heading(self, first: int, stop: int, *, at_end: bool) -> float:
        """Cap au début ou à la fin d'un tronçon, sur `line_gap_m` au plus."""
        n = max(1, math.ceil(self.line_gap_m / max(self.s_m[1], 1e-9)))
        i, j = (max(first, stop - 1 - n), stop - 1) if at_end else (first, min(stop - 1, first + n))
        return _bearing(self.sample_xy[i], self.sample_xy[j if j > i else min(i + 1, len(self.s_m) - 1)])


@dataclass(frozen=True)
class RouteContext:
    """Ce qu'il faut connaître de la carte pour mesurer un itinéraire."""

    grid: object
    speed_class: np.ndarray
    in_open: np.ndarray
    segments: LineSegments
    slow_tree: shapely.STRtree          # lignes qui font perdre du temps à qui les franchit
    slow_families: tuple[str, ...]
    site_xy: np.ndarray                 # sites valables
    site_obviousness: np.ndarray
    site_label: tuple[str, ...]
    corridor_m: float
    config: FeatureConfig
    dtm: Dtm | None = None
    cost: CostConfig = DEFAULT_COST


def route_facts(route: Route, ctx: RouteContext) -> RouteFacts:
    config, segments = ctx.config, ctx.segments
    xy = resample(route.xy, config.step_m) if route.length_m > 0 else route.xy[:1]
    s_m = np.linspace(0, route.length_m, len(xy))
    if len(xy) > 1:
        followed = segments.followed(xy, _directions(xy, config), ctx.corridor_m, config.follow_angle_deg)
        line = LineString(route.xy)
        n_turns, crossings = _count_turns(line, config), _slow_crossings(line, ctx)
        collecting = _collecting(line, followed, s_m, ctx)
        exit_deg, approach_deg = _end_bearings(route, config)
    else:
        followed = np.full(len(xy), -1)
        n_turns, crossings, collecting, exit_deg, approach_deg = 0, {}, 0, 0.0, 0.0
    climb = climb_m(route.xy, ctx.dtm) if ctx.dtm is not None else None
    on = followed >= 0
    r = np.clip(((ctx.grid.y0 - xy[:, 1]) / ctx.grid.res_m).astype(int), 0, ctx.grid.n_rows - 1)
    c = np.clip(((xy[:, 0] - ctx.grid.x0) / ctx.grid.res_m).astype(int), 0, ctx.grid.n_cols - 1)
    return RouteFacts(
        xy=route.xy, flat_time_s=route.time_s, climb_m=climb, climb_time_s=climb_time_s(climb or 0.0, ctx.cost),
        length_m=route.length_m, sample_xy=xy, s_m=s_m,
        line_class=_pick(segments.line_class, followed, on, 0).astype(np.uint8),
        line_id=_pick(segments.line_id, followed, on, -1).astype(np.int32),
        line_family=tuple(segments.lines[k].family if k >= 0 else "" for k in followed.tolist()),
        on_road=_pick(segments.is_road, followed, on, 0).astype(bool),
        in_open=ctx.in_open[r, c], speed_class=ctx.speed_class[r, c],
        n_turns=n_turns, crossings=crossings, n_collecting=collecting,
        exit_bearing_deg=exit_deg, approach_bearing_deg=approach_deg,
        follow_angle_deg=config.follow_angle_deg, line_gap_m=config.line_gap_m,
    )


def attack_point(facts: RouteFacts, max_obviousness: int, ctx: RouteContext) -> Support | None:
    """Dernier élément évident avant le poste, et sa distance le long de l'itinéraire. Les jonctions
    et les croisements de lignes sont des sites : ils comptent. À 0 m si le poste est évident."""
    if facts.length_m <= 0:
        return None
    line = LineString(facts.xy)
    easy = np.flatnonzero(ctx.site_obviousness <= max_obviousness)
    easy = easy[shapely.dwithin(line, shapely.points(ctx.site_xy[easy]), ctx.config.attack_near_m)]
    if not len(easy):
        return None
    at_m = shapely.line_locate_point(line, shapely.points(ctx.site_xy[easy]))
    last = int(np.argmax(at_m))
    left_m = facts.length_m - float(at_m[last])
    return Support(left_m, ctx.site_label[easy[last]]) if left_m <= ctx.config.attack_search_m else None


def catching_line(b_xy: XY, approach_deg: float, line_class: int, ctx: RouteContext) -> Support | None:
    """Première ligne en travers derrière le poste, dans l'axe d'arrivée."""
    config, seg = ctx.config, ctx.segments
    axis = math.radians(90 - approach_deg)       # cap (nord, sens horaire) → angle (est, trigonométrique)
    half = math.radians(config.catch_half_angle_deg)
    arc = axis + np.linspace(-half, half, 13)
    x, y = b_xy
    sector = shapely.Polygon([b_xy, *zip(x + config.catch_radius_m * np.cos(arc), y + config.catch_radius_m * np.sin(arc))])
    hits = seg.tree.query(sector, predicate="intersects")
    owner = seg.owner[hits]
    across = undirected_angle(seg.angle[hits], np.full(len(hits), axis)) >= math.radians(config.catch_min_angle_deg)
    hits = hits[across & (seg.line_class[owner] == line_class)]
    if not len(hits):
        return None
    parts = shapely.intersection(sector, seg.geoms[hits])
    ids = seg.line_id[seg.owner[hits]]
    lengths, dists = shapely.length(parts), shapely.distance(parts, shapely.Point(b_xy))
    best = None
    for k in np.unique(ids):
        mine = ids == k
        dist = float(dists[mine].min())
        width = 2 * dist * math.tan(half)
        if lengths[mine].sum() >= config.catch_min_share * width and (best is None or dist < best.dist_m):
            best = Support(dist, seg.lines[seg.owner[hits[mine][0]]].label_fr)
    return best


# ---------------------------------------------------------------------------
# Détails
# ---------------------------------------------------------------------------

def _ranks(classes: Collection[str]) -> list[int]:
    return [int(cls[1:]) for cls in classes]


def _pick(values: np.ndarray, rank: np.ndarray, on: np.ndarray, default: int) -> np.ndarray:
    out = np.full(len(rank), default)
    out[on] = values[rank[on]]
    return out


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Suites de vrais : (premier, dernier + 1)."""
    edges = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(np.int8), [0]])))
    return list(zip(edges[::2].tolist(), edges[1::2].tolist()))


def _runs_of(values: np.ndarray) -> list[tuple[int, int]]:
    """Suites de valeurs égales."""
    cuts = [0, *(np.flatnonzero(np.diff(values)) + 1).tolist(), len(values)]
    return list(pairwise(cuts))


def _directions(xy: np.ndarray, config: FeatureConfig) -> np.ndarray:
    k = max(1, round(config.tangent_m / config.step_m))
    n = len(xy)
    ahead, behind = np.minimum(np.arange(n) + k, n - 1), np.maximum(np.arange(n) - k, 0)
    delta = xy[ahead] - xy[behind]
    return np.arctan2(delta[:, 1], delta[:, 0])


def _bearing(a, b) -> float:
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360


def _angle_between(a_deg: float, b_deg: float) -> float:
    diff = abs(a_deg - b_deg) % 360
    return min(diff, 360 - diff)


def _end_bearings(route: Route, config: FeatureConfig) -> tuple[float, float]:
    """Cap des premiers et des derniers mètres."""
    reach = min(config.bearing_m, route.length_m)
    line = LineString(route.xy)
    start, end = route.xy[0], route.xy[-1]
    after, before = line.interpolate(reach), line.interpolate(route.length_m - reach)
    return _bearing(start, (after.x, after.y)), _bearing((before.x, before.y), end)


def _count_turns(line: LineString, config: FeatureConfig) -> int:
    """Changements de direction nets. Des angles rapprochés s'ajoutent : un virage arrondi est un
    virage, un zigzag autour d'un poteau n'en est pas un."""
    xy = shapely.get_coordinates(line.simplify(config.turn_simplify_m))
    delta = np.diff(xy, axis=0)
    lengths, angles = np.hypot(*delta.T), np.arctan2(delta[:, 1], delta[:, 0])
    deviations = (np.diff(angles) + np.pi) % (2 * np.pi) - np.pi
    turns, total = 0, 0.0
    for k, deviation in enumerate(deviations):
        if k and lengths[k] >= config.turn_merge_m:
            turns += abs(total) >= math.radians(config.turn_angle_deg) - 1e-9
            total = 0.0
        total += deviation
    return int(turns + (abs(total) >= math.radians(config.turn_angle_deg) - 1e-9))


def _slow_crossings(line: LineString, ctx: RouteContext) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for k in ctx.slow_tree.query(line, predicate="crosses"):
        cuts = line.intersection(ctx.slow_tree.geometries[k])
        counts[ctx.slow_families[k]] += sum(g.geom_type == "Point" for g in shapely.get_parts(cuts))
    return dict(sorted(counts.items()))


def _collecting(line: LineString, followed: np.ndarray, s_m: np.ndarray, ctx: RouteContext) -> int:
    config, segments = ctx.config, ctx.segments
    owner, at_m = segments.crossed(line, (1, 2))
    seen: dict[int, float] = {}
    n_lines = 0
    for k, s in zip(owner.tolist(), at_m.tolist()):
        sample = min(round(s / max(s_m[1], 1e-9)), len(followed) - 1)
        same = followed[sample] >= 0 and segments.line_id[followed[sample]] == segments.line_id[k]
        line_id = int(segments.line_id[k])
        if not same and s - seen.get(line_id, -math.inf) > config.line_gap_m:
            n_lines += 1
            seen[line_id] = s
    easy = ctx.site_xy[ctx.site_obviousness <= config.collect_max_obviousness]
    return n_lines + int(shapely.dwithin(line, shapely.points(easy), config.collect_near_m).sum())
