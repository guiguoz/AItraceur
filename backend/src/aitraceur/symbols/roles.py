"""Modèles de données pour les rôles des symboles cartographiques (étape 2.2).

Sources :
- ISOM 2017-2 §2.3 (classes de vitesse)
- FFCO, Traçage – Aspects pratiques, §3.1 (types de lignes)
- Annexe A1 du plan (tables de sémantique)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class Passability(str, Enum):
    FREE = "libre"
    SLOW = "lent"
    IMPASSABLE = "infranchissable"
    FORBIDDEN = "interdit"
    OPENING = "ouvre"


class SpeedClass(str, Enum):
    """Classes de la norme ISOM 2017-2 §2.3 « Capacité à courir »."""
    V1 = "V1"   # > 100 % — pelouse, zone pavée, chemin
    V2 = "V2"   # 80–100 % — forêt ouverte, terrain découvert encombré
    V3 = "V3"   # 60–80 % — course ralentie
    V4 = "V4"   # 20–60 % — marche
    V5 = "V5"   # < 20 % — progression difficile


class LineClass(str, Enum):
    """Types de lignes de la FFCO (Traçage – Aspects pratiques, p. 8 et 10)."""
    L1 = "L1"   # Routes, chemins, sentiers, clôtures, murs, rivières, bâtiments
    L2 = "L2"   # Sentiers peu visibles, talus, fossés nets, ruisseaux, lisières, layons
    L3 = "L3"   # Limites de végétation ou de culture, fossés intermittents, murs ruinés


@dataclass(frozen=True)
class SymbolSemantics:
    """Rôle d'un symbole cartographique CO pour le moteur v2."""

    family: str
    """Famille : batiment | interdit | chemin | vegetation | eau | relief | roche |
    ouvrage | mise_en_page | parcours"""

    passability: Passability = Passability.FREE
    speed: SpeedClass | None = None
    cross_penalty_s: float = 0.0
    """Pénalité de franchissement en secondes pour SLOW (source="implementation", à caler en phase 9)."""

    line: LineClass | None = None
    site: str | None = None
    """Rôle de site : coin | jonction | ponctuel | petite_surface | extremite | None."""

    obviousness: int | None = None
    """1 (évident) … 4 (difficile). Source : FFCO Principes §3.5.1."""

    label_fr: str = ""
    flags: frozenset[str] = field(default_factory=frozenset)
    """Drapeaux : ouvert | saisonnier | voie_ferree | circulation | multi_niveaux |
    directionnel | danger | courbe | route (en forêt : route large, ouverte ou non aux voitures)"""

    source: str = ""
    """Citation (document §…) ou 'implementation' pour les choix de ce plan."""

    def __post_init__(self) -> None:
        valid_families = {
            "batiment", "interdit", "chemin", "vegetation", "eau",
            "relief", "roche", "ouvrage", "mise_en_page", "parcours",
        }
        if self.family not in valid_families:
            raise ValueError(f"Famille inconnue : {self.family!r}")
        valid_sites = {None, "coin", "jonction", "ponctuel", "petite_surface", "extremite"}
        if self.site not in valid_sites:
            raise ValueError(f"Site inconnu : {self.site!r}")
        if self.obviousness is not None and not (1 <= self.obviousness <= 4):
            raise ValueError(f"Évidence hors [1, 4] : {self.obviousness}")
