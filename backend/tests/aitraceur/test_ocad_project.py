"""Tests du projet OCAD rempli (étape 11.6)."""

import struct
from datetime import UTC, datetime

import pytest

from aitraceur.io.iofxml import NamedCourse, number_controls
from aitraceur.io.ocad_project import NotAnEmptyProject, fill_project, ocad_number
from aitraceur.mapmodel.package import GeoRef
from aitraceur.sites.definitions import Definition, Mark
from tests.aitraceur.fixtures.ocad import (
    DEFINITION_NUMBERS,
    empty_project,
    read_objects,
    read_strings,
)

SHEET = GeoRef(True, 2154, 10000, 500000.0, 6829000.0, 0.0)
PLACES = ((-0.7, 48.5), (-0.701, 48.501), (-0.702, 48.502), (-0.703, 48.503))
METERS = dict(zip(PLACES, ((500100.0, 6829200.0), (500517.0, 6829240.0), (500848.0, 6828858.0), (500300.0, 6829300.0))))
CORNER = Definition(Mark("5.11"), where=Mark("12.5", 1), which=Mark("0.1", 0))


def fill(project=None, *, names=("MD violet",), definitions=None, sheet=SHEET, shift_m=0.0):
    courses = [NamedCourse(n, PLACES) for n in names]
    stops, codes = number_controls(courses)
    return fill_project(
        empty_project() if project is None else project, stops=stops, courses=list(zip(names, codes)),
        definitions={"31": CORNER} if definitions is None else definitions, sheet=sheet,
        to_map=lambda lng, lat: tuple(v + shift_m for v in METERS[lng, lat]),
        created=datetime(2026, 12, 29, 12, tzinfo=UTC), file_name="violet.ocd",
    )


def test_writes_controls_definitions_and_courses_like_ocad():
    found = fill()
    assert found.warnings == ()
    assert read_objects(found.data) == [
        (701000, 10.0, 20.0, "00S1\tYs\taS1"),
        (703000, 51.7, 24.0, "1031\tYc\ta31\tc0.101\td5.011\tg12.508"),
        (703000, 84.8, -14.2, "1032\tYc\ta32"),
        (706000, 30.0, 30.0, "30F1\tYf\taF1"),
    ]
    assert read_strings(found.data, 2) == ["MD violet\tsS1\tc31\tc32\tfF1"]


def test_shows_the_courses_when_opened():
    view = read_strings(fill().data, 1030)
    assert view == ["\tx47.400000\ty7.900000\tz0.5"]


def test_dates_are_counted_like_ocad():
    data = fill().data
    at = data.index("00S1".encode("utf-16-le")) - 64
    assert struct.unpack_from("<d", data, at + 24)[0] == struct.unpack_from("<d", data, at + 36)[0] == 46385.5


def test_forgets_the_path_of_the_original_project():
    data = fill().data
    assert b"quelqu-un" not in data
    at, room = struct.unpack_from("<II", data, 36)
    assert data[at:at + room].rstrip(b"\0") == b"violet.ocd"


def test_keeps_what_the_project_already_had():
    project = empty_project(used_entries=255, strings=[(9, "Pourpre"), (1031, "\teMa course")])
    data = fill(project).data
    assert read_strings(data, 9) == ["Pourpre"]
    assert read_strings(data, 1031) == ["\teMa course"]
    assert len(read_objects(data)) == 4         # l'index avait une seule entrée libre : un bloc de plus


def test_many_courses_need_another_index_block():
    names = [f"circuit {k}" for k in range(260)]
    assert [s.split("\t")[0] for s in read_strings(fill(names=names).data, 2)] == names


def test_a_name_never_breaks_the_line():
    assert read_strings(fill(names=("MD\tviolet\n2",)).data, 2)[0].startswith("MD violet 2\tsS1")


def test_uses_the_scale_origin_and_angle_of_the_project():
    turned = "m5000.000000\tr1\tx500100\ty6829200\ta90.00000000"
    places = [o[1:3] for o in read_objects(fill(empty_project(georef=turned)).data)]
    assert places[:2] == [(0.0, 0.0), (pytest.approx(-8.0), pytest.approx(83.4))]


def test_a_project_without_origin_takes_the_one_of_the_map():
    bare = "m10000.000000\tr0\tx0\ty0\ta0.0"
    assert read_objects(fill(empty_project(georef=bare)).data)[1][1:3] == (51.7, 24.0)
    with pytest.raises(NotAnEmptyProject, match="1:15000"):
        fill(empty_project(georef=bare.replace("10000", "15000")))


@pytest.mark.parametrize(("project", "message"), [
    (b"PK\x03\x04" + bytes(100), "n'est pas un fichier OCAD"),
    (b"", "n'est pas un fichier OCAD"),
    (empty_project(version=11), "OCAD 12 ou plus récent"),
    (empty_project(file_type=0), "est une carte"),
    (empty_project(strings=[(2, "Rouge\tsS1\tfF1")]), "déjà des postes ou des circuits"),
    (empty_project(course_symbols=False), "symboles de départ"),
    (empty_project()[:200], "abîmé"),
])
def test_refuses_what_is_not_an_empty_project(project, message):
    with pytest.raises(NotAnEmptyProject, match=message):
        fill(project)


def test_refuses_to_fill_a_project_twice():
    with pytest.raises(NotAnEmptyProject, match="déjà des postes"):
        fill(fill().data)


def test_refuses_a_loop_in_the_index():
    data = bytearray(empty_project())
    block = struct.unpack_from("<I", data, 32)[0]
    struct.pack_into("<I", data, block, block)
    with pytest.raises(NotAnEmptyProject, match="abîmé"):
        fill(bytes(data))


def test_refuses_a_project_placed_elsewhere():
    with pytest.raises(NotAnEmptyProject, match="même endroit"):
        fill(shift_m=100_000.0)


def test_says_what_is_missing_in_the_project():
    found = fill(empty_project(background=False, definitions=[n for n in DEFINITION_NUMBERS if n != 12508]))
    assert "carte en fond" in found.warnings[0]
    assert "12.508" in found.warnings[1]
    assert read_objects(found.data)[1][3] == "1031\tYc\ta31\tc0.101\td5.011"


@pytest.mark.parametrize(("mark", "number"), [
    (Mark("0.1", 0), "0.101"), (Mark("0.1", 6), "0.102"), (Mark("0.1", 4), "0.103"), (Mark("0.1", 2), "0.104"),
    (Mark("0.1", 7), "0.205"), (Mark("0.1", 5), "0.206"), (Mark("0.1", 3), "0.207"), (Mark("0.1", 1), "0.208"),
    (Mark("0.5"), "0.500"), (Mark("1.10"), "1.010"), (Mark("12.11"), "12.011"), (Mark("12.7", 7), "12.705"),
])
def test_numbers_of_ocad_symbols(mark, number):
    assert ocad_number(mark) == number
