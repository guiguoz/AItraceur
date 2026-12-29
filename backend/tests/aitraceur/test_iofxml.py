"""Tests de l'export IOF XML 3.0 (étape 11.6)."""

import math
import xml.etree.ElementTree as ET

import pytest
from pyproj import Transformer

from aitraceur.io.iofxml import MAX_CODE, NAMESPACE, NamedCourse, export_courses, map_mm
from aitraceur.mapmodel.package import GeoRef, load_map_package
from tests.aitraceur.fixtures.maps import bois

NS = {"i": NAMESPACE}
E0, N0 = 500000.0, 6829000.0
TO_WGS84 = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True).transform


def at(x, y):
    return TO_WGS84(E0 + x, N0 + y)


def georeferenced(**changes):
    raw = dict(bois())
    raw["georef"] = raw["georef"] | {
        "georeferenced": True, "epsg": 2154, "easting": E0, "northing": N0, "scale": 10000, "grivation_deg": 0.0,
    } | changes
    return load_map_package(raw)


def export(*courses, **options):
    found = export_courses(courses, created="2026-12-29T20:00:00+01:00", event="Essai", **options)
    return found, ET.fromstring(found.xml).find("i:RaceCourseData", NS)


LOOP = NamedCourse("violet", (at(517, 240), at(848, 262), at(848, -142), at(517, 240)))


def test_numbers_start_controls_and_finish():
    found, race = export(LOOP)
    assert found.codes == (("S1", "31", "32", "F1"),)
    kinds = [(c.find("i:Id", NS).text, c.get("type")) for c in race.findall("i:Control", NS)]
    assert kinds == [("S1", "Start"), ("31", "Control"), ("32", "Control"), ("F1", "Finish")]


def test_places_controls_on_the_sheet_like_ocad():
    """OCAD écrit x="51.7" y="24.0" pour un point à 517 m à l'est et 240 m au nord de l'origine, au 1:10 000."""
    _, race = export(LOOP, pkg=georeferenced())
    places = [(float(p.get("x")), float(p.get("y")), p.get("unit")) for p in race.findall("i:Control/i:MapPosition", NS)]
    assert places == [(51.7, 24.0, "mm"), (84.8, 26.2, "mm"), (84.8, -14.2, "mm"), (51.7, 24.0, "mm")]
    assert race.find("i:Map/i:Scale", NS).text == "10000"
    corner = race.find("i:Map/i:MapPositionTopLeft", NS)
    assert float(corner.get("y")) > float(race.find("i:Map/i:MapPositionBottomRight", NS).get("y"))


def test_a_turned_map_gives_the_coordinates_of_the_drawing():
    """Deux points d'une vraie carte tournée de 3,5° : coordonnées du dessin, puis projetées par ocad2geojson."""
    sheet = GeoRef(True, 2154, 4000, 453000.0, 6905000.0, math.degrees(0.061086523819801536))
    assert map_mm((453401.96007165656, 6905686.180790166), sheet) == pytest.approx((89.83, 177.36), abs=0.01)
    assert map_mm((453490.51857216633, 6905365.015384827), sheet) == pytest.approx((116.83, 98.57), abs=0.01)


def test_geographic_position_is_kept_to_the_centimetre():
    _, race = export(LOOP)
    p = race.find("i:Control/i:Position", NS)
    assert (float(p.get("lng")), float(p.get("lat"))) == pytest.approx(at(517, 240), abs=1e-7)


def test_without_a_map_there_is_no_sheet():
    _, race = export(LOOP)
    assert race.find("i:Map", NS) is None and race.find("i:Control/i:MapPosition", NS) is None


def test_two_courses_share_the_controls_at_the_same_place():
    other = NamedCourse("jaune", (at(517, 240), at(848, -142), at(600, 0), at(0, 0)))
    found, race = export(LOOP, other)
    assert found.codes == (("S1", "31", "32", "F1"), ("S1", "32", "33", "F2"))
    assert len(race.findall("i:Control", NS)) == 6
    assert [c.find("i:Name", NS).text for c in race.findall("i:Course", NS)] == ["violet", "jaune"]


def test_lengths_are_straight_and_climb_is_not_invented():
    _, race = export(LOOP)
    course = race.find("i:Course", NS)
    legs = [int(n.text) for n in course.findall("i:CourseControl/i:LegLength", NS)]
    assert legs == pytest.approx([math.hypot(331, 22), 404, math.hypot(331, 382)], abs=1)
    assert int(course.find("i:Length", NS).text) == pytest.approx(sum(legs), abs=2)
    assert course.find("i:Climb", NS) is None


def test_names_are_escaped():
    _, race = export(NamedCourse("Forêt <A> & « B »", LOOP.stops))
    assert race.find("i:Course/i:Name", NS).text == "Forêt <A> & « B »"


def test_first_code_can_be_chosen():
    assert export(LOOP, first_code=101)[0].codes == (("S1", "101", "102", "F1"),)


@pytest.mark.parametrize(("courses", "first_code", "message"), [
    ([], 31, "Aucun circuit"),
    ([NamedCourse("court", LOOP.stops[:2])], 31, "« court »"),
    ([LOOP], 30, "inférieur à 31"),
    ([LOOP], MAX_CODE, "s'arrêtent à 255"),
])
def test_refuses_what_cannot_be_exported(courses, first_code, message):
    with pytest.raises(ValueError, match=message):
        export(*courses, first_code=first_code)
