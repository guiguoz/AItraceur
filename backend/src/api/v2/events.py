"""API v2 — tous les circuits d'un événement : modèles, écarts de temps, vérification d'ensemble (étape 12.1)."""

from __future__ import annotations

import math
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from aitraceur.events.check import EventCourse, check_event
from aitraceur.events.plan import CategoryFit, asked_colors, category_fits
from aitraceur.levels.formats import Format
from aitraceur.routes.leg import analyze_leg
from api.v2 import course_store, leg_store
from api.v2.courses import CheckBody, CourseBody, check_map, checked_course
from api.v2.legs import LegPoint
from api.v2.levels import current_levels, source_out, spec_or_404
from api.v2.terrain_store import lnglat_converter

router = APIRouter(prefix="/api/v2", tags=["events-v2"])

MAX_CIRCUITS = 40
_LABELS = {Format.LD: "longue distance", Format.MD: "moyenne distance", Format.SPRINT: "sprint"}

Category = Annotated[str, Field(pattern=r"^[DH]\d{2}$")]


class FitRow(BaseModel):
    format: Format
    categories: list[Category] = Field(max_length=30)


class FitBody(BaseModel):
    circuits: list[FitRow] = Field(max_length=MAX_CIRCUITS)


class EventCircuitBody(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    categories: list[Category] = Field(default_factory=list, max_length=30)
    brief: CourseBody
    controls: list[LegPoint] = Field(min_length=1, max_length=60)


class EventCheckBody(BaseModel):
    color_event: bool = False          # circuits de couleur, et non championnat
    circuits: list[EventCircuitBody] = Field(min_length=1, max_length=MAX_CIRCUITS)


@router.get("/events/templates")
def get_templates() -> dict:
    """Circuits de départ d'un événement : ceux des championnats de France, ou ceux d'une journée de couleur."""
    levels = current_levels()
    templates = []
    for fmt in (Format.LD, Format.MD, Format.SPRINT):
        table = {t.age: t for t in levels.winner_times[fmt]}
        source = next(iter(table.values())).citation
        templates.append({
            "id": f"championnat_{fmt.value}", "label_fr": f"Championnat de France, {_LABELS[fmt]}", "format": fmt.value,
            "color_event": False, **source_out(source.ref_fr, levels),
            "circuits": [
                {"name": c.name, "categories": list(c.categories), "color": table[int(c.categories[0][1:])].color.value, "outside": c.outside}
                for c in levels.events.championships[fmt]
            ],
        })
    five = levels.citations[levels.events.findings["couleurs_manquantes"]].ref_fr
    for fmt in (Format.LD, Format.MD):
        templates.append({
            "id": f"couleur_{fmt.value}", "label_fr": f"Circuits de couleur, {_LABELS[fmt]}", "format": fmt.value,
            "color_event": True, **source_out(five, levels),
            "circuits": [
                {"name": c.value.capitalize(), "categories": [], "color": c.value, "outside": False} for c in levels.events.colors
            ],
        })
    return {"templates": templates}


@router.post("/events/fit")
def post_fit(body: FitBody) -> dict:
    """Avant de tracer : ces catégories peuvent-elles courir ensemble ?"""
    levels = current_levels()
    fits = [category_fits(levels, c.format, c.categories) for c in body.circuits]
    return {"circuits": [{"fits": [_fit_out(f) for f in own], "colors": [c.value for c in asked_colors(own)]} for own in fits]}


@router.post("/maps/{map_id}/events/check")
def post_event_check(map_id: str, body: EventCheckBody) -> dict:
    """Juge les circuits ensemble ; suivre avec `GET …/course-tasks/{task_id}`."""
    check_map(map_id)
    for c in body.circuits:
        spec_or_404(c.brief.format, c.brief.color)

    def work(tell) -> dict:
        prepared, levels = leg_store.prepared_map(map_id), current_levels()
        fmt = body.circuits[0].brief.format
        if any(c.brief.format is not fmt for c in body.circuits):
            raise ValueError("Les circuits vérifiés ensemble doivent avoir le même format : les règles ne sont pas les mêmes.")
        checked, courses = {}, {}
        # Par couleur : le contexte « en suivant les lignes » du vert et du bleu ne se garde que pour un niveau à la fois.
        for n, k in enumerate(sorted(range(len(body.circuits)), key=lambda k: body.circuits[k].brief.color.value)):
            circuit = body.circuits[k]
            tell(f"Circuit « {circuit.name} »", n, len(body.circuits))
            try:
                found, allowed, _ = checked_course(map_id, CheckBody(brief=circuit.brief, controls=circuit.controls), with_remarks=False)
            except (HTTPException, ValueError) as exc:
                raise ValueError(f"« {circuit.name} » : {getattr(exc, 'detail', exc)}") from exc
            legs = tuple(c.leg for c in found.legs)
            minutes = None if None in legs else sum(leg.time_s for leg in legs) / 60
            sites = (found.sites[0], *found.sites[2:], found.sites[1])
            drawn = tuple(
                prepared.to_map(p.lnglat) if p.lnglat is not None else s.xy
                for p, s in zip((circuit.brief.start, *circuit.controls, circuit.brief.finish), sites, strict=True)
            )
            fits = category_fits(levels, fmt, circuit.categories, minutes) if minutes is not None else ()
            checked[k], courses[k] = found, EventCourse(circuit.name, allowed.color, fits, sites, drawn, legs)
        tell("Comparaison des circuits")

        def run_m(a, b) -> float:
            if a.stand_xy is None or b.stand_xy is None:
                return math.inf
            routes = analyze_leg(a.stand_xy, b.stand_xy, prepared.ctx).routes
            return routes[0].length_m if routes else math.inf

        ordered = [courses[k] for k in range(len(courses))]
        with prepared.lock:
            event = check_event(ordered, fmt, levels, color_event=body.color_event, run_m=run_m)
        convert = lnglat_converter(prepared.data.epsg)
        return {
            "circuits": [_circuit_out(ordered[k], checked[k]) for k in range(len(ordered))],
            "findings": [
                {
                    "rule": f.rule, "fault": f.is_fault, "detail_fr": f.detail_fr, "merge": f.merge,
                    "stops": [
                        {"circuit": s.course, "place": s.place, "lnglat": convert([ordered[s.course].sites[s.place].xy])[0]} for s in f.stops
                    ],
                } | source_out(f.source_fr, levels)
                for f in event.findings
            ],
            "places": {"n": len(event.places), "n_visits": event.n_visits, "n_single": event.n_single},
        }

    return course_store.start(map_id, work)


def _fit_out(fit: CategoryFit) -> dict:
    return {
        "category": fit.category, "asked_min": fit.asked_min, "color": fit.color,
        "estimated_min": None if fit.estimated_min is None else round(fit.estimated_min), "gap_min": round(fit.gap_min),
        "reliability": fit.reliability,
    }


def _circuit_out(course: EventCourse, checked) -> dict:
    whole = checked.course
    return {
        "name": course.name, "ok": checked.ok, "n_problems": len(checked.violations) + sum(not leg.ok for leg in checked.legs),
        "n_controls": len(course.sites) - 2, "fits": [_fit_out(f) for f in course.fits],
        "length_m": whole and round(whole.length_m), "run_m": whole and round(whole.run_m),
        "climb_m": None if whole is None or whole.climb_m is None else round(whole.climb_m),
    }
