"""Réglages des itinéraires (phase 5). Toute constante numérique du paquet `routes` est ici."""

from __future__ import annotations

import copyreg
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from aitraceur.terrain.config import is_sprint


def _read_only(table: dict) -> Mapping:
    return MappingProxyType(table)


# Python ne sait pas envoyer une table en lecture seule à un autre processus (legs/catalog.py).
copyreg.pickle(MappingProxyType, lambda table: (_read_only, (dict(table),)))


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
    basin_min_m2: float = 5000.0
    """En ville, une eau infranchissable au moins aussi grande que cela est un bassin : on en fait le tour, ou l'on
    passe par un pont ou par un autre. source="implementation" (le bassin sud de Port-en-Bessin fait 2,3 ha)."""
    around_basin_m: float = 650.0
    """Rayon où chercher les itinéraires d'une jambe qui traverse un bassin. source="implementation"""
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


@dataclass(frozen=True)
class FeatureConfig:
    """Mesures d'un itinéraire. Distances en mètres. source="implementation" sauf mention contraire."""

    step_m: float                       # un échantillon tous les… mètres
    tangent_m: float                    # direction de l'itinéraire mesurée sur ± cette distance
    turn_merge_m: float                 # deux angles plus proches que cela n'en font qu'un
    attack_near_m: float                # un élément à cette distance de l'itinéraire se voit en passant
    follow_angle_deg: float = 35.0
    turn_simplify_m: float = 2.0
    turn_angle_deg: float = 45.0
    """source="traceur, 2026-12-23" (A2 §7, question 6)"""
    line_gap_m: float = 10.0            # interruption d'une ligne suivie qui ne compte pas
    collect_near_m: float = 10.0
    collect_max_obviousness: int = 2
    bearing_m: float = 30.0
    attack_search_m: float = 300.0
    attack_obviousness: tuple[int, ...] = (2, 3)
    catch_radius_m: float = 200.0
    catch_half_angle_deg: float = 45.0
    catch_min_angle_deg: float = 45.0
    catch_min_share: float = 0.5
    """La ligne barre au moins cette part de la largeur du secteur, à sa distance."""
    barrier_near_m: float = 3.0
    barrier_other_side_m: float = 6.0
    barrier_time_s: float = 20.0
    obstacle_gap_m: float = 3.0         # deux murs plus proches que cela ne font qu'un obstacle
    obstacle_aside_m: float = 2.0       # l'itinéraire passe au moins à cette distance : il contourne
    guided_eps: float = 0.6
    """Variantes conduites cherchées jusqu'à + 60 % : le vert en tolère une à partir de + 50 %."""


TOWN_FEATURES = FeatureConfig(step_m=1.0, tangent_m=2.0, turn_merge_m=5.0, attack_near_m=5.0)
FOREST_FEATURES = FeatureConfig(step_m=5.0, tangent_m=5.0, turn_merge_m=15.0, attack_near_m=10.0)


def feature_config(standard: str) -> FeatureConfig:
    return TOWN_FEATURES if is_sprint(standard) else FOREST_FEATURES
