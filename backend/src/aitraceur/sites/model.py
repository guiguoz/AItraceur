"""Un site : emplacement de poste réel, et la place où se tient le coureur (étape 3.6)."""

from __future__ import annotations

from dataclasses import dataclass

XY = tuple[float, float]

LANDFORM_LABELS = ("colline", "dépression")
"""Petites courbes fermées de la carte."""

REJECT_REASONS = (
    "symbole_a_confirmer", "terrain_absent", "terrain_inaccessible", "hors_zone",
    "bord_de_carte", "interdit", "multi_niveaux", "inaccessible",
)


@dataclass(frozen=True)
class Site:
    id: str                       # stable : "<symbole>:<objet>:<rang>"
    xy: XY                        # l'élément (centre du cercle de poste)
    stand_xy: XY | None           # où se tient le coureur ; bout des itinéraires
    kind: str                     # jonction | croisement | coude | extremite | coin | cote | pied | rentrant | ponctuel | petite_surface
    family: str
    label_fr: str
    obviousness: int              # 1 (évident) … 4 (difficile), après correction de contexte
    n_similar: int                # autres sites valables de même label_fr dans le voisinage
    n_similar_objects: int        # autres éléments à qui ces sites appartiennent (maisons, arbres…)
    line_classes: tuple[str, ...]
    sym_num: int
    object_index: int | None
    access_bearing_deg: float | None   # direction élément → coureur ; None s'il se tient dessus
    rejected: str | None          # None = site valable
    # Pour la définition de poste (étape 11.6) :
    elements: tuple[str, ...] = ()      # nom de l'élément ; à une jonction ou un croisement, ceux qui se rencontrent
    points_to_deg: float | None = None  # vers où pointe le bout ou l'angle : 0 au nord de la projection, 90 à l'est
    wedge_deg: float | None = None      # ouverture de l'angle

    @property
    def is_landform(self) -> bool:
        """Forme du terrain qu'il faut lire sur les courbes ou au pied d'une paroi, et non un petit symbole."""
        return self.kind in ("rentrant", "pied") or self.label_fr in LANDFORM_LABELS


@dataclass(frozen=True)
class SiteConfig:
    """Distances en mètres. Deux jeux : ville et forêt (`SPRINT`, `FOREST`). Source : plan §3.6,
    sauf mention « implementation »."""

    small_surface_max_m: float
    corner_min_side_m: float
    simplify_m: float
    stand_radius_m: float
    stand_radius_cells: float
    edge_margin_m: float
    similar_radius_m: float
    merge_m: float
    # Côté de bâtiment, en ville. La règle vient de l'IOF (définitions de postes 2024, 12.1 :
    # « Building, east side ») ; les longueurs sont « implementation ».
    facade_min_m: float | None = None
    facade_max_m: float | None = None
    corner_min_turn_deg: float = 60.0
    corner_min_area_m2: float = 0.0      # forêt : 1 mm × 1 mm au 1:15 000, la plus petite surface du symbole 403 (ISOM 2017-2)
    bend_min_turn_deg: float = 45.0
    bend_arm_m: float = 10.0
    snap_mm: float = 0.3            # bouts de chemin regroupés, en mm sur la carte
    free_end_mm: float = 0.15       # implementation : un mur qui s'arrête plus près d'un autre le touche
    drawing_error_mm: float = 0.05  # implementation : débord de dessin toléré au bord d'un interdit
    near_forbidden_m: float = 0.5
    noding_grid_m: float = 0.01     # implementation
    # Pied d'une falaise ou d'un talus (définitions de postes 2024, 12.11) ; les distances sont « implementation ».
    foot_max_m: float = 30.0        # au pied d'une falaise plus longue, on ne sait pas où chercher la balise
    foot_off_m: float = 2.0         # la balise est devant la falaise, du côté du bas
    tag_max_mm: float = 2.0         # une barbe dessinée à part est plus courte que cela
    # Rentrants, collines, dépressions et petites clairières : forêt seulement.
    contour_sites: bool = False
    clearing_min_m: float | None = None      # plus petite, une clairière ne se voit pas : mêmes 15 m que ses coins


SPRINT = SiteConfig(
    small_surface_max_m=10.0, corner_min_side_m=3.0, simplify_m=0.5,
    stand_radius_m=1.5, stand_radius_cells=2.5, edge_margin_m=5.0,
    similar_radius_m=30.0, merge_m=2.0, facade_min_m=8.0, facade_max_m=30.0,
)
FOREST = SiteConfig(
    small_surface_max_m=30.0, corner_min_side_m=10.0, corner_min_area_m2=225.0, simplify_m=2.0,
    stand_radius_m=4.0, stand_radius_cells=2.0, edge_margin_m=15.0,
    similar_radius_m=60.0, merge_m=8.0, contour_sites=True, clearing_min_m=15.0,
)
