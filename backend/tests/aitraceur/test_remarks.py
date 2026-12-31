"""Remarques de « Vérifier mon circuit » : à regarder sur place, sans changer le verdict (phase 7)."""

import re
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
from shapely.geometry import Point

from aitraceur.courses.check import check_course
from aitraceur.courses.model import CourseBrief
from aitraceur.courses.remarks import (
    BOTH_WAYS,
    CROSSING,
    MEETING,
    SHORTCUT,
    THROUGH,
    UNREAD,
    WAITING,
    Surroundings,
    _both_ways,
    _meetings,
    _through,
    course_remarks,
)
from aitraceur.levels.ffco import Color, level_spec, load_levels
from aitraceur.levels.formats import Format
from aitraceur.routes.context import build_context
from aitraceur.sites.extract import extract_sites
from aitraceur.terrain.rasterize import fill_polygons
from aitraceur.terrain.reach import compute_reachability
from tests.aitraceur.fixtures.maps import bois, place, village
from tests.aitraceur.fixtures.world import world_of
from tests.aitraceur.test_features import TOWN_MAP
from tests.aitraceur.test_layers import add_object

LEVELS = load_levels()


def check(pkg, start, controls, finish, *, decisions=None, fmt=Format.MD, color=Color.ORANGE):
    w = world_of(pkg)
    ctx = build_context(w.pkg, w.reading, w.terrain, extract_sites(w.pkg, w.reading, w.terrain, compute_reachability(w.terrain)))
    around = Surroundings.of(w.pkg, w.reading, w.terrain, decisions)
    return check_course(
        ctx, w.lines, level_spec(color, fmt), CourseBrief(color, fmt, distance_km=(0.5, 5.0)), LEVELS,
        start_xy=start, finish_xy=finish, controls=controls, around=around,
    )


def rules(found):
    return [r.rule for r in found.remarks]


def _walled(half_height):
    """Zone interdite en travers de la ligne droite, plus ou moins haute."""
    box = [[290, 200 - half_height], [310, 200 - half_height], [310, 200 + half_height], [290, 200 + half_height], [290, 200 - half_height]]
    return add_object(bois(), 520000, "A", "Zone interdite d'accès", [box])


def test_a_leg_that_tempts_through_a_forbidden_area():
    """« Éviter les parcours entre postes qui encourageraient les compétiteurs à franchir des zones interdites »."""
    high = check(_walled(150), (100, 200), [(250, 200), (350, 200)], (500, 200))
    (one,) = [r for r in high.remarks if r.rule == SHORTCUT]
    assert one.stops == (1, 2) and "1 → 2" in one.detail_fr and one.source_fr.startswith("Traçage – Principes, p. 8")
    low = check(_walled(8), (100, 200), [(250, 200), (350, 200)], (500, 200))
    assert SHORTCUT not in rules(low)                       # le détour ne coûte presque rien


def test_a_house_is_not_a_shortcut():
    """On ne traverse pas un bâtiment : seul ce qui est interdit, et non infranchissable, tente le coureur."""
    pkg = add_object(bois(), 521000, "A", "Bâtiment", [[[290, 50], [310, 50], [310, 350], [290, 350], [290, 50]]])
    assert SHORTCUT not in rules(check(pkg, (100, 200), [(250, 200), (350, 200)], (500, 200)))


def test_roads_and_crops_are_listed_once():
    pkg = add_object(bois(), 502000, "L", "Route large", [[300, 0], [300, 400]])
    add_object(pkg, 412000, "A", "Culture", [[[380, 0], [420, 0], [420, 400], [380, 400], [380, 0]]])
    found = check(pkg, (100, 250), [(250, 250), (350, 250), (250, 330)], (500, 330))
    road, crop = [r for r in found.remarks if r.rule == CROSSING]
    assert "route large en allant aux postes 2 et 3, et à l'arrivée" in road.detail_fr and "p. 4" in road.source_fr
    assert "culture en allant à l'arrivée" in crop.detail_fr
    settled = check(pkg, (100, 250), [(250, 250), (350, 250), (250, 330)], (500, 330), decisions={"saisonnier": "libre"})
    assert len([r for r in settled.remarks if r.rule == CROSSING]) == 1     # le traceur a tranché pour la culture


def test_a_railway_tempts_until_it_is_settled():
    pkg = add_object(bois(), 509000, "L", "Voie ferrée", [[300, 0], [300, 340]])
    ends = (100, 100), [(270, 100), (330, 100)], (500, 100)
    (one,) = [r for r in check(pkg, *ends).remarks if r.rule == SHORTCUT]   # fermée tant que rien n'est dit
    assert "voie ferrée" in one.detail_fr


def _legs(*tracks):
    return [SimpleNamespace(route_xy=tuple(map(tuple, t))) for t in tracks]


def test_the_same_passage_in_both_directions():
    there, away, back = [(0, 0), (300, 0)], [(300, 0), (300, 200)], [(300, 5), (0, 5)]
    (one,) = _both_ways(_legs(there, away, back, away), "RTS")
    assert one.rule == BOTH_WAYS and one.stops == (0, 1, 2, 3) and "sur 300 m" in one.detail_fr
    assert not _both_ways(_legs(there, away, there, away), "RTS")           # même sens
    assert not _both_ways(_legs(there, back), "RTS")                        # jambes qui se suivent : autre règle
    assert not _both_ways(_legs(there, away, [(300, 40), (0, 40)], away), "RTS")
    short = [[(0, 0), (60, 0)], away, [(60, 0), (0, 0)], away]
    assert not _both_ways(_legs(*short), "RTS")                             # un bout de rue


def _town(*buildings):
    w = world_of(place(*buildings), "ISSPROM2019")
    return build_context(w.pkg, w.reading, w.terrain, [])


ALONE = [(5, 5), (6, 5)]                 # une jambe sans rapport, pour séparer les deux autres
CORRIDOR = (40, 20, 80, 50), (0, 56, 120, 80), (86, 0, 120, 56)     # deux couloirs de 6 m, qui tournent autour d'un bâtiment


def test_two_runners_who_cannot_see_each_other_at_a_corner():
    """Orange long de Sées, 14 → 15 et 17 → 18 (traceur, 30 décembre 2026)."""
    ctx, around = _town(*CORRIDOR), [(45, 53), (83, 53), (83, 8)]
    (one,) = _meetings(_legs(around, ALONE, around[::-1]), ctx, "Guide")
    assert one.rule == MEETING and one.stops == (0, 1, 2, 3)
    assert "Départ → 1, puis 2 → arrivée" in one.detail_fr and "cache" in one.detail_fr and re.search(r"environ [56] m", one.detail_fr)
    assert not _meetings(_legs(around, ALONE, around), ctx, "Guide")                      # même sens
    assert not _meetings(_legs(around, around[::-1]), ctx, "Guide")                       # jambes qui se suivent : autre règle
    assert not _meetings(_legs(around, ALONE, around[::-1]), ctx, "Guide", {(0, 1, 2, 3)})   # déjà dit
    assert not _meetings([_legs(around)[0], None, None], ctx, "Guide")


def test_face_to_face_in_a_narrow_street():
    ctx, there = _town(*CORRIDOR), [(42, 53), (79, 53)]
    (one,) = _meetings(_legs(there, ALONE, there[::-1]), ctx, "Guide")
    assert "de face sur" in one.detail_fr
    assert not _meetings(_legs(there, ALONE, [(60, 53), (42, 53)]), ctx, "Guide")         # trop court


def test_no_meeting_in_the_open_nor_in_a_forest():
    wide, corner = _town((40, 20, 60, 40)), [(20, 45), (65, 45), (65, 10)]
    assert not _meetings(_legs(corner, ALONE, corner[::-1]), wide, "Guide")               # on a la place de s'écarter
    town = _town(*CORRIDOR)
    around = [(45, 53), (83, 53), (83, 8)]
    assert not _meetings(_legs(around, ALONE, around[::-1]), replace(town, sprint=False), "Guide")


def test_a_control_near_a_symbol_the_application_could_not_read():
    w = world_of(bois())
    around = replace(Surroundings.of(w.pkg, w.reading, w.terrain), unread=(("Machin", Point(150, 260)),))
    sites = [SimpleNamespace(xy=p, stand_xy=p) for p in ((100, 100), (150, 250), (300, 250), (500, 100))]
    ctx = build_context(w.pkg, w.reading, w.terrain, [])
    (one,) = course_remarks(sites, [None] * 3, ctx, w.lines, around, LEVELS)
    assert one.rule == UNREAD and one.stops == (1,) and "« Machin »" in one.detail_fr


def test_a_control_that_could_be_punched_through_a_wall():
    """« Do not use control sites, where “punching” through an impassable object is possible » (IOF, sprint, p. 16)."""
    w = world_of(place((0, 0, 1, 1), width=160, height=80, walls=(((0, 40), (130, 40)),)), TOWN_MAP)
    ctx = build_context(w.pkg, w.reading, w.terrain, [])
    stands = (150, 10), (60, 39.1), (60, 10), (90, 40.9), (150, 70)          # deux postes sont au pied du mur
    sites = [SimpleNamespace(xy=(x, 40) if abs(y - 40) < 1 else (x, y), stand_xy=(x, y)) for x, y in stands]
    (one,) = _through(sites, ctx, "Guide")
    assert one.rule == THROUGH and one.stops == (1, 3) and one.detail_fr.startswith("Postes 1 et 3 contre un mur")
    assert not _through(sites, replace(ctx, sprint=False), "Guide")
    assert not _through([sites[0], sites[2], sites[4]], ctx, "Guide")


def test_remarks_do_not_change_the_verdict():
    with_wall = check(_walled(150), (100, 200), [(250, 200), (350, 200)], (500, 200))
    assert with_wall.remarks
    assert with_wall.ok == (not with_wall.violations and all(leg.ok for leg in with_wall.legs))


def test_every_cited_remark_has_its_page():
    assert set(LEVELS.remark_sources) == {SHORTCUT, CROSSING, BOTH_WAYS, MEETING, THROUGH, WAITING, "cheminement"}
    assert all(key in LEVELS.citations for key in LEVELS.remark_sources.values())


def test_only_closed_ground_is_opened_in_town():
    w = world_of(village())
    around = Surroundings.of(w.pkg, w.reading, w.terrain)
    assert around.closed_cells.shape == w.grid.shape and not np.any(around.closed_cells & w.terrain.passable)
    assert around.closed_cells.any() and not np.any(around.closed_cells & fill_polygons(w.grid, w.terrain.building_geom))
    assert around.unread == ()
