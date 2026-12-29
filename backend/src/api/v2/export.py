"""API v2 — export des circuits vers OCAD (étape 11.6)."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from pyproj import Transformer

from aitraceur.courses.check import site_at
from aitraceur.io.iofxml import MAX_CODE, MIN_CODE, NamedCourse, export_courses
from aitraceur.levels.formats import Format
from api.v2 import storage, terrain_store
from api.v2.reading import read_stored_map
from api.v2.terrain_store import MapNotReady

router = APIRouter(prefix="/api/v2/courses", tags=["export-v2"])

Lng = Annotated[float, Field(ge=-180, le=180)]
Lat = Annotated[float, Field(ge=-90, le=90)]


class ExportCourse(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    stops: list[tuple[Lng, Lat]] = Field(min_length=3, max_length=102)      # départ, postes dans l'ordre, arrivée


class ExportBody(BaseModel):
    map_id: str | None = None       # sans carte lue, les postes n'ont que leur longitude et leur latitude
    format: Format                  # à quelle distance d'un élément un poste lui appartient
    first_code: int = Field(MIN_CODE, ge=MIN_CODE, le=MAX_CODE)
    courses: list[ExportCourse] = Field(min_length=1, max_length=30)


@router.post("/export")
def post_export(body: ExportBody) -> dict:
    """Le fichier IOF XML 3.0, et le numéro donné à chaque poste avec l'élément où il se trouve."""
    if body.map_id is not None and not storage.package_exists(body.map_id):
        raise HTTPException(status_code=404, detail="Carte inconnue : rouvrez-la.")
    pkg = read_stored_map(body.map_id)[0] if body.map_id is not None else None
    try:
        found = export_courses(
            [NamedCourse(c.name, tuple(c.stops)) for c in body.courses], pkg=pkg, first_code=body.first_code,
            event="AItraceur", created=datetime.now().astimezone().isoformat(timespec="seconds"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    label = _labels(body)
    controls = [{"code": s.code, "label_fr": label(s.lnglat)} for s in found.stops if s.code.isdigit()]
    return {
        "xml": found.xml, "controls": controls,
        "courses": [{"name": c.name, "codes": list(codes)} for c, codes in zip(body.courses, found.codes)],
    }


def _labels(body: ExportBody):
    """Ce qu'il y a sur la carte à l'endroit d'un poste ; None si la carte n'est pas lue ou s'il n'y a rien."""
    if body.map_id is None:
        return lambda lnglat: None
    try:
        data = terrain_store.terrain_data(body.map_id)
    except MapNotReady:
        return lambda lnglat: None      # norme non reconnue : la carte n'a pas encore d'emplacements
    to_map = Transformer.from_crs("EPSG:4326", f"EPSG:{data.epsg}", always_xy=True).transform

    def label(lnglat) -> str | None:
        site = site_at(to_map(*lnglat), data.sites, body.format)
        return site.label_fr if site is not None else None

    return label
