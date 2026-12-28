"""Catalogue des jambes conformes d'une carte (étape 6.3)."""

import copy
import math
import os
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import pytest
import shapely

import aitraceur
from aitraceur.courses.check import check_course
from aitraceur.courses.model import CourseBrief
from aitraceur.legs import catalog as catalog_module
from aitraceur.legs.catalog import (
    FINISH,
    FOREST,
    OFF_MAP,
    START,
    CatalogConfig,
    build_catalog,
    finish_entry,
    guided_for,
    leg_window,
    place,
    widen,
)
from aitraceur.legs.fit import leg_conformity
from aitraceur.levels.ffco import Color, level_spec, load_levels
from aitraceur.levels.formats import Format
from aitraceur.levels.sites_filter import site_verdict
from aitraceur.routes.context import PHYSICAL, build_context
from aitraceur.routes.leg import analyze_both_ways, analyze_leg
from aitraceur.sites.extract import extract_sites
from aitraceur.terrain.reach import compute_reachability
from tests.aitraceur.fixtures.maps import bois, village
from tests.aitraceur.fixtures.maps import place as square
from tests.aitraceur.fixtures.world import world_of
from tests.aitraceur.test_layers import add_object

ALONE = replace(FOREST, workers=0)


class Forest:
    """`bois()` avec un second chemin nord-sud, donc plusieurs carrefours."""

    def __init__(self, color):
        pkg = bois()
        add_object(pkg, 505000, "L", "Chemin", [[400, 0], [400, 400]])
        add_object(pkg, 505000, "L", "Chemin", [[0, 390], [600, 390]])
        w = world_of(pkg)
        self.spec = level_spec(color, Format.MD)
        self.sites = extract_sites(w.pkg, w.reading, w.terrain, compute_reachability(w.terrain))
        self.lines = w.lines
        self.ctx = build_context(w.pkg, w.reading, w.terrain, self.sites, guided=guided_for(self.spec))

    def catalog(self, config=ALONE, **options):
        return build_catalog(
            self.ctx, self.lines, self.sites, self.spec, start_xy=(300, 100), finish_xy=(300, 200),
            max_course_m=4000, config=config, **options,
        )


@pytest.fixture(scope="module")
def green():
    return Forest(Color.VERT)


@pytest.fixture(scope="module")
def yellow():
    return Forest(Color.JAUNE)


@pytest.fixture(scope="module")
def yellow_catalog(yellow):
    return yellow.catalog()


def test_green_only_uses_controls_on_paths(green):
    catalog = green.catalog()
    assert catalog.legs
    for site in catalog.sites[2:]:
        assert site_verdict(site, green.spec, green.lines).allowed
        assert green.lines.nearest(site.xy, ("L1",), 5) is not None


def test_yellow_reaches_the_boulder_before_a_path(yellow_catalog):
    boulder = next(i for i, s in enumerate(yellow_catalog.sites) if math.dist(s.xy, (350, 260)) < 3)
    arriving = [leg for (_, b), leg in yellow_catalog.legs.items() if b == boulder]
    assert arriving and any(leg.has_catching for leg in arriving)


def test_every_leg_is_judged_once_and_every_refusal_is_explained(yellow_catalog):
    assert yellow_catalog.refused
    assert yellow_catalog.examined == len(yellow_catalog.legs) + sum(yellow_catalog.refused.values())


def test_kept_legs_are_conform_and_measured_like_a_single_leg(yellow, yellow_catalog):
    guided = [k for k in yellow.ctx.cost if k != PHYSICAL]
    for (i, j), entry in list(yellow_catalog.legs.items())[::5]:
        a, b = yellow_catalog.sites[i], yellow_catalog.sites[j]
        leg = analyze_leg(a.stand_xy, b.stand_xy, yellow.ctx, guided=guided)
        assert leg_conformity(leg, a, b, yellow.spec, yellow.lines, a_is_start=i == START).ok
        assert entry.time_s == pytest.approx(leg.routes[0].time_s, rel=0.03)


def test_nobody_goes_back_to_the_start_or_through_the_finish(yellow_catalog):
    assert all(b not in (START, FINISH) and a != FINISH for a, b in yellow_catalog.legs)
    assert yellow_catalog.to_finish and all(leg.b == FINISH for leg in yellow_catalog.to_finish.values())
    assert {leg.b for leg in yellow_catalog.leaving(START)} == {b for a, b in yellow_catalog.legs if a == START}


def test_same_seed_same_catalogue(yellow, yellow_catalog):
    again = yellow.catalog()
    assert again.sites == yellow_catalog.sites
    assert again.legs == yellow_catalog.legs
    assert again.to_finish == yellow_catalog.to_finish


def test_another_seed_gives_the_same_values_to_common_legs(yellow):
    few = replace(ALONE, max_sites=10)
    first, second = yellow.catalog(few, seed=1), yellow.catalog(few, seed=2)

    def by_place(catalog):
        return {(catalog.sites[a].id, catalog.sites[b].id): leg for (a, b), leg in catalog.legs.items()}

    one, two = by_place(first), by_place(second)
    common = one.keys() & two.keys()
    assert common
    for key in common:
        assert one[key].time_s == two[key].time_s
        assert one[key].interest == two[key].interest


def test_several_processes_give_the_same_catalogue(yellow, yellow_catalog):
    shared = yellow.catalog(replace(FOREST, workers=2))
    assert shared.legs == yellow_catalog.legs
    assert shared.refused == yellow_catalog.refused


def test_required_control_is_kept_and_reported_when_unsuitable(green):
    boulder = next(s for s in green.sites if math.dist(s.xy, (350, 260)) < 3)
    catalog = green.catalog(required=[boulder])
    assert catalog.sites[2] == boulder
    assert len(catalog.warnings) == 1 and "hors niveau" in catalog.warnings[0]
    assert green.catalog().warnings == ()


def test_progress_reaches_the_end(yellow):
    seen = []
    yellow.catalog(progress=lambda done, total: seen.append((done, total)))
    assert seen[-1][0] == seen[-1][1] > 0
    assert seen == sorted(seen)


def test_sites_are_spread_over_the_map(yellow):
    catalog = yellow.catalog(CatalogConfig(max_sites=6, run_in_sites=0, workers=0))
    kept = [s.xy for s in catalog.sites[2:]]
    assert len(kept) == 6
    assert min(math.dist(p, q) for i, p in enumerate(kept) for q in kept[:i]) > 60


def test_town_catalogue():
    w = world_of(village())
    sites = extract_sites(w.pkg, w.reading, w.terrain, compute_reachability(w.terrain))
    spec = level_spec(Color.ORANGE, Format.SPRINT)
    ctx = build_context(w.pkg, w.reading, w.terrain, sites, guided=guided_for(spec))
    a, b = (s.stand_xy for s in [s for s in sites if s.rejected is None][:2])
    catalog = build_catalog(
        ctx, w.lines, sites, spec, start_xy=a, finish_xy=b, max_course_m=3000,
        config=CatalogConfig(max_sites=20, workers=0),
    )
    assert catalog.examined == len(catalog.legs) + sum(catalog.refused.values()) > 0


def test_a_fixed_window_is_never_enlarged():
    """Un mur presque aussi large que la carte : contourné par une jambe seule, trop loin pour le catalogue."""
    pkg = bois()
    add_object(pkg, 515000, "L", "Mur infranchissable", [[0, 260], [590, 260]])
    w = world_of(pkg)
    ctx = build_context(w.pkg, w.reading, w.terrain, [])
    a, b = (100, 250), (100, 270)
    assert analyze_leg(a, b, ctx).routes
    ctx.fields.n_computed = 0
    assert not analyze_both_ways(a, b, ctx, radius_m=100)[0].routes
    assert ctx.fields.n_computed == 2


def test_a_proposed_leg_is_measured_the_same_when_checked(yellow):
    """Le catalogue et « Vérifier mon circuit » trouvent les mêmes itinéraires, dans les deux sens."""
    brief = CourseBrief(Color.JAUNE, Format.MD, distance_km=(3.5, 4.0))
    catalog = yellow.catalog()
    kept = [(a, b) for a, b in catalog.legs if a != START]
    assert any(a < b for a, b in kept) and any(a > b for a, b in kept)
    for a, b in kept[::max(1, len(kept) // 25)]:
        found = check_course(
            yellow.ctx, yellow.lines, yellow.spec, brief, load_levels(), start_xy=(300, 100), finish_xy=(300, 200),
            controls=[catalog.sites[a], catalog.sites[b]],
        )
        leg = found.legs[1]
        assert leg.ok
        assert replace(leg.leg, a=a, b=b) == catalog.legs[a, b]


def test_workers_stop_with_their_parent():
    """Un processus tué net ne laisse pas ses calculs tourner derrière lui."""
    code = (
        "import multiprocessing as mp, os, sys, time\n"
        "from aitraceur.legs import catalog\n"
        "def work(queue):\n"
        "    catalog._follow_parent()\n"
        "    queue.put(os.getpid())\n"
        "    time.sleep(60)\n"
        "if __name__ == '__main__':\n"
        "    ctx = mp.get_context('spawn')\n"
        "    queue = ctx.Queue()\n"
        "    ctx.Process(target=work, args=(queue,)).start()\n"
        "    print(queue.get(), flush=True)\n"
        "    os._exit(0)\n"
    )
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "parent.py"
        script.write_text(code, encoding="utf-8")
        env = os.environ | {"PYTHONPATH": str(Path(aitraceur.__file__).parents[1])}
        # La sortie n'est rendue que lorsque le dernier processus qui la tient s'est arrêté.
        done = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True, timeout=40, check=False)
    assert done.stdout.strip().isdigit(), done.stderr


def test_leftover_fields_are_swept(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    old, recent, other = (tmp_path / name for name in ("aitraceur_catalogue_a", "aitraceur_catalogue_b", "autre"))
    for folder in (old, recent, other):
        folder.mkdir()
        (folder / "champ.npy").write_bytes(b"x")
    for folder in (old, other):
        os.utime(folder, (0, 0))
    catalog_module._sweep()
    assert not old.exists() and recent.exists() and other.exists()


def test_the_run_in_follows_a_path_when_there_is_one(yellow, yellow_catalog):
    """Des postes au bord d'un chemin sont ajoutés près de l'arrivée, et le couloir suit ce chemin."""
    few = yellow.catalog(CatalogConfig(max_sites=2, workers=0))
    near = [s for s in few.sites[2:] if 30 <= math.dist(s.xy, (300, 200)) <= 150]
    assert near and any(yellow.lines.nearest(s.xy, ("L1",), 5) for s in near)
    leg = analyze_leg((300, 390), (300, 200), yellow.ctx)
    along = max(r.on_line_m(("L1", "L2")) / r.length_m for r in leg.routes)
    assert finish_entry(2, leg, yellow.spec).line_share == pytest.approx(along)


def test_the_last_control_is_a_path_junction_only_if_nothing_else_fits():
    """« Jonction de chemins en noir ? » (traceur, 28 décembre 2026, dernier poste)."""
    template = next(s for s in Forest(Color.NOIR).sites if s.rejected is None)
    crossing, knoll = (replace(template, id=i, xy=xy, kind=k) for i, xy, k in (("a", (80.0, 0.0), "jonction"), ("b", (0.0, 90.0), "ponctuel")))

    def pick(sites, easy):
        return [s.id for s in catalog_module._run_in(sites, (0.0, 0.0), None, CatalogConfig(), easy)]

    assert pick([crossing, knoll], {"a"}) == ["b"]
    assert pick([crossing], {"a"}) == ["a"]
    assert sorted(pick([crossing, knoll], ())) == ["a", "b"]


def test_the_nearest_controls_replace_a_missing_run_in():
    sites = [replace(place(f"p{k}", "rocher", (300.0 + 40 * k, 0.0)), family="point") for k in range(6)]
    kept = catalog_module._run_in(sites, (0.0, 0.0), None, CatalogConfig())
    assert [s.id for s in kept] == ["p0", "p1", "p2"]


def test_small_areas_with_several_features_are_kept_for_a_group():
    """Un parc avec cinq éléments passe avant les coins d'un bâtiment ; deux éléments seuls ne font pas un amas."""
    def around(name, x, family, n):
        return [replace(place(f"{name}{k}", name, (x + 20.0 * (k % 3), 20.0 * (k // 3))), family=family) for k in range(n)]

    sites = [*around("coin", 0.0, "batiment", 4), *around("arbre", 1000.0, "vegetation", 5), *around("seul", 2000.0, "point", 2)]
    found = catalog_module._nests(sites, 15.0, catalog_module.TOWN)
    assert [{s.label_fr for s in nest} for nest in found] == [{"arbre"}, {"coin"}]
    assert all(math.dist(a.xy, b.xy) >= 15 for nest in found for a, b in combinations(nest, 2))
    assert catalog_module._nests(sites, 15.0, CatalogConfig()) == []         # pas en forêt


def test_expert_courses_avoid_paths_and_look_for_the_finest_area():
    """« Poste sur un chemin, bof trop facile », « zone de micro relief pas assez exploitée » (traceur, 28 décembre 2026)."""
    world, knolls = Forest(Color.VIOLET), [(80 + 22 * i, 230 + 22 * j) for i in range(5) for j in range(4)]
    template = next(s for s in world.sites if s.rejected is None)
    small = [
        replace(template, id=f"109:{k}:0", xy=xy, stand_xy=xy, kind="ponctuel", family="relief", label_fr="petite butte", obviousness=4, line_classes=())
        for k, xy in enumerate(knolls)
    ]
    sites = [*(s for s in world.sites if s.family not in ("relief", "roche")), *small]
    found = build_catalog(
        world.ctx, world.lines, sites, world.spec, start_xy=(300, 100), finish_xy=(300, 200), max_course_m=4000, config=ALONE)
    fine = [found.sites[i] for i in sorted(found.fine)]
    assert len(fine) >= 5 and all(s.family == "relief" or 40 < s.xy[0] < 210 for s in fine)
    paths = [ref.geom for ref in world.lines.lines if ref.family == "chemin" and ref.line_class == "L1"]
    near = {i for i, s in enumerate(found.sites) if i > FINISH and any(p.distance(shapely.Point(s.xy)) <= 10 for p in paths)}
    assert near == found.easy <= found.by_path
    yellow = replace(world.spec, color=Color.JAUNE)
    plain = build_catalog(
        world.ctx, world.lines, sites, yellow, start_xy=(300, 100), finish_xy=(300, 200), max_course_m=4000, config=ALONE)
    assert not plain.easy and not plain.fine


def test_expert_courses_always_have_landforms_to_choose_from():
    """Rentrants, collines et pieds de falaise sont rares : noyés parmi les buissons, ils ne sortaient presque jamais."""
    world = Forest(Color.VIOLET)
    template = next(s for s in world.sites if s.rejected is None)

    def site(k, xy, kind, label):
        return replace(template, id=f"{kind}:{k}:0", xy=xy, stand_xy=xy, kind=kind, family="relief", label_fr=label, obviousness=4, line_classes=())

    bushes = [site(k, (60.0 + 12 * (k % 30), 220.0 + 12 * (k // 30)), "ponctuel", "buisson") for k in range(300)]
    forms = [site(k, (70.0 + 25 * k, 305.0), "rentrant", "rentrant") for k in range(8)]
    config = replace(ALONE, max_sites=20, fine_sites=0, landform_sites=5)

    def n_forms(config):
        found = build_catalog(
            world.ctx, world.lines, [*bushes, *forms], world.spec, start_xy=(300, 100), finish_xy=(300, 200), max_course_m=4000,
            config=config)
        return sum(s.is_landform for s in found.sites)

    assert n_forms(replace(config, landform_sites=0)) < 5 <= n_forms(config)


def test_relief_and_rocks_choose_their_place_before_bushes():
    """À Caen, 107 emplacements sur 318 étaient des buissons, et 9 postes sur 19 du circuit proposé (28 décembre 2026)."""
    world = Forest(Color.VIOLET)
    template = next(s for s in world.sites if s.rejected is None)

    def site(k, xy, family, label):
        return replace(template, id=f"{family}:{k}:0", xy=xy, stand_xy=xy, kind="ponctuel", family=family, label_fr=label, obviousness=4, line_classes=())

    bushes = [site(k, (60.0 + 12 * (k % 30), 220.0 + 12 * (k // 30)), "vegetation", "buisson") for k in range(300)]
    knolls = [site(k, (66.0 + 45 * (k % 8), 226.0 + 40 * (k // 8)), "relief", "petite butte") for k in range(16)]
    config = replace(ALONE, max_sites=20, fine_sites=0, landform_sites=0, run_in_sites=0)

    def kept(config, places):
        found = build_catalog(
            world.ctx, world.lines, places, world.spec, start_xy=(300, 100), finish_xy=(300, 200), max_course_m=4000, config=config)
        return Counter(s.family for s in found.sites[2:])

    mixed = kept(config, [*bushes, *knolls])
    assert mixed["relief"] == 12 and mixed["vegetation"] == 8          # six places sur dix, les autres comblent les vides
    assert kept(replace(config, ground_share=0.0), [*bushes, *knolls])["relief"] < 12
    assert kept(config, bushes)["vegetation"] == 20                   # sans relief, rien ne se perd


def test_widening_gives_the_same_legs_as_a_fresh_analysis(yellow, yellow_catalog):
    whole = yellow_catalog
    gone = sorted(k for k in whole.legs if k[0] < k[1])[::3]
    small = replace(whole, legs={k: leg for k, leg in whole.legs.items() if k not in gone and k[::-1] not in gone})
    wide = widen(small, gone, yellow.ctx, yellow.lines, max_course_m=4000, config=ALONE)
    assert len(small.legs) < len(wide.legs) and wide.legs == whole.legs
    assert wide.sites == whole.sites and wide.to_finish == whole.to_finish
    assert widen(whole, gone, yellow.ctx, yellow.lines, max_course_m=4000, config=ALONE) is whole


def test_a_line_that_leaves_the_map_is_not_proposed(yellow):
    """Une carte en U : le trait d'une branche à l'autre passe dans le blanc."""
    whole = yellow.lines.mapped
    hole = shapely.box(200, 210, 380, 1000)
    lines = copy.copy(yellow.lines)
    lines.mapped = whole.difference(hole)
    found = build_catalog(
        yellow.ctx, lines, yellow.sites, yellow.spec, start_xy=(300, 100), finish_xy=(300, 200), max_course_m=4000, config=ALONE,
    )
    assert found.refused[OFF_MAP] > 0
    for a, b in found.legs:
        line = shapely.LineString([found.sites[a].xy, found.sites[b].xy])
        assert line.difference(lines.mapped).length <= ALONE.max_off_map_m


def test_a_black_leg_that_suits_yellow_is_marked():
    black = Forest(Color.NOIR)
    found = black.catalog()
    marks = {leg.easy for leg in found.legs.values()}
    assert True in marks
    easier = level_spec(Color.JAUNE, Format.MD)
    for (a, b), leg in list(found.legs.items())[:40]:
        one, two = found.sites[a], found.sites[b]
        there, _ = analyze_both_ways(one.stand_xy, two.stand_xy, black.ctx, radius_m=leg_window(black.spec, 4000, ALONE)[1])
        assert leg.easy == leg_conformity(there, one, two, easier, black.lines, a_is_start=a == START).ok


def test_no_control_beside_a_house_but_a_field_is_no_house():
    pkg = bois()
    add_object(pkg, 520000, "A", "Zone interdite d'accès", [[[380, 240], [420, 240], [420, 280], [380, 280]]])
    add_object(pkg, 520000, "A", "Zone interdite d'accès", [[[100, 100], [140, 100], [140, 140], [100, 140]]])
    add_object(pkg, 521000, "A", "Bâtiment", [[[395, 255], [405, 255], [405, 265], [395, 265]]])
    w = world_of(pkg)
    spec = level_spec(Color.JAUNE, Format.MD)
    sites = extract_sites(w.pkg, w.reading, w.terrain, compute_reachability(w.terrain))
    ctx = build_context(w.pkg, w.reading, w.terrain, sites, guided=guided_for(spec))
    house, field = shapely.box(380, 240, 420, 280), shapely.box(100, 100, 140, 140)
    assert ctx.homes.covers(house.boundary) and ctx.homes.disjoint(field)

    def near(config):
        found = build_catalog(
            ctx, w.lines, sites, spec, start_xy=(300, 100), finish_xy=(300, 200), max_course_m=4000, config=config,
        ).sites[2:]
        return [s for s in found if house.distance(shapely.Point(s.xy)) < 50]

    assert near(replace(ALONE, from_homes_m=0.0))
    assert not near(ALONE)


def test_controls_keep_away_from_the_edge_of_the_map(yellow):
    """« Mieux vaut éviter les bordures des cartes » (traceur, 28 décembre 2026)."""
    edge = yellow.lines.mapped.boundary

    def nearest(config):
        return min(edge.distance(shapely.Point(s.xy)) for s in yellow.catalog(config).sites[2:])

    assert nearest(replace(ALONE, from_edge_m=0.0)) == 40 and nearest(replace(ALONE, from_edge_m=45.0)) >= 45
    assert FOREST.from_edge_m == 20


def test_a_sprint_stays_among_the_houses():
    """« Trop de postes dans des champs » (traceur, 28 décembre 2026, Port-en-Bessin)."""
    houses = [(x, y, x + 12, y + 12) for x in range(20, 180, 30) for y in range(20, 180, 30)]
    pkg = square(*houses, width=600, height=200)
    for k in range(40):
        add_object(pkg, 417000, "P", "Arbre remarquable", [300.0 + 25 * (k % 10), 30.0 + 40 * (k // 10)])
    w = world_of(pkg, "ISSPROM2019")
    spec = level_spec(Color.ORANGE, Format.SPRINT)
    sites = extract_sites(w.pkg, w.reading, w.terrain, compute_reachability(w.terrain))
    ctx = build_context(w.pkg, w.reading, w.terrain, sites, guided=guided_for(spec))

    def built(n_sites):
        return build_catalog(
            ctx, w.lines, sites, spec, start_xy=(10, 10), finish_xy=(190, 10), max_course_m=3000,
            config=CatalogConfig(max_sites=n_sites, sectors=4, run_in_sites=0, nests=0, workers=0),
        )

    found = built(30)
    assert len(found.outside) == 3 and all(found.sites[k].xy[0] > 220 for k in found.outside)
    assert all(found.sites[k].xy[0] < 280 for k in range(2, len(found.sites)) if k not in found.outside)
