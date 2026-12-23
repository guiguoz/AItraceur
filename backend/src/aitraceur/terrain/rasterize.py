"""Rastérisation des objets de la carte sur la grille (étape 3.2).

Sans GDAL : numpy et shapely seulement, pour une installation simple sous Windows.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator

import numpy as np
import shapely
from shapely.geometry import LinearRing, LineString, Point, Polygon

from aitraceur.terrain.config import CENTER, DEFAULT_CONFIG, PRUDENT
from aitraceur.terrain.grid import Grid

# Deux bouts de ligne plus proches que cela sont le même point.
_SAME_POINT_DECIMALS = 2

# Hauteur des tranches de calcul : borne la mémoire sur les grandes cartes.
_ROWS_PER_PASS = 512


def fill_polygons(grid: Grid, geom) -> np.ndarray:
    """Cellules dont le CENTRE est dans `geom` (surface, ou suite de surfaces). Trous respectés.

    Balayage ligne par ligne : chaque bord compte +1 ou −1 pour toutes les cellules à sa
    droite ; le total est le nombre de polygones qui contiennent la cellule. Tous les
    polygones se remplissent donc en une passe, même quand ils se recouvrent ou quand une île
    est dessinée dans le trou d'un autre. Le temps ne dépend pas de surface × nombre de sommets.
    """
    out = np.zeros(grid.shape, dtype=bool)
    rows, cols, signs = _crossings(grid, list(iter_polygons(geom)))
    for first in range(0, grid.n_rows, _ROWS_PER_PASS):
        n = min(_ROWS_PER_PASS, grid.n_rows - first)
        start, stop = np.searchsorted(rows, (first, first + n))
        if start == stop:
            continue
        count = np.zeros((n, grid.n_cols + 1), dtype=np.int16)
        np.add.at(count, (rows[start:stop] - first, cols[start:stop]), signs[start:stop])
        out[first:first + n] = np.cumsum(count, axis=1, dtype=np.int16)[:, :-1] > 0
    return out


def _crossings(grid: Grid, polygons: list[Polygon]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Passages des bords sur la ligne des centres : (ligne, première cellule à droite, ±1).

    Triés par ligne. Un centre posé exactement sur un bord appartient à un seul des deux côtés.
    """
    none = np.empty(0, dtype=np.int64)
    if not polygons:
        return none, none, none
    rings, ring_poly = shapely.get_rings(np.array(polygons, dtype=object), return_index=True)
    is_hole = np.r_[False, ring_poly[1:] == ring_poly[:-1]]   # l'extérieur vient en premier
    xy, ring = shapely.get_coordinates(rings, return_index=True)
    r, c = grid.frac_rows_cols(xy[:, 0], xy[:, 1])
    same = ring[1:] == ring[:-1]
    r1, r2, c1, c2, ring = r[:-1][same], r[1:][same], c[:-1][same], c[1:][same], ring[:-1][same]

    # Sens de parcours de chaque anneau : un extérieur doit compter +1, un trou −1. Aire
    # calculée près de l'origine, pour ne pas perdre la précision des coordonnées projetées.
    r0, c0 = r1 - r1.min(), c1 - c1.min()
    area = np.bincount(ring, weights=r0 * (c2 - c1.min()) - (r2 - r1.min()) * c0, minlength=len(rings))
    ring_sign = np.where(area < 0, 1, -1) * np.where(is_hole, -1, 1)

    first = np.clip(np.ceil(np.minimum(r1, r2)), 0, grid.n_rows).astype(np.int64)
    stop = np.clip(np.ceil(np.maximum(r1, r2)), 0, grid.n_rows).astype(np.int64)
    n_rows = stop - first
    edge = np.repeat(np.arange(len(first)), n_rows)
    rank = np.arange(len(edge)) - np.repeat(np.cumsum(n_rows) - n_rows, n_rows)
    rows = first[edge] + rank
    slope = np.divide(c2 - c1, r2 - r1, out=np.zeros_like(r1), where=r2 != r1)
    at_col = c1[edge] + (rows - r1[edge]) * slope[edge]
    cols = np.clip(np.ceil(at_col), 0, grid.n_cols).astype(np.int64)
    # Un bord qui remonte (vers le nord) et un bord qui descend se compensent.
    signs = np.where(r2 > r1, -1, 1)[edge] * ring_sign[ring[edge]]
    order = np.argsort(rows, kind="stable")
    return rows[order], cols[order], signs[order]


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
