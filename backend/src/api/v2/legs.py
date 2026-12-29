"""API v2 — inspecteur de jambe : les itinéraires entre deux points et leurs mesures (étape 5.7)."""

from __future__ import annotations

from itertools import pairwise
from typing import Annotated

import numpy as np
import shapely
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from shapely.geometry import LineString, Point
from shapely.ops import substring

from aitraceur.levels.formats import Format
from aitraceur.levels.pace import category_pace
from aitraceur.routes.features import RouteFacts, Support
from aitraceur.routes.leg import LINE_CLASSES, LegFacts, analyze_leg
from aitraceur.terrain.reach import nearest_passable
from api.v2 import leg_store, storage
from api.v2.leg_store import PreparedMap
from api.v2.levels import pace_out
from api.v2.terrain_store import MapNotReady, lnglat_converter

router = APIRouter(prefix="/api/v2/maps/{map_id}", tags=["legs-v2"])

_SNAP_M = 5.0
"""Un clic ou un poste posé sur un mur ou dans un angle de bâtiment est ramené au terrain voisin."""

_CLEAR_LINES = ("L1", "L2")
"""Lignes comptées comme suivies : celles qui séparent le mieux les jambes annotées (étape 5.6)."""

_ATTACK_OBVIOUSNESS = 2      # point d'attaque : élément évident ou facile


class LegPoint(BaseModel):
    site_id: str | None = None
    lnglat: Annotated[list[float], Field(min_length=2, max_length=2)] | None = None


class LegBody(BaseModel):
    a: LegPoint
    b: LegPoint
    category: str = "H21"          # donne l'allure
    format: Format


@router.post("/prepare")
def post_prepare(map_id: str) -> dict:
    """Prépare la carte en tâche de fond ; suivre avec `GET …/prepare/{task_id}`."""
    _assert_exists(map_id)
    return leg_store.start_preparation(map_id)


@router.get("/prepare/{task_id}")
def get_prepare(map_id: str, task_id: str) -> dict:
    task = leg_store.preparation(map_id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Préparation inconnue : le serveur a peut-être redémarré.")
    return task


@router.post("/leg")
def post_leg(map_id: str, body: LegBody) -> dict:
    """Itinéraires entre deux points, du plus rapide au plus lent. Montées comprises si le relief est là. Aucun avis
    sur leur intérêt."""
    _assert_exists(map_id)
    pace = category_pace(body.format, body.category)
    if pace is None:
        raise HTTPException(status_code=404, detail=f"Aucune course relevée pour la catégorie {body.category!r}.")
    try:
        prepared = leg_store.prepared_map(map_id)
    except MapNotReady as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    a, b = (place_of(p, prepared, name) for p, name in ((body.a, "Départ"), (body.b, "Arrivée")))
    if a == b:
        raise HTTPException(status_code=422, detail="Les deux points sont au même endroit.")
    with prepared.lock:
        facts = analyze_leg(a, b, prepared.ctx)
    return _leg_out(facts, prepared, pace.factor) | {"pace": pace_out(pace)}


# ---------------------------------------------------------------------------
# Aides
# ---------------------------------------------------------------------------

def _assert_exists(map_id: str) -> None:
    if not storage.package_exists(map_id):
        raise HTTPException(status_code=404, detail=f"Carte inconnue : {map_id!r}")


def place_of(point: LegPoint, prepared: PreparedMap, name: str) -> tuple[float, float]:
    """Place du coureur, en mètres, au centre d'une cellule franchissable."""
    if (point.site_id is None) == (point.lnglat is None):
        raise HTTPException(status_code=422, detail=f"{name} : donnez un emplacement ou des coordonnées.")
    data, terrain = prepared.data, prepared.terrain
    if point.site_id is not None:
        site = next((s for s in data.sites if s.id == point.site_id), None)
        if site is None:
            raise HTTPException(status_code=404, detail=f"{name} : emplacement inconnu.")
        xy = site.stand_xy or site.xy
    else:
        xy = prepared.to_map(point.lnglat)
        # Hors du dessin, le point serait ramené au hasard d'un côté ou de l'autre d'une clôture.
        if not np.isfinite(xy).all() or not data.geoms["mapped"].intersects(Point(xy)):
            raise HTTPException(status_code=422, detail=f"{name} : point hors de la carte.")
    cell = nearest_passable(terrain.grid, terrain.passable, xy, _SNAP_M)
    if cell is None:
        raise HTTPException(status_code=422, detail=f"{name} : on ne peut pas courir à cet endroit. Déplacez ce point.")
    return terrain.grid.center_of(*cell)


def _leg_out(facts: LegFacts, prepared: PreparedMap, pace: float) -> dict:
    convert = lnglat_converter(prepared.data.epsg)
    best_s = facts.routes[0].time_s if facts.routes else 0.0
    ways = facts.ways
    caught = [(cls, facts.catching[cls]) for cls in LINE_CLASSES if facts.catching[cls] is not None]
    cls, line = min(caught, key=lambda c: c[1].dist_m, default=(None, None))
    return {
        "a": convert([facts.a_xy])[0],
        "b": convert([facts.b_xy])[0],
        "straight_m": round(facts.straight_m, 1),
        "routes": [
            {
                "time_s": round(r.time_s * pace, 1),
                "gap": round(r.time_s / best_s - 1, 4) if best_s else 0.0,
                "length_m": round(r.length_m, 1),
                "climb_m": None if r.climb_m is None else round(r.climb_m, 1),
                "line_share": round(r.on_line_m(_CLEAR_LINES) / r.length_m, 3) if r.length_m else 0.0,
                "max_offline_m": round(max((o.length_m for o in r.offline_runs(_CLEAR_LINES, open_counts=True)), default=0.0), 1),
                "n_turns": r.n_turns,
                "natural": any(r is way for way in ways),
                "segments": _segments(r, convert),
            }
            for r in facts.routes
        ],
        "n_choices": facts.n_choices,
        "choice_eps": prepared.ctx.routes.choice_eps,
        "attack": _support(facts.attack[_ATTACK_OBVIOUSNESS]),
        "catching": line and _support(line) | {"line_class": cls},
        "barrier_at_control": facts.barrier_at_control,
        "climb_known": all(r.climb_m is not None for r in facts.routes),
        "flags": list(facts.flags),
    }


def _support(found: Support | None) -> dict | None:
    return found and {"dist_m": round(found.dist_m, 1), "label": found.label_fr}


def _segments(route: RouteFacts, convert) -> list[dict]:
    """L'itinéraire découpé selon ce que le coureur suit : L1 à L3, terrain ouvert, ou rien."""
    if route.length_m <= 0:
        return []
    kind = np.where(route.line_class > 0, route.line_class, np.where(route.in_open, 4, 0))
    cuts = np.flatnonzero(np.diff(kind)) + 1
    ends_m = [0.0, *((route.s_m[cuts - 1] + route.s_m[cuts]) / 2).tolist(), route.length_m]
    names = {0: "hors_ligne", 1: "L1", 2: "L2", 3: "L3", 4: "ouvert"}
    line = LineString(route.xy)
    return [
        {
            "kind": names[int(kind[first])],
            "coords": convert(shapely.get_coordinates(substring(line, start, end)).tolist()),
        }
        for first, (start, end) in zip([0, *cuts.tolist()], pairwise(ends_m))
    ]
