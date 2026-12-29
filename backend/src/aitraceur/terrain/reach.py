"""Atteignabilité : ce que l'on peut rejoindre depuis le départ sans rien enfreindre (3.5)."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property

import numpy as np
import shapely
from scipy import ndimage

from aitraceur.terrain.config import DEFAULT_CONFIG, TerrainConfig
from aitraceur.terrain.grid import Grid
from aitraceur.terrain.layers import Terrain, cells_to_geom
from aitraceur.terrain.rasterize import iter_polygons

XY = tuple[float, float]

_EIGHT = np.ones((3, 3), dtype=bool)


@dataclass(frozen=True)
class Reachability:
    labels: np.ndarray            # int32 ; 0 = non franchissable
    main_label: int
    n_components: int
    area_m2: Mapping[int, float]
    narrow_access: tuple[XY, ...]
    """Un point de chaque zone fermée seulement par la marge de prudence : son accès dépend
    d'un passage plus étroit que ce que la grille garantit."""
    other_labels: tuple[int, ...] = ()
    """Autres grandes zones, sans lien avec la principale, où un circuit peut se tenir. Vide si le départ est connu."""

    @cached_property
    def usable(self) -> np.ndarray:
        """Cellules où un circuit peut se tenir."""
        return np.isin(self.labels, (self.main_label, *self.other_labels))


def compute_reachability(
    terrain: Terrain, start_xy: XY | None = None, config: TerrainConfig = DEFAULT_CONFIG,
) -> Reachability:
    """Zones d'un seul tenant (8-connexité). La principale est celle du départ, sinon la plus grande."""
    labels, n = ndimage.label(terrain.passable, structure=_EIGHT)
    if n == 0:
        raise ValueError("Aucun terrain franchissable sur cette carte.")
    sizes = np.bincount(labels.ravel(), minlength=n + 1)
    sizes[0] = 0
    main = int(sizes.argmax())
    if start_xy is not None:
        cell = nearest_passable(terrain.grid, terrain.passable, start_xy, config.start_search_m)
        if cell is None:
            raise ValueError("Départ en zone non franchissable.")
        main = int(labels[cell])
    cell_area = terrain.grid.cell_area_m2
    large = max(config.second_zone_share * sizes[main], config.second_zone_min_m2 / cell_area)
    others = () if start_xy is not None else tuple(int(k) for k in np.flatnonzero(sizes >= large) if k != main)
    return Reachability(
        labels=labels,
        main_label=main,
        n_components=n,
        area_m2={k: float(sizes[k] * cell_area) for k in range(1, n + 1)},
        narrow_access=_narrow_access(terrain, labels, sizes, main, config),
        other_labels=others,
    )


def nearest_passable(grid: Grid, passable: np.ndarray, xy: XY, radius_m: float) -> tuple[int, int] | None:
    """Cellule franchissable la plus proche, None s'il n'y en a pas dans le rayon."""
    reach = math.ceil(radius_m / grid.res_m) + 1
    row = math.floor((grid.y0 - xy[1]) / grid.res_m)
    col = math.floor((xy[0] - grid.x0) / grid.res_m)
    r0, c0 = max(0, row - reach), max(0, col - reach)
    window = passable[r0:max(0, row + reach + 1), c0:max(0, col + reach + 1)]
    rows, cols = np.nonzero(window)
    if not len(rows):
        return None
    xs = grid.x0 + (cols + c0 + 0.5) * grid.res_m
    ys = grid.y0 - (rows + r0 + 0.5) * grid.res_m
    dist = np.hypot(xs - xy[0], ys - xy[1])
    # À moins d'une demi-diagonale, le point est dans la cellule même.
    best = np.lexsort((cols, rows, np.round(dist, 6)))[0]
    if dist[best] > radius_m:
        return None
    return int(rows[best] + r0), int(cols[best] + c0)


def is_reachable(terrain: Terrain, reach: Reachability, xy: XY, radius_m: float) -> bool:
    """Un coureur parti du départ peut-il venir à ce point ?

    Sur du terrain franchissable, le point doit être dans la zone principale. Sinon il est sur un
    élément (coin de bâtiment, mur) : la zone principale doit passer à moins de `radius_m`.
    """
    cell = terrain.grid.cell_of(*xy)
    if cell is not None and terrain.passable[cell]:
        return bool(reach.usable[cell])
    return nearest_passable(terrain.grid, reach.usable, xy, radius_m) is not None


def inaccessible_geom(
    terrain: Terrain, reach: Reachability, config: TerrainConfig = DEFAULT_CONFIG,
) -> shapely.MultiPolygon:
    """Contour des terrains où l'on pourrait courir, mais que rien ne relie au départ."""
    min_cells = config.inaccessible_min_area_m2 / terrain.grid.cell_area_m2
    closed = np.bincount(reach.labels.ravel(), minlength=reach.n_components + 1) >= min_cells
    closed[[0, reach.main_label, *reach.other_labels]] = False
    res = terrain.grid.res_m
    outline = cells_to_geom(terrain.grid, closed[reach.labels])
    # Les marches d'escalier du bord disparaissent ; le contour bouge de moins d'une cellule.
    return shapely.MultiPolygon(list(iter_polygons(shapely.simplify(outline, 0.75 * res))))


def _narrow_access(
    terrain: Terrain, labels: np.ndarray, sizes: np.ndarray, main: int, config: TerrainConfig,
) -> tuple[XY, ...]:
    if terrain.passable_center is None:
        return ()
    min_cells = config.narrow_min_area_m2 / terrain.grid.cell_area_m2
    closed = [k for k in np.flatnonzero(sizes > min_cells) if k != main]
    if not closed:
        return ()
    loose, _ = ndimage.label(terrain.passable_center, structure=_EIGHT)
    # La zone principale prudente est contenue dans une seule zone « au centre ».
    first_main = np.unravel_index(int(np.argmax(labels == main)), labels.shape)
    loose_main = loose[first_main]

    found = []
    boxes = ndimage.find_objects(labels)
    for k in closed:
        window = boxes[k - 1]
        rows, cols = np.nonzero(labels[window] == k)
        rows, cols = rows + window[0].start, cols + window[1].start
        if loose[rows[0], cols[0]] != loose_main:
            continue
        # Un point de la zone, le plus proche de son centre : le centre d'un U est dehors.
        best = np.argmin((rows - rows.mean()) ** 2 + (cols - cols.mean()) ** 2)
        found.append(terrain.grid.center_of(int(rows[best]), int(cols[best])))
    return tuple(found)
