"""Les calculs rapides donnent les mêmes résultats que leurs versions lentes."""

import numpy as np
import pytest
from skimage.graph import MCP_Geometric

from aitraceur.routes import tighten, timefield
from aitraceur.routes.fastfield import fast_costs
from aitraceur.terrain.grid import Grid


def slow_costs(cost, start, res_m):
    return MCP_Geometric(cost, fully_connected=True, sampling=(res_m, res_m)).find_costs([start])[0]


def uneven_ground(seed, shape=(90, 130), high=3.0):
    rng = np.random.default_rng(seed)
    cost = rng.uniform(0.2, high, shape).astype(np.float32)
    cost[rng.random(shape) < 0.3] = np.inf          # murs au hasard : certaines cellules sont enfermées
    start = tuple(int(n) for n in rng.integers(0, shape))
    cost[start] = 0.24
    return cost, start


@pytest.mark.parametrize("seed", range(6))
def test_same_times_as_the_reference(seed):
    cost, start = uneven_ground(seed)
    np.testing.assert_allclose(fast_costs(cost, start, 1.5), slow_costs(cost, start, 1.5), rtol=1e-12)


@pytest.mark.parametrize("start", [(0, 0), (0, 39), (29, 0), (29, 39)])
def test_a_start_in_a_corner_stays_on_the_map(start):
    cost = np.full((30, 40), 0.24, np.float32)
    np.testing.assert_allclose(fast_costs(cost, start, 0.5), slow_costs(cost, start, 0.5), rtol=1e-12)


def test_slow_cells_among_fast_ones():
    """Franchir une clôture coûte mille fois plus qu'un pas : les tranches de temps doivent faire le tour."""
    cost, start = uneven_ground(7, high=200.0)
    np.testing.assert_allclose(fast_costs(cost, start, 1.0), slow_costs(cost, start, 1.0), rtol=1e-12)


def test_a_closed_room():
    cost = np.full((20, 20), np.inf, np.float32)
    cost[5, 5] = 0.24
    times = fast_costs(cost, (5, 5), 1.0)
    assert times[5, 5] == 0 and np.isinf(times).sum() == 399


def test_costs_too_uneven_use_the_other_calculation():
    cost = np.array([[1e-9, 1.0, 1.0]], np.float32)
    assert fast_costs(cost, (0, 0), 1.0) is None
    assert fast_costs(np.zeros((3, 3), np.float32), (1, 1), 1.0) is None
    grid = Grid(x0=0.0, y0=1.0, res_m=1.0, n_rows=1, n_cols=3)
    assert timefield.time_field(cost, grid, grid.center_of(0, 0)).t_s[0, 2] == pytest.approx(1.5)


def test_without_numba_the_field_is_the_same(monkeypatch):
    cost, start = uneven_ground(3)
    grid = Grid(x0=0.0, y0=90.0, res_m=1.0, n_rows=90, n_cols=130)
    fast = timefield.time_field(cost, grid, grid.center_of(*start), radius_m=40)
    monkeypatch.setattr(timefield, "fast", None)
    slow = timefield.time_field(cost, grid, grid.center_of(*start), radius_m=40)
    np.testing.assert_array_equal(fast.t_s, slow.t_s)


def test_the_same_way_back(monkeypatch):
    cost, start = uneven_ground(4)
    grid = Grid(x0=0.0, y0=90.0, res_m=1.0, n_rows=90, n_cols=130)
    field = timefield.time_field(cost, grid, grid.center_of(*start), radius_m=45)
    r0, _, c0, _ = field.window
    ends = [(int(r) + r0, int(c) + c0) for r, c in np.argwhere(np.isfinite(field.t_s))[::97]]
    assert len(ends) > 20
    quick = [timefield.trace_cells(field.t_s, cost, grid, field.window, end) for end in ends]
    monkeypatch.setattr(timefield, "fast", None)
    assert quick == [timefield.trace_cells(field.t_s, cost, grid, field.window, end) for end in ends]


@pytest.mark.parametrize("quick", [True, False])
def test_a_field_without_a_way_back_is_refused(quick, monkeypatch):
    if not quick:
        monkeypatch.setattr(timefield, "fast", None)
    grid = Grid(x0=0.0, y0=3.0, res_m=1.0, n_rows=3, n_cols=3)
    with pytest.raises(ValueError, match="incohérent"):
        timefield.trace_cells(np.full((3, 3), 5.0, np.float32), np.ones((3, 3), np.float32), grid, (0, 3, 0, 3), (1, 1))


def test_the_same_time_along_straight_lines(monkeypatch):
    """Segments quelconques, le long des lignes de la grille, en diagonale exacte, et de longueur nulle."""
    cost, _ = uneven_ground(5)
    cost[~np.isfinite(cost)] = 9.0
    grid = Grid(x0=10.0, y0=190.0, res_m=2.0, n_rows=90, n_cols=130)
    rng = np.random.default_rng(0)
    a, b = (rng.uniform((12, 12), (268, 188), (400, 2)) for _ in range(2))
    a[:100], b[:100] = np.round(a[:100] / 2) * 2, np.round(b[:100] / 2) * 2      # sur les coins des cellules
    b[100:120, 0], b[120:140, 1], b[140:150] = a[100:120, 0], a[120:140, 1], a[140:150]
    b[150:200] = a[150:200] + 40 * np.sign(150 - a[150:200])
    quick = tighten._times(a, b, cost, grid)
    monkeypatch.setattr(timefield, "fast", None)
    slow = tighten._times(a, b, cost, grid)
    np.testing.assert_allclose(quick, slow, rtol=1e-6, atol=1e-6)


def test_a_wall_still_stops_a_straight_line():
    cost = np.full((10, 10), 0.24, np.float32)
    cost[:, 5] = np.inf
    grid = Grid(x0=0.0, y0=10.0, res_m=1.0, n_rows=10, n_cols=10)
    times = tighten.leg_times(np.array([[1.5, 5.5], [4.5, 5.5], [8.5, 5.5]]), cost, grid)
    assert times[0] == pytest.approx(0.72) and np.isinf(times[1])


def test_the_same_tightened_route(monkeypatch):
    cost, start = uneven_ground(9, shape=(140, 160), high=0.6)
    grid = Grid(x0=0.0, y0=140.0, res_m=1.0, n_rows=140, n_cols=160)
    field = timefield.time_field(cost, grid, grid.center_of(*start))
    ends = [grid.center_of(int(r), int(c)) for r, c in np.argwhere(np.isfinite(field.t_s))[::401]]
    routes = [r for r in (field.route_to(end, cost) for end in ends) if r is not None and len(r.xy) > 20]
    assert len(routes) > 20
    quick = [tighten.tighten(route, cost, grid) for route in routes]
    monkeypatch.setattr(timefield, "fast", None)
    for one, two in zip(quick, (tighten.tighten(route, cost, grid) for route in routes), strict=True):
        np.testing.assert_allclose(one.xy, two.xy)
        assert one.time_s == pytest.approx(two.time_s, rel=1e-9)
