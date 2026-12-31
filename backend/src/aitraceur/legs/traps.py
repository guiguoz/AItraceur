"""Jambes pièges d'un sprint orange : l'itinéraire qui attire n'est pas le bon.

« Un piège c'est assez simple, on est tenté de prendre un itinéraire parce qu'il nous attire mais il se révèle le plus
long. » « Un autre piège classique c'est la balise qui se trouve de l'autre côté de la clôture. » Le plus court peut aussi être
haché par des angles, et l'on n'a pas envie de faire demi-tour : tout dépend de la jambe d'avant (traceur, 31 décembre 2026).
Le guide IOF du sprint demande la même chose : « the fastest route should ideally not be the one which looks most obvious »,
« but it must be possible to understand which route is fastest » (éd. 2022, p. 15).

Les nombres sont source="implementation" : ils retrouvent trois jambes de Sées que le traceur a jugées bonnes."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from shapely.geometry import LineString

from aitraceur.levels.ffco import Color, LevelSpec
from aitraceur.levels.formats import Format
from aitraceur.routes.context import PHYSICAL, LegContext, radius_for
from aitraceur.routes.leg import LegFacts
from aitraceur.routes.timefield import XY, Route

CORNER_S = 1.0               # secondes perdues à un angle de 90°, en proportion pour les autres
CORNER_DEG = 35.0            # en dessous, on ne ralentit pas
HEADWAY_M = 35.0             # ce que « pèse » à l'œil un demi-tour complet au départ du poste
TURN_BACK_S = 2.5            # secondes perdues par ce demi-tour ; rien jusqu'à `EASY_TURN_DEG`
EASY_TURN_DEG = 60.0
LOSS_S = 4.0
"""Perte à partir de laquelle on parle de piège : « 20 metres or 4-5 seconds of time, a significant difference in the
competition » (IOF, même guide, p. 16)."""
SHORTER_M = 5.0              # l'itinéraire trompeur paraît plus court d'au moins cela…
WRONG_SIDE_LONGER_M = 12.0   # … ou, du mauvais côté d'un mur, plus long de cela au plus
THIN_M = 2.0                 # un mur, une clôture, une haie ; plus épais, on ne s'y trompe pas
REACH_M = 8.0                # du poste à l'autre côté de l'obstacle
AROUND_M = 50.0              # détour pour revenir du bon côté
_RAYS = 16
_SIMPLIFY_M = 2.5
_BEARING_M = 15.0            # sur quoi se mesure la direction de départ
_HEADINGS = tuple(range(0, 360, 45))


@dataclass(frozen=True)
class Glance:
    """Un itinéraire, tel qu'il paraît sur la carte et tel qu'il se court."""

    seen_m: float                # longueur que le coureur croit courir
    run_m: float
    time_s: float                # à l'allure de référence, angles compris
    exit_deg: float
    n_corners: int
    wrong_side: bool = False     # mène de l'autre côté de l'obstacle, puis en fait le tour


@dataclass(frozen=True)
class Trap:
    bait: Glance
    best: Glance
    loss_s: float


def seeks_traps(spec: LevelSpec) -> bool:
    """Au plus haut niveau du sprint seulement (choix du plan)."""
    return spec.fmt is Format.SPRINT and spec.color is Color.ORANGE


def trap(glances: Sequence[Glance], arriving_deg: float | None) -> Trap | None:
    """Le piège que tend une jambe au coureur qui arrive dans cette direction (`None` : au départ)."""
    if len(glances) < 2:
        return None

    def turn(g: Glance) -> float:
        return 0.0 if arriving_deg is None else abs((g.exit_deg - arriving_deg + 180) % 360 - 180)

    def real_s(g: Glance) -> float:
        return g.time_s + TURN_BACK_S * max(0.0, turn(g) - EASY_TURN_DEG) / (180 - EASY_TURN_DEG)

    def seen_m(g: Glance) -> float:
        return g.seen_m + HEADWAY_M * turn(g) / 180

    best = min(glances, key=real_s)
    baits = [
        g for g in glances if real_s(g) - real_s(best) >= LOSS_S
        and seen_m(g) <= seen_m(best) + (WRONG_SIDE_LONGER_M if g.wrong_side else -SHORTER_M)
    ]
    if best.wrong_side or not baits:
        return None
    bait = min(baits, key=seen_m)
    return Trap(bait, best, real_s(bait) - real_s(best))


def may_trap(glances: Sequence[Glance]) -> bool:
    """Existe-t-il une arrivée au poste d'avant qui fasse de cette jambe un piège ?"""
    return any(trap(glances, deg) is not None for deg in (None, *_HEADINGS))


def reason_fr(found: Trap) -> str:
    bait, best = found.bait, found.best
    if bait.wrong_side:
        return f"piège : chercher le poste du mauvais côté de l'obstacle coûte environ {10 * round((bait.run_m - best.run_m) / 10)} m"
    corners = f"{bait.n_corners} angle{'s' if bait.n_corners > 1 else ''}"
    if bait.run_m < best.run_m:
        return f"piège : le plus court ({bait.run_m:.0f} m, {corners}) prend environ {found.loss_s:.0f} s de plus que l'itinéraire de {best.run_m:.0f} m"
    return f"piège : l'itinéraire qui attire ({bait.run_m:.0f} m, {corners}) prend environ {found.loss_s:.0f} s de plus"


def leg_glances(leg: LegFacts, wrong_xy: XY | None, ctx: LegContext, radius_m: float | None = None) -> tuple[Glance, ...]:
    """Les itinéraires d'une jambe et, si le poste peut se chercher du mauvais côté (`wrong_xy`), celui qui y mène."""
    found = [_glance(route.xy, route.time_s) for route in leg.routes if len(route.xy) > 1]
    if found and wrong_xy is not None and (lost := _lost_way(leg, wrong_xy, ctx, radius_m)) is not None:
        found.append(lost)
    return tuple(found)


def wrong_side(xy: XY, ctx: LegContext, radius_m: float | None = None) -> XY | None:
    """Où l'on arrive en cherchant ce poste (place du coureur) de l'autre côté d'un mur, d'une clôture ou d'une haie ; `None`
    si rien ne prête à confusion ou si le tour est vite fait."""
    cost, grid = ctx.cost[PHYSICAL], ctx.grid
    places = [place for k in range(_RAYS) if (place := _behind(xy, 2 * math.pi * k / _RAYS, cost, grid)) is not None]
    if not places:
        return None
    field = ctx.fields.get(PHYSICAL, xy, _radius(radius_m, AROUND_M))
    # Aucun terrain ne se court plus vite : un temps trop court exclut le détour, sans tracer l'itinéraire.
    fastest = ctx.features.cost.pace_ref_s_per_m / max(ctx.features.cost.speed_ratio.values())
    far = [(field.at(p), p) for p in places if AROUND_M * fastest <= field.at(p) < math.inf]
    if not far:
        return None
    place = max(far)[1]
    return place if field.route_to(place, cost).length_m >= AROUND_M else None


def _behind(xy: XY, angle: float, cost: np.ndarray, grid) -> XY | None:
    """Le premier endroit libre derrière un obstacle mince, dans cette direction."""
    step, start = grid.res_m, None
    for k in range(1, int(REACH_M / step) + 1):
        point = (xy[0] + math.cos(angle) * k * step, xy[1] + math.sin(angle) * k * step)
        cell = grid.cell_of(*point)
        if cell is None:
            return None
        if not np.isfinite(cost[cell]):
            start = k if start is None else start
            if (k - start + 1) * step > THIN_M:
                return None
        elif start is not None:
            return point
    return None


def _lost_way(leg: LegFacts, wrong_xy: XY, ctx: LegContext, radius_m: float | None) -> Glance | None:
    cost, radius = ctx.cost[PHYSICAL], _radius(radius_m, leg.straight_m)
    there, around = (ctx.fields.get(PHYSICAL, xy, radius).route_to(wrong_xy, cost) for xy in (leg.a_xy, leg.b_xy))
    if there is None or around is None or there.length_m < _BEARING_M:
        return None
    whole = Route(np.vstack([there.xy, around.xy[::-1][1:]]), there.time_s + around.time_s, there.length_m + around.length_m)
    return _glance(whole.xy, whole.time_s, seen_m=there.length_m)


def _radius(radius_m: float | None, distance_m: float) -> float:
    return radius_for(distance_m) if radius_m is None else radius_m


def _glance(xy: np.ndarray, time_s: float, seen_m: float | None = None) -> Glance:
    line = LineString(xy)
    way = np.diff(np.array(line.simplify(_SIMPLIFY_M).coords), axis=0)
    angles = np.degrees(np.arctan2(way[:, 1], way[:, 0]))
    corners = np.abs((np.diff(angles) + 180) % 360 - 180)
    corners = corners[corners > CORNER_DEG]
    ahead = line.interpolate(min(_BEARING_M, line.length / 2))
    return Glance(
        seen_m=line.length if seen_m is None else seen_m, run_m=line.length, time_s=time_s + CORNER_S * float(corners.sum()) / 90,
        exit_deg=math.degrees(math.atan2(ahead.x - xy[0][0], ahead.y - xy[0][1])) % 360, n_corners=len(corners),
        wrong_side=seen_m is not None,
    )
