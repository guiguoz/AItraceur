"""Tests de l'atteignabilité (étape 3.5)."""

import pytest

from aitraceur.terrain.reach import (
    compute_reachability,
    inaccessible_geom,
    is_reachable,
)
from tests.aitraceur.fixtures.maps import _make_package, _make_sym, _rect, village
from tests.aitraceur.test_layers import terrain_of


def _reach(pkg_dict, start=None, standard=None):
    terrain = terrain_of(pkg_dict, standard=standard)
    reach = compute_reachability(terrain, start)

    def in_main(x, y):
        return reach.labels[terrain.grid.cell_of(x, y)] == reach.main_label

    return reach, in_main


def test_village():
    reach, in_main = _reach(village())
    assert in_main(100, 75) and in_main(45, 30) and in_main(125, 48)
    assert not in_main(160, 30)       # enclos
    assert reach.n_components == len(reach.area_m2) >= 2


def test_walled_park_is_cut_off():
    _, in_main = _reach(village(gap_m=0))
    assert in_main(100, 75)
    assert not in_main(45, 30)


def test_gap_in_a_wall_is_not_narrowed():
    _, in_main = _reach(village(gap_m=1.0))
    assert in_main(45, 30)


def test_start_decides_the_main_area():
    reach, in_main = _reach(village(), start=(160, 30))
    assert in_main(150, 20) and not in_main(100, 75)
    assert reach.area_m2[reach.main_label] < 1200


def test_start_against_a_wall_uses_the_nearest_open_cell():
    _, in_main = _reach(village(), start=(150, 91))   # dans B2, à 1 m de la rue
    assert in_main(100, 75)


def test_start_deep_in_a_private_area_is_refused():
    with pytest.raises(ValueError, match="Départ en zone non franchissable"):
        _reach(village(), start=(20, 120))


def cour(alley_m):
    """Cour de 20 m × 20 m fermée par des bâtiments, avec une seule ruelle au sud."""
    half = alley_m / 2
    buildings = [
        _rect(30, 30, 40, 70), _rect(60, 30, 70, 70), _rect(40, 60, 60, 70),
        _rect(40, 30, 50 - half, 40), _rect(50 + half, 30, 60, 40),
    ]
    objects = [{"oi": 1, "s": 401000, "k": "A", "c": [_rect(0, 0, 100, 100)]}]
    objects += [{"oi": 2 + k, "s": 521000, "k": "A", "c": [b]} for k, b in enumerate(buildings)]
    return _make_package(
        standard="ISSPROM2019", scale=4000, objects=objects,
        symbols=[
            _make_sym(401000, "A", "Terrain découvert"),
            _make_sym(521000, "A", "Bâtiment", len(buildings)),
        ],
    )


def test_narrow_alley_is_reported():
    reach, in_main = _reach(cour(1.0), standard="ISSPROM2019")
    assert not in_main(50, 50)
    assert len(reach.narrow_access) == 1
    x, y = reach.narrow_access[0]
    assert 40 < x < 60 and 40 < y < 60


def test_wide_enough_alley_is_open():
    reach, in_main = _reach(cour(2.0), standard="ISSPROM2019")
    assert in_main(50, 50)
    assert reach.narrow_access == ()


def test_really_closed_yard_is_not_reported_as_narrow():
    reach, in_main = _reach(cour(0.0), standard="ISSPROM2019")
    assert not in_main(50, 50)
    assert reach.narrow_access == ()


def test_is_reachable():
    terrain = terrain_of(village())
    reach = compute_reachability(terrain)
    assert is_reachable(terrain, reach, (100, 75), 2.0)          # dans la rue
    assert not is_reachable(terrain, reach, (160, 30), 2.0)      # dans l'enclos
    # Près de la clôture, mais du mauvais côté : la rue toute proche ne compte pas.
    assert not is_reachable(terrain, reach, (142, 30), 5.0)
    # Dans le bâtiment B2, à 1 m de la rue : le coureur s'arrête devant.
    assert is_reachable(terrain, reach, (150, 91), 2.0)
    assert not is_reachable(terrain, reach, (150, 91), 0.5)
    assert not is_reachable(terrain, reach, (5000, 5000), 2.0)   # hors de la carte


def test_both_banks_of_a_canal_can_hold_a_course():
    """Dôme : un canal sans pont coupe la carte en deux ; les deux côtés servent tant que le départ n'est pas connu."""
    def town(east):
        return _make_package(
            standard="ISSPROM2019", scale=4000,
            symbols=[_make_sym(501000, "A", "Zone pavée"), _make_sym(301000, "A", "Eau infranchissable")],
            objects=[
                {"oi": 1, "s": 501000, "k": "A", "c": [_rect(0, 0, 220 + east, 200)]},
                {"oi": 2, "s": 301000, "k": "A", "c": [_rect(200, 0, 220, 200)]},
            ],
        )

    def both(east, start=None):
        terrain = terrain_of(town(east), standard="ISSPROM2019")
        reach = compute_reachability(terrain, start)
        return [is_reachable(terrain, reach, xy, 2.0) for xy in ((100, 100), (220 + east / 2, 100))], inaccessible_geom(terrain, reach).area

    assert both(150)[0] == [True, True] and both(150)[1] == 0
    assert both(60)[0] == [True, False]                       # 1,2 ha : trop petit pour un circuit
    shown, closed = both(150, start=(100, 100))
    assert shown == [True, False] and closed == pytest.approx(150 * 200, rel=0.05)
