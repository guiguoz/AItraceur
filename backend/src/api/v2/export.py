"""API v2 — export des circuits vers OCAD (étape 11.6)."""

from __future__ import annotations

import base64
from collections.abc import Sequence
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints
from pyproj import Transformer

from aitraceur.courses.check import site_at
from aitraceur.io.iofxml import (
    MAX_CODE,
    MIN_CODE,
    ExportedStop,
    NamedCourse,
    export_courses,
    number_controls,
)
from aitraceur.io.ocad_project import fill_project
from aitraceur.levels.formats import Format
from aitraceur.mapmodel.package import MapPackage
from aitraceur.sites.definitions import Definition, Definitions
from aitraceur.sites.model import Site
from api.v2 import storage, terrain_store
from api.v2.reading import read_stored_map
from api.v2.terrain_store import MapNotReady

router = APIRouter(prefix="/api/v2/courses", tags=["export-v2"])

MAX_PROJECT_BYTES = 20_000_000       # implementation : un projet vide pèse un demi-mégaoctet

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


class ProjectBody(ExportBody):
    map_id: str
    project_base64: str = Field(min_length=1, max_length=MAX_PROJECT_BYTES * 4 // 3 + 4)    # projet OCAD vide
    file_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


@router.post("/export")
def post_export(body: ExportBody) -> dict:
    """Le fichier IOF XML 3.0, et le numéro donné à chaque poste avec l'élément où il se trouve."""
    pkg = _package(body.map_id) if body.map_id is not None else None
    try:
        found = export_courses(
            _named(body), pkg=pkg, first_code=body.first_code,
            event="AItraceur", created=datetime.now().astimezone().isoformat(timespec="seconds"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"xml": found.xml} | _summary(body, found.stops, found.codes, _definitions(body, found.stops))


@router.post("/export-project")
def post_export_project(body: ProjectBody) -> dict:
    """Une copie du projet OCAD vide, avec les circuits et les définitions des postes."""
    sheet = _package(body.map_id).georef
    if not sheet.georeferenced or sheet.epsg is None:
        raise HTTPException(status_code=422, detail="La carte n'est pas géoréférencée : exportez plutôt les circuits en XML.")
    try:
        project = base64.b64decode(body.project_base64, validate=True)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Fichier illisible.") from exc
    try:
        courses = _named(body)
        stops, codes = number_controls(courses, body.first_code)
        described = _definitions(body, stops)
        filled = fill_project(
            project, stops=stops, courses=[(c.name, its) for c, its in zip(courses, codes)],
            definitions={code: d for code, (_, d) in described.items() if d is not None}, sheet=sheet,
            to_map=Transformer.from_crs("EPSG:4326", f"EPSG:{sheet.epsg}", always_xy=True).transform,
            created=datetime.now().astimezone(), file_name=body.file_name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "project_base64": base64.b64encode(filled.data).decode("ascii"), "warnings": list(filled.warnings),
    } | _summary(body, stops, codes, described)


def _package(map_id: str) -> MapPackage:
    if not storage.package_exists(map_id):
        raise HTTPException(status_code=404, detail="Carte inconnue : rouvrez-la.")
    return read_stored_map(map_id)[0]


def _named(body: ExportBody) -> list[NamedCourse]:
    return [NamedCourse(c.name, tuple(c.stops)) for c in body.courses]


def _summary(body: ExportBody, stops, codes, described) -> dict:
    controls = []
    for code in (s.code for s in stops if s.code.isdigit()):
        site, definition = described.get(code, (None, None))
        controls.append({
            "code": code,
            "label_fr": definition.text_fr if definition is not None else site.label_fr if site is not None else None,
            "note_fr": definition.note_fr if definition is not None else None,
        })
    return {"controls": controls, "courses": [{"name": c.name, "codes": list(k)} for c, k in zip(body.courses, codes)]}


def _definitions(body: ExportBody, stops: Sequence[ExportedStop]) -> dict[str, tuple[Site, Definition | None]]:
    """Pour chaque poste posé sur un élément de la carte : cet élément et sa définition. Vide si la carte n'est pas lue."""
    if body.map_id is None:
        return {}
    try:
        data = terrain_store.terrain_data(body.map_id)
    except MapNotReady:
        return {}       # norme non reconnue : la carte n'a pas encore d'emplacements
    pkg, reading, _ = read_stored_map(body.map_id)
    to_map = Transformer.from_crs("EPSG:4326", f"EPSG:{data.epsg}", always_xy=True).transform
    known = Definitions(pkg, reading, data.sites)
    sites = {s.code: site_at(to_map(*s.lnglat), data.sites, body.format) for s in stops if s.code.isdigit()}
    return {code: (site, known.of(site)) for code, site in sites.items() if site is not None}
