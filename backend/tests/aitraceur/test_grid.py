"""Tests de la grille et du choix de résolution (étape 3.1)."""

import pytest

from aitraceur.terrain.config import TerrainConfig
from aitraceur.terrain.grid import Grid, choose_grid

SMALL = (0.0, 0.0, 200.0, 150.0)


@pytest.mark.parametrize("standard, scale, expected", [
    ("ISSPROM2019", 4000, (0.5, "prudente", 1.6)),
    ("ISSOM2007", 4000, (0.5, "prudente", 1.6)),
    ("ISSPROM2019", 3000, (0.375, "prudente", 1.2)),
    ("ISOM2017_2", 10000, (2.0, "centre", 2.0)),
    ("ISOM2017_2", 15000, (3.0, "centre", 3.0)),
    ("ISOM2000", 7500, (2.0, "centre", 2.0)),
])
def test_choose_grid(standard, scale, expected):
    choice = choose_grid(standard, scale, SMALL)
    assert (choice.res_m, choice.policy, choice.min_passage_m) == expected
    assert not choice.degraded


def test_too_large_map_is_degraded_and_says_so():
    choice = choose_grid("ISSPROM2019", 4000, (0, 0, 500, 500), TerrainConfig(max_cells=250_000))
    assert choice.degraded
    assert choice.res_m == 1.0
    assert "3,2 m" in choice.reason
    grid = Grid.covering((0, 0, 500, 500), choice.res_m)
    assert grid.n_rows * grid.n_cols <= 250_000


def test_invalid_scale_is_refused():
    with pytest.raises(ValueError, match="Échelle"):
        choose_grid("ISSPROM2019", 0, SMALL)


def test_cell_round_trip():
    grid = Grid.covering((10.0, 20.0, 40.0, 50.0), 0.5)
    for x, y in [(10.1, 49.9), (25.3, 33.7), (39.9, 20.1)]:
        cx, cy = grid.center_of(*grid.cell_of(x, y))
        assert abs(cx - x) <= 0.25 and abs(cy - y) <= 0.25


def test_row_zero_is_north():
    grid = Grid.covering((0.0, 0.0, 10.0, 10.0), 1.0)
    assert grid.cell_of(0.5, 9.5) == (0, 0)
    assert grid.shape == (10, 10)


def test_cell_outside_grid_is_none():
    grid = Grid.covering((0.0, 0.0, 10.0, 10.0), 1.0)
    assert grid.cell_of(-0.1, 5.0) is None
    assert grid.cell_of(5.0, 10.1) is None
