"""Altitudes d'une carte, lues dans des dalles gardées sur l'ordinateur (phase 10, §1, avancé en phase 6).

Le moteur ne télécharge rien : les dalles sont des fichiers, rangés par `api/v2/relief.py`. Une dalle
couvre 1 km × 1 km en Lambert-93, un point tous les 2 m, ligne 0 au nord ; NaN où l'altitude manque."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import shapely
from pyproj import Transformer
from scipy import ndimage
from shapely.geometry.base import BaseGeometry

from aitraceur.terrain.grid import Grid

EPSG = 2154
TILE_M = 1000
RES_M = 2.0
TILE_CELLS = round(TILE_M / RES_M)

_FRANCE = (0, 6000, 1300, 7200)
"""Emprise de la métropole en Lambert-93, en km (xmin, ymin, xmax, ymax)."""

Tile = tuple[int, int]          # coin sud-ouest, en km


def tile_path(folder: Path, tile: Tile) -> Path:
    return folder / f"{tile[0]:04d}_{tile[1]:04d}.npy"


def tiles_covering(mapped: BaseGeometry, epsg: int) -> list[Tile]:
    """Dalles que touche la partie dessinée de la carte ; aucune hors de la métropole."""
    zone = _to_lambert(mapped, epsg)
    if zone.is_empty or not np.isfinite(zone.bounds).all():
        return []
    xmin, ymin, xmax, ymax = (v / TILE_M for v in zone.bounds)
    if xmin < _FRANCE[0] or ymin < _FRANCE[1] or xmax > _FRANCE[2] or ymax > _FRANCE[3]:
        return []
    shapely.prepare(zone)
    return [
        (e, n)
        for e in range(math.floor(xmin), math.ceil(xmax))
        for n in range(math.floor(ymin), math.ceil(ymax))
        if zone.intersects(shapely.box(e * TILE_M, n * TILE_M, (e + 1) * TILE_M, (n + 1) * TILE_M))
    ]


@dataclass(frozen=True)
class Dtm:
    grid: Grid                  # en Lambert-93
    z_m: np.ndarray             # float32, NaN où l'altitude manque
    coverage: float             # part de la zone dessinée dont l'altitude est connue
    epsg: int                   # système de la carte

    def heights(self, xy: np.ndarray) -> np.ndarray:
        """Altitude de points de la carte ; NaN où elle manque."""
        x, y = np.asarray(xy, dtype=float).reshape(-1, 2).T
        if self.epsg != EPSG:
            x, y = Transformer.from_crs(self.epsg, EPSG, always_xy=True).transform(x, y)
        rows, cols = self.grid.frac_rows_cols(x, y)
        return ndimage.map_coordinates(self.z_m, [rows, cols], order=1, cval=np.nan)


def load_dtm(folder: Path, mapped: BaseGeometry, epsg: int) -> Dtm | None:
    """Relief de la carte ; `None` si aucune de ses dalles n'est là."""
    wanted = tiles_covering(mapped, epsg)
    found = {t: tile_path(folder, t) for t in wanted if tile_path(folder, t).exists()}
    if not found:
        return None
    grid = _grid(list(found))
    z = np.full(grid.shape, np.nan, dtype=np.float32)
    for (e, n), path in found.items():
        row = round((grid.y0 - (n + 1) * TILE_M) / RES_M)
        col = round((e * TILE_M - grid.x0) / RES_M)
        z[row:row + TILE_CELLS, col:col + TILE_CELLS] = np.load(path)
    dtm = Dtm(grid, z, 0.0, epsg)
    if not np.isfinite(z).any():
        return None
    return Dtm(grid, z, _coverage(dtm, mapped), epsg)


def _grid(tiles: Sequence[Tile]) -> Grid:
    east, north = zip(*tiles)
    return Grid.covering(
        (min(east) * TILE_M, min(north) * TILE_M, (max(east) + 1) * TILE_M, (max(north) + 1) * TILE_M), RES_M,
    )


def _to_lambert(geom: BaseGeometry, epsg: int) -> BaseGeometry:
    if epsg == EPSG:
        return geom
    to_lambert = Transformer.from_crs(epsg, EPSG, always_xy=True)
    return shapely.transform(geom, lambda xy: np.column_stack(to_lambert.transform(*xy.T)))


def _coverage(dtm: Dtm, mapped: BaseGeometry, step_m: float = 25.0) -> float:
    xmin, ymin, xmax, ymax = mapped.bounds
    x, y = np.meshgrid(np.arange(xmin + step_m / 2, xmax, step_m), np.arange(ymin + step_m / 2, ymax, step_m))
    xy = np.column_stack([x.ravel(), y.ravel()])
    shapely.prepare(mapped)
    xy = xy[shapely.contains_xy(mapped, xy)]
    return float(np.isfinite(dtm.heights(xy)).mean()) if len(xy) else 0.0
