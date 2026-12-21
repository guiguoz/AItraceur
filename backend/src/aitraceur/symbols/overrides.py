"""
Modèles de rôle proposés au traceur pour corriger un symbole.
Liste fermée — chaque modèle correspond à une SymbolSemantics définie ici.
"""

from __future__ import annotations

from aitraceur.symbols.roles import (
    LineClass,
    Passability,
    SpeedClass,
    SymbolSemantics,
)

# Modèle → SymbolSemantics associée (liste fermée)
ROLE_MODELS: dict[str, SymbolSemantics] = {
    "interdit": SymbolSemantics(
        family="interdit",
        passability=Passability.FORBIDDEN,
        label_fr="interdit",
        source="implementation",
    ),
    "infranchissable": SymbolSemantics(
        family="ouvrage",
        passability=Passability.IMPASSABLE,
        label_fr="infranchissable",
        source="implementation",
    ),
    "batiment": SymbolSemantics(
        family="batiment",
        passability=Passability.IMPASSABLE,
        line=LineClass.L1,
        site="coin",
        obviousness=1,
        label_fr="bâtiment",
        source="implementation",
    ),
    "auvent": SymbolSemantics(
        family="batiment",
        passability=Passability.FREE,
        speed=SpeedClass.V1,
        line=LineClass.L1,
        site="coin",
        obviousness=2,
        label_fr="auvent",
        source="implementation",
    ),
    "zone_pavee": SymbolSemantics(
        family="chemin",
        passability=Passability.FREE,
        speed=SpeedClass.V1,
        label_fr="zone pavée",
        source="implementation",
    ),
    "chemin_net": SymbolSemantics(
        family="chemin",
        passability=Passability.FREE,
        speed=SpeedClass.V1,
        line=LineClass.L1,
        label_fr="chemin net",
        source="implementation",
    ),
    "chemin_peu_visible": SymbolSemantics(
        family="chemin",
        passability=Passability.FREE,
        speed=SpeedClass.V2,
        line=LineClass.L2,
        label_fr="chemin peu visible",
        source="implementation",
    ),
    "ligne_nette": SymbolSemantics(
        family="ouvrage",
        passability=Passability.IMPASSABLE,
        line=LineClass.L1,
        label_fr="ligne nette",
        source="implementation",
    ),
    "ligne_peu_nette": SymbolSemantics(
        family="ouvrage",
        passability=Passability.FREE,
        line=LineClass.L2,
        label_fr="ligne peu nette",
        source="implementation",
    ),
    "vegetation_V1": SymbolSemantics(
        family="vegetation",
        passability=Passability.FREE,
        speed=SpeedClass.V1,
        label_fr="végétation V1",
        source="implementation",
    ),
    "vegetation_V2": SymbolSemantics(
        family="vegetation",
        passability=Passability.FREE,
        speed=SpeedClass.V2,
        label_fr="végétation V2",
        source="implementation",
    ),
    "vegetation_V3": SymbolSemantics(
        family="vegetation",
        passability=Passability.SLOW,
        speed=SpeedClass.V3,
        label_fr="végétation V3 (course ralentie)",
        source="implementation",
    ),
    "vegetation_V4": SymbolSemantics(
        family="vegetation",
        passability=Passability.SLOW,
        speed=SpeedClass.V4,
        cross_penalty_s=5.0,
        label_fr="végétation V4 (marche)",
        source="implementation",
    ),
    "vegetation_V5": SymbolSemantics(
        family="vegetation",
        passability=Passability.SLOW,
        speed=SpeedClass.V5,
        cross_penalty_s=15.0,
        label_fr="végétation V5 (progression difficile)",
        source="implementation",
    ),
    "eau_franchissable": SymbolSemantics(
        family="eau",
        passability=Passability.SLOW,
        speed=SpeedClass.V4,
        cross_penalty_s=3.0,
        label_fr="eau franchissable",
        source="implementation",
    ),
    "ponctuel_evident": SymbolSemantics(
        family="relief",
        passability=Passability.FREE,
        site="ponctuel",
        obviousness=1,
        label_fr="ponctuel évident",
        source="implementation",
    ),
    "ponctuel_moyen": SymbolSemantics(
        family="relief",
        passability=Passability.FREE,
        site="ponctuel",
        obviousness=2,
        label_fr="ponctuel moyen",
        source="implementation",
    ),
    "ponctuel_fin": SymbolSemantics(
        family="relief",
        passability=Passability.FREE,
        site="ponctuel",
        obviousness=3,
        label_fr="ponctuel fin",
        source="implementation",
    ),
    "courbe_de_niveau": SymbolSemantics(
        family="relief",
        passability=Passability.FREE,
        flags=frozenset(["courbe"]),
        label_fr="courbe de niveau",
        source="implementation",
    ),
    "ignorer": SymbolSemantics(
        family="mise_en_page",
        label_fr="ignorer",
        source="implementation",
    ),
}


def get_role_model(role_name: str) -> SymbolSemantics | None:
    """Retourne la sémantique du modèle de rôle, ou None si inconnu."""
    return ROLE_MODELS.get(role_name)


def list_role_names() -> list[str]:
    return list(ROLE_MODELS.keys())
