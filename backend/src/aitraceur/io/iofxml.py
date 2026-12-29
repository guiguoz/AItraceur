"""Export des circuits en IOF XML 3.0 (`CourseData`), pour les reprendre dans OCAD.

Le fichier suit celui qu'OCAD 2020 écrit lui-même : chaque poste porte sa longitude et sa latitude, et sa place sur la
feuille en millimètres. OCAD compte ces millimètres vers le haut, alors que le schéma de l'IOF les décrit vers le bas ;
c'est OCAD qui est suivi. Les exports d'OCAD ne portent pas de définitions de postes : celui-ci non plus (pour elles, voir
`ocad_project`). Ni dénivelé, qui serait inventé.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass

from pyproj import Geod, Transformer

from aitraceur.mapmodel.package import GeoRef, MapPackage

NAMESPACE = "http://www.orienteering.org/datastandard/3.0"
# Règles techniques et de sécurité de la FFCO, décembre 2025, §3.2.2 b, p. 8 : ni moins de 31, ni plus de 255.
MIN_CODE, MAX_CODE = 31, 255
SAME_PLACE_M = 1.0      # implementation : deux circuits qui passent au même élément partagent la balise

_GEOD = Geod(ellps="WGS84")
_KINDS = {"S": "Start", "F": "Finish"}

LngLat = tuple[float, float]


@dataclass(frozen=True)
class NamedCourse:
    name: str
    stops: tuple[LngLat, ...]       # départ, postes dans l'ordre, arrivée


@dataclass(frozen=True)
class ExportedStop:
    code: str                       # « S1 », « 31 », « F1 »
    lnglat: LngLat


@dataclass(frozen=True)
class CourseExport:
    xml: str
    stops: tuple[ExportedStop, ...]         # tous les départs, postes et arrivées du fichier, sans doublon
    codes: tuple[tuple[str, ...], ...]      # les codes de chaque circuit, dans l'ordre


def map_mm(xy: tuple[float, float], georef: GeoRef) -> tuple[float, float]:
    """Mètres de la carte projetée → millimètres sur la feuille, x vers la droite et y vers le haut."""
    dx, dy = ((v - v0) * 1000 / georef.scale for v, v0 in zip(xy, (georef.easting, georef.northing)))
    turn = math.radians(georef.grivation_deg)
    return dx * math.cos(turn) - dy * math.sin(turn), dx * math.sin(turn) + dy * math.cos(turn)


def export_courses(
    courses: Sequence[NamedCourse], *, created: str, event: str, pkg: MapPackage | None = None, first_code: int = MIN_CODE,
) -> CourseExport:
    """`created` : date et heure ISO 8601. Sans carte lue, les postes n'ont que leur longitude et leur latitude."""
    stops, codes = number_controls(courses, first_code)

    root = ET.Element("CourseData", {
        "xmlns": NAMESPACE, "iofVersion": "3.0", "createTime": created, "creator": "AItraceur",
    })
    _child(_child(root, "Event"), "Name", event)
    race = _child(root, "RaceCourseData")
    sheet = pkg.georef if pkg is not None and pkg.georef.epsg is not None and pkg.georef.scale else None
    if sheet is not None:
        _write_map(race, pkg)
        to_map = Transformer.from_crs("EPSG:4326", f"EPSG:{sheet.epsg}", always_xy=True).transform
    for stop in stops:
        control = _child(race, "Control", type=_KINDS.get(stop.code[0], "Control"))
        _child(control, "Id", stop.code)
        lng, lat = stop.lnglat
        _child(control, "Position", lng=f"{lng:.7f}", lat=f"{lat:.7f}")
        if sheet is not None:
            _mm(control, "MapPosition", map_mm(to_map(lng, lat), sheet))
    for course, its_codes in zip(courses, codes):
        _write_course(race, course, its_codes)
    ET.indent(root)
    xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"
    return CourseExport(xml, stops, codes)


def number_controls(
    courses: Sequence[NamedCourse], first_code: int = MIN_CODE,
) -> tuple[tuple[ExportedStop, ...], tuple[tuple[str, ...], ...]]:
    """Donne un code à chaque lieu, dans l'ordre des circuits. Un départ et une arrivée ont chacun leur suite."""
    if first_code < MIN_CODE:
        raise ValueError(f"Un numéro de poste ne peut pas être inférieur à {MIN_CODE}.")
    if not courses:
        raise ValueError("Aucun circuit à exporter.")
    for c in courses:
        if len(c.stops) < 3:
            raise ValueError(f"« {c.name} » : il faut un départ, au moins un poste et une arrivée.")
    known: dict[str, list[ExportedStop]] = {"S": [], "": [], "F": []}

    def code_at(kind: str, lnglat: LngLat) -> str:
        same = next((s for s in known[kind] if _meters(s.lnglat, lnglat) <= SAME_PLACE_M), None)
        if same is None:
            number = len(known[kind]) + (1 if kind else first_code)
            if not kind and number > MAX_CODE:
                raise ValueError(f"Trop de postes : les numéros s'arrêtent à {MAX_CODE}.")
            same = ExportedStop(f"{kind}{number}", lnglat)
            known[kind].append(same)
        return same.code

    codes = tuple(
        (code_at("S", c.stops[0]), *(code_at("", p) for p in c.stops[1:-1]), code_at("F", c.stops[-1])) for c in courses
    )
    return (*known["S"], *known[""], *known["F"]), codes


def _write_map(race: ET.Element, pkg: MapPackage) -> None:
    sheet = pkg.georef
    x0, y0, x1, y1 = pkg.bbox
    corners = [map_mm(xy, sheet) for xy in ((x0, y0), (x0, y1), (x1, y0), (x1, y1))]
    xs, ys = zip(*corners)
    node = _child(race, "Map")
    _child(node, "Scale", str(sheet.scale))
    _mm(node, "MapPositionTopLeft", (min(xs), max(ys)))
    _mm(node, "MapPositionBottomRight", (max(xs), min(ys)))


def _write_course(race: ET.Element, course: NamedCourse, codes: Sequence[str]) -> None:
    legs = [_meters(a, b) for a, b in zip(course.stops, course.stops[1:])]
    node = _child(race, "Course")
    _child(node, "Name", course.name)
    _child(node, "Length", str(round(sum(legs))))
    for code, leg_m in zip(codes, [None, *legs]):
        stop = _child(node, "CourseControl", type=_KINDS.get(code[0], "Control"))
        _child(stop, "Control", code)
        if leg_m is not None:
            _child(stop, "LegLength", str(round(leg_m)))


def _meters(a: LngLat, b: LngLat) -> float:
    return _GEOD.inv(*a, *b)[2]


def _child(parent: ET.Element, tag: str, text: str | None = None, **attributes: str) -> ET.Element:
    node = ET.SubElement(parent, tag, attributes)
    node.text = text
    return node


def _mm(parent: ET.Element, tag: str, xy: tuple[float, float]) -> None:
    _child(parent, tag, x=f"{xy[0]:.2f}", y=f"{xy[1]:.2f}", unit="mm")
