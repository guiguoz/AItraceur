"""Catalogues de jambes dessinés à la main, sans carte."""

import math
from dataclasses import replace

from shapely.geometry import LineString

from aitraceur.legs.catalog import FINISH, LegCatalog, LegEntry, place
from aitraceur.levels.ffco import Color, level_spec
from aitraceur.levels.formats import Format


def bearing(a, b):
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360


def entry(a, b, route, **changes):
    route = [tuple(map(float, p)) for p in route]
    length = LineString(route).length
    values = {
        "time_s": 0.24 * length, "route_m": length, "straight_m": math.dist(route[0], route[-1]), "climb_m": 0.0,
        "interest": 0.5, "reasons_fr": ("essai",), "exit_bearing_deg": bearing(route[0], route[1]),
        "approach_bearing_deg": bearing(route[-2], route[-1]), "n_midleg_line_changes": 0, "has_catching": True,
    }
    return LegEntry(a=a, b=b, route_xy=tuple(route), **(values | changes))


def catalog(points, *, color=Color.JAUNE, fmt=Format.MD, labels=None, routes=None, changes=None, near_run=None, legs=None):
    """Catalogue où toutes les jambes existent, en ligne droite sauf `routes`. `points` : départ,
    arrivée, puis les postes."""
    sites = [place("depart", "départ", points[0]), place("arrivee", "arrivée", points[1])]
    for k, xy in enumerate(points[2:], start=2):
        label = labels[k] if labels and k in labels else f"élément {k}"
        sites.append(replace(place(f"p{k}", label, xy), family="point"))
    routes, changes = routes or {}, changes or {}

    def make(a, b):
        middle = routes.get((a, b), ())
        return entry(a, b, [points[a], *middle, points[b]], **changes.get((a, b), {}))

    n = len(points)
    wanted = legs if legs is not None else [(a, b) for a in range(n) for b in range(2, n) if a not in (b, FINISH)]
    return LegCatalog(
        spec=level_spec(color, fmt), sites=tuple(sites), legs={(a, b): make(a, b) for a, b in wanted},
        to_finish={a: make(a, FINISH) for a in range(2, n)}, examined=len(wanted), refused={},
        n_allowed_sites=n - 2, near_run_m=near_run or {},
    )
