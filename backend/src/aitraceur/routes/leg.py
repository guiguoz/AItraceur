"""Analyse d'une jambe : les itinéraires entre deux postes et ce qu'ils demandent (étape 5.4)."""

from __future__ import annotations

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass, replace

import numpy as np
from shapely.geometry import LineString

from aitraceur.routes.alternatives import RouteSet, route_alternatives
from aitraceur.routes.context import PHYSICAL, LegContext, radius_for, wider
from aitraceur.routes.features import (
    RouteFacts,
    Support,
    attack_point,
    catching_line,
    route_facts,
)
from aitraceur.routes.timefield import XY, TimeField, window_cell

LINE_CLASSES = ("L1", "L2", "L3")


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


def analyze_leg(a_xy: XY, b_xy: XY, ctx: LegContext, *, guided: Collection[str] = ()) -> LegFacts:
    """Jambe entre deux places de coureur (`Site.stand_xy`). `guided` : classes de lignes à essayer."""
    cfg = ctx.features.config
    straight = math.dist(a_xy, b_xy)
    found, from_b = _alternatives(PHYSICAL, a_xy, b_xy, ctx, ctx.routes)
    routes = _facts(found, ctx)
    guided_best: dict[str, RouteFacts | None] = {}
    guided_ratio: dict[str, float | None] = {}
    for key in guided:
        variants = RouteSet((), math.inf)
        if all(np.isfinite(ctx.cost[key][ctx.grid.cell_of(*p)]) for p in (a_xy, b_xy)):
            variants, _ = _alternatives(key, a_xy, b_xy, ctx, replace(ctx.routes, eps=cfg.guided_eps))
        kept = _facts(variants, ctx)
        guided_best[key] = kept[0] if kept else None
        guided_ratio[key] = kept[1].time_s / kept[0].time_s if len(kept) > 1 else None

    best = routes[0] if routes else None
    times = [r.time_s for r in routes]
    return LegFacts(
        a_xy=a_xy, b_xy=b_xy, straight_m=straight, routes=routes,
        n_choices=sum(t <= (1 + ctx.routes.choice_eps) * times[0] for t in times),
        spread=(times[1] - times[0]) / times[0] if len(times) > 1 else None,
        detour=best.length_m / straight if best and straight > 0 else None,
        guided=guided_best, guided_alt_ratio=guided_ratio,
        attack={k: attack_point(best, k, ctx.features) if best else None for k in cfg.attack_obviousness},
        catching={
            cls: catching_line(b_xy, best.approach_bearing_deg, int(cls[1:]), ctx.features)
            if best and best.length_m > 0 else None
            for cls in LINE_CLASSES
        },
        barrier_at_control=ctx.sprint and from_b is not None and _barrier(b_xy, from_b, ctx),
        n_obstacles=_obstacles(a_xy, b_xy, ctx),
        multi_level=tuple(len(r.xy) > 1 and ctx.multi_level.intersects(LineString(r.xy)) for r in routes),
    )


def _facts(found: RouteSet, ctx: LegContext) -> tuple[RouteFacts, ...]:
    """Mesures des itinéraires, du plus rapide au plus lent une fois les montées comptées."""
    return tuple(sorted((route_facts(r, ctx.features) for r in found.routes), key=lambda r: r.time_s))


def _alternatives(key: str, a_xy: XY, b_xy: XY, ctx: LegContext, config) -> tuple[RouteSet, TimeField | None]:
    """Itinéraires dans une fenêtre autour de la jambe, agrandie tant qu'il n'y en a aucun, et le
    champ de temps de B."""
    if not ctx.connected(key, a_xy, b_xy):
        return RouteSet((), math.inf), None
    radius = radius_for(math.dist(a_xy, b_xy))
    while True:
        fa, fb = (ctx.fields.get(key, p, radius) for p in (a_xy, b_xy))
        found = route_alternatives(fa, fb, ctx.cost[key], config)
        if found.routes or math.isinf(radius):
            return found, fb
        radius = wider(radius)


def _obstacles(a_xy: XY, b_xy: XY, ctx: LegContext) -> int:
    """Zones infranchissables que coupe la ligne droite."""
    grid, n = ctx.grid, max(2, math.ceil(2 * math.dist(a_xy, b_xy) / ctx.grid.res_m))
    x, y = np.linspace(a_xy, b_xy, n).T
    rows = np.clip(((grid.y0 - y) / grid.res_m).astype(int), 0, grid.n_rows - 1)
    cols = np.clip(((x - grid.x0) / grid.res_m).astype(int), 0, grid.n_cols - 1)
    blocked = np.isinf(ctx.cost[PHYSICAL][rows, cols])
    return int((np.diff(blocked.astype(np.int8)) == 1).sum())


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
