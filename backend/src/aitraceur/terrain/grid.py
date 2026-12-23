"""Grille du terrain et choix de sa résolution (étape 3.1)."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from aitraceur.terrain.config import CENTER, DEFAULT_CONFIG, PRUDENT, TerrainConfig, is_sprint

BBox = tuple[float, float, float, float]


@dataclass(frozen=True)
class Grid:
    """Grille régulière. Ligne 0 au nord ; (x0, y0) est le coin nord-ouest, en mètres."""

    x0: float
    y0: float
    res_m: float
    n_rows: int
    n_cols: int

    @property
    def shape(self) -> tuple[int, int]:
        return self.n_rows, self.n_cols

    @property
    def cell_area_m2(self) -> float:
        return self.res_m**2

    def cell_of(self, x: float, y: float) -> tuple[int, int] | None:
        """Cellule contenant (x, y), None hors de la grille."""
        col = math.floor((x - self.x0) / self.res_m)
        row = math.floor((self.y0 - y) / self.res_m)
        if 0 <= row < self.n_rows and 0 <= col < self.n_cols:
            return row, col
        return None

    def center_of(self, row: int, col: int) -> tuple[float, float]:
        return self.x0 + (col + 0.5) * self.res_m, self.y0 - (row + 0.5) * self.res_m

    def frac_rows_cols(self, xs, ys) -> tuple[np.ndarray, np.ndarray]:
        """Coordonnées fractionnaires pour skimage.draw (0 = centre de la première cellule)."""
        rows = (self.y0 - np.asarray(ys, dtype=float)) / self.res_m - 0.5
        cols = (np.asarray(xs, dtype=float) - self.x0) / self.res_m - 0.5
        return rows, cols

    @classmethod
    def covering(cls, bbox: BBox, res_m: float, margin_m: float = 0.0) -> Grid:
        xmin, ymin, xmax, ymax = bbox
        x0, y0 = xmin - margin_m, ymax + margin_m
        # 1e-6 : une étendue multiple de la résolution ne gagne pas de cellule par arrondi.
        n_cols = max(1, math.ceil((xmax + margin_m - x0) / res_m - 1e-6))
        n_rows = max(1, math.ceil((y0 - (ymin - margin_m)) / res_m - 1e-6))
        return cls(x0=x0, y0=y0, res_m=res_m, n_rows=n_rows, n_cols=n_cols)


@dataclass(frozen=True)
class GridChoice:
    res_m: float
    policy: str              # "prudente" | "centre"
    min_passage_m: float     # largeur à partir de laquelle un passage est garanti ouvert
    reason: str
    degraded: bool = False   # résolution réduite pour tenir en mémoire


def choose_grid(
    standard: str, scale: int, bbox: BBox, config: TerrainConfig = DEFAULT_CONFIG,
) -> GridChoice:
    """Résolution et politique de rastérisation d'une carte.

    En ville, une fuite entre deux bâtiments fabrique un itinéraire à travers un mur :
    politique prudente. En forêt, fermer un chemin entre deux jardins rendrait tout un
    secteur inaccessible : politique « centre ».
    """
    if scale <= 0:
        raise ValueError(f"Échelle de carte invalide : {scale!r}")

    if is_sprint(standard):
        policy, cells_per_passage = PRUDENT, config.prudent_cells_per_gap
        wanted = config.min_gap_mm * scale / 1000 / config.prudent_cells_per_gap
        res = math.floor(wanted / config.res_step_m + 1e-9) * config.res_step_m
        res = min(max(res, config.sprint_res_min_m), config.sprint_res_max_m)
    else:
        policy, cells_per_passage = CENTER, 1.0
        res = config.forest_res_m if scale <= 10_000 else config.forest_res_small_scale_m

    grid = Grid.covering(bbox, res)
    cells = grid.n_rows * grid.n_cols
    degraded = cells > config.max_cells
    if degraded:
        coarser = res * math.sqrt(cells / config.max_cells)
        res = math.ceil(coarser / config.res_step_m - 1e-9) * config.res_step_m

    passage = round(cells_per_passage * res, 3)
    reason = f"Cases de {_fr(res)} m : un passage d'au moins {_fr(passage)} m reste toujours ouvert."
    if degraded:
        reason += (
            f" Carte très grande, cases agrandies : un passage de moins de {_fr(passage)} m "
            "peut être vu fermé. Dessinez une zone de course pour retrouver le détail."
        )
    return GridChoice(res, policy, passage, reason, degraded)


def _fr(value: float) -> str:
    return f"{value:g}".replace(".", ",")
