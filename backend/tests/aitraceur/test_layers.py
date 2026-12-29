"""Tests des calques de terrain (étapes 3.3 et 3.4)."""

import numpy as np
import pytest
from shapely.geometry import Point, box

from aitraceur.mapmodel.package import load_map_package
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.layers import UnresolvedSymbols, build_terrain, mapped_area
from tests.aitraceur.fixtures.maps import _make_package, _make_sym, _rect, bois, village


def terrain_of(pkg_dict, *, standard=None, **kwargs):
    """`standard` : à donner pour une carte trop petite pour que sa norme se devine."""
    pkg = load_map_package(pkg_dict)
    return build_terrain(pkg, read_map(pkg, forced_standard=standard), **kwargs)


def add_object(pkg_dict, sym_num, kind, name, coords, width_mm=None):
    """Ajoute un objet, et son symbole s'il est nouveau."""
    if all(s["sym_num"] != sym_num for s in pkg_dict["symbols"]):
        pkg_dict["symbols"].append(
            {**_make_sym(sym_num, kind, name), "line_width_mm": width_mm}
        )
    n = len(pkg_dict["objects"])
    pkg_dict["objects"].append({"i": n, "oi": n + 1, "s": sym_num, "k": kind, "c": coords})
    return pkg_dict


@pytest.fixture(scope="module")
def town():
    return terrain_of(village())


@pytest.fixture(scope="module")
def forest():
    return terrain_of(bois())


def at(terrain, layer, x, y):
    return getattr(terrain, layer)[terrain.grid.cell_of(x, y)]


def test_town_grid(town):
    assert (town.choice.res_m, town.choice.policy) == (0.5, "prudente")
    assert town.grid.shape == (300, 400)
    assert town.mapped.all()


@pytest.mark.parametrize("x, y, forbidden, impassable", [
    (20, 120, True, False),    # olive
    (10, 75, True, False),     # zone fermée
    (45, 120, True, True),     # bâtiment dans l'olive
    (150, 110, True, True),    # B2, posé sur l'olive est
    (100, 106, False, True),   # pilier
    (20, 60, False, True),     # mur
])
def test_town_obstacles(town, x, y, forbidden, impassable):
    assert at(town, "forbidden", x, y) == forbidden
    assert at(town, "impassable", x, y) == impassable
    assert not at(town, "passable", x, y)
    assert at(town, "speed_class", x, y) == 0


@pytest.mark.parametrize("x, y", [
    (100, 75),    # carrefour
    (100, 104),   # sous l'auvent
    (45, 30),     # parc
    (160, 30),    # dans l'enclos : franchissable, l'atteignabilité vient après
])
def test_town_open_ground(town, x, y):
    assert at(town, "passable", x, y)
    assert at(town, "speed_class", x, y) == 1


def test_gap_in_the_wall_is_open(town):
    assert at(town, "passable", 45, 60)
    assert not at(terrain_of(village(gap_m=0)), "passable", 45, 60)


def test_crossable_fence_costs_time(town):
    assert at(town, "passable", 125, 30)
    assert at(town, "cross_penalty_s", 125, 30) == 4.0
    assert at(town, "cross_penalty_s", 45, 30) == 0.0


def test_both_standards_give_the_same_layers(town):
    old = terrain_of(village("ISSOM2007"))
    for layer in ("mapped", "forbidden", "impassable", "passable", "speed_class", "cross_penalty_s"):
        assert np.array_equal(getattr(town, layer), getattr(old, layer)), layer


def test_forest(forest):
    assert (forest.choice.res_m, forest.choice.policy) == (2.0, "centre")
    assert forest.mapped.all()
    assert at(forest, "impassable", 490, 100)
    for x, y, speed in [(300, 200, 1), (150, 300, 3), (150, 100, 4), (20, 390, 2)]:
        assert at(forest, "speed_class", x, y) == speed


# --- Géométries exactes ---

def test_exact_geometries(town):
    assert town.forbidden_geom.contains(Point(20, 120))
    # Le coin sud de B2 est sur la limite : pas « dedans ».
    assert not town.forbidden_geom.contains(Point(130, 90))
    assert town.building_geom.area == pytest.approx(30 * 30 + 40 * 35 + Point(0, 0).buffer(0.5).area)


# --- Ouvertures ---

def _wall_with_opening(kind, sym_num, name, coords):
    pkg = village(gap_m=0)
    return terrain_of(add_object(pkg, sym_num, kind, name, coords))


def test_tunnel_opens_a_wall():
    terrain = _wall_with_opening("L", 512000, "Passage souterrain", [[45, 58], [45, 62]])
    assert at(terrain, "passable", 45, 60)
    assert at(terrain, "speed_class", 45, 60) == 1


def test_bridge_never_opens_a_private_area():
    terrain = _wall_with_opening("L", 512000, "Pont", [[20, 85], [20, 100]])
    assert not at(terrain, "passable", 20, 95)


# --- Drapeaux ---

def _with_railway(**kwargs):
    pkg = add_object(village(), 509000, "L", "Voie ferrée", [[0, 10], [80, 10]])
    return terrain_of(pkg, **kwargs)


def test_railway_blocks_until_decided():
    undecided = _with_railway()
    assert at(undecided, "impassable", 40, 10)
    assert any("Voie ferrée" in w for w in undecided.warnings)
    free = _with_railway(flag_decisions={"voie_ferree": "libre"})
    assert at(free, "passable", 40, 10)
    assert not any("Voie ferrée" in w for w in free.warnings)
    closed = _with_railway(flag_decisions={"voie_ferree": "interdit"})
    assert at(closed, "forbidden", 40, 10) and not at(closed, "impassable", 40, 10)


def test_crop_is_free_until_decided():
    pkg = add_object(bois(), 412000, "A", "Culture", [_rect(520, 200, 590, 390)])
    undecided = terrain_of(pkg)
    assert at(undecided, "passable", 550, 300)
    assert "saisonnier" in undecided.flagged_geom
    assert any("Culture" in w for w in undecided.warnings)
    assert at(terrain_of(pkg, flag_decisions={"saisonnier": "interdit"}), "forbidden", 550, 300)


def test_unknown_decision_is_refused():
    with pytest.raises(ValueError, match="Décision inconnue"):
        terrain_of(village(), flag_decisions={"voie_ferree": "peut-être"})


# --- Symboles à confirmer ---

def test_unresolved_symbol_stops_the_build():
    pkg = add_object(village(), 850000, "A", "Truc de club", [_rect(20, 10, 30, 20)])
    with pytest.raises(UnresolvedSymbols, match="850.0 Truc de club"):
        terrain_of(pkg)
    terrain = terrain_of(pkg, allow_unresolved=True)
    assert at(terrain, "passable", 25, 15)
    assert any("Truc de club" in w for w in terrain.warnings)


def test_conflicting_symbol_stays_closed_while_waiting():
    """Dans le doute, on ne fait pas passer la course dans une zone interdite."""
    pkg = add_object(village(), 402000, "A", "Zone interdite club", [_rect(20, 10, 30, 20)])
    assert at(terrain_of(pkg, allow_unresolved=True), "forbidden", 25, 15)


# --- Zone cartographiée ---

def _two_blocks(second_size):
    x = 600
    return _make_package(
        standard="ISSPROM2019", scale=4000,
        symbols=[_make_sym(401000, "A", "Terrain découvert", 2)],
        objects=[
            {"oi": 1, "s": 401000, "k": "A", "c": [_rect(0, 0, 100, 100)]},
            {"oi": 2, "s": 401000, "k": "A", "c": [_rect(x, 0, x + second_size, second_size)]},
        ],
    )


def _mapped(pkg_dict):
    pkg = load_map_package(pkg_dict)
    return mapped_area(pkg, [o.geom for o in pkg.objects], radius_m=30.0)


def test_two_distant_blocks_are_two_areas():
    zone, dropped = _mapped(_two_blocks(100))
    assert len(zone.geoms) == 2 and dropped == 0
    assert not zone.contains(Point(350, 50))


def test_legend_far_from_the_map_is_dropped():
    zone, dropped = _mapped(_two_blocks(5))
    assert len(zone.geoms) == 1 and dropped == 1


def test_white_area_inside_the_map_is_mapped():
    """Blanc d'une carte = forêt : un vide entouré d'objets fait partie du terrain."""
    pkg = bois()
    pkg["objects"] = [o for o in pkg["objects"] if o["s"] != 405000]
    pkg["objects"] += [
        {"i": 90 + k, "oi": 90 + k, "s": 505000, "k": "L", "c": c}
        for k, c in enumerate([[[0, 0], [600, 0]], [[600, 0], [600, 400]], [[600, 400], [0, 400]], [[0, 400], [0, 0]]])
    ]
    zone, _ = _mapped(pkg)
    assert zone.contains(Point(300, 100)) and len(zone.geoms) == 1


def test_course_area_replaces_the_computation():
    terrain = terrain_of(village(), course_area=box(20, 0, 100, 80))
    assert terrain.grid.shape == (160, 160)
    assert terrain.grid.cell_of(150, 30) is None


def test_path_drawn_across_a_private_area_is_reported_and_stays_closed():
    pkg = add_object(village(), 505000, "L", "Chemin", [[70, 80], [70, 140]])
    terrain = terrain_of(pkg)
    assert any(w.startswith("1 chemin(s)") for w in terrain.warnings)
    assert not at(terrain, "passable", 70, 120)


# --- Aplat blanc posé sur le dessin (carte de Kûti) --------------------------------------

def _covered(order, *, terrain_top=6):
    """Le bois de test, dont l'angle bas gauche (60 m) est couvert d'un aplat blanc."""
    pkg = bois()
    for s in pkg["symbols"]:
        s["top_order"] = terrain_top
    add_object(pkg, 1005, "A", "", [_rect(-10, -10, 60, 60)])
    pkg["symbols"][-1]["white_fill_order"] = pkg["symbols"][-1]["top_order"] = order
    return pkg


def test_ground_under_a_white_cover_is_off_the_map(forest):
    assert at(forest, "mapped", 30, 30)
    terrain = terrain_of(_covered(1))
    assert not at(terrain, "mapped", 30, 30)
    assert not at(terrain, "passable", 30, 30)
    assert at(terrain, "mapped", 90, 90)
    assert any("aplat blanc" in w for w in terrain.warnings)


@pytest.mark.parametrize("order", [30, None])
def test_white_printed_below_the_drawing_hides_nothing(order):
    """Le blanc de la forêt, ou un paquet d'avant cette information."""
    assert at(terrain_of(_covered(order)), "mapped", 30, 30)


HEDGE, BIG_TREE = (410001, "L", "Végétation infranchissable, haie"), (417000, "P", "Gros arbre remarquable")


def _park(*objects):
    package = _make_package(
        standard="ISSPROM2019", scale=4000, symbols=[_make_sym(401000, "A", "Terrain découvert", 1)],
        objects=[{"oi": 1, "s": 401000, "k": "A", "c": [_rect(0, 0, 100, 60)]}],
    )
    for symbol, coords, width_mm in objects:
        add_object(package, *symbol, coords, width_mm=width_mm)
    return terrain_of(package, standard="ISSPROM2019")


@pytest.mark.parametrize(("hole", "tree", "is_open"), [
    (1.4, False, False),       # moins de 0,40 mm sur la carte : personne n'y voit un passage
    (2.4, False, True),
    (4.4, True, False),        # le trou est caché sous l'arbre
    (7.0, True, True),
])
def test_a_hole_that_cannot_be_read_in_a_hedge_is_closed(hole, tree, is_open):
    """Bayeux, 14 → 15 : la haie dessinée en deux bouts laissait passer l'itinéraire (traceur, 28 décembre 2026)."""
    ends = [[0, 30], [50 - hole / 2, 30]], [[50 + hole / 2, 30], [100, 30]]
    found = _park(*((HEDGE, coords, 0.5) for coords in ends), *([(BIG_TREE, [50, 30], None)] if tree else []))
    column = [at(found, "passable", 50, 25 + 0.25 * k) for k in range(41)]
    assert all(column) == is_open


def test_a_hedge_that_stops_just_before_a_garden_is_closed():
    garden = (520001, "A", "Zone interdite d'accès"), [_rect(50, 20, 60, 40)], None
    found = _park((HEDGE, [[0, 30], [48.8, 30]], 0.5), garden)
    assert not any(at(found, "passable", x, 30) for x in (48.5, 49, 49.5)) and at(found, "passable", 48, 34)


def test_the_white_paper_around_a_town_is_not_on_the_map():
    """Dôme, 7 → 8 : l'itinéraire passait dans le papier blanc, entre le dessin et le bord (traceur, 28 décembre 2026)."""
    package = _make_package(
        standard="ISSPROM2019", scale=4000, symbols=[_make_sym(401000, "A", "Terrain découvert", 1)],
        # Un cadre ouvert à l'est, et un carré fermé dont l'intérieur est resté blanc.
        objects=[{"oi": k, "s": 401000, "k": "A", "c": [_rect(*r)]} for k, r in enumerate([
            (0, 0, 60, 10), (0, 0, 10, 60), (0, 50, 60, 60), (0, 60, 10, 100), (0, 90, 40, 100), (30, 60, 40, 100),
        ], start=1)],
    )
    found = terrain_of(package, standard="ISSPROM2019")
    assert at(found, "passable", 5, 30) and not at(found, "mapped", 35, 30)      # le creux ouvert sur l'extérieur
    assert at(found, "mapped", 20, 75)                                           # le blanc entouré de dessin est un bois


def test_a_town_map_mostly_left_white_keeps_its_woods():
    """Si presque tout est blanc, ce blanc est la forêt : on n'en retire rien."""
    package = _make_package(
        standard="ISSPROM2019", scale=4000, symbols=[_make_sym(401000, "A", "Terrain découvert", 1)],
        objects=[{"oi": 1, "s": 401000, "k": "A", "c": [_rect(0, 0, 40, 4)]}, {"oi": 2, "s": 401000, "k": "A", "c": [_rect(0, 34, 40, 38)]}],
    )
    assert at(terrain_of(package, standard="ISSPROM2019"), "mapped", 20, 20)
