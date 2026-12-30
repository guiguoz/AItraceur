"""API v2 — circuits : propositions, pas à pas, « un autre poste ici », vérification (étape 6.8)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from aitraceur.courses.assemble import Assembly, propose
from aitraceur.courses.check import check_course, site_at
from aitraceur.courses.constraints import Rulebook
from aitraceur.courses.improve import second_look
from aitraceur.courses.map_issue import MapIssue, place_issue, with_issue
from aitraceur.courses.model import Course, CourseBrief, target_of
from aitraceur.courses.polish import alternatives_at, best_legs_from, polish
from aitraceur.courses.remarks import Surroundings
from aitraceur.learn.prefs import Choice, append_choice
from aitraceur.legs.catalog import FINISH, START, LegCatalog, LegEntry
from aitraceur.levels.ffco import Color
from aitraceur.levels.formats import Format
from aitraceur.levels.map_limit import capped
from aitraceur.routes.context import PHYSICAL
from aitraceur.sites.model import Site
from aitraceur.terrain.rasterize import iter_polygons
from api.v2 import course_store, leg_store, storage, terrain_store
from api.v2.course_store import StoredCatalog
from api.v2.legs import LegPoint, place_of
from api.v2.levels import cited_url, current_levels, source_out, spec_or_404
from api.v2.reading import read_stored_map
from api.v2.terrain_store import MapNotReady, lnglat_converter

router = APIRouter(prefix="/api/v2/maps/{map_id}", tags=["courses-v2"])

Pair = Annotated[list[float], Field(min_length=2, max_length=2)]


class CourseBody(BaseModel):
    """La demande du traceur. Les points sont des emplacements de la carte ou des coordonnées."""

    color: Color
    format: Format
    start: LegPoint
    finish: LegPoint
    map_issue: LegPoint | None = None       # prise de carte, si elle n'est pas au départ
    close_way: bool = False                 # la rue de la prise de carte au départ, interdite pendant la course
    category: str | None = Field(None, pattern=r"^[DH]\d{2}$")     # fixe la longueur par le temps du vainqueur
    minutes: Pair | None = None
    distance_km: Pair | None = None
    n_controls: Pair | None = None
    required: list[str] = Field(default_factory=list, max_length=30)
    avoid: list[str] = Field(default_factory=list, max_length=500)
    max_cluster: int | None = Field(None, ge=1, le=10)
    max_crossings: int | None = Field(None, ge=0, le=50)
    n_proposals: int = Field(3, ge=1, le=5)
    seed: int = 0

    @model_validator(mode="after")
    def _ranges(self):
        for name in ("minutes", "distance_km", "n_controls"):
            pair = getattr(self, name)
            if pair is not None and not 0 < pair[0] <= pair[1]:
                raise ValueError(f"{name} : deux nombres positifs, du plus petit au plus grand")
        return self

    def brief(self) -> CourseBrief:
        def pair(value, kind=float):
            return None if value is None else tuple(kind(v) for v in value)
        return CourseBrief(
            self.color, self.format, category=self.category, minutes=pair(self.minutes),
            distance_km=pair(self.distance_km), n_controls=pair(self.n_controls, int),
            required_ids=tuple(self.required), avoid_ids=tuple(self.avoid), max_cluster=self.max_cluster,
            max_crossings=self.max_crossings, n_proposals=self.n_proposals, seed=self.seed,
        )


class ChoiceBody(BaseModel):
    """Un geste du traceur ; sens de chaque `kind` : `aitraceur.learn.prefs.KINDS`."""

    kind: Literal["adopted", "replaced", "leg_chosen", "checked"]
    color: Color
    format: Format
    category: str | None = None
    site_ids: list[str] = Field(min_length=2, max_length=100)
    offered: list[list[str]] = Field(default_factory=list, max_length=20)
    place: int | None = None
    ok: bool | None = None


class AlternativesBody(BaseModel):
    brief: CourseBody
    site_ids: list[str] = Field(min_length=3)       # le circuit, départ et arrivée compris
    place: int = Field(ge=1)                        # 1 pour le premier poste


class StepBody(BaseModel):
    brief: CourseBody
    placed: list[str] = Field(default_factory=list)  # postes déjà posés, dans l'ordre


class IssueBody(BaseModel):
    start: LegPoint
    map_issue: LegPoint
    close_way: bool = False


class CheckBody(BaseModel):
    brief: CourseBody
    controls: list[LegPoint] = Field(min_length=1, max_length=60)


@router.post("/map-issue")
def post_map_issue(map_id: str, body: IssueBody) -> dict:
    """Cheminement balisé de la prise de carte au départ, sa longueur, et la rue fermée si le traceur le veut."""
    _check_map(map_id)
    try:
        prepared = leg_store.prepared_map(map_id)
        issue = _issue(prepared, place_of(body.start, prepared, "Départ"), body.map_issue, body.close_way)
    except (MapNotReady, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    convert, levels = lnglat_converter(prepared.data.epsg), current_levels()
    return {
        "way": convert(issue.way) if issue.way else [], "way_m": round(issue.way_m),
        "closed": [convert(p.exterior.coords) for p in iter_polygons(issue.closed)],
    } | source_out(levels.citations[levels.remark_sources["cheminement"]].ref_fr, levels)


@router.post("/catalog")
def post_catalog(map_id: str, body: CourseBody) -> dict:
    """Cherche toutes les bonnes jambes autour du départ ; suivre avec `GET …/course-tasks/{task_id}`."""
    _check_map(map_id)
    spec_or_404(body.format, body.color)

    def work(tell) -> dict:
        allowed, level = _allowed(map_id, body)
        return _catalog_out(_catalog(map_id, allowed, tell)) | {"level": level}

    return course_store.start(map_id, work)


@router.post("/courses")
def post_courses(map_id: str, body: CourseBody) -> dict:
    """Propose des circuits. Le catalogue des jambes est calculé d'abord s'il ne l'est pas déjà."""
    _check_map(map_id)
    spec_or_404(body.format, body.color)

    def work(tell) -> dict:
        allowed, level = _allowed(map_id, body)
        stored = _catalog(map_id, allowed, tell)
        tell("Assemblage des circuits")
        book = _book(stored, allowed)
        found: Assembly = propose(book, improve=lambda course: polish(course, book))
        stage = "Recherche de meilleurs postes autour des circuits"
        tell(stage)
        book, found = second_look(
            book, found, lambda pairs: course_store.widened(stored, pairs, lambda done, total: tell(stage, done, total)),
        )
        return {
            "level": level, "catalog": _catalog_out(stored), "target": _target_out(book), "reason_fr": found.reason_fr,
            "courses": [_course_out(c, book, stored) for c in found.courses],
        }

    return course_store.start(map_id, work)


@router.get("/course-tasks/{task_id}")
def get_task(map_id: str, task_id: str) -> dict:
    task = course_store.task(map_id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Calcul inconnu : le serveur a peut-être redémarré.")
    return task


@router.post("/catalogs/{catalog_id}/next-legs")
def post_next_legs(map_id: str, catalog_id: str, body: StepBody) -> dict:
    """Mode pas à pas : les meilleures jambes au départ du dernier poste posé."""
    stored = _stored(map_id, catalog_id)
    book = _book(stored, body.brief, stored.wide)
    placed = [_rank(stored.catalog, i) for i in body.placed]
    last = placed[-1] if placed else START
    legs = best_legs_from(book, last, placed)
    return {
        "legs": [_leg_out(leg, book, stored) for leg in legs],
        "to_finish": _leg_out(stored.catalog.to_finish[last], book, stored) if last in stored.catalog.to_finish else None,
    }


@router.post("/catalogs/{catalog_id}/alternatives")
def post_alternatives(map_id: str, catalog_id: str, body: AlternativesBody) -> dict:
    """« Un autre poste ici » : les meilleurs circuits où seul ce poste change."""
    stored = _stored(map_id, catalog_id)
    book = _book(stored, body.brief, stored.wide)
    stops = [_rank(stored.catalog, i) for i in body.site_ids]
    if stops[0] != START or stops[-1] != FINISH or book.violations(stops):
        raise HTTPException(status_code=422, detail="Ce circuit ne respecte pas les règles : vérifiez-le d'abord.")
    if body.place >= len(stops) - 1:
        raise HTTPException(status_code=422, detail=f"Pas de poste {body.place} dans ce circuit.")
    found = alternatives_at(book.course(stops), body.place, book)
    return {"courses": [_course_out(c, book, stored) for c in found]}


@router.post("/courses/check")
def post_check(map_id: str, body: CheckBody) -> dict:
    """Juge un circuit dessiné par le traceur, jambe par jambe puis en entier."""
    _check_map(map_id)
    spec_or_404(body.brief.format, body.brief.color)

    def work(tell) -> dict:
        prepared = leg_store.prepared_map(map_id)
        allowed, level = _allowed(map_id, body.brief)
        spec = spec_or_404(allowed.format, allowed.color)
        tell("Vérification des jambes")
        start, finish = (place_of(p, prepared, n) for p, n in ((body.brief.start, "Départ"), (body.brief.finish, "Arrivée")))
        controls = [_drawn(p, prepared, body.brief.format, f"Poste {k}") for k, p in enumerate(body.controls, 1)]
        levels, brief = current_levels(), allowed.brief()
        pkg, reading, _ = read_stored_map(map_id)
        issue = _issue(prepared, start, allowed.map_issue, allowed.close_way, finish)
        with prepared.lock:
            found = check_course(
                course_store.course_context(map_id, prepared, spec, issue), terrain_store.line_index(map_id), spec, brief, levels,
                start_xy=start, finish_xy=finish, controls=controls,
                around=Surroundings.of(pkg, reading, prepared.terrain, terrain_store.choices(map_id)["flag_decisions"]),
                issue=issue,
            )
        convert, factor = lnglat_converter(prepared.data.epsg), target_of(brief, spec, levels).factor
        course = found.course
        return {
            "ok": found.ok, "level": level,
            "controls": [_site_out(s, convert) for s in (found.sites[0], *found.sites[2:], found.sites[1])],
            "legs": [
                {"ok": c.ok, "problems_fr": list(c.problems_fr), "problem_urls": [cited_url(p, levels) for p in c.problems_fr]}
                | (_leg_facts(c.leg, convert, factor) if c.leg is not None else {"route": None})
                for c in found.legs
            ],
            "violations": [
                {"rule": v.rule, "detail_fr": v.detail_fr, "stops": list(v.stops)} | source_out(v.source_fr, levels)
                for v in found.violations
            ],
            "remarks": [
                {"rule": r.rule, "detail_fr": r.detail_fr, "stops": list(r.stops)} | source_out(r.source_fr, levels)
                for r in found.remarks
            ],
            "totals": course and _totals(course),
        }

    return course_store.start(map_id, work)


@router.post("/choices")
def post_choice(map_id: str, body: ChoiceBody) -> dict:
    """Garde la trace d'un choix du traceur, sur ce serveur seulement."""
    _check_map(map_id)
    append_choice(storage.choices_file(), Choice(
        body.kind, map_id, body.format, body.color, tuple(body.site_ids), tuple(map(tuple, body.offered)),
        category=body.category, place=body.place, ok=body.ok,
    ))
    return {"saved": True}


# ---------------------------------------------------------------------------
# Aides
# ---------------------------------------------------------------------------

def _check_map(map_id: str) -> None:
    if not storage.package_exists(map_id):
        raise HTTPException(status_code=404, detail=f"Carte inconnue : {map_id!r}")


def _allowed(map_id: str, body: CourseBody) -> tuple[CourseBody, dict]:
    """La demande, ramenée à la couleur la plus difficile que la carte permet, et ce qu'il faut en dire."""
    level = terrain_store.map_level(map_id)
    color = capped(body.color, body.format, Color(level["max_color"])) if level is not None else body.color
    return body.model_copy(update={"color": color}), {
        "asked": body.color.value, "color": color.value, "reason_fr": level["reason_fr"] if level is not None else None,
    }


def _catalog(map_id: str, body: CourseBody, tell) -> StoredCatalog:
    spec, prepared = spec_or_404(body.format, body.color), leg_store.prepared_map(map_id)
    start, finish = (place_of(p, prepared, name) for p, name in ((body.start, "Départ"), (body.finish, "Arrivée")))
    issue = _issue(prepared, start, body.map_issue, body.close_way, finish)
    by_id = {s.id: s for s in prepared.data.sites}
    if missing := [i for i in body.required if i not in by_id or by_id[i].stand_xy is None]:
        raise ValueError(f"Postes imposés introuvables ou inaccessibles : {', '.join(missing)}.")
    target = target_of(body.brief(), spec, current_levels())
    tell("Recherche des bonnes jambes")
    return course_store.catalog_for(
        map_id, spec, start, finish, [by_id[i] for i in body.required], target.max_length_m,
        lambda done, total: tell("Recherche des bonnes jambes", done, total), issue,
    )


def _issue(prepared, start, point: LegPoint | None, close: bool, finish=None) -> MapIssue | None:
    if point is None:
        return None
    xy = place_of(point, prepared, "Prise de carte")
    with prepared.lock:
        issue = place_issue(xy, start, prepared.ctx, close=close)
    if finish is not None and not with_issue(prepared.ctx, issue).connected(PHYSICAL, start, finish):
        raise ValueError("Une fois la rue de la prise de carte fermée, on ne peut plus aller du départ à l'arrivée.")
    return issue


def _stored(map_id: str, catalog_id: str) -> StoredCatalog:
    _check_map(map_id)
    stored = course_store.stored_catalog(map_id, catalog_id)
    if stored is None:
        raise HTTPException(status_code=409, detail="La liste des jambes n'est plus à jour : relancez la recherche.")
    return stored


def _book(stored: StoredCatalog, body: CourseBody, catalog: LegCatalog | None = None) -> Rulebook:
    try:
        return Rulebook(catalog or stored.catalog, body.brief(), levels=current_levels())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def _rank(catalog: LegCatalog, site_id: str) -> int:
    rank = next((i for i, s in enumerate(catalog.sites) if s.id == site_id), None)
    if rank is None:
        raise HTTPException(status_code=404, detail=f"Emplacement absent de la liste des jambes : {site_id}")
    return rank


def _drawn(point: LegPoint, prepared, fmt: Format, name: str) -> Site | tuple[float, float]:
    """L'emplacement où le traceur a posé son poste, ou le point lui-même s'il n'y a pas d'élément.
    Un poste venu d'une proposition porte son emplacement et ses coordonnées : celles-ci servent si
    l'emplacement n'existe plus, après une nouvelle lecture de la carte."""
    site = next((s for s in prepared.data.sites if s.id == point.site_id), None) if point.site_id else None
    if site is not None:
        return site
    if point.lnglat is None:
        raise ValueError(f"{name} : emplacement inconnu.")
    xy = prepared.to_map(point.lnglat)
    return site_at(xy, prepared.data.sites, fmt) or place_of(LegPoint(lnglat=point.lnglat), prepared, name)


def _catalog_out(stored: StoredCatalog) -> dict:
    c = stored.catalog
    labels = {name: p.info.label_fr for name, p in c.spec.params.items()}
    return {
        "catalog_id": stored.id, "n_allowed_sites": c.n_allowed_sites, "n_sites": len(c.sites) - 2,
        "examined": c.examined, "conform": len(c.legs), "warnings": list(c.warnings),
        "refused": [
            {"rule": name, "label_fr": labels.get(name, "Trop grand détour, ou aucun itinéraire"), "n": n}
            for name, n in c.refused.items()
        ],
    }


def _target_out(book: Rulebook) -> dict:
    t = book.target
    return {
        "kind": t.kind, "low": round(t.low), "high": round(t.high), "source_fr": t.source_fr,
        "text_fr": f"{t.show(t.low)} à {t.show(t.high)}", "warnings": list(t.warnings),
    }


def _site_out(site: Site, convert) -> dict:
    return {"site_id": site.id, "label_fr": site.label_fr, "lnglat": convert([site.xy])[0]}


def _leg_facts(leg: LegEntry, convert, factor: float) -> dict:
    return {
        "straight_m": round(leg.straight_m), "run_m": round(leg.route_m), "time_s": round(leg.time_s * factor),
        "climb_m": None if leg.climb_m is None else round(leg.climb_m), "interest": round(leg.interest, 3),
        "reasons_fr": list(leg.reasons_fr), "route": convert(leg.route_xy),
    }


def _leg_out(leg: LegEntry, book: Rulebook, stored: StoredCatalog) -> dict:
    convert = lnglat_converter(stored.epsg)
    return {"to": _site_out(stored.catalog.sites[leg.b], convert)} | _leg_facts(leg, convert, book.target.factor)


def _totals(course: Course) -> dict:
    return {
        "length_m": round(course.length_m), "run_m": round(course.run_m), "time_s": round(course.time_s),
        "climb_m": None if course.climb_m is None else round(course.climb_m),
        "n_controls": len(course.controls), "warnings": list(course.warnings),
    }


def _course_out(course: Course, book: Rulebook, stored: StoredCatalog) -> dict:
    convert = lnglat_converter(stored.epsg)
    return {
        "controls": [_site_out(stored.catalog.sites[i], convert) for i in course.stops],
        "legs": [
            _leg_out(leg, book, stored) | {"reasons_fr": list(book.reasons_fr(course.stops, k))}
            for k, leg in enumerate(course.legs)
        ],
        "score": round(course.score, 3), "parts": {k: round(v, 3) for k, v in course.parts.items()},
        **_totals(course),
    }
