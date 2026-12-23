"""Rastérisation des objets de la carte sur la grille (étape 3.2).

Sans GDAL : numpy, shapely et skimage.draw seulement, pour une installation simple sous Windows.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Iterator

import numpy as np
import shapely
from shapely.geometry import LinearRing, LineString, Point, Polygon
from skimage.draw import polygon as fill_ring

from aitraceur.terrain.config import CENTER, DEFAULT_CONFIG, PRUDENT
from aitraceur.terrain.grid import Grid

# Deux bouts de ligne plus proches que cela sont le même point.
_SAME_POINT_DECIMALS = 2

# Décalage infime, en cellules : un centre posé exactement sur un bord appartient à un seul des
# deux côtés. Sinon une ruelle d'une cellule, alignée sur la grille, serait fermée des deux.
_TIE_BREAK = 1e-6


def fill_polygons(grid: Grid, geom) -> np.ndarray:
    """Cellules dont le CENTRE est dans `geom` (surface, ou suite de surfaces). Trous respectés."""
    out = np.zeros(grid.shape, dtype=bool)
    for poly in iter_polygons(geom):
        _fill_one(grid, poly, out)
    return out


def _fill_one(grid: Grid, poly: Polygon, out: np.ndarray) -> None:
    """Remplit un polygone dans un masque à part, puis l'ajoute : une île dessinée dans le trou
    d'un autre polygone n'est pas vidée."""
    xmin, ymin, xmax, ymax = poly.bounds
    r0 = max(0, math.floor((grid.y0 - ymax) / grid.res_m) - 1)
    r1 = min(grid.n_rows, math.ceil((grid.y0 - ymin) / grid.res_m) + 1)
    c0 = max(0, math.floor((xmin - grid.x0) / grid.res_m) - 1)
    c1 = min(grid.n_cols, math.ceil((xmax - grid.x0) / grid.res_m) + 1)
    if r0 >= r1 or c0 >= c1:
        return
    window = np.zeros((r1 - r0, c1 - c0), dtype=bool)
    for ring, value in [(poly.exterior, True), *((hole, False) for hole in poly.interiors)]:
        xy = shapely.get_coordinates(ring)
        rows, cols = grid.frac_rows_cols(xy[:, 0], xy[:, 1])
        window[fill_ring(rows - r0 + _TIE_BREAK, cols - c0 + _TIE_BREAK, window.shape)] = value
    out[r0:r1, c0:c1] |= window


def burn_lines(grid: Grid, lines: Iterable[LineString], half_width_m: float) -> np.ndarray:
    """Lignes épaissies : bouts plats, pour ne pas rétrécir une brèche dessinée dans un mur.

    Lève ValueError sous 0,75 × la résolution : en dessous, le trait fuit.
    """
    _check_sealed(grid, half_width_m)
    return fill_polygons(grid, thicken_lines(lines, half_width_m))


def _check_sealed(grid: Grid, half_width_m: float) -> None:
    minimum = DEFAULT_CONFIG.line_seal_cells * grid.res_m
    if half_width_m < minimum - 1e-9:
        raise ValueError(
            f"Trait trop fin pour la grille : {half_width_m} m, il faut au moins {minimum} m."
        )


def thicken_lines(lines: Iterable[LineString], half_width_m: float) -> list[Polygon]:
    """Bandes autour des lignes, et un disque là où deux lignes se touchent par le bout.

    Un mur est souvent dessiné en plusieurs objets : avec des bouts plats, il resterait un
    coin ouvert à chaque raccord oblique.
    """
    lines = [line for line in lines if line is not None and not line.is_empty and line.length > 0]
    bands: list = []
    ends: Counter[tuple[float, float]] = Counter()
    for line in lines:
        if line.is_ring:
            bands.append(LinearRing(line.coords).buffer(half_width_m, join_style="mitre"))
            continue
        bands.append(line.buffer(half_width_m, cap_style="flat", join_style="mitre"))
        for x, y in (line.coords[0], line.coords[-1]):
            ends[round(x, _SAME_POINT_DECIMALS), round(y, _SAME_POINT_DECIMALS)] += 1
    bands.extend(Point(xy).buffer(half_width_m) for xy, n in ends.items() if n >= 2)
    return list(iter_polygons(bands))


def burn_points(grid: Grid, points: Iterable[Point], radius_m: float) -> np.ndarray:
    """Disque autour de chaque point. La cellule du point est toujours marquée."""
    points = [p for p in points if p is not None and not p.is_empty]
    out = fill_polygons(grid, [p.buffer(radius_m) for p in points])
    for p in points:
        cell = grid.cell_of(p.x, p.y)
        if cell is not None:
            out[cell] = True
    return out


def block_areas(grid: Grid, geom, policy: str) -> np.ndarray:
    """Surfaces infranchissables.

    « centre » : cellules dont le centre est dedans. « prudente » : toute cellule touchée,
    même à peine ; deux bâtiments qui se touchent par un coin ne laissent alors rien passer.
    """
    if policy == CENTER:
        return fill_polygons(grid, geom)
    if policy != PRUDENT:
        raise ValueError(f"Politique de rastérisation inconnue : {policy!r}")
    polygons = list(iter_polygons(geom))
    if not polygons:
        return np.zeros(grid.shape, dtype=bool)
    margin = DEFAULT_CONFIG.prudent_buffer_cells * grid.res_m
    # L'union d'abord : un seul tampon, et pas de recouvrement à remplir deux fois.
    return fill_polygons(grid, shapely.union_all(polygons).buffer(margin, join_style="mitre"))


def iter_polygons(geom) -> Iterator[Polygon]:
    """Polygones contenus dans une géométrie ou une suite de géométries."""
    if geom is None:
        return
    parts = shapely.get_parts(geom) if isinstance(geom, shapely.Geometry) else geom
    for part in parts:
        if part is None or part.is_empty:
            continue
        if part.geom_type == "Polygon":
            yield part
        elif part.geom_type in ("MultiPolygon", "GeometryCollection"):
            yield from iter_polygons(part)
