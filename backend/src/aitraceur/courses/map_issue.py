"""Prise de carte quand elle n'est pas au triangle de départ : cheminement balisé, rue fermée au choix, coureurs qui attendent.

Le coureur reçoit la carte à la prise de carte, suit un cheminement balisé, et commence à s'orienter au triangle. Ce trajet
ne compte pas dans la longueur du circuit. Demande du traceur, 30 décembre 2026.
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace

import numpy as np
import shapely
from scipy import ndimage
from shapely.geometry import LineString, Point
from shapely.ops import substring

from aitraceur.routes.context import PHYSICAL, FieldStore, LegContext
from aitraceur.routes.leg import analyze_leg
from aitraceur.routes.timefield import XY
from aitraceur.sites.model import Site
from aitraceur.terrain.rasterize import fill_polygons

SAME_PLACE_M = 5.0      # plus près, la carte se prend au triangle : rien à baliser (implementation)
CLOSED_M = 15.0         # de chaque côté du cheminement : la rue entière, d'un mur à l'autre (implementation)
FREE_M = 12.0           # laissés libres autour du triangle, pour en partir (implementation)
WAITING_M = 30.0        # d'un poste aux coureurs qui attendent ou rejoignent le départ (choix du plan)


@dataclass(frozen=True)
class MapIssue:
    xy: XY
    way: tuple[XY, ...]                 # de la prise de carte au triangle ; vide si c'est le même endroit
    closed: shapely.Geometry            # partie interdite à la course ; vide si le traceur la laisse ouverte
    closed_cells: np.ndarray | None

    @property
    def way_m(self) -> float:
        return LineString(self.way).length if self.way else 0.0

    @property
    def busy(self) -> shapely.Geometry:
        """Là où des coureurs attendent ou marchent : la prise et le cheminement, sans les derniers mètres."""
        before = self._before_start()
        return Point(self.xy) if before is None else before

    def _before_start(self) -> LineString | None:
        length = self.way_m - FREE_M
        return substring(LineString(self.way), 0, length) if length > 1 else None


def place_issue(xy: XY, start_xy: XY, ctx: LegContext, *, close: bool) -> MapIssue:
    """`close` : personne ne court dans cette rue pendant la course, faute de place."""
    nothing = shapely.MultiPolygon()
    if math.dist(xy, start_xy) <= SAME_PLACE_M:
        return MapIssue(xy, (), nothing, None)
    routes = analyze_leg(xy, start_xy, ctx).routes
    if not routes:
        raise ValueError("Aucun chemin entre la prise de carte et le départ.")
    issue = MapIssue(xy, tuple((float(x), float(y)) for x, y in routes[0].xy), nothing, None)
    street = issue._before_start()
    if not close or street is None:
        return issue
    # Seulement ce qui touche le cheminement : une cour derrière un mur, à moins de 15 m, reste ouverte.
    free = np.isfinite(ctx.cost[PHYSICAL])
    band = fill_polygons(ctx.grid, street.buffer(CLOSED_M, cap_style="flat")) & free
    zones, _ = ndimage.label(band, np.ones((3, 3)))
    on_way = {zones[c] for p in shapely.get_coordinates(street.segmentize(ctx.grid.res_m)) if (c := ctx.grid.cell_of(*p)) is not None} - {0}
    cells = np.isin(zones, list(on_way))
    half = ctx.grid.res_m / 2
    centers = np.array([ctx.grid.center_of(int(r), int(c)) for r, c in np.argwhere(cells)]).reshape(-1, 2)
    area = shapely.union_all(shapely.box(*(centers - half).T, *(centers + half).T)).simplify(ctx.grid.res_m)
    return replace(issue, closed=area, closed_cells=cells)


def with_issue(ctx: LegContext, issue: MapIssue | None) -> LegContext:
    """Le même contexte, sans la rue fermée. Les champs déjà calculés ne valent plus : ils passaient par elle."""
    if issue is None or issue.closed_cells is None or not issue.closed_cells.any():
        return ctx
    cost = {key: np.where(issue.closed_cells, np.float32(np.inf), values) for key, values in ctx.cost.items()}
    return replace(ctx, cost=cost, fields=FieldStore(ctx.grid, cost), _zones={})


def away_from_waiting(sites: Sequence[Site], issue: MapIssue | None, keep: Collection[str] = ()) -> list[Site]:
    """Les emplacements que les coureurs en attente ne voient pas de près. `keep` : postes imposés par le traceur."""
    if issue is None:
        return list(sites)
    busy = issue.busy
    return [s for s in sites if s.id in keep or busy.distance(Point(s.xy)) >= WAITING_M]
