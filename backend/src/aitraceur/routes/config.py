"""Réglages des itinéraires (phase 5). Toute constante numérique du paquet `routes` est ici."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from aitraceur.terrain.config import is_sprint


@dataclass(frozen=True)
class CostConfig:
    pace_ref_s_per_m: float = 0.24
    """4 min/km en forêt ouverte et plate. source="ISOM 2017-2 §2.3"""
    speed_ratio: Mapping[str, float] = MappingProxyType(
        {"V1": 1.10, "V2": 0.90, "V3": 0.70, "V4": 0.40, "V5": 0.15})
    """Milieu de chaque catégorie de la norme (V2 80-100 %, V3 60-80 %, V4 20-60 %, V5 moins de
    20 %) ; V1, plus de 100 % : source="implementation"""
    penalty_strip_cells: float = 1.5
    """Largeur de la bande de pénalité, en cellules : celle de `terrain.layers`."""


DEFAULT_COST = CostConfig()


@dataclass(frozen=True)
class RouteConfig:
    """Distances en mètres. source="implementation" sauf mention contraire."""

    corridor_m: float               # à cette distance d'une ligne, le coureur la suit
    sep_m: float                    # deux itinéraires plus proches que cela n'en font qu'un
    choice_eps: float               # écart de temps sous lequel un itinéraire est un choix
    eps: float = 0.25               # écart de temps au-delà duquel un itinéraire n'est pas cherché
    same_share: float = 0.8
    max_routes: int = 4
    bands: tuple[float, ...] = (-0.5, 0.0, 0.5)


TOWN = RouteConfig(corridor_m=2.0, sep_m=10.0, choice_eps=0.10)
FOREST = RouteConfig(corridor_m=6.0, sep_m=40.0, choice_eps=0.15)

MIN_CORRIDOR_CELLS = 2.5
"""En dessous, un couloir oblique se rompt entre deux cellules. source="implementation"""


def route_config(standard: str) -> RouteConfig:
    return TOWN if is_sprint(standard) else FOREST


def corridor_for(config: RouteConfig, res_m: float) -> float:
    """Couloir de la carte, élargi si ses cellules sont grandes (3 m au 1:15 000)."""
    return max(config.corridor_m, MIN_CORRIDOR_CELLS * res_m)
