"""Montées d'un itinéraire et effort qu'elles demandent (phase 10, §2, avancé en phase 6)."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from aitraceur.relief.dtm import Dtm
from aitraceur.routes.config import CostConfig
from aitraceur.routes.timefield import resample

EFFORT_M_PER_CLIMB_M = 10.0
"""« 100 mètres de dénivelé positif = 1 kilomètre en terrain plat » (Guide des circuits de couleur, p. 4)."""


@dataclass(frozen=True)
class SlopeConfig:
    """source="implementation"""

    step_m: float = 2.0
    smooth_m: float = 20.0          # les altitudes sont lissées sur cette longueur
    min_rise_m: float = 1.0         # une montée plus petite est du bruit
    max_missing_share: float = 0.05     # au-delà, le dénivelé n'est pas donné


DEFAULT_SLOPE = SlopeConfig()


def climb_m(route_xy: np.ndarray, dtm: Dtm, config: SlopeConfig = DEFAULT_SLOPE) -> float | None:
    """Somme des montées le long de l'itinéraire ; `None` si trop d'altitudes manquent."""
    if len(route_xy) < 2:
        return 0.0
    z = dtm.heights(resample(np.asarray(route_xy, dtype=float), config.step_m)).astype(float)
    known = np.isfinite(z)
    if 1 - known.mean() > config.max_missing_share:
        return None
    rank = np.arange(len(z))
    z = np.interp(rank, rank[known], z[known])
    return total_rise(_smooth(z, round(config.smooth_m / config.step_m)), config.min_rise_m)


def total_rise(z: np.ndarray, min_rise_m: float) -> float:
    """Somme des montées d'un profil. Une montée ou une descente plus petite que `min_rise_m` ne
    coupe pas celle qui l'entoure et ne compte pas seule."""
    total, low, high = 0.0, float(z[0]), float(z[0])
    climbing = False
    for value in z.tolist():
        if climbing:
            if value > high:
                high = value
            elif high - value >= min_rise_m:        # la montée est finie
                total += high - low
                climbing, low = False, value
        elif value < low:
            low = value
        elif value - low >= min_rise_m:
            climbing, high = True, value
    return total + (high - low if climbing else 0.0)


def effort_m(length_m: float, climb: float) -> float:
    """Longueur en terrain plat qui demande le même effort."""
    return length_m + EFFORT_M_PER_CLIMB_M * climb


def climb_time_s(climb: float, cost: CostConfig) -> float:
    """Temps ajouté par une montée, à l'allure de référence sur terrain plat."""
    return EFFORT_M_PER_CLIMB_M * climb * cost.pace_ref_s_per_m


def _smooth(z: np.ndarray, width: int) -> np.ndarray:
    """Moyenne glissante, sur ce qui existe aux deux bouts."""
    half = min(width // 2, (len(z) - 1) // 2)
    if half < 1:
        return z
    window = np.ones(2 * half + 1)
    return np.convolve(z, window, "same") / np.convolve(np.ones(len(z)), window, "same")
