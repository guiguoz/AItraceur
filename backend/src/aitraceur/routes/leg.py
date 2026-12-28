"""Analyse d'une jambe : les itinéraires entre deux postes et ce qu'ils demandent (étape 5.4)."""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace

import numpy as np
import shapely
from shapely.geometry import LineString, Point

from aitraceur.routes.alternatives import RouteSet, route_alternatives
from aitraceur.routes.context import PHYSICAL, LegContext, radius_for, wider
from aitraceur.routes.features import (
    RouteFacts,
    Support,
    attack_point,
    catching_line,
    route_facts,
)
from aitraceur.routes.timefield import XY, Route, TimeField, window_cell

LINE_CLASSES = ("L1", "L2", "L3")
SLOWER = 0.03
"""Écart de temps à partir duquel un itinéraire qui tourne plus n'intéresse personne. source="traceur, 28/12/2026"
(Dôme 4 → 5 : 5 % de plus et un virage de plus) ; valeur exacte : implementation."""


@dataclass(frozen=True)
class LegFacts:
    """Temps en secondes à l'allure de référence : à multiplier par celle du niveau."""

    a_xy: XY
    b_xy: XY
    straight_m: float
    routes: tuple[RouteFacts, ...]             # du plus rapide au plus lent ; vide si B est inatteignable
    n_choices: int                             # itinéraires à moins de `choice_eps` du plus rapide
    spread: float | None                       # retard du 2e sur le 1er, en part ; None s'il est seul
    detour: float | None                       # longueur du plus rapide ÷ vol d'oiseau
    guided: Mapping[str, RouteFacts | None]    # meilleur itinéraire sans quitter ces lignes
    guided_alt_ratio: Mapping[str, float | None]   # temps de la 2e variante conduite ÷ 1re
    attack: Mapping[int, Support | None]       # par évidence maximale de l'élément d'attaque
    catching: Mapping[str, Support | None]     # par classe de ligne
    barrier_at_control: bool                   # ville : infranchissable collé au poste, qui commande l'approche
    n_obstacles: int                           # infranchissables sur la ligne droite, à contourner
    multi_level: tuple[bool, ...]              # par itinéraire : passe par un pont, un tunnel…
    around_m2: float = 0.0
    """Entre deux itinéraires qui se valent : terrain presque impénétrable en forêt, eau infranchissable en ville."""
    climb_gap_m: float = 0.0                   # différence de montée entre deux itinéraires qui se valent

    @property
    def ways(self) -> tuple[RouteFacts, ...]:
        """Itinéraires qu'un coureur prendrait vraiment, du plus rapide au plus lent : ni détour, ni variante à la fois
        plus lente et plus compliquée qu'une autre. « Personne ne prendra le vert » (traceur, 28 décembre 2026)."""
        near = self.routes[:self.n_choices]
        return tuple(
            r for k, r in enumerate(near)
            if not any(r.time_s > (1 + SLOWER) * q.time_s and r.n_turns > q.n_turns for q in near[:k])
        )

    @property
    def flags(self) -> tuple[str, ...]:
        return ("multi_niveaux",) if any(self.multi_level) else ()

    @property
    def attack_dist_m(self) -> dict[int, float | None]:
        return {k: s and s.dist_m for k, s in self.attack.items()}

    @property
    def catching_dist_m(self) -> dict[str, float | None]:
        return {k: s and s.dist_m for k, s in self.catching.items()}

    def line_share(self, classes: Collection[str]) -> float | None:
        """Part de la jambe que l'on peut courir le long d'une ligne sans vraiment perdre de temps :
        la plus grande parmi les `n_choices` itinéraires. Le plus rapide seul coupe souvent à travers
        bois pour quelques secondes, ce qu'un coureur ne fait pas (étape 5.6)."""
        shares = [r.on_line_m(classes) / r.length_m for r in self.routes[:self.n_choices] if r.length_m > 0]
        return max(shares, default=None)


def across_basin(a_xy: XY, b_xy: XY, ctx: LegContext) -> bool:
    """En ville : le trait de cette jambe traverse un bassin, une rivière large, un port."""
    return not ctx.basins.is_empty and LineString([a_xy, b_xy]).intersection(ctx.basins).length >= 10.0


def analyze_leg(
    a_xy: XY, b_xy: XY, ctx: LegContext, *, guided: Collection[str] = (), radius_m: float | None = None,
) -> LegFacts:
    """Jambe entre deux places de coureur (`Site.stand_xy`). `guided` : classes de lignes à essayer ;
    `radius_m` : comme pour `analyze_both_ways`."""
    return _describe(_search(a_xy, b_xy, ctx, guided, radius_m), ctx)


def analyze_both_ways(
    a_xy: XY, b_xy: XY, ctx: LegContext, *, guided: Collection[str] = (), radius_m: float | None = None,
) -> tuple[LegFacts, LegFacts]:
    """La jambe de A à B et celle de B à A : les mêmes itinéraires, cherchés une seule fois.
    `radius_m` : rayon des champs de temps, si toutes les jambes d'un poste doivent partager le même.
    Il n'est alors jamais agrandi : un itinéraire qui en sort n'est pas trouvé."""
    found = _search(a_xy, b_xy, ctx, guided, radius_m)
    return _describe(found, ctx), _describe(found.reversed(), ctx)


@dataclass(frozen=True)
class _Found:
    """Itinéraires d'une jambe, avant toute mesure."""

    a_xy: XY
    b_xy: XY
    routes: RouteSet
    guided: Mapping[str, RouteSet]
    from_a: TimeField | None
    from_b: TimeField | None

    def reversed(self) -> _Found:
        return _Found(
            self.b_xy, self.a_xy, _turned(self.routes), {k: _turned(r) for k, r in self.guided.items()},
            self.from_b, self.from_a,
        )


def _turned(found: RouteSet) -> RouteSet:
    return RouteSet(tuple(Route(r.xy[::-1], r.time_s, r.length_m) for r in found.routes), found.best_time_s)


def _search(a_xy: XY, b_xy: XY, ctx: LegContext, guided: Collection[str], radius_m: float | None = None) -> _Found:
    if radius_m is not None and across_basin(a_xy, b_xy, ctx):
        radius_m = max(radius_m, ctx.routes.around_basin_m)
    if b_xy < a_xy:
        # Toujours cherchée dans le même sens : deux itinéraires presque aussi rapides pourraient
        # sinon s'échanger selon que l'on part de A ou de B.
        return _search(b_xy, a_xy, ctx, guided, radius_m).reversed()
    found, from_a, from_b = _alternatives(PHYSICAL, a_xy, b_xy, ctx, ctx.routes, radius_m)
    variants = {}
    for key in guided:
        variants[key] = RouteSet((), math.inf)
        if all(np.isfinite(ctx.cost[key][ctx.grid.cell_of(*p)]) for p in (a_xy, b_xy)):
            wide = replace(ctx.routes, eps=ctx.features.config.guided_eps)
            variants[key], _, _ = _alternatives(key, a_xy, b_xy, ctx, wide, radius_m)
    return _Found(a_xy, b_xy, found, variants, from_a, from_b)


def _describe(found: _Found, ctx: LegContext) -> LegFacts:
    cfg, b_xy = ctx.features.config, found.b_xy
    straight = math.dist(found.a_xy, b_xy)
    routes = _facts(found.routes, ctx)
    guided = {key: _facts(variants, ctx) for key, variants in found.guided.items()}
    best = routes[0] if routes else None
    times = [r.time_s for r in routes]
    rivals = [r for r in routes[1:] if r.time_s <= (1 + ctx.routes.choice_eps / (1 if ctx.sprint else 2)) * times[0]]
    return LegFacts(
        a_xy=found.a_xy, b_xy=b_xy, straight_m=straight, routes=routes,
        n_choices=sum(t <= (1 + ctx.routes.choice_eps) * times[0] for t in times),
        spread=(times[1] - times[0]) / times[0] if len(times) > 1 else None,
        detour=best.length_m / straight if best and straight > 0 else None,
        guided={key: kept[0] if kept else None for key, kept in guided.items()},
        guided_alt_ratio={
            key: kept[1].time_s / kept[0].time_s if len(kept) > 1 else None for key, kept in guided.items()
        },
        attack={k: attack_point(best, k, ctx.features) if best else None for k in cfg.attack_obviousness},
        catching={
            cls: catching_line(b_xy, best.approach_bearing_deg, int(cls[1:]), ctx.features)
            if best and best.length_m > 0 else None
            for cls in LINE_CLASSES
        },
        barrier_at_control=ctx.sprint and found.from_b is not None and _barrier(b_xy, found.from_b, ctx),
        n_obstacles=_obstacles(found.a_xy, b_xy, best, ctx),
        multi_level=tuple(len(r.xy) > 1 and ctx.multi_level.intersects(LineString(r.xy)) for r in routes),
        around_m2=max(((_water_m2 if ctx.sprint else _impenetrable_m2)(best.xy, r.xy, ctx) for r in rivals), default=0.0),
        climb_gap_m=max((abs(r.climb_m - best.climb_m) for r in rivals if None not in (r.climb_m, best.climb_m)), default=0.0),
    )


def _between(one: np.ndarray, two: np.ndarray) -> shapely.Geometry:
    return shapely.make_valid(shapely.polygons(np.concatenate([one, two[::-1]])))


def _water_m2(one: np.ndarray, two: np.ndarray, ctx: LegContext) -> float:
    """Bassin, canal ou rivière entre deux itinéraires : on passe par un pont ou par un autre, ou l'on fait le tour."""
    return 0.0 if ctx.basins.is_empty else float(_between(one, two).intersection(ctx.basins).area)


def _impenetrable_m2(one: np.ndarray, two: np.ndarray, ctx: LegContext) -> float:
    """Surface presque impénétrable, ou infranchissable, qu'entourent deux itinéraires : ce que l'on contourne d'un
    côté ou de l'autre."""
    grid, speed = ctx.grid, ctx.features.speed_class
    loop = _between(one, two)
    if loop.area == 0:
        return 0.0
    west, south, east, north = loop.bounds
    rows = np.arange(max(0, int((grid.y0 - north) / grid.res_m)), min(grid.n_rows, int((grid.y0 - south) / grid.res_m) + 1), 2)
    cols = np.arange(max(0, int((west - grid.x0) / grid.res_m)), min(grid.n_cols, int((east - grid.x0) / grid.res_m) + 1), 2)
    shut = np.isin(speed[np.ix_(rows, cols)], (0, 5))
    if not shut.any():
        return 0.0
    r, c = np.nonzero(shut)
    x, y = grid.x0 + (cols[c] + 0.5) * grid.res_m, grid.y0 - (rows[r] + 0.5) * grid.res_m
    shapely.prepare(loop)
    return float(shapely.contains_xy(loop, x, y).sum()) * (2 * grid.res_m) ** 2


def _facts(found: RouteSet, ctx: LegContext) -> tuple[RouteFacts, ...]:
    """Mesures des itinéraires, du plus rapide au plus lent une fois les montées comptées."""
    return tuple(sorted((route_facts(r, ctx.features) for r in found.routes), key=lambda r: r.time_s))


def _alternatives(
    key: str, a_xy: XY, b_xy: XY, ctx: LegContext, config, radius_m: float | None,
) -> tuple[RouteSet, TimeField | None, TimeField | None]:
    """Itinéraires dans une fenêtre autour de la jambe, et les champs de temps de A et de B. Sans
    `radius_m`, la fenêtre est agrandie tant qu'il n'y en a aucun."""
    if not ctx.connected(key, a_xy, b_xy):
        return RouteSet((), math.inf), None, None
    radius = radius_m or radius_for(math.dist(a_xy, b_xy))
    while True:
        fa, fb = (ctx.fields.get(key, p, radius) for p in (a_xy, b_xy))
        found = route_alternatives(fa, fb, ctx.cost[key], config)
        if found.routes or radius_m or math.isinf(radius):
            return found, fa, fb
        radius = wider(radius)


def _obstacles(a_xy: XY, b_xy: XY, best: RouteFacts | None, ctx: LegContext) -> int:
    """Zones infranchissables que coupe la ligne droite et que l'itinéraire contourne vraiment. Une
    droite qui rase une façade y entre et en ressort sans cesse : ce n'est pas un obstacle."""
    grid, cfg, n = ctx.grid, ctx.features.config, max(2, math.ceil(2 * math.dist(a_xy, b_xy) / ctx.grid.res_m))
    x, y = np.linspace(a_xy, b_xy, n).T
    rows = np.clip(((grid.y0 - y) / grid.res_m).astype(int), 0, grid.n_rows - 1)
    cols = np.clip(((x - grid.x0) / grid.res_m).astype(int), 0, grid.n_cols - 1)
    blocked = np.flatnonzero(np.isinf(ctx.cost[PHYSICAL][rows, cols]))
    if not len(blocked):
        return 0
    step_m = math.dist(a_xy, b_xy) / (n - 1)
    runs = np.split(blocked, np.flatnonzero(np.diff(blocked) * step_m > cfg.obstacle_gap_m) + 1)
    if best is None:
        return len(runs)
    route = LineString(best.xy)
    middles = [(run[0] + run[-1]) // 2 for run in runs]
    return sum(route.distance(Point(x[k], y[k])) > cfg.obstacle_aside_m for k in middles)


def _barrier(b_xy: XY, from_b: TimeField, ctx: LegContext) -> bool:
    """Le poste touche un infranchissable dont l'autre côté, tout proche, est loin à la course."""
    cfg, grid = ctx.features.config, ctx.grid
    row, col = window_cell(grid, from_b.window, b_xy)
    reach = math.ceil(cfg.barrier_other_side_m / grid.res_m)
    r0, c0 = max(0, row - reach), max(0, col - reach)
    t = from_b.t_s[r0:row + reach + 1, c0:col + reach + 1]
    rows, cols = np.ogrid[r0:r0 + t.shape[0], c0:c0 + t.shape[1]]
    dist = np.hypot(rows - row, cols - col) * grid.res_m
    cost = ctx.cost[PHYSICAL][from_b.window[0] + r0:, from_b.window[2] + c0:][:t.shape[0], :t.shape[1]]
    touches = (np.isinf(cost) & (dist <= cfg.barrier_near_m)).any()
    # Un jardin fermé (temps infini) n'est l'autre côté de rien : on n'y arrive jamais.
    far = np.isfinite(t) & (t > cfg.barrier_time_s) & (dist <= cfg.barrier_other_side_m)
    return bool(touches and far.any())
