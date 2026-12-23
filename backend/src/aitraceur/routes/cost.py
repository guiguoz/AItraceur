"""Du terrain au temps de course de chaque cellule (étape 5.1)."""

from __future__ import annotations

from collections.abc import Collection

import numpy as np

from aitraceur.mapmodel.package import MapPackage
from aitraceur.routes.config import DEFAULT_COST, MIN_CORRIDOR_CELLS, CostConfig
from aitraceur.sites.lines import LineIndex
from aitraceur.symbols.classify import MapReading
from aitraceur.terrain.layers import Terrain, usable_semantics
from aitraceur.terrain.rasterize import fill_polygons, thicken_lines


def cost_grid(terrain: Terrain, config: CostConfig = DEFAULT_COST) -> np.ndarray:
    """Secondes par mètre (float32) à l'allure de référence ; `inf` où l'on ne passe pas.

    L'allure d'un niveau multiplie tous les temps par le même nombre : elle ne change aucun
    itinéraire, et s'applique au moment d'afficher ou de comparer un temps.
    """
    per_class = np.full(256, np.inf, dtype=np.float32)
    for name, ratio in config.speed_ratio.items():
        per_class[int(name[1:])] = config.pace_ref_s_per_m / ratio
    cost = per_class[terrain.speed_class]
    # Franchir la bande coûte la pénalité entière, quelle que soit la taille des cellules.
    cost += terrain.cross_penalty_s.astype(np.float32) / (config.penalty_strip_cells * terrain.grid.res_m)
    cost[~terrain.passable] = np.inf
    return cost


def open_mask(terrain: Terrain, pkg: MapPackage, reading: MapReading) -> np.ndarray:
    """Terrain ouvert : surfaces qui portent le drapeau `ouvert` (A1 §3.3)."""
    semantics, _ = usable_semantics(reading, allow_unresolved=True)
    surfaces = [
        obj.geom for obj in pkg.objects
        if obj.kind == "A" and (sem := semantics.get(obj.sym_num)) is not None and "ouvert" in sem.flags
    ]
    return fill_polygons(terrain.grid, surfaces) & terrain.passable


def guided_mask(
    terrain: Terrain, lines: LineIndex, classes: Collection[str], *,
    open_counts: bool, open_mask: np.ndarray, corridor_m: float,
) -> np.ndarray:
    """Cellules où un coureur « conduit » peut se trouver : à moins de `corridor_m` d'une ligne
    des classes données ou, si `open_counts`, en terrain ouvert."""
    if corridor_m < MIN_CORRIDOR_CELLS * terrain.grid.res_m - 1e-9:
        raise ValueError(
            f"Couloir trop étroit : {corridor_m} m, il faut au moins "
            f"{MIN_CORRIDOR_CELLS * terrain.grid.res_m} m sur cette carte."
        )
    geoms = [ref.geom for ref in lines.lines if ref.line_class in classes]
    mask = fill_polygons(terrain.grid, thicken_lines(geoms, corridor_m))
    if open_counts:
        mask |= open_mask
    return mask & terrain.passable
