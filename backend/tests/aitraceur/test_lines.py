"""Index des lignes (étape 4.3)."""

import pytest
from shapely.geometry import box

from aitraceur.mapmodel.package import load_map_package
from aitraceur.sites.lines import LineIndex
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.layers import build_terrain
from tests.aitraceur.fixtures.maps import bois
from tests.aitraceur.test_layers import add_object


def index_of(pkg_dict):
    pkg = load_map_package(pkg_dict)
    reading = read_map(pkg)
    return LineIndex(pkg, reading, build_terrain(pkg, reading, allow_unresolved=True).mapped_geom)


@pytest.fixture(scope="module")
def forest():
    return index_of(bois())


def test_nearest_path(forest):
    ref, dist = forest.nearest((310, 250), {"L1"}, 50)
    assert (ref.sym_num, ref.family, ref.from_area_edge) == (505000, "chemin", False)
    assert dist == pytest.approx(10)
    assert forest.nearest((150, 300), {"L1"}, 50) is None


def test_nearest_edge_of_a_clearing(forest):
    ref, dist = forest.nearest((400, 300), {"L2"}, 5)
    assert ref.from_area_edge and dist == pytest.approx(0)
    assert list(ref.geom.coords) in ([(400, 250), (400, 350)], [(400, 350), (400, 250)])


def test_exact_distance_and_zero(forest):
    assert forest.nearest((310, 250), {"L1"}, 10) is not None
    assert forest.nearest((310, 250), {"L1"}, 9.99) is None
    assert forest.nearest((300, 77), {"L1"}, 0) is not None


def test_best_of_several_classes(forest):
    assert forest.nearest((390, 300), {"L1", "L2"}, 200)[0].line_class == "L2"
    assert forest.nearest((390, 300), {"L3"}, 200) is None


def test_within(forest):
    found = forest.within(box(395, 245, 405, 255), {"L1", "L2", "L3"})
    assert len(found) == 2 and all(r.from_area_edge for r in found)   # les deux côtés du coin


def test_map_edge_is_not_a_line():
    """Un champ coupé par le bord de la carte n'a pas de lisière à cet endroit."""
    pkg = bois()
    add_object(pkg, 401000, "A", "Terrain découvert", [[[500, 0], [600, 0], [600, 30], [500, 30], [500, 0]]])
    index = index_of(pkg)
    assert index.nearest((550, 30), {"L2"}, 1) is not None
    assert index.nearest((550, 0), {"L2"}, 5) is None
    assert index.nearest((600, 15), {"L2"}, 5) is None


def test_no_line_between_two_halves_of_a_field():
    pkg = bois()
    add_object(pkg, 401000, "A", "Terrain découvert", [[[320, 210], [340, 210], [340, 240], [320, 240], [320, 210]]])
    add_object(pkg, 401000, "A", "Terrain découvert", [[[340, 210], [360, 210], [360, 240], [340, 240], [340, 210]]])
    assert index_of(pkg).nearest((340, 225), {"L2"}, 5) is None
