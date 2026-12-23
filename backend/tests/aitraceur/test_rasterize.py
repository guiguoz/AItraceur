"""Tests de la rastérisation (étape 3.2) : elle ne doit ni fuir, ni boucher les ruelles."""

import numpy as np
import pytest
import shapely
from scipy import ndimage
from shapely import affinity
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box

from aitraceur.terrain.grid import Grid
from aitraceur.terrain.rasterize import block_areas, burn_lines, burn_points, fill_polygons

EIGHT = np.ones((3, 3))


def _labels(free):
    return ndimage.label(free, structure=EIGHT)[0]


def _connected(grid, free, a, b):
    labels = _labels(free)
    la, lb = labels[grid.cell_of(*a)], labels[grid.cell_of(*b)]
    assert la and lb, "point témoin dans un obstacle"
    return la == lb


def test_square_and_hole():
    grid = Grid.covering((0, 0, 30, 30), 1.0)
    square = box(10, 10, 20, 20)
    assert fill_polygons(grid, square).sum() == 100
    assert fill_polygons(grid, square.difference(box(13, 13, 17, 17))).sum() == 84


def test_island_inside_hole_of_another_polygon_is_kept():
    grid = Grid.covering((0, 0, 30, 30), 1.0)
    ring = box(5, 5, 25, 25).difference(box(10, 10, 20, 20))
    island = box(14, 14, 16, 16)
    for order in ([ring, island], [island, ring]):
        assert fill_polygons(grid, MultiPolygon(order)).sum() == 300 + 4


def test_polygon_partly_outside_the_grid():
    grid = Grid.covering((0, 0, 10, 10), 1.0)
    assert fill_polygons(grid, box(-50, -50, 5, 50)).sum() == 50
    assert fill_polygons(grid, box(20, 20, 30, 30)).sum() == 0


@pytest.mark.parametrize("angle", [0, 10, 30, 45, 60, 80])
def test_line_is_sealed(angle):
    grid = Grid.covering((0, 0, 60, 60), 1.0)
    line = affinity.rotate(LineString([(-30, 30), (90, 30)]), angle, origin=(30, 30))
    a, b = (affinity.rotate(Point(30, y), angle, origin=(30, 30)) for y in (20, 40))
    free = ~burn_lines(grid, [line], half_width_m=0.75)
    assert not _connected(grid, free, (a.x, a.y), (b.x, b.y))


@pytest.mark.parametrize("angle", range(0, 180, 15))
@pytest.mark.parametrize("turn", [30, 60, 90, 120])
def test_wall_drawn_in_two_pieces_is_sealed(angle, turn):
    """Deux objets bout à bout : le raccord oblique ne doit pas laisser passer."""
    grid = Grid.covering((0, 0, 60, 60), 1.0)
    corner = (30.3, 30.2)
    first = LineString([(-60, corner[1]), corner])
    second = affinity.rotate(LineString([corner, (150, corner[1])]), turn, origin=corner)
    lines = [affinity.rotate(piece, angle, origin=corner) for piece in (first, second)]
    free = ~burn_lines(grid, lines, half_width_m=0.75)
    side = turn / 2 + angle + 90
    a, b = (
        affinity.rotate(Point(corner[0] + d, corner[1]), side, origin=corner) for d in (12, -12)
    )
    assert not _connected(grid, free, (a.x, a.y), (b.x, b.y))


def test_closed_fence_is_sealed_at_its_first_vertex():
    grid = Grid.covering((0, 0, 40, 40), 1.0)
    fence = affinity.rotate(LineString([(10, 10), (30, 10), (30, 30), (10, 30), (10, 10)]), 33)
    assert not _connected(grid, ~burn_lines(grid, [fence], 0.75), (20, 20), (1, 1))


def test_too_thin_line_is_refused():
    grid = Grid.covering((0, 0, 60, 60), 1.0)
    with pytest.raises(ValueError, match="Trait trop fin"):
        burn_lines(grid, [LineString([(0, 0), (60, 60)])], half_width_m=0.5)


@pytest.mark.parametrize("angle", [0, 20, 45])
def test_corner_to_corner_does_not_leak_when_prudent(angle):
    grid = Grid.covering((0, 0, 60, 60), 0.5)
    contact = (30.0, 30.0)
    squares = [affinity.rotate(s, angle, origin=contact) for s in (box(5, 5, 30, 30), box(30, 30, 55, 55))]
    free = ~block_areas(grid, MultiPolygon(squares), "prudente")
    free &= fill_polygons(grid, Point(contact).buffer(12))
    a, b = (affinity.rotate(Point(p), angle, origin=contact) for p in ((24, 36), (36, 24)))
    assert not _connected(grid, free, (a.x, a.y), (b.x, b.y))


def _alley(width, angle):
    walls = [box(20, 5, 30 - width / 2, 55), box(30 + width / 2, 5, 40, 55)]
    walls = MultiPolygon([affinity.rotate(w, angle, origin=(30, 30)) for w in walls])
    ends = [affinity.rotate(Point(30, y), angle, origin=(30, 30)) for y in (8, 52)]
    corridor = affinity.rotate(box(20, 5, 40, 55), angle, origin=(30, 30))
    return walls, corridor, [(p.x, p.y) for p in ends]


@pytest.mark.parametrize("angle", [0, 15, 45, 75])
@pytest.mark.parametrize("width, res, policy", [(1.6, 0.5, "prudente"), (2.0, 2.0, "centre")])
def test_alley_stays_open(width, res, policy, angle):
    grid = Grid.covering((0, 0, 60, 60), res)
    walls, corridor, (a, b) = _alley(width, angle)
    free = ~block_areas(grid, walls, policy) & fill_polygons(grid, corridor)
    labels = _labels(free)
    # À 2 m, le centre de la ruelle peut tomber sur une cellule voisine : on regarde autour.
    near = [set(labels[tuple(slice(max(0, i - 1), i + 2) for i in grid.cell_of(*p))].flat) - {0} for p in (a, b)]
    assert near[0] & near[1]


def test_unknown_policy():
    grid = Grid.covering((0, 0, 10, 10), 1.0)
    with pytest.raises(ValueError, match="Politique"):
        block_areas(grid, Polygon(), "autre")


def test_point_always_marks_its_cell():
    grid = Grid.covering((0, 0, 10, 10), 2.0)
    mask = burn_points(grid, [Point(0.1, 0.1)], radius_m=0.5)
    assert mask.sum() == 1 and mask[grid.cell_of(0.1, 0.1)]


def test_fill_matches_point_in_polygon():
    """Référence indépendante : le test « centre dans la surface » de shapely, sur des formes
    tordues qui se recouvrent, dans les coordonnées d'une vraie projection."""
    rng = np.random.default_rng(7)
    x0, y0 = 454_681.13, 6_902_310.29
    grid = Grid.covering((x0, y0, x0 + 80, y0 + 60), 0.5)
    shapes = []
    for _ in range(25):
        cx, cy = x0 + rng.uniform(-5, 85), y0 + rng.uniform(-5, 65)
        angles = np.sort(rng.uniform(0, 2 * np.pi, 14))
        radii = rng.uniform(2, 14, 14)
        shell = Polygon([(cx + r * np.cos(a), cy + r * np.sin(a)) for a, r in zip(angles, radii)])
        shapes.append(shapely.make_valid(shell).difference(Point(cx, cy).buffer(1.7)))
    cols, rows = np.meshgrid(np.arange(grid.n_cols), np.arange(grid.n_rows))
    xs, ys = grid.x0 + (cols + 0.5) * grid.res_m, grid.y0 - (rows + 0.5) * grid.res_m
    expected = shapely.contains_xy(shapely.union_all(shapes), xs, ys)
    assert 0.2 < expected.mean() < 0.95
    assert np.array_equal(fill_polygons(grid, shapes), expected)
