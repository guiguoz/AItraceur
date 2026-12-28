"""Tests des sites (étape 3.6) : présence ou absence de sites nommés, pas de total."""

import math

import pytest

from aitraceur.mapmodel.package import load_map_package
from aitraceur.sites.extract import extract_sites
from aitraceur.sites.model import REJECT_REASONS
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.layers import build_terrain
from aitraceur.terrain.reach import compute_reachability
from tests.aitraceur.fixtures.maps import bois, bois_t, village
from tests.aitraceur.test_layers import add_object


def sites_of(pkg_dict, observations=(), standard=None):
    pkg = load_map_package(pkg_dict)
    reading = read_map(pkg, forced_standard=standard)
    terrain = build_terrain(pkg, reading, allow_unresolved=True)
    return extract_sites(pkg, reading, terrain, compute_reachability(terrain), observations=observations)


def near(sites, x, y, dist=0.1):
    return [s for s in sites if math.dist(s.xy, (x, y)) <= dist]


def only(sites, x, y, dist=0.1):
    found = near(sites, x, y, dist)
    assert len(found) == 1, f"{len(found)} site(s) en ({x}, {y}) : {found}"
    return found[0]


@pytest.fixture(scope="module")
def town():
    return sites_of(village())


@pytest.fixture(scope="module")
def forest():
    return sites_of(bois())


# --- Ville ---

def test_fountain_and_tree(town):
    fountain = only(town, 40, 30)
    assert (fountain.kind, fountain.rejected, fountain.stand_xy) == ("ponctuel", None, (40, 30))
    assert fountain.access_bearing_deg is None
    assert only(town, 125, 48).rejected is None


@pytest.mark.parametrize("x", [130, 170])
def test_building_corners_on_the_street(town, x):
    corner = only(town, x, 90)
    assert (corner.kind, corner.label_fr, corner.obviousness) == ("coin", "coin de bâtiment", 1)
    assert corner.rejected is None
    assert corner.stand_xy[1] < 90
    assert abs(corner.access_bearing_deg - 180) <= 45


@pytest.mark.parametrize("x, y", [
    (130, 125), (170, 125),                        # B2, côté jardin
    (30, 105), (60, 105), (30, 135), (60, 135),    # B1, au fond de l'olive
])
def test_building_corners_in_private_areas(town, x, y):
    assert only(town, x, y).rejected == "interdit"


def test_fountain_behind_a_fence(town):
    assert only(town, 160, 30).rejected == "inaccessible"


@pytest.mark.parametrize("x, y", [(140, 15), (180, 15), (180, 45), (140, 45)])
def test_fence_corners_are_taken_from_outside(town, x, y):
    corner = only(town, x, y)
    assert corner.rejected is None
    sx, sy = corner.stand_xy
    assert not (140 < sx < 180 and 15 < sy < 45)


@pytest.mark.parametrize("x, y", [(92, 100), (108, 100), (92, 112), (108, 112)])
def test_canopy_corners(town, x, y):
    assert only(town, x, y).rejected is None


def test_gap_in_a_wall_is_one_site(town):
    gap = only([s for s in town if s.rejected is None], 45, 60, dist=1.0)
    assert gap.kind == "extremite"


def test_pillar_is_a_site_beside_it(town):
    """IOF, définitions de postes 2024, 5.11 : « A pillar supporting a roof »."""
    pillar = only(town, 100, 106)
    assert (pillar.kind, pillar.label_fr, pillar.rejected) == ("ponctuel", "pilier", None)
    assert pillar.stand_xy != pillar.xy


def test_middle_of_a_long_building_side_is_not_a_site(town):
    assert near(town, 150, 90) == []   # façade de 40 m : on n'en trouve pas le milieu à l'œil


def _house(*coords, standard="ISSPROM2019"):
    ring = [list(c) for c in (*coords, coords[0])]
    return sites_of(add_object(village(standard), 521000, "A", "Bâtiment", [ring]))


def test_short_building_sides():
    """IOF, définitions de postes 2024, 12.1 : « Building, east side »."""
    sites = _house((60, 65), (75, 65), (75, 77), (60, 77))
    sides = [s for s in sites if s.kind == "cote" and 59 < s.xy[0] < 76 and 64 < s.xy[1] < 78]
    assert {s.xy for s in sides} == {(67.5, 65), (75, 71), (67.5, 77), (60, 71)}
    east = only(sites, 75, 71)
    assert (east.label_fr, east.rejected, east.obviousness) == ("côté de bâtiment", None, 3)
    assert east.n_similar == 3   # les trois autres façades : 2 (façade) + 1 (contexte)
    assert east.access_bearing_deg == pytest.approx(90, abs=30) and east.stand_xy[0] > 75


def test_two_sides_facing_the_same_way_are_ambiguous():
    # Maison en L : deux façades au nord et deux à l'est, une seule au sud et à l'ouest.
    sites = _house((60, 62), (84, 62), (84, 70), (72, 70), (72, 78), (60, 78))
    sides = {s.xy for s in sites if s.kind == "cote" and 59 < s.xy[0] < 85 and 61 < s.xy[1] < 79}
    assert sides == {(72, 62), (60, 70)}


def test_no_building_side_in_the_forest(forest):
    assert all(s.kind != "cote" for s in forest)


def test_joined_walls_have_a_corner_not_two_ends(town):
    assert all(s.kind != "extremite" for s in near(town, 90, 60))


def test_walled_park():
    assert only(sites_of(village(gap_m=0)), 40, 30).rejected == "inaccessible"


def test_both_standards_give_the_same_sites(town):
    def key(sites):
        return sorted((s.xy, s.stand_xy, s.kind, s.family, s.obviousness, s.rejected or "") for s in sites)

    assert key(town) == key(sites_of(village("ISSOM2007")))


def test_identifiers_are_unique_sorted_and_stable(town):
    ids = [s.id for s in town]
    assert ids == sorted(set(ids))
    assert town == sites_of(village())
    assert {s.rejected for s in town} - {None} <= set(REJECT_REASONS)


def test_three_similar_features_are_harder_to_tell_apart():
    pkg = village()
    for x in (20, 30):
        add_object(pkg, 311000, "P", "Fontaine", [x, 30])
    fountain = only(sites_of(pkg), 40, 30)
    assert fountain.n_similar == 2
    assert fountain.obviousness == 4


def test_symbol_waiting_for_an_answer():
    pkg = add_object(village(), 850000, "P", "Truc de club", [30, 20])
    assert only(sites_of(pkg), 30, 20).rejected == "symbole_a_confirmer"


def test_area_on_two_levels():
    pkg = add_object(village(), 512305, "A", "Zone franchissable à 2 niveaux (", [[[35, 25], [45, 25], [45, 35], [35, 35], [35, 25]]])
    assert only(sites_of(pkg), 40, 30).rejected == "multi_niveaux"


def test_thick_wall_does_not_hide_its_own_corner():
    """Un mur dessiné en trait épais couvre plusieurs cases autour de son axe."""
    pkg = village()
    for s in pkg["symbols"]:
        if s["sym_num"] == 518000:
            s["line_width_mm"] = 0.4
    assert only(sites_of(pkg), 140, 15).rejected is None


def test_feature_drawn_under_a_thick_wall_is_taken_from_its_edge():
    pkg = village()
    for s in pkg["symbols"]:
        if s["sym_num"] == 515000:
            s["line_width_mm"] = 0.8
    add_object(pkg, 417000, "P", "Arbre remarquable", [70, 60])   # dans l'axe du mur
    tree = only(sites_of(pkg), 70, 60)
    assert tree.rejected is None
    assert abs(tree.stand_xy[1] - 60) > 1.6


# --- Observations de terrain (3.7) ---

@pytest.mark.parametrize("status, rejected", [
    ("absent", "terrain_absent"), ("inaccessible", "terrain_inaccessible"),
    ("ok", None), ("to_verify", None),
])
def test_field_observation(status, rejected):
    sites = sites_of(village(), observations=[{"ocadObjectId": 16, "status": status}])
    assert only(sites, 40, 30).rejected == rejected


def test_latest_field_observation_wins():
    seen = [{"ocadObjectId": 16, "status": "absent"}, {"ocadObjectId": 16, "status": "ok"}]
    assert only(sites_of(village(), observations=seen), 40, 30).rejected is None


# --- Forêt ---

def test_crossroads(forest):
    cross = only(forest, 300, 200)
    assert (cross.kind, cross.obviousness, cross.rejected) == ("croisement", 1, None)
    assert cross.line_classes == ("L1",) * 4


@pytest.mark.parametrize("x, y", [(0, 200), (600, 200), (300, 0), (300, 400)])
def test_paths_leaving_the_map(forest, x, y):
    assert only(forest, x, y).rejected == "bord_de_carte"


@pytest.mark.parametrize("x, y", [(150, 300), (350, 260), (540, 300), (60, 100)])
def test_point_features(forest, x, y):
    s = only(forest, x, y)
    assert (s.kind, s.obviousness, s.rejected) == ("ponctuel", 4, None)


@pytest.mark.parametrize("x, y", [(400, 250), (500, 250), (500, 350), (400, 350)])
def test_clearing_corners(forest, x, y):
    s = only(forest, x, y)
    assert (s.kind, s.obviousness, s.rejected) == ("coin", 2, None)


@pytest.mark.parametrize("x, y", [(420, 40), (560, 40), (560, 160), (420, 160)])
def test_lake_corners_are_taken_from_the_shore(forest, x, y):
    s = only(forest, x, y)
    assert s.rejected is None
    assert not (420 < s.stand_xy[0] < 560 and 40 < s.stand_xy[1] < 160)


def test_running_speed_areas_give_no_site(forest):
    for x, y in [(50, 220), (250, 380), (80, 20), (220, 180)]:
        assert near(forest, x, y) == []


def test_t_junction():
    s = only(sites_of(bois_t(), standard="ISOM2017_2"), 100, 200)
    assert (s.kind, s.obviousness, s.rejected) == ("jonction", 1, None)


def _with_paths(*coords):
    pkg = bois()
    for c in coords:
        add_object(pkg, 505000, "L", "Chemin", c)
    return sites_of(pkg)


def test_path_drawn_a_little_short_still_joins():
    sites = _with_paths([[200, 60], [200, 198]])
    assert [s.kind for s in near(sites, 200, 200, dist=3)] == ["jonction"]


def test_bend_and_dead_end():
    sites = _with_paths([[300, 100], [360, 100], [360, 160]])
    assert only(sites, 300, 100).kind == "jonction"
    bend = only(sites, 360, 100)
    assert (bend.kind, bend.obviousness) == ("coude", 2)
    end = only(sites, 360, 160)
    assert (end.kind, end.label_fr, end.obviousness) == ("extremite", "extrémité de chemin", 2)


def test_path_crossing_a_stream():
    pkg = add_object(bois(), 305000, "L", "Petit cours d'eau", [[360, 170], [360, 230]])
    s = only(sites_of(pkg), 360, 200)
    assert (s.kind, s.label_fr, s.obviousness) == ("croisement", "chemin × petit cours d'eau franchissable", 2)


def test_two_pieces_end_to_end_are_not_a_junction():
    sites = _with_paths([[330, 100], [360, 100]], [[360, 100], [410, 100]])
    assert near(sites, 360, 100, dist=2) == []
    assert only(sites, 330, 100).kind == "extremite"


def test_bend_drawn_with_several_points_is_one_site():
    sites = _with_paths([[330, 20], [378, 20], [380, 21], [381, 23], [381, 120]],
                        [[320, 230], [350, 230], [376, 245]])   # 30° : pas un coude
    assert len([s for s in sites if s.kind == "coude"]) == 1


@pytest.mark.parametrize("size, kind", [(9, "petite_surface"), (12, None)])
def test_small_surface_in_town(size, kind):
    ring = [[50, 20], [50 + size, 20], [50 + size, 25], [50, 25], [50, 20]]
    sites = sites_of(add_object(village(), 206000, "A", "Rocher", [ring]))
    assert (kind == "petite_surface") is any(
        s.kind == "petite_surface" and 50 < s.xy[0] < 50 + size for s in sites
    )


def test_sites_do_not_depend_on_object_order():
    package = village()
    mirrored = {**package, "objects": package["objects"][::-1]}
    assert {(s.xy, s.kind, s.rejected) for s in sites_of(package)} == {
        (s.xy, s.kind, s.rejected) for s in sites_of(mirrored)}


def test_the_corner_of_a_tiny_clearing_is_not_a_control():
    """Sous 15 m × 15 m, un coin ne se lit plus sur la carte."""
    pkg = bois()
    add_object(pkg, 401000, "A", "Terrain découvert", [[[300, 20], [312, 20], [312, 32], [300, 32], [300, 20]]])
    add_object(pkg, 401000, "A", "Terrain découvert", [[[340, 20], [380, 20], [380, 60], [340, 60], [340, 20]]])
    sites = sites_of(pkg)
    assert not [s for s in near(sites, 306, 26, 12) if s.kind == "coin"]
    assert len([s for s in near(sites, 360, 40, 30) if s.kind == "coin"]) == 4


# --- Postes que le traceur a trouvés oubliés, 28 décembre 2026 ---

def _labels(pkg, x, y, dist=1.0):
    return sorted((s.kind, s.label_fr) for s in near(sites_of(pkg), x, y, dist))


def _with_ticks(pkg, xy, bearing):
    add_object(pkg, 101001, "P", "Tiret de pente", list(xy))["objects"][-1]["a"] = bearing
    return pkg


def test_reentrant_with_its_tick():
    pkg = add_object(bois(), 101000, "L", "Courbe de niveau", [[310, 310], [350, 370], [390, 310]])
    assert not [s for s in sites_of(pkg) if s.kind == "rentrant"]
    [site] = [s for s in sites_of(_with_ticks(pkg, (350, 368), 180.0)) if s.kind == "rentrant"]
    assert math.dist(site.xy, (350, 370)) < 3
    assert (site.family, site.label_fr, site.obviousness, site.rejected) == ("relief", "rentrant", 4, None)
    assert site.id.startswith("101001:") and site.is_landform


def test_a_package_without_tick_directions_gives_no_reentrant():
    pkg = add_object(bois(), 101000, "L", "Courbe de niveau", [[310, 310], [350, 370], [390, 310]])
    add_object(pkg, 101001, "P", "Tiret de pente", [350, 368])
    assert not [s for s in sites_of(pkg) if s.kind == "rentrant"]


def test_hill_and_depression_drawn_by_a_contour():
    def square(x):
        return [[x, 330], [x + 30, 330], [x + 30, 360], [x, 360], [x, 330]]

    pkg = add_object(bois(), 101000, "L", "Courbe de niveau", square(320))
    add_object(pkg, 101000, "L", "Courbe de niveau", square(530))
    _with_ticks(pkg, (531, 345), 90.0)
    assert _labels(pkg, 335, 345) == [("ponctuel", "colline")]
    assert _labels(pkg, 545, 345) == [("ponctuel", "dépression")]


def test_the_smallest_hill_is_not_a_slope_tick():
    pkg = add_object(bois(), 101002, "P", "Contour, hill minimum", [350, 350])
    add_object(pkg, 103003, "P", "Form line, depression minimum", [540, 220])
    assert _labels(pkg, 350, 350) == [("ponctuel", "petite colline")]
    assert _labels(pkg, 540, 220) == [("ponctuel", "petite dépression")]


@pytest.mark.parametrize("sym_num, label", [
    (108000, "coude de petite ravine"), (104000, "coude de talus"), (202000, "coude de falaise franchissable"),
    (410002, "coude de bande de végétation dense, largeur minimale"),
])
def test_bends_of_ditches_banks_cliffs_and_hedges(sym_num, label):
    pkg = add_object(bois(), sym_num, "L", "", [[320, 330], [360, 330], [360, 370]])
    assert _labels(pkg, 360, 330) == [("coude", label)]
    assert [kind for kind, _ in _labels(pkg, 320, 330)] == ["extremite"] == [kind for kind, _ in _labels(pkg, 360, 370)]


def _cliff(length, side, sym_num=201001):
    pkg = add_object(bois(), sym_num, "L", "Falaise", [[330, 350], [330 + length, 350]], width_mm=0.5)
    pkg["symbols"][-1]["tag_side"] = side
    return pkg


@pytest.mark.parametrize("side, y", [(1, 354.5), (-1, 345.5)])
def test_foot_of_a_short_cliff_is_on_the_low_side(side, y):
    """« Pied de falaise ? » : 2,5 m de demi-trait, puis 2 m vers le bas ; le coureur ne se tient jamais au-dessus."""
    site = only(sites_of(_cliff(20, side)), 340, y)
    assert (site.kind, site.label_fr, site.rejected) == ("pied", "pied de falaise infranchissable", None)
    assert (site.stand_xy[1] - 350) * side > 0


def test_no_foot_when_the_cliff_is_long_or_its_low_side_unknown():
    for pkg in (_cliff(40, 1), _cliff(20, None)):
        kinds = [s.kind for s in near(sites_of(pkg), 350, 350, 30)]
        assert "pied" not in kinds and kinds.count("extremite") == 2


def test_a_very_short_cliff_is_one_control():
    assert [s.kind for s in near(sites_of(_cliff(10, 1)), 335, 350, 12)] == ["pied"]


def test_tags_drawn_one_by_one_are_not_banks_and_tell_the_low_side():
    pkg = add_object(bois(), 104001, "L", "Talus, ligne", [[330, 350], [350, 350]])
    for x in (335, 345):
        add_object(pkg, 104004, "L", "Talus, barbe", [[x, 350], [x, 344]])
    assert _labels(pkg, 340, 350, 14) == [
        ("extremite", "extrémité de talus"), ("extremite", "extrémité de talus"), ("pied", "pied de talus")]
    assert only([s for s in sites_of(pkg) if s.kind == "pied"], 340, 348).stand_xy[1] < 350


def test_small_clearing_is_a_control_of_its_own():
    def square(x, side):
        return [[[x, 20], [x + side, 20], [x + side, 20 + side], [x, 20 + side], [x, 20]]]

    pkg = add_object(bois(), 403000, "A", "Découvert encombré", square(340, 18))
    assert ("petite_surface", "petite clairière") in _labels(pkg, 349, 29, 5)
    assert not [s for s in near(sites_of(add_object(bois(), 403000, "A", "Découvert", square(340, 10))), 345, 25, 9)]
    # Deux morceaux qui se touchent font une grande clairière.
    add_object(pkg, 401000, "A", "Terrain découvert", square(358, 40))
    assert not [s for s in sites_of(pkg) if s.label_fr == "petite clairière"]
