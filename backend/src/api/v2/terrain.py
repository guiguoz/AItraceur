"""API v2 — terrain, sites, et choix du traceur qui les changent (étapes 3.7 et 3.8)."""

from __future__ import annotations

import json
from typing import Literal

import shapely
from aitraceur.levels.ffco import Color
from aitraceur.levels.formats import Format
from aitraceur.levels.sites_filter import site_verdict
from aitraceur.sites.model import Site
from aitraceur.terrain.layers import DECIDABLE_FLAGS
from aitraceur.terrain.rasterize import iter_polygons
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel
from pyproj import Transformer
from shapely.geometry import Polygon

from api.v2 import storage, terrain_store
from api.v2.levels import spec_or_404
from api.v2.terrain_store import MapNotReady, TerrainData, lnglat_converter

router = APIRouter(prefix="/api/v2/maps/{map_id}", tags=["terrain-v2"])

# Contours envoyés à l'écran : simplifiés à 10 cm, sous l'épaisseur d'un trait.
_DISPLAY_TOLERANCE_M = 0.1


class ObservationsBody(BaseModel):
    """Contenu d'`exportToJson` (frontend/src/services/terrainAudit.js)."""

    fingerprint: str
    observations: list[dict]


class CourseAreaBody(BaseModel):
    ring: list[tuple[float, float]] | None   # [[lng, lat], …] ; null pour revenir à toute la carte


class MaxColorBody(BaseModel):
    color: Color | None          # null pour revenir à la mesure


class FlagBody(BaseModel):
    decision: Literal["libre", "interdit"] | None


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------

@router.get("/terrain")
def get_terrain(map_id: str) -> dict:
    """Résumé du terrain, avertissements et choix du traceur."""
    data = _data(map_id)
    decisions = storage.load_json(map_id, terrain_store.FLAG_DECISIONS, {})
    return {
        **{k: v for k, v in data.summary.items() if k != "level_measures"},
        "map_level": terrain_store.map_level(map_id),
        "narrow_access": lnglat_converter(data.epsg)(data.summary["narrow_access"]),
        "n_sites": sum(s.rejected is None for s in data.sites),
        "n_rejected": sum(s.rejected is not None for s in data.sites),
        "decisions": {f: decisions.get(f) for f in DECIDABLE_FLAGS if f in data.summary["flags"]},
        "course_area": storage.load_json(map_id, terrain_store.COURSE_AREA),
    }


@router.get("/terrain/layers/{layer}")
def get_layer(
    map_id: str, layer: Literal["forbidden", "impassable", "inaccessible", "mapped", "flagged"],
) -> dict:
    """Un calque en GeoJSON WGS84, un élément par polygone."""
    data = _data(map_id)
    if layer == "flagged":
        parts = [(p, {"flag": f}) for f, g in sorted(data.flagged().items()) for p in iter_polygons(g)]
    else:
        parts = [(p, {}) for p in iter_polygons(data.geoms[layer])]
    if not parts:
        return {"type": "FeatureCollection", "features": []}
    to_wgs84 = Transformer.from_crs(f"EPSG:{data.epsg}", "EPSG:4326", always_xy=True)
    shapes = shapely.simplify([p for p, _ in parts], _DISPLAY_TOLERANCE_M)
    shapes = shapely.transform(shapes, to_wgs84.transform, interleaved=False)
    return {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": props, "geometry": json.loads(text)}
            for (_, props), text in zip(parts, shapely.to_geojson(shapes))
        ],
    }


@router.get("/sites")
def get_sites(
    map_id: str,
    rejected: bool = Query(False),
    fmt: Format | None = Query(None, alias="format"),
    color: Color | None = Query(None),
) -> dict:
    """Emplacements de poste ; avec `rejected=1`, aussi les refusés et leur motif. Avec un format
    et une couleur, chaque emplacement valable dit s'il convient à ce niveau, sinon pourquoi."""
    if (fmt is None) != (color is None):
        raise HTTPException(status_code=422, detail="Donnez le format et la couleur, ou aucun des deux.")
    spec = spec_or_404(fmt, color) if fmt is not None else None
    data = _data(map_id)
    lines = terrain_store.line_index(map_id) if spec is not None and fmt.domain == "forest" else None

    def level_fields(site: Site) -> dict:
        if spec is None or site.rejected is not None:
            return {}
        verdict = site_verdict(site, spec, lines)
        return {"allowed": verdict.allowed, "detail_fr": verdict.detail_fr}

    sites = [s for s in data.sites if rejected or s.rejected is None]
    convert = lnglat_converter(data.epsg)
    places = convert([s.xy for s in sites])
    stands = convert([s.stand_xy or s.xy for s in sites])
    return {
        "sites": [
            {
                "id": s.id, "kind": s.kind, "label": s.label_fr, "rejected": s.rejected,
                "obviousness": s.obviousness, "n_similar": s.n_similar,
                "xy": s.xy, "stand_xy": s.stand_xy,
                "lnglat": place, "stand_lnglat": stand if s.stand_xy else None,
                **level_fields(s),
            }
            for s, place, stand in zip(sites, places, stands)
        ],
    }


# ---------------------------------------------------------------------------
# Choix du traceur
# ---------------------------------------------------------------------------

@router.put("/observations")
def put_observations(map_id: str, body: ObservationsBody) -> dict:
    """Remplace les observations de terrain de cette carte."""
    _assert_exists(map_id)
    # L'interface garde l'empreinte entière du fichier ; l'identifiant en est le début.
    if body.fingerprint[:16] != map_id:
        raise HTTPException(status_code=409, detail="Ces observations concernent une autre carte.")
    storage.save_json(map_id, terrain_store.OBSERVATIONS, body.observations)
    return {"map_id": map_id, "n_observations": len(body.observations)}


@router.put("/course-area")
def put_course_area(map_id: str, body: CourseAreaBody) -> dict:
    """Limite le terrain à une zone dessinée par le traceur."""
    _assert_exists(map_id)
    if body.ring is not None:
        poly = Polygon(body.ring) if len(body.ring) >= 3 else Polygon()
        if poly.is_empty or poly.area == 0:
            raise HTTPException(status_code=422, detail="La zone de course doit avoir au moins trois points.")
    storage.save_json(map_id, terrain_store.COURSE_AREA, body.ring)
    return {"map_id": map_id, "course_area": body.ring}


@router.put("/max-color")
def put_max_color(map_id: str, body: MaxColorBody) -> dict:
    """Le traceur connaît sa carte mieux que la mesure : son choix prime."""
    if _data(map_id).summary["level_measures"] is None:
        raise HTTPException(status_code=422, detail="Le niveau maximal ne concerne que les cartes de forêt.")
    storage.save_json(map_id, terrain_store.MAX_COLOR, body.color)
    return terrain_store.map_level(map_id)


@router.put("/flags/{flag}")
def put_flag(map_id: str, flag: str, body: FlagBody) -> dict:
    """Tranche le cas des cultures, des voies ferrées ou des routes à grande circulation."""
    _assert_exists(map_id)
    if flag not in DECIDABLE_FLAGS:
        raise HTTPException(status_code=404, detail=f"Choix inconnu : {flag!r}")
    decisions = storage.load_json(map_id, terrain_store.FLAG_DECISIONS, {})
    decisions.pop(flag, None)
    if body.decision is not None:
        decisions[flag] = body.decision
    storage.save_json(map_id, terrain_store.FLAG_DECISIONS, decisions)
    return {"map_id": map_id, "decisions": decisions}


# ---------------------------------------------------------------------------
# Aides
# ---------------------------------------------------------------------------

def _assert_exists(map_id: str) -> None:
    if not storage.package_exists(map_id):
        raise HTTPException(status_code=404, detail=f"Carte inconnue : {map_id!r}")


def _data(map_id: str) -> TerrainData:
    _assert_exists(map_id)
    try:
        return terrain_store.terrain_data(map_id)
    except MapNotReady as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
