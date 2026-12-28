"""Mesures d'un itinéraire et d'une jambe (étape 5.4), contexte et champs gardés (étape 5.5)."""

import math
from dataclasses import replace

import numpy as np
import pytest

from aitraceur.legs.catalog import _path_ends_near
from aitraceur.routes.context import PHYSICAL, FieldStore, build_context, radius_for
from aitraceur.routes.leg import across_basin, analyze_both_ways, analyze_leg
from aitraceur.sites.extract import extract_sites
from aitraceur.terrain.reach import compute_reachability
from tests.aitraceur.fixtures.maps import _rect, bois, croix, place, village
from tests.aitraceur.fixtures.world import world_of
from tests.aitraceur.test_layers import add_object

FOREST_MAP, TOWN_MAP = "ISOM2017_2", "ISSPROM2019"
GUIDED = {"L1": True, "L1L2L3": True}


def context_of(pkg, standard=None, **kwargs):
    w = world_of(pkg, standard)
    sites = extract_sites(w.pkg, w.reading, w.terrain, compute_reachability(w.terrain))
    guided = GUIDED if w.grid.res_m >= 2 else None
    return build_context(w.pkg, w.reading, w.terrain, sites, guided=guided, **kwargs)


def leg(ctx, a, b):
    return analyze_leg(a, b, ctx, guided=[k for k in ctx.cost if k != PHYSICAL])


@pytest.fixture(scope="module")
def cross():
    return context_of(croix(), FOREST_MAP)


@pytest.fixture(scope="module")
def forest():
    return context_of(bois())


@pytest.fixture(scope="module")
def block():
    """Bâtiment tout en longueur : on le contourne à angle franc."""
    return context_of(place((50, 10, 70, 70)), TOWN_MAP)


# --- Lignes suivies ---

def test_two_paths_and_one_turn(cross):
    facts = leg(cross, (100, 200), (300, 100))
    best = facts.routes[0]
    assert best.on_line_m({"L1"}) >= 0.95 * best.length_m
    assert all(run.length_m <= 10 for run in best.offline_runs({"L1"}, open_counts=False))
    assert (best.n_line_changes({"L1"}), best.n_turns) == (1, 1)
    assert facts.guided["L1"].time_s == pytest.approx(best.time_s, rel=0.02)
    assert facts.detour == pytest.approx(300 / math.hypot(200, 100), rel=0.05)
    assert best.exit_bearing_deg == pytest.approx(90, abs=6)
    assert best.approach_bearing_deg == pytest.approx(180, abs=6)


def test_what_is_left_to_run_after_the_path_is_measured(cross):
    """« Poste trop près du chemin » (traceur, 28 décembre 2026) : ce qui compte est où l'on quitte le chemin."""
    route = leg(cross, (100, 200), (450, 160)).routes[0]
    assert 30 <= route.left_line_m({"L1"}) <= 60                               # le poste est à 40 m du chemin
    through = leg(cross, (30, 60), (80, 60)).routes[0]
    assert through.left_line_m({"L1"}) == through.length_m                     # aucun chemin suivi


def test_a_path_may_lead_almost_to_the_control(cross):
    assert _path_ends_near(leg(cross, (100, 200), (450, 180)))
    assert not _path_ends_near(leg(cross, (100, 200), (450, 120)))             # 80 m à chercher à travers bois
    assert not _path_ends_near(leg(cross, (350, 120), (450, 120)))             # tout se court à travers bois


def test_running_along_a_wide_road_is_measured(cross):
    """Forêt de Caen, jaune : « 6-7 la route, non ». Suivre une route compte, la traverser non."""
    road = context_of(add_object(croix(), 502000, "L", "Route large", [[0, 60], [400, 60]]), FOREST_MAP)
    along, across = leg(road, (60, 60), (340, 60)).routes[0], leg(road, (200, 20), (200, 100)).routes[0]
    assert along.road_m == pytest.approx(280, rel=0.1)
    assert across.road_m <= 15
    assert leg(cross, (100, 200), (300, 100)).routes[0].road_m == 0      # un chemin n'est pas une route


def test_the_mass_between_two_routes_is_measured():
    """« La grosse masse verte […] : je passe à l'ouest ou je passe à l'est » (traceur, 28 décembre 2026)."""
    green = add_object(croix(), 410000, "A", "Végétation impénétrable", [[[60, 60], [130, 60], [130, 140], [60, 140], [60, 60]]])
    ctx = context_of(green, FOREST_MAP)
    around = leg(ctx, (20, 100), (170, 100))
    assert around.n_choices == 2 and around.around_m2 == pytest.approx(70 * 80, rel=0.1)
    assert leg(ctx, (20, 20), (170, 20)).around_m2 == 0                  # passe à côté


def test_attack_point_then_offline(cross):
    """Un point à 30 m du chemin : on y va par le carrefour, puis on quitte le chemin."""
    facts = leg(cross, (100, 200), (330, 320))
    best = facts.routes[0]
    last = best.offline_runs({"L1"}, open_counts=False)[-1]
    assert 25 <= last.length_m <= 45 and last.ends_on is None
    assert facts.attack_dist_m[2] == pytest.approx(140, abs=15)
    assert facts.guided["L1"] is None


def test_straight_through_a_crossing_is_no_change(cross):
    """Le chemin dessiné en deux morceaux, coupés au carrefour : c'est toujours le même chemin."""
    pkg = croix()
    pkg["objects"][1]["c"] = [[0, 200], [300, 200]]
    add_object(pkg, 505000, "L", "Chemin", [[300, 200], [600, 200]])
    for ctx in (cross, context_of(pkg, FOREST_MAP)):
        assert leg(ctx, (100, 200), (500, 200)).routes[0].n_line_changes({"L1"}) == 0


def test_a_crossed_line_is_not_followed(forest):
    best = leg(forest, (350, 100), (240, 300)).routes[0]
    crossing = np.hypot(*(best.sample_xy - (300, 191)).T).argmin()
    assert best.line_class[crossing] in (0, 1)       # au carrefour, l'un des deux chemins peut l'être
    assert best.on_line_m({"L1"}) < 0.6 * best.length_m


def test_open_land_can_guide(forest):
    best = leg(forest, (350, 300), (550, 300)).routes[0]
    without = best.offline_runs({"L1"}, open_counts=False)
    assert max(run.length_m for run in without) == pytest.approx(200, abs=12)
    runs = best.offline_runs({"L1"}, open_counts=True)
    assert [run.length_m for run in runs] == [pytest.approx(50, abs=8)] * 2
    assert not any(run.all_open for run in runs)


def test_line_share_looks_at_every_choice():
    """Le chemin fait un détour qui coûte à peine plus que la ligne droite en forêt : on peut le suivre."""
    pkg = bois()
    pkg["objects"] = [o for o in pkg["objects"] if o["s"] == 405000]
    add_object(pkg, 505000, "L", "Chemin", [[100, 100], [150, 190], [450, 190], [500, 100]])
    facts = leg(context_of(pkg, FOREST_MAP), (100, 100), (500, 100))
    straight, by_path = facts.routes
    assert facts.n_choices == 2 and straight.on_line_m({"L1"}) < 0.1 * straight.length_m
    assert facts.line_share({"L1"}) == pytest.approx(by_path.on_line_m({"L1"}) / by_path.length_m) and facts.line_share({"L1"}) > 0.8


# --- Ligne d'arrêt ---

def test_catching_line(cross):
    across = leg(cross, (100, 320), (270, 320))
    assert across.catching_dist_m["L1"] == pytest.approx(30, abs=5)
    along = leg(cross, (300, 100), (300, 300))
    assert along.catching_dist_m["L1"] is None


def test_a_stub_does_not_stop_a_runner():
    pkg = croix()
    pkg["objects"] = pkg["objects"][:2]
    add_object(pkg, 505000, "L", "Chemin", [[200, 300], [200, 312]])     # 12 m, à 100 m derrière
    facts = leg(context_of(pkg, FOREST_MAP), (30, 306), (100, 306))
    assert facts.catching_dist_m["L1"] is None


# --- Choix, virages, franchissements ---

def test_two_ways_around_a_block(block):
    facts = leg(block, (40, 40), (80, 40))
    assert facts.n_choices == 2 and facts.spread < 0.03
    assert all(r.n_turns >= 2 for r in facts.routes)
    assert facts.attack_dist_m[2] is not None and facts.catching_dist_m["L1"] is None


def test_unreachable_leg():
    ctx = context_of(village(gap_m=0))
    facts = leg(ctx, (100, 75), (40, 30))
    assert facts.routes == () and facts.n_choices == 0 and facts.detour is None and facts.spread is None
    assert ctx.fields.n_computed == 0     # pas de recherche sur toute la carte pour rien


def test_crossing_a_stream_is_counted():
    pkg = bois()
    add_object(pkg, 304000, "L", "Ruisseau", [[350, 210], [350, 400]])
    best = leg(context_of(pkg), (320, 300), (380, 300)).routes[0]
    assert best.crossings == {"eau": 1}
    assert best.n_collecting >= 1


# --- Poste collé à un infranchissable ---

@pytest.mark.parametrize("y, barrier", [(39, True), (30, False)])
def test_barrier_at_control(y, barrier):
    """Mur de 100 m qui part du bord : l'autre côté est à deux pas, et à plus de 20 s de course."""
    ctx = context_of(place(walls=(((0, 40), (100, 40)),)), TOWN_MAP)
    assert leg(ctx, (30, 10), (40, y)).barrier_at_control is barrier


def test_barrier_needs_a_long_way_round():
    ctx = context_of(place(walls=(((30, 40), (60, 40)),)), TOWN_MAP)
    assert leg(ctx, (30, 10), (45, 39)).barrier_at_control is False


# --- Variantes conduites ---

def test_guided_variant():
    """Deux chemins mènent au poste : le second compte comme variante, avec son retard."""
    pkg = croix()
    pkg["objects"] = pkg["objects"][:2]
    add_object(pkg, 505000, "L", "Chemin", [[100, 200], [100, 280], [400, 280], [400, 200]])
    facts = leg(context_of(pkg, FOREST_MAP), (100, 200), (400, 200))
    assert facts.guided["L1"].length_m == pytest.approx(300, rel=0.03)
    assert facts.guided_alt_ratio["L1"] == pytest.approx(460 / 300, rel=0.05)


# --- Champs gardés ---

def test_same_field_is_computed_once(cross, tmp_path):
    store = FieldStore(cross.grid, cross.cost, tmp_path)
    first = store.get(PHYSICAL, (100, 200), 300)
    assert store.get(PHYSICAL, (100.4, 199.7), 300) is first       # même cellule
    assert store.n_computed == 1
    again = FieldStore(cross.grid, cross.cost, tmp_path)
    read = again.get(PHYSICAL, (100, 200), 300)
    assert again.n_computed == 0 and read.window == first.window
    assert np.array_equal(read.t_s, first.t_s)


def test_limits_of_the_store(cross, tmp_path):
    size_mb = FieldStore(cross.grid, cross.cost).get(PHYSICAL, (300, 200), 200).t_s.nbytes / 1e6
    store = FieldStore(cross.grid, cross.cost, tmp_path, ram_mb=2.5 * size_mb, disk_mb=3.5 * size_mb)
    for x in (260, 280, 300, 320, 340):
        store.get(PHYSICAL, (x, 200), 200)
    assert len(store._ram) == 2
    assert len(list(tmp_path.rglob("*.npy"))) == 3
    assert not list(tmp_path.rglob("*.tmp"))


def test_window_grows_until_a_route_is_found():
    """Le passage est loin de la jambe : la première fenêtre ne le voit pas."""
    wall = [(300, 0), (300, 370)]
    pkg = place(width=600, height=400, walls=(wall,))
    ctx = context_of(pkg, TOWN_MAP)
    assert radius_for(10) == 200
    facts = leg(ctx, (295, 20), (302, 20))
    assert facts.routes[0].length_m == pytest.approx(700, rel=0.03)
    assert facts.barrier_at_control


def test_context_key_changes_with_the_map(tmp_path):
    a, b = (context_of(croix(), FOREST_MAP, cache_dir=tmp_path, cache_key=k) for k in "ab")
    assert a.fields.folder != b.fields.folder


def test_same_place(cross):
    facts = leg(cross, (100, 200), (100, 200))
    assert facts.routes[0].time_s == 0 and facts.detour is None
    assert replace(facts).attack_dist_m == {2: None, 3: None}


def test_both_ways_at_once(forest):
    """Chercher une fois pour les deux sens donne ce que donnent deux recherches."""
    a, b = (30, 210), (350, 260)
    for both, alone in zip(analyze_both_ways(a, b, forest, guided=GUIDED), (leg(forest, a, b), leg(forest, b, a))):
        assert (both.a_xy, both.b_xy, both.n_choices) == (alone.a_xy, alone.b_xy, alone.n_choices)
        assert [r.time_s for r in both.routes] == pytest.approx([r.time_s for r in alone.routes], rel=0.02)
        assert both.routes[0].approach_bearing_deg == pytest.approx(alone.routes[0].approach_bearing_deg, abs=15)
        assert both.attack_dist_m[3] == pytest.approx(alone.attack_dist_m[3], abs=10)


def test_only_the_ways_a_runner_would_take_are_proposed(block):
    """« Personne ne prendra le vert » (traceur, 28 décembre 2026, Dôme 4 → 5) : plus lent et plus compliqué."""
    facts = leg(block, (30, 40), (90, 40))
    one = facts.routes[0]

    def ways(*others):
        routes = (one, *(replace(one, flat_time_s=one.flat_time_s * slower, n_turns=one.n_turns + more) for slower, more in others))
        return len(replace(facts, routes=routes, n_choices=len(routes)).ways)

    assert ways((1.05, 1)) == 1 and ways((1.05, 0)) == 2 and ways((1.02, 1)) == 2
    assert len(replace(facts, routes=(one, one), n_choices=1).ways) == 1          # au-delà de l'écart de temps admis


def test_a_leg_across_a_basin_asks_which_side_to_take():
    """« Créer un choix qui traverse le bassin » (traceur, 28 décembre 2026, Port-en-Bessin)."""
    def port(basin):
        return context_of(add_object(place(width=300, height=300), 301000, "A", "Eau infranchissable", [_rect(*basin)]), TOWN_MAP)

    ends = (150, 60), (150, 240)
    around = leg(port((60, 100, 240, 200)), *ends)
    assert around.n_choices == 2 and around.around_m2 == pytest.approx(18_000, rel=0.03)
    pond = port((120, 130, 180, 170))                          # 2 400 m² : une mare, pas un bassin
    assert leg(pond, *ends).around_m2 == 0 and not across_basin(*ends, pond)
