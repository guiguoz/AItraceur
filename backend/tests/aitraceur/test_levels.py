"""Modèle des niveaux (étape 4.2) et emplacements admis (étape 4.4)."""

import pytest

from aitraceur.levels.ffco import (
    ORDER,
    Color,
    check_value,
    course_rules,
    level_spec,
    load_levels,
    max_color_for_age,
    param_key,
    winner_time,
)
from aitraceur.levels.formats import Format
from aitraceur.levels.sites_filter import site_verdict
from aitraceur.mapmodel.package import load_map_package
from aitraceur.sites.extract import extract_sites
from aitraceur.sites.lines import LineIndex
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.layers import build_terrain
from aitraceur.terrain.reach import compute_reachability
from tests.aitraceur.fixtures.maps import bois, village
from tests.aitraceur.test_layers import add_object
from tests.aitraceur.test_sites import only

VERT, BLEU, JAUNE, ORANGE, VIOLET, NOIR = ORDER
SPRINT, MD, LD = Format.SPRINT, Format.MD, Format.LD


# --- Modèle ---

def test_specs():
    assert level_spec(VERT, LD).get("max_offline_m") == 0
    assert level_spec(BLEU, SPRINT).codes == ("S1",)
    assert level_spec(ORANGE, MD).distance_km == (3, 4)
    assert level_spec(ORANGE, LD).param("attack_max_m").source_fr == "Méthode fédérale, p. 7"
    assert level_spec(JAUNE, LD).leg_length_m == (100, 1200)
    assert level_spec(JAUNE, MD).leg_length_m == (80, 700)


@pytest.mark.parametrize("color", [VERT, VIOLET, NOIR])
def test_sprint_has_three_levels(color):
    with pytest.raises(ValueError, match=r"bleu, jaune, orange \(Guide des circuits de couleur, p\. 5\)"):
        level_spec(color, SPRINT)


def test_unknown_param_is_an_error():
    with pytest.raises(KeyError, match="max_turns_leg"):
        level_spec(VERT, LD).get("max_turns_leg")


def test_order_is_increasing():
    """Rien de ce qui est permis à une couleur n'est interdit à la suivante."""
    specs = [level_spec(c, LD) for c in ORDER]
    limits = ("site_max_obviousness", "max_offline_m", "attack_max_m", "max_time_min")
    for name in limits:
        values = [float("inf") if s.get(name) is None else s.get(name) for s in specs]
        assert values == sorted(values), name


@pytest.mark.parametrize("age, color, if_acquired", [
    (8, VERT, BLEU), (10, VERT, BLEU), (11, BLEU, JAUNE), (12, BLEU, JAUNE), (14, JAUNE, ORANGE),
    (16, ORANGE, VIOLET), (17, ORANGE, VIOLET), (18, ORANGE, VIOLET), (19, NOIR, NOIR), (45, NOIR, NOIR),
])
def test_max_color_for_age(age, color, if_acquired):
    """Règles techniques de décembre 2025 ; l'édition précédente ouvrait le noir à 17 ans."""
    assert max_color_for_age(age) == color
    assert max_color_for_age(age, next_color_acquired=True) == if_acquired


def test_violet_needs_the_minimum_age():
    levels = load_levels()
    youngest = min(age for age in range(5, 25) if max_color_for_age(age, next_color_acquired=True) == VIOLET)
    assert youngest == 15
    assert levels.age_limit(15).max_winner_time_min == 80 and levels.age_limit(18).max_winner_time_min == 120


# --- Réponses du traceur ---

@pytest.mark.parametrize("fmt, age, minutes, color", [
    # Règlement des compétitions 2027, p. 33 et 34
    ("sprint", 14, (12, 15), "jaune"), ("sprint", 45, (12, 15), "orange"),
    ("md", 21, (35, 35), "noir"), ("md", 18, (30, 30), "noir"), ("md", 16, (25, 25), "violet"), ("md", 70, (35, 35), "violet"),
    ("ld", 21, (80, 80), "noir"), ("ld", 35, (70, 70), "noir"), ("ld", 45, (65, 65), "noir"), ("ld", 55, (55, 55), "noir"),
    ("ld", 16, (50, 50), "violet"), ("ld", 12, (30, 30), "bleu"), ("ld", 10, (20, 20), "vert"),
])
def test_winner_time(fmt, age, minutes, color):
    found = winner_time(load_levels(), fmt, age)
    assert (found.minutes, found.color) == (minutes, color)
    assert found.citation.doc.edition == "décembre 2026"


def test_winner_time_unknown_or_too_long_for_the_young():
    levels = load_levels()
    assert winner_time(levels, "sprint", 12) is None    # pas de D/H12 au championnat de sprint
    for times in levels.winner_times.values():
        for t in times:
            limit = levels.age_limit(t.age)
            assert limit is None or t.minutes[1] <= limit.max_winner_time_min


def test_answer_replaces_a_plan_value_in_both_forest_formats():
    answer = {param_key(MD, BLEU, "site_max_dist_to_line_m"): {"value": 20, "source": "traceur, 2026-12-23"}}
    levels = load_levels(overrides=answer)
    for fmt in (MD, LD):
        param = levels.spec(BLEU, fmt).param("site_max_dist_to_line_m")
        assert (param.value, param.source_fr) == (20, "choix du traceur, 2026-12-23")
    assert levels.spec(JAUNE, MD).get("site_max_dist_to_line_m") is None


def test_leg_length_answer_is_for_one_format():
    levels = load_levels(overrides={param_key(MD, VERT, "leg_length_m"): {"value": [50, 250], "source": "traceur, 2026-12-23"}})
    assert levels.spec(VERT, MD).leg_length_m == (50, 250)
    assert levels.spec(VERT, LD).leg_length_m == (60, 400)


def test_answer_never_replaces_a_ffco_text():
    levels = load_levels(overrides={param_key(LD, ORANGE, "attack_max_m"): {"value": 300, "source": "traceur, 2026-12-23"}})
    assert levels.spec(ORANGE, LD).get("attack_max_m") == 200


@pytest.mark.parametrize("name, good, bad", [
    ("site_max_dist_to_line_m", 25, -1), ("site_max_dist_to_line_m", None, "25"), ("max_offline_m", 50, -1),
    ("catching_absent_min_share", 0.5, 50), ("leg_length_m", [60, 300], [300, 60]),
    ("speed_classes_allowed", ["V1"], ["V9"]), ("speed_classes_allowed", ["V1", "V2"], []),
    ("route_choice", "libre", "gratuit"), ("open_counts_as_handrail", False, 0), ("site_on_line", "L2", "L7"),
])
def test_check_value(name, good, bad):
    info = level_spec(VERT, LD).param(name).info
    assert check_value(info, good) is None
    assert check_value(info, bad)


# --- Emplacements admis ---

def _world(pkg_dict):
    pkg = load_map_package(pkg_dict)
    reading = read_map(pkg)
    terrain = build_terrain(pkg, reading, allow_unresolved=True)
    sites = extract_sites(pkg, reading, terrain, compute_reachability(terrain))
    return sites, LineIndex(pkg, reading, terrain.mapped_geom)


@pytest.fixture(scope="module")
def forest():
    return _world(bois())


@pytest.fixture(scope="module")
def town():
    return _world(village())


def _rules(world, xy, colors, fmt):
    """Règle qui refuse le site en `xy`, par couleur ; `None` s'il est admis."""
    sites, lines = world
    site = only(sites, *xy)
    return [site_verdict(site, level_spec(c, fmt), lines).rule for c in colors]


@pytest.mark.parametrize("xy, vert, bleu, jaune", [
    ((300, 200), None, None, None),                                      # croisement de chemins
    ((400, 250), "site_on_line", None, None),                            # coin de clairière
    ((350, 260), "site_max_obviousness", "site_max_obviousness", None),  # gros rocher
    ((150, 300), "site_max_obviousness", "site_max_obviousness", None),  # rocher
])
def test_forest_sites(forest, xy, vert, bleu, jaune):
    assert _rules(forest, xy, (VERT, BLEU, JAUNE), MD) == [vert, bleu, jaune]


def test_refusal_names_its_source(forest):
    sites, lines = forest
    verdict = site_verdict(only(sites, 150, 300), level_spec(VERT, LD), lines)
    assert not verdict.allowed
    assert verdict.detail_fr == "difficulté 4, au plus 2 en vert (Méthode fédérale, p. 4)"


def test_blue_site_too_far_from_any_line():
    """Un arbre remarquable, bien visible, à 25 m puis à 45 m du chemin."""
    pkg = bois()
    add_object(pkg, 417000, "P", "Arbre remarquable", [325, 60])
    add_object(pkg, 417000, "P", "Arbre remarquable", [345, 340])
    world = _world(pkg)
    assert _rules(world, (325, 60), (BLEU, JAUNE), LD) == [None, None]
    assert _rules(world, (345, 340), (BLEU, JAUNE), LD) == ["site_max_dist_to_line_m", None]


def test_a_reentrant_suits_violet_and_black_only():
    pkg = add_object(bois(), 101000, "L", "Courbe de niveau", [[310, 310], [350, 370], [390, 310]])
    add_object(pkg, 101001, "P", "Tiret de pente", [350, 368])["objects"][-1]["a"] = 180.0
    sites, lines = _world(pkg)
    [site] = [s for s in sites if s.kind == "rentrant"]
    verdicts = [site_verdict(site, level_spec(c, MD), lines) for c in (JAUNE, ORANGE, VIOLET, NOIR)]
    assert [v.allowed for v in verdicts] == [False, False, True, True]
    assert verdicts[1].detail_fr == "rentrant : trop fin à lire en orange (choix du plan)"


def test_small_object_beside_a_line_suits_green_and_blue():
    """Réponse du traceur du 23 décembre 2026 : admis à 5 m du chemin au plus."""
    pkg = bois()
    for x in (303, 308):
        add_object(pkg, 205000, "P", "Gros rocher", [x, 60 if x == 303 else 340])
    world = _world(pkg)
    assert _rules(world, (303, 60), (VERT, BLEU), MD) == [None, None]
    assert _rules(world, (308, 340), (VERT, BLEU), MD) == ["site_max_obviousness"] * 2
    assert _rules(world, (150, 300), (VERT,), MD) != [None]


def test_the_traceur_can_go_back_on_an_answer():
    pkg = bois()
    add_object(pkg, 205000, "P", "Gros rocher", [303, 60])
    sites, lines = _world(pkg)
    answer = {param_key(MD, VERT, "site_beside_line_m"): {"value": None, "source": "traceur, 2026-12-24"}}
    spec = load_levels(overrides=answer).spec(VERT, MD)
    assert site_verdict(only(sites, 303, 60), spec, lines).rule == "site_max_obviousness"


@pytest.mark.parametrize("xy", [(130, 90), (40, 30)])   # coin sud de B2, fontaine
def test_sprint_never_refuses_a_hard_element(town, xy):
    assert _rules(town, xy, (BLEU, JAUNE, ORANGE), SPRINT) == [None, None, None]


def test_sprint_refuses_look_alikes():
    pkg = village()
    for x in range(115, 165, 10):
        add_object(pkg, 417000, "P", "Arbre remarquable", [x, 8])
    world = _world(pkg)
    for x in range(115, 165, 10):
        assert _rules(world, (x, 8), (BLEU, JAUNE, ORANGE), SPRINT) == [
            "site_max_similar_nearby", "site_max_similar_nearby", None,
        ]


def test_corners_of_one_house_are_not_look_alikes():
    """Une petite maison isolée a quatre coins à moins de 30 m : la définition dit lequel."""
    pkg = village()
    add_object(pkg, 521000, "A", "Bâtiment", [[[20, 8], [32, 8], [32, 18], [20, 18], [20, 8]]])
    world = _world(pkg)
    assert only(world[0], 20, 8).n_similar == 3
    assert _rules(world, (20, 8), (BLEU, JAUNE), SPRINT) == [None, None]


def test_long_distance_allows_what_a_real_championship_does():
    """Saint-Sever 2026 : jambes de 387 m en vert et 553 m en bleu, plusieurs croisements sur les grands circuits."""
    assert level_spec(VERT, LD).leg_length_m[1] >= 387 and level_spec(BLEU, LD).leg_length_m[1] >= 553
    long, middle = course_rules(LD), course_rules(MD)
    assert (long.max_crossings.value, middle.max_crossings.value) == (3, 1)
    assert long.min_spacing_m == middle.min_spacing_m and long.max_cluster == middle.max_cluster
