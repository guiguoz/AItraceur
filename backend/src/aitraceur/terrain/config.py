"""Réglages du terrain (phase 3). Toute constante numérique du paquet `terrain` est ici."""

from __future__ import annotations

from dataclasses import dataclass

from aitraceur.symbols.roles import SpeedClass

PRUDENT = "prudente"
CENTER = "centre"

SPRINT_STANDARDS = frozenset({"ISSPROM2019", "ISSOM2007"})


@dataclass(frozen=True)
class TerrainConfig:
    # --- Grille ---
    min_gap_mm: float = 0.40
    """Passage minimal entre deux infranchissables. source="ISSprOM 2019-2, symbole 521 :
    « The minimum gap between buildings and other uncrossable features shall be 0.40 mm. »"""
    tree_radius_mm: float = 0.7
    """Un trou de haie caché sous le dessin d'un arbre n'est pas un passage : le coureur voit une haie
    continue. Rayon du rond d'un gros arbre, halo compris. source="traceur, 28/12/2026" (Bayeux)."""
    prudent_cells_per_gap: float = 3.2
    """Largeur, en cellules, d'un passage toujours conservé. source="implementation" (E16)"""
    sprint_res_min_m: float = 0.25
    sprint_res_max_m: float = 0.5
    res_step_m: float = 0.125
    forest_res_m: float = 2.0            # échelle ≤ 1:10 000
    forest_res_small_scale_m: float = 3.0
    max_cells: int = 130_000_000
    """source="implementation" : Port-en-Bessin (6,8 × 4,3 km à 0,5 m, 118 millions de cases) se
    construit en 12 s avec 2,5 Go de mémoire. Le plan disait 25 millions, ce qui fermait les
    ruelles de Bayeux et de Port-en-Bessin."""

    # --- Zone cartographiée ---
    coarse_res_m: float = 10.0
    mapped_radius_sprint_m: float = 30.0
    mapped_radius_forest_m: float = 100.0
    min_piece_share: float = 0.02
    """Un morceau isolé plus petit que cette part du plus grand (légende, logo, essai de
    dessin) n'est pas du terrain. source="implementation"""

    blank_seal_m: float = 1.0
    """En ville, deux surfaces dessinées à moins de deux fois cette distance se touchent. source="implementation"""
    max_blank_share: float = 0.5
    """En ville, le papier blanc au bord du dessin est hors de la carte (traceur, 28/12/2026, Dôme 7 → 8). S'il
    occupe plus que cette part de la zone, c'est plutôt un bois laissé en blanc : on le garde. source="implementation"""

    # --- Obstacles et ouvertures ---
    line_seal_cells: float = 0.75        # demi-largeur minimale d'un trait étanche (E12)
    prudent_buffer_cells: float = 0.7072  # demi-diagonale d'une cellule (E15)
    point_obstacle_radius_m: float = 0.5
    opening_half_width_m: float = 1.0
    opening_point_radius_m: float = 1.5

    # --- Vitesse ---
    default_speed: SpeedClass = SpeedClass.V2
    """Blanc de la carte = forêt. source="ISOM 2017-2, symbole 405"""

    # --- Atteignabilité ---
    second_zone_share: float = 0.25
    second_zone_min_m2: float = 20_000.0
    """Sans départ connu, une zone fermée au moins aussi grande que cette part de la plus grande, et que cette
    surface, peut recevoir un circuit : la carte du Dôme est coupée en deux par un canal. source="implementation"""
    start_search_m: float = 10.0
    narrow_min_area_m2: float = 200.0
    inaccessible_min_area_m2: float = 4.0
    """Plus petite zone fermée dessinée au traceur. source="implementation"""


DEFAULT_CONFIG = TerrainConfig()


def is_sprint(standard: str) -> bool:
    return standard in SPRINT_STANDARDS
