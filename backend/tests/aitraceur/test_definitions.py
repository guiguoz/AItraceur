"""Tests des définitions de postes (étape 11.6)."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from shapely.geometry import LineString

import aitraceur.symbols
from aitraceur.io.ocad_project import ocad_number
from aitraceur.mapmodel.package import load_map_package
from aitraceur.sites.definitions import Definitions, Mark, element_numbers
from aitraceur.sites.extract import extract_sites
from aitraceur.sites.shapes import corners, end_headings
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.layers import build_terrain
from aitraceur.terrain.reach import compute_reachability
from tests.aitraceur.fixtures.maps import bois, village
from tests.aitraceur.fixtures.ocad import DEFINITION_NUMBERS
from tests.aitraceur.test_layers import add_object
from tests.aitraceur.test_sites import only


class Described:
    def __init__(self, raw, turn_deg=0.0):
        raw["georef"] = raw["georef"] | {"grivation_deg": turn_deg}
        pkg = load_map_package(raw)
        reading = read_map(pkg)
        terrain = build_terrain(pkg, reading, allow_unresolved=True)
        self.sites = extract_sites(pkg, reading, terrain, compute_reachability(terrain))
        self.definitions = Definitions(pkg, reading, self.sites)

    def at(self, x, y):
        return self.definitions.of(only(self.sites, x, y))


def marks(d):
    return {k: ocad_number(m) for k, m in zip("CDEFG", (d.which, d.element, d.nature, d.meeting, d.where)) if m is not None}


@pytest.fixture(scope="module")
def town():
    return Described(village())


@pytest.fixture(scope="module")
def forest():
    return Described(bois())


def test_every_element_of_the_app_has_a_symbol_that_ocad_knows():
    numbers, ruined = element_numbers()
    names = {
        entry["label_fr"].split(" (")[0]
        for path in (Path(aitraceur.symbols.__file__).parent / "semantics").glob("*.json")
        for entry in json.loads(path.read_text(encoding="utf-8")).values() if entry.get("site")
    } | {"rentrant", "colline", "dépression", "petite clairière"}
    assert names <= set(numbers)
    assert ruined <= set(numbers)
    assert {int(1000 * float(ocad_number(Mark(n))) + 0.5) for n in numbers.values()} <= set(DEFINITION_NUMBERS)


def test_building_corner_seen_from_the_street(town):
    south_west, south_east = town.at(130, 90), town.at(170, 90)
    assert marks(south_west) == {"D": "5.011", "G": "12.506"}
    assert south_west.text_fr == "coin de bâtiment, angle extérieur sud-ouest"
    assert marks(south_east) == {"D": "5.011", "G": "12.507"}


def test_inside_only_between_the_two_sides(town):
    """Le coureur collé au mur, juste après l'angle, reste dehors ; dans le renfoncement, il est dedans."""
    corner = only(town.sites, 130, 90)
    where = lambda **changes: marks(town.definitions.of(replace(corner, **changes)))["G"]
    assert where(access_bearing_deg=110.0) == "12.506"      # la maison est au nord-est de cet angle
    assert where(access_bearing_deg=45.0) == "12.406"
    assert where(access_bearing_deg=None) == "12.506"
    assert where(access_bearing_deg=None, elements=("terrain découvert",)) == "12.406"
    assert where(wedge_deg=30.0) == "12.606"


def test_small_feature_alone_has_only_its_symbol(town):
    assert marks(town.at(125, 48)) == {"D": "4.009"}


def test_path_crossing_names_both_paths(forest):
    assert marks(forest.at(300, 200)) == {"D": "5.002", "E": "5.002", "F": "10.001"}


def test_paths_of_two_kinds():
    raw = bois()
    add_object(raw, 503000, "L", "Route", [[300, 300], [400, 300]])
    assert marks(Described(raw).at(300, 300)) == {"D": "5.001", "E": "5.002", "F": "10.002"}


def test_directions_follow_the_sheet():
    """Une feuille tournée de 90° : ce qui pointe au nord de la projection pointe à gauche sur la carte."""
    raw = bois()
    add_object(raw, 107000, "L", "Ravine", [[320, 300], [320, 350]])
    straight, turned = (Described(raw, turn).at(320, 350).where for turn in (0.0, 90.0))
    assert (straight.way, turned.way) == (0, 6)


def test_tells_apart_features_that_look_the_same():
    raw = bois()
    for xy in ([330, 300], [330, 315], [345, 40], [360, 40], [375, 40]):
        add_object(raw, 204000, "P", "Rocher", xy)
    found = Described(raw)
    assert marks(found.at(330, 315)) == {"C": "0.101", "D": "2.004"}
    assert marks(found.at(330, 300))["C"] == "0.103"
    assert marks(found.at(360, 40))["C"] == "0.500"
    assert found.at(360, 40).text_fr.endswith("celui du milieu")
    assert marks(found.at(345, 40))["C"] == "0.102"


def test_sees_the_twin_that_the_app_does_not_propose():
    """Deux rochers à 5 m : l'application n'en garde qu'un, le coureur en voit deux."""
    raw = bois()
    add_object(raw, 204000, "P", "Rocher", [330, 300])
    add_object(raw, 204000, "P", "Rocher", [330, 305])
    found = Described(raw)
    site = next(s for s in found.sites if s.xy[0] == 330 and s.kind == "ponctuel")
    assert marks(found.definitions.of(site))["C"] == ("0.101" if site.xy[1] == 305 else "0.103")


def test_says_when_the_symbols_are_not_enough():
    raw = bois()
    for xy in ([340, 300], [340, 315], [340, 285], [355, 300], [325, 300]):
        add_object(raw, 204000, "P", "Rocher", xy)
    middle = Described(raw).at(340, 300)
    assert middle.which is None
    assert "à vérifier" in middle.note_fr


def test_a_special_item_must_be_explained():
    raw = bois()
    add_object(raw, 530000, "P", "Élément particulier", [340, 300])
    found = Described(raw).at(340, 300)
    assert marks(found) == {"D": "6.001"}
    assert "expliquer" in found.note_fr


def test_corner_direction_and_opening():
    right = corners(LineString([(0, 10), (0, 0), (10, 0)]), 60, 3, 0.1)
    assert [(c.xy, round(c.points_to_deg), round(c.wedge_deg)) for c in right] == [((0, 0), 225, 90)]
    sharp = corners(LineString([(-4, -20), (0, 0), (4, -20)]), 60, 3, 0.1)
    assert (round(sharp[0].points_to_deg), round(sharp[0].wedge_deg)) == (0, 23)


def test_the_crack_between_two_houses_is_not_a_corner():
    assert corners(LineString([(-0.2, -20), (0, 0), (0.2, -20)]), 60, 3, 0.1) == []


def test_ends_point_away_from_the_line():
    (first, back), (last, ahead) = end_headings(LineString([(0, 0), (0, 5), (30, 5)]), 10.0)
    assert (first, last) == ((0, 0), (30, 5))
    assert (round(back), round(ahead)) == (225, 90)
    assert end_headings(LineString([(0, 0), (4, 0)]), 10.0) == [((0, 0), 270.0), ((4, 0), 90.0)]
    assert end_headings(LineString([(0, 0), (4, 0), (4, 4), (0, 0)]), 10.0) == []
