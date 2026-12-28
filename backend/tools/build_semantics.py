"""Génère les 4 fichiers JSON de sémantique des symboles CO.

Usage :
    python backend/tools/build_semantics.py [--out <dir>]

Sortie :
    <dir>/isom2017_2.json
    <dir>/issprom2019.json
    <dir>/isom2000.json
    <dir>/issom2007.json

Sources :
    docs/plan/A1_symboles_reference.md  (table de référence, source de données)
    backend/src/aitraceur/symbols/standards/crossref_isom2000.json
    backend/src/aitraceur/symbols/standards/crossref_issom2007.json
    backend/src/aitraceur/symbols/standards/isom2000.json
    backend/src/aitraceur/symbols/standards/issom2007.json
"""
import sys
sys.stdout.reconfigure(encoding='utf-8')

import argparse
import json
from pathlib import Path


# ---------------------------------------------------------------------------
# Répertoires
# ---------------------------------------------------------------------------
_REPO_ROOT = Path(__file__).resolve().parents[2]
_STANDARDS_DIR = _REPO_ROOT / "backend" / "src" / "aitraceur" / "symbols" / "standards"
_DEFAULT_OUT = _REPO_ROOT / "backend" / "src" / "aitraceur" / "symbols" / "semantics"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _entry(
    family: str,
    passability: str,
    speed,
    cross_penalty_s: float,
    line,
    site,
    obviousness,
    label_fr: str,
    flags: list,
    source: str,
) -> dict:
    """Construit un dict d'entrée sémantique canonique."""
    return {
        "family": family,
        "passability": passability,
        "speed": speed,
        "cross_penalty_s": cross_penalty_s,
        "line": line,
        "site": site,
        "obviousness": obviousness,
        "label_fr": label_fr,
        "flags": flags,
        "source": source,
    }


def _passability_fields(raw: str) -> tuple:
    """Convertit la colonne Passabilité A1 en (passability, cross_penalty_s)."""
    raw = raw.strip()
    if raw == "libre":
        return "libre", 0.0
    if raw == "libre (1 s)":
        return "lent", 1.0
    if raw.startswith("lent ("):
        # ex. "lent (3 s)"
        s = raw[len("lent ("):-len(" s)")]
        return "lent", float(s)
    if raw == "infranchissable":
        return "infranchissable", 0.0
    if raw == "interdit":
        return "interdit", 0.0
    if raw == "ouvre":
        return "ouvre", 0.0
    raise ValueError(f"Passabilité inconnue: {raw!r}")


def _E(
    key: str,
    family: str,
    passability_raw: str,
    speed,
    line,
    site,
    obviousness,
    label_fr: str,
    flags=None,
    source: str = "ISOM 2017-2",
) -> tuple:
    """Raccourci pour construire (key, entry)."""
    passability, cross_penalty_s = _passability_fields(passability_raw)
    return key, _entry(
        family=family,
        passability=passability,
        speed=speed,
        cross_penalty_s=cross_penalty_s,
        line=line,
        site=site,
        obviousness=obviousness,
        label_fr=label_fr,
        flags=flags or [],
        source=source,
    )


# ---------------------------------------------------------------------------
# ISOM 2017-2 (table A1 §2.1) — transcription intégrale
# ---------------------------------------------------------------------------
def _build_isom2017_2() -> dict:
    src = "ISOM 2017-2"
    rows = [
        _E("101/L",   "relief",       "libre",         None, None, None, None,  "contour",                              ["courbe"],            src),
        _E("101/P",   "mise_en_page",  "libre",         None, None, None, None,  "tiret de pente (contour)",             ["tiret_de_pente"],                    src),
        _E("102/L",   "relief",       "libre",         None, None, None, None,  "courbe maîtresse",                     ["courbe"],            src),
        _E("103/L",   "relief",       "libre",         None, None, None, None,  "courbe de forme",                      ["courbe"],            src),
        _E("103/P",   "mise_en_page",  "libre",         None, None, None, None,  "tiret de pente (courbe de forme)",     ["tiret_de_pente"],                    src),
        # Gabarits OCAD de la norme, absents de sa liste : sans ces lignes, une petite colline passait pour un tiret de pente.
        *(_E(f"{k}.2/P", "relief",    "libre",         None, None, "ponctuel",  4, "petite colline",                    [],                    "implementation") for k in (101, 103)),
        *(_E(f"{k}.3/P", "relief",    "libre",         None, None, "ponctuel",  4, "petite dépression",                 [],                    "implementation") for k in (101, 103)),
        _E("104/L",   "relief",       "lent (3 s)",    None, "L2", "extremite", 3, "talus",                             [],                    src),
        _E("104/P",   "relief",       "libre",         None, None, "ponctuel",  4, "talus, taille minimale",            [],                    src),
        _E("105/L",   "relief",       "lent (2 s)",    None, "L2", "extremite", 3, "levée de terre",                   [],                    src),
        _E("106/L",   "relief",       "libre",         None, "L3", "extremite", 3, "levée de terre ruinée",            [],                    "implementation"),
        _E("107/L",   "relief",       "lent (3 s)",    None, "L3", "extremite", 3, "ravine",                           [],                    "implementation"),
        _E("108/L",   "relief",       "libre",         None, "L3", "extremite", 3, "petite ravine",                    [],                    "implementation"),
        _E("109/P",   "relief",       "libre",         None, None, "ponctuel",  4, "petite butte",                     [],                    src),
        _E("110/P",   "relief",       "libre",         None, None, "ponctuel",  4, "butte allongée",                   [],                    src),
        _E("111/P",   "relief",       "libre",         None, None, "ponctuel",  4, "petite dépression",                [],                    src),
        _E("112/P",   "relief",       "libre",         None, None, "ponctuel",  4, "trou",                             [],                    src),
        _E("113/A",   "relief",       "libre",         "V2", None, None,        None, "terrain accidenté",             [],                    src),
        _E("113/P",   "mise_en_page",  "libre",         None, None, None,        None, "point de trame (terrain accidenté)", [],               src),
        _E("114/A",   "relief",       "libre",         "V3", None, None,        None, "terrain très accidenté",        [],                    src),
        _E("115/P",   "relief",       "libre",         None, None, "ponctuel",  4, "élément de relief particulier",    [],                    src),
        _E("201/A",   "roche",        "infranchissable", None, None, None,      None, "falaise, représentation en plan", [],                  src),
        _E("201/L",   "roche",        "infranchissable", None, "L3", "extremite", 3, "falaise infranchissable",        ["danger"],            "implementation"),
        _E("201/P",   "roche",        "infranchissable", None, None, "ponctuel",  4, "falaise infranchissable, taille minimale", ["danger"],  src),
        _E("202/L",   "roche",        "lent (10 s)",   None, "L3", "extremite", 3, "falaise franchissable",            [],                    "implementation"),
        _E("202/P",   "roche",        "libre",         None, None, "ponctuel",  4, "falaise franchissable, taille minimale", [],             src),
        _E("203/P",   "roche",        "libre",         None, None, "ponctuel",  4, "trou rocheux, grotte",             [],                    src),
        _E("204/P",   "roche",        "libre",         None, None, "ponctuel",  4, "rocher",                           [],                    src),
        _E("205/P",   "roche",        "libre",         None, None, "ponctuel",  4, "gros rocher",                      [],                    src),
        _E("206/A",   "roche",        "infranchissable", None, None, "petite_surface", 3, "rocher gigantesque",        [],                    src),
        _E("207/P",   "roche",        "libre",         None, None, "ponctuel",  4, "groupe de rochers",                [],                    src),
        _E("208/A",   "roche",        "libre",         "V2", None, None,        None, "champ de blocs",                [],                    src),
        _E("208/P",   "mise_en_page",  "libre",         None, None, None,        None, "triangle de trame (champ de blocs)", [],              src),
        _E("209/A",   "roche",        "libre",         "V3", None, None,        None, "champ de blocs dense",          [],                    src),
        _E("210/A",   "roche",        "libre",         "V3", None, None,        None, "sol pierreux, course ralentie", [],                    src),
        _E("210/P",   "mise_en_page",  "libre",         None, None, None,        None, "point de trame (sol pierreux)", [],                   src),
        _E("211/A",   "roche",        "libre",         "V4", None, None,        None, "sol pierreux, marche",          [],                    src),
        _E("212/A",   "roche",        "libre",         "V5", None, None,        None, "sol pierreux, progression difficile", [],             src),
        _E("213/A",   "roche",        "libre",         "V3", None, None,        None, "sol sablonneux",                [],                    src),
        _E("214/A",   "roche",        "libre",         "V2", None, None,        None, "dalle rocheuse",                [],                    src),
        _E("215/L",   "roche",        "lent (3 s)",    None, "L2", "extremite", 3, "tranchée",                         [],                    src),
        _E("301/A",   "eau",          "infranchissable", None, "L2", "coin",    2, "eau infranchissable",              [],                    src),
        _E("301/L",   "eau",          "libre",         None, None, None,        None, "trait de rive (eau infranchissable)", [],             src),
        _E("302/A",   "eau",          "libre",         "V4", "L2", "petite_surface", 2, "eau peu profonde franchissable", [],               src),
        _E("302/L",   "eau",          "libre",         None, None, None,        None, "trait de rive (eau peu profonde)", [],               src),
        _E("303/P",   "eau",          "libre",         None, None, "ponctuel",  4, "trou d'eau",                       [],                    src),
        _E("304/L",   "eau",          "lent (6 s)",    None, "L1", "jonction",  2, "cours d'eau franchissable",        [],                    src),
        _E("305/L",   "eau",          "lent (2 s)",    None, "L2", "jonction",  3, "petit cours d'eau franchissable",  [],                    src),
        _E("306/L",   "eau",          "libre",         None, "L3", "jonction",  3, "rigole, cours d'eau saisonnier",   [],                    src),
        _E("307/A",   "eau",          "infranchissable", None, "L3", None,      None, "marais infranchissable",        [],                    "implementation"),
        _E("307/L",   "eau",          "libre",         None, None, None,        None, "contour de marais (infranchissable)", [],             src),
        _E("308/A",   "eau",          "libre",         "V3", "L3", "petite_surface", 3, "marais",                      [],                    "implementation"),
        _E("308/P",   "eau",          "libre",         None, None, "ponctuel",  4, "marais, taille minimale",          [],                    src),
        _E("309/L",   "eau",          "libre",         None, "L3", "extremite", 3, "marais étroit",                   [],                    "implementation"),
        _E("310/A",   "eau",          "libre",         "V2", None, None,        None, "marais peu visible",            [],                    src),
        _E("310/P",   "eau",          "libre",         None, None, "ponctuel",  4, "marais peu visible, taille minimale", [],               src),
        _E("311/P",   "eau",          "libre",         None, None, "ponctuel",  4, "puits, fontaine",                  [],                    src),
        _E("312/P",   "eau",          "libre",         None, None, "ponctuel",  4, "source",                           [],                    src),
        _E("313/P",   "eau",          "libre",         None, None, "ponctuel",  4, "élément d'eau particulier",        [],                    src),
        _E("401/A",   "vegetation",   "libre",         "V1", "L2", "coin",      2, "terrain découvert",                ["ouvert"],            src),
        _E("402/A",   "vegetation",   "libre",         "V1", "L3", None,        None, "terrain découvert, arbres dispersés", [],            src),
        _E("403/A",   "vegetation",   "libre",         "V2", "L3", "coin",      3, "terrain découvert encombré",       ["ouvert"],            src),
        _E("404/A",   "vegetation",   "libre",         "V2", None, None,        None, "découvert encombré, arbres dispersés", [],           src),
        _E("405/A",   "vegetation",   "libre",         "V2", None, None,        None, "forêt",                         [],                    src),
        _E("406/A",   "vegetation",   "libre",         "V3", None, None,        None, "course ralentie",               [],                    src),
        _E("407/A",   "vegetation",   "libre",         "V3", None, None,        None, "course ralentie, bonne visibilité", [],              src),
        _E("408/A",   "vegetation",   "libre",         "V4", None, None,        None, "marche",                        [],                    src),
        _E("409/A",   "vegetation",   "libre",         "V4", None, None,        None, "marche, bonne visibilité",      [],                    src),
        _E("410/A",   "vegetation",   "libre",         "V5", None, None,        None, "progression difficile (franchissable ISOM 2017-2)", [], src),
        _E("410/L",   "vegetation",   "lent (15 s)",   None, "L2", "extremite", 3, "bande de végétation dense, largeur minimale", [],     src),
        _E("411/A",   "vegetation",   "infranchissable", None, None, None,      None, "végétation infranchissable (ISOM 2017 1re éd.)", [], src),
        _E("412/A",   "vegetation",   "libre",         "V2", "L3", "coin",      3, "culture",                          ["ouvert", "saisonnier"], src),
        _E("412/L",   "vegetation",   "libre",         None, None, None,        None, "contour de culture",            [],                    src),
        _E("413/A",   "vegetation",   "libre",         "V2", "L3", None,        None, "verger",                        [],                    src),
        _E("414/A",   "vegetation",   "libre",         "V3", "L3", None,        None, "vigne",                         ["directionnel"],       src),
        _E("415/L",   "vegetation",   "libre",         None, "L3", "coin",      3, "limite de culture nette",          [],                    src),
        _E("416/L",   "vegetation",   "libre",         None, "L3", "coin",      3, "limite de végétation nette",       [],                    src),
        _E("417/P",   "vegetation",   "libre",         None, None, "ponctuel",  3, "arbre remarquable",                [],                    src),
        _E("418/P",   "vegetation",   "libre",         None, None, "ponctuel",  4, "buisson ou petit arbre remarquable", [],                 src),
        _E("419/P",   "vegetation",   "libre",         None, None, "ponctuel",  4, "élément de végétation particulier", [],                   src),
        _E("501/A",   "chemin",       "libre",         "V1", "L1", "coin",      2, "zone pavée",                       ["ouvert"],            src),
        _E("501/L",   "chemin",       "libre",         None, None, None,        None, "bord de zone pavée",            [],                    src),
        _E("502/A",   "chemin",       "libre",         "V1", None, None,        None, "route à deux chaussées (emprise)", ["circulation"],    src),
        _E("502/L",   "chemin",       "libre",         "V1", "L1", "jonction",  2, "route large",                      ["route"],             src),
        _E("503/L",   "chemin",       "libre",         "V1", "L1", "jonction",  2, "route",                            [],                    src),
        _E("504/L",   "chemin",       "libre",         "V1", "L1", "jonction",  2, "chemin carrossable",               [],                    src),
        _E("505/L",   "chemin",       "libre",         "V1", "L1", "jonction",  2, "chemin",                           [],                    src),
        _E("506/L",   "chemin",       "libre",         "V1", "L1", "jonction",  2, "sentier",                          [],                    src),
        _E("507/L",   "chemin",       "libre",         "V2", "L2", "jonction",  3, "sentier peu visible",              [],                    src),
        _E("508/A",   "chemin",       "libre",         "V2", None, None,        None, "layon (emprise)",               [],                    src),
        _E("508/L",   "chemin",       "libre",         "V2", "L2", "jonction",  3, "layon",                            [],                    src),
        # La couleur du fond dit la vitesse : jaune, course aisée ; vert 30 %, ralentie ; vert 60 %, marche.
        *(_E(f"508.{k}/L", "chemin",  "libre",         "V1", "L2", "jonction",  3, "layon, course aisée",              [],                    src) for k in (1, 6, 10)),
        *(_E(f"508.{k}/L", "chemin",  "libre",         "V3", "L2", "jonction",  3, "layon, course ralentie",           [],                    src) for k in (2, 7)),
        *(_E(f"508.{k}/L", "chemin",  "libre",         "V4", "L2", "jonction",  3, "layon, marche",                    [],                    src) for k in (3, 8)),
        _E("509/A",   "ouvrage",      "libre",         None, None, None,        None, "emprise de voie ferrée",        ["voie_ferree"],        src),
        _E("509/L",   "ouvrage",      "libre",         None, "L1", None,        None, "voie ferrée",                   ["voie_ferree"],        src),
        _E("510/L",   "ouvrage",      "libre",         None, "L1", None,        None, "ligne électrique, téléphérique", [],                   src),
        _E("511/A",   "ouvrage",      "libre",         None, None, None,        None, "ligne électrique majeure (emprise)", [],               src),
        _E("511/L",   "ouvrage",      "libre",         None, "L1", None,        None, "ligne électrique majeure",      [],                    src),
        _E("512/L",   "ouvrage",      "ouvre",         None, None, "extremite", 2, "pont, tunnel",                     [],                    src),
        _E("512/P",   "ouvrage",      "ouvre",         None, None, "ponctuel",  2, "pont, passerelle",                 [],                    src),
        _E("513/L",   "ouvrage",      "lent (5 s)",    None, "L1", "coin",      2, "mur",                              [],                    src),
        _E("514/L",   "ouvrage",      "libre (1 s)",   None, "L3", "coin",      3, "mur ruiné",                        [],                    src),
        _E("515/L",   "ouvrage",      "infranchissable", None, "L1", "coin",    2, "mur infranchissable",              [],                    src),
        _E("516/L",   "ouvrage",      "lent (5 s)",    None, "L1", "coin",      2, "clôture",                          [],                    src),
        _E("517/L",   "ouvrage",      "libre (1 s)",   None, "L3", "coin",      3, "clôture ruinée",                   [],                    "implementation"),
        _E("518/L",   "ouvrage",      "infranchissable", None, "L1", "coin",    2, "clôture infranchissable",          [],                    src),
        _E("519/P",   "ouvrage",      "ouvre",         None, None, "ponctuel",  3, "point de passage",                 [],                    src),
        _E("520/A",   "interdit",     "interdit",      None, None, None,        None, "zone interdite",                [],                    src),
        _E("520/L",   "interdit",     "libre",         None, None, None,        None, "trait de limite (zone interdite)", [],                 src),
        _E("521/A",   "batiment",     "infranchissable", None, "L1", "coin",    1, "bâtiment",                         [],                    src),
        _E("521/L",   "batiment",     "libre",         None, None, None,        None, "contour de bâtiment",           [],                    src),
        _E("521/P",   "batiment",     "infranchissable", None, None, "ponctuel", 2, "bâtiment, taille minimale",       [],                    src),
        _E("522/A",   "batiment",     "libre",         "V1", None, "coin",      2, "auvent, passage couvert",          [],                    src),
        _E("522/L",   "batiment",     "libre",         None, None, None,        None, "contour d'auvent",              [],                    src),
        _E("523/L",   "batiment",     "libre",         None, None, "coin",      3, "ruine",                            [],                    src),
        _E("523/P",   "batiment",     "libre",         None, None, "ponctuel",  3, "ruine, taille minimale",           [],                    src),
        _E("524/P",   "ouvrage",      "libre",         None, None, "ponctuel",  3, "grande tour",                      [],                    src),
        _E("525/P",   "ouvrage",      "libre",         None, None, "ponctuel",  3, "petite tour, affût",               [],                    src),
        _E("526/P",   "ouvrage",      "libre",         None, None, "ponctuel",  4, "cairn, borne, petit monument",     [],                    src),
        _E("527/P",   "ouvrage",      "libre",         None, None, "ponctuel",  3, "mangeoire",                        [],                    src),
        _E("528/L",   "ouvrage",      "lent (2 s)",    None, "L2", "coin",      3, "élément linéaire particulier",     [],                    "implementation"),
        _E("529/L",   "ouvrage",      "infranchissable", None, "L2", "coin",    3, "élément linéaire infranchissable", [],                    "implementation"),
        _E("530/P",   "ouvrage",      "libre",         None, None, "ponctuel",  3, "élément particulier (cercle)",     [],                    src),
        _E("531/P",   "ouvrage",      "libre",         None, None, "ponctuel",  3, "élément particulier (croix)",      [],                    src),
        _E("532/L",   "chemin",       "libre",         "V3", "L1", "extremite", 2, "escalier",                         [],                    src),
    ]
    return dict(rows)


# ---------------------------------------------------------------------------
# ISSprOM 2019 (table A1 §2.2) — transcription intégrale
# ---------------------------------------------------------------------------
def _build_issprom2019() -> dict:
    src = "ISSprOM 2019"
    rows = [
        _E("101/L",   "relief",       "libre",         None, None, None,        None, "contour",                              ["courbe"],            src),
        _E("101/P",   "mise_en_page",  "libre",         None, None, None,        None, "tiret de pente (contour)",             ["tiret_de_pente"],                    src),
        _E("102/L",   "relief",       "libre",         None, None, None,        None, "courbe maîtresse",                     ["courbe"],            src),
        _E("102/P",   "mise_en_page",  "libre",         None, None, None,        None, "tiret de pente (courbe maîtresse)",    ["tiret_de_pente"],                    src),
        _E("103/L",   "relief",       "libre",         None, None, None,        None, "courbe de forme",                      ["courbe"],            src),
        _E("103/P",   "mise_en_page",  "libre",         None, None, None,        None, "tiret de pente (courbe de forme)",     ["tiret_de_pente"],                    src),
        _E("104/L",   "relief",       "lent (3 s)",    None, "L2", "extremite", 3, "talus",                                   [],                    src),
        _E("105/L",   "relief",       "lent (2 s)",    None, "L2", "extremite", 3, "levée de terre",                         [],                    src),
        _E("107/L",   "relief",       "lent (3 s)",    None, "L3", "extremite", 3, "ravine",                                  [],                    "implementation"),
        _E("108/L",   "relief",       "libre",         None, "L3", "extremite", 3, "petite ravine",                           [],                    "implementation"),
        _E("109/P",   "relief",       "libre",         None, None, "ponctuel",  4, "petite butte",                            [],                    src),
        _E("110/P",   "relief",       "libre",         None, None, "ponctuel",  4, "butte allongée",                          [],                    src),
        _E("111/P",   "relief",       "libre",         None, None, "ponctuel",  4, "petite dépression",                      [],                    src),
        _E("112/P",   "relief",       "libre",         None, None, "ponctuel",  4, "trou",                                    [],                    src),
        _E("113/A",   "relief",       "libre",         "V2", None, None,        None, "terrain accidenté",                    [],                    src),
        _E("113/P",   "mise_en_page",  "libre",         None, None, None,        None, "point de trame (terrain accidenté)",   [],                    src),
        _E("115/P",   "relief",       "libre",         None, None, "ponctuel",  4, "élément de relief particulier",           [],                    src),
        _E("201/L",   "roche",        "infranchissable", None, "L3", "extremite", 3, "falaise infranchissable",               ["danger"],            "implementation"),
        _E("201/P",   "roche",        "infranchissable", None, None, "ponctuel",  4, "falaise infranchissable, taille minimale", ["danger"],         src),
        _E("202/L",   "roche",        "lent (10 s)",   None, "L3", "extremite", 3, "falaise franchissable",                   [],                    "implementation"),
        _E("202/P",   "roche",        "libre",         None, None, "ponctuel",  4, "falaise franchissable, taille minimale",  [],                    src),
        _E("203/P",   "roche",        "libre",         None, None, "ponctuel",  4, "trou rocheux, grotte",                    [],                    src),
        _E("204/P",   "roche",        "libre",         None, None, "ponctuel",  4, "rocher",                                  [],                    src),
        _E("205/P",   "roche",        "libre",         None, None, "ponctuel",  4, "gros rocher",                             [],                    src),
        _E("206/A",   "roche",        "infranchissable", None, None, "petite_surface", 3, "rocher gigantesque, pilier rocheux", [],                  src),
        _E("207/P",   "roche",        "libre",         None, None, "ponctuel",  4, "groupe de rochers",                       [],                    src),
        _E("208/A",   "roche",        "libre",         "V2", None, None,        None, "champ de blocs",                       [],                    src),
        _E("208/P",   "mise_en_page",  "libre",         None, None, None,        None, "triangle de trame (champ de blocs)",   [],                    src),
        _E("210/A",   "roche",        "libre",         "V3", None, None,        None, "sol pierreux, course ralentie",         [],                    src),
        _E("210/P",   "mise_en_page",  "libre",         None, None, None,        None, "point de trame (sol pierreux)",        [],                    src),
        _E("213/A",   "roche",        "libre",         "V3", None, None,        None, "sol sablonneux",                        [],                    src),
        _E("214/A",   "roche",        "libre",         "V2", None, None,        None, "dalle rocheuse",                        [],                    src),
        _E("301/A",   "eau",          "infranchissable", None, "L2", "coin",    2, "eau infranchissable",                     [],                    src),
        _E("301/L",   "eau",          "libre",         None, None, None,        None, "trait de rive (eau infranchissable)",   [],                    src),
        _E("302/A",   "eau",          "libre",         "V4", "L2", "petite_surface", 2, "eau peu profonde franchissable",     [],                    src),
        _E("302/L",   "eau",          "libre",         None, None, None,        None, "trait de rive (eau peu profonde)",     [],                    src),
        _E("303/P",   "eau",          "libre",         None, None, "ponctuel",  4, "trou d'eau",                              [],                    src),
        _E("305/L",   "eau",          "lent (2 s)",    None, "L2", "jonction",  3, "petit cours d'eau franchissable",         [],                    src),
        _E("306/L",   "eau",          "libre",         None, "L3", "jonction",  3, "rigole, cours d'eau saisonnier",          [],                    src),
        _E("307/A",   "eau",          "infranchissable", None, "L3", None,      None, "marais infranchissable",               [],                    "implementation"),
        _E("307/L",   "eau",          "libre",         None, None, None,        None, "contour de marais (infranchissable)",  [],                    src),
        _E("308/A",   "eau",          "libre",         "V3", "L3", "petite_surface", 3, "marais",                            [],                    "implementation"),
        _E("308/P",   "eau",          "libre",         None, None, "ponctuel",  4, "marais, taille minimale",                 [],                    src),
        _E("309/L",   "eau",          "libre",         None, "L3", "extremite", 3, "marais étroit",                          [],                    "implementation"),
        _E("310/A",   "eau",          "libre",         "V2", None, None,        None, "marais peu visible",                   [],                    src),
        _E("310/P",   "eau",          "libre",         None, None, "ponctuel",  4, "marais peu visible, taille minimale",     [],                    src),
        _E("311/P",   "eau",          "libre",         None, None, "ponctuel",  4, "puits, fontaine",                         [],                    src),
        _E("312/P",   "eau",          "libre",         None, None, "ponctuel",  4, "source",                                  [],                    src),
        _E("313/P",   "eau",          "libre",         None, None, "ponctuel",  4, "élément d'eau particulier",               [],                    src),
        _E("401/A",   "vegetation",   "libre",         "V1", "L2", "coin",      2, "terrain découvert",                      ["ouvert"],            src),
        _E("402/A",   "vegetation",   "libre",         "V1", "L3", None,        None, "terrain découvert, arbres dispersés",  [],                   src),
        _E("403/A",   "vegetation",   "libre",         "V2", "L3", "coin",      3, "terrain découvert encombré",             ["ouvert"],            src),
        _E("404/A",   "vegetation",   "libre",         "V2", None, None,        None, "découvert encombré, arbres dispersés", [],                   src),
        _E("405/A",   "vegetation",   "libre",         "V2", None, None,        None, "forêt",                                [],                    src),
        _E("406/A",   "vegetation",   "libre",         "V3", None, None,        None, "course ralentie",                      [],                    src),
        _E("406/L",   "vegetation",   "lent (4 s)",    None, "L3", None,        None, "bande de végétation lente, largeur minimale", [],            src),
        _E("407/A",   "vegetation",   "libre",         "V3", None, None,        None, "course ralentie, bonne visibilité",    [],                    src),
        _E("408/A",   "vegetation",   "libre",         "V4", None, None,        None, "marche",                               [],                    src),
        _E("408/L",   "vegetation",   "lent (10 s)",   None, "L3", None,        None, "bande de végétation dense, largeur minimale", [],            src),
        _E("409/A",   "vegetation",   "libre",         "V4", None, None,        None, "marche, bonne visibilité",             [],                    src),
        _E("410/A",   "vegetation",   "infranchissable", None, None, None,      None, "végétation INFRANCHISSABLE (ISSprOM 2019)", [],               src),
        _E("410/L",   "vegetation",   "infranchissable", None, "L2", "coin",    3, "haie infranchissable",                   [],                    src),
        _E("412/A",   "vegetation",   "libre",         "V2", "L3", "coin",      3, "culture",                                ["ouvert", "saisonnier"], src),
        _E("412/L",   "vegetation",   "libre",         None, None, None,        None, "contour de culture",                  [],                    src),
        _E("413/A",   "vegetation",   "libre",         "V2", "L3", None,        None, "verger",                              [],                    src),
        _E("414/A",   "vegetation",   "libre",         "V3", "L3", None,        None, "vigne",                               ["directionnel"],       src),
        _E("415/L",   "vegetation",   "libre",         None, "L3", "coin",      3, "limite de culture nette",                [],                    src),
        _E("416/L",   "vegetation",   "libre",         None, "L3", "coin",      3, "limite de végétation nette",             [],                    src),
        _E("417/P",   "vegetation",   "libre",         None, None, "ponctuel",  3, "arbre remarquable",                      [],                    src),
        _E("418/P",   "vegetation",   "libre",         None, None, "ponctuel",  4, "buisson ou petit arbre remarquable",     [],                    src),
        _E("419/P",   "vegetation",   "libre",         None, None, "ponctuel",  4, "élément de végétation particulier",      [],                    src),
        _E("501/A",   "chemin",       "libre",         "V1", "L1", "coin",      2, "zone pavée",                             ["ouvert"],            src),
        _E("501/L",   "chemin",       "libre",         None, None, None,        None, "bord de zone pavée",                  [],                    src),
        _E("505/L",   "chemin",       "libre",         "V1", "L1", "jonction",  2, "sentier ou chemin non pavé",             [],                    src),
        _E("506/L",   "chemin",       "libre",         "V1", "L1", "jonction",  2, "sentier",                                [],                    src),
        _E("507/L",   "chemin",       "libre",         "V2", "L2", "jonction",  3, "sentier peu visible",                    [],                    src),
        _E("508/L",   "chemin",       "libre",         "V2", "L2", "jonction",  3, "layon",                                  [],                    src),
        _E("509/A",   "ouvrage",      "libre",         None, None, None,        None, "emprise de voie ferrée",              ["voie_ferree"],        src),
        _E("509/L",   "ouvrage",      "libre",         None, "L1", None,        None, "voie ferrée, tramway",                ["voie_ferree"],        src),
        _E("510/L",   "ouvrage",      "libre",         None, "L1", None,        None, "ligne électrique, téléphérique",     [],                    src),
        _E("511/L",   "ouvrage",      "libre",         None, "L1", None,        None, "ligne électrique majeure",            [],                    src),
        _E("512/L",   "ouvrage",      "ouvre",         None, None, "extremite", 2, "pont, passage souterrain, tunnel",      ["multi_niveaux"],       src),
        _E("513/L",   "ouvrage",      "lent (4 s)",    None, "L1", "coin",      2, "mur franchissable",                     [],                    src),
        _E("515/L",   "ouvrage",      "infranchissable", None, "L1", "coin",    2, "mur infranchissable",                   [],                    src),
        _E("516/L",   "ouvrage",      "lent (4 s)",    None, "L1", "coin",      2, "clôture ou barrière franchissable",    [],                    src),
        _E("518/L",   "ouvrage",      "infranchissable", None, "L1", "coin",    2, "clôture infranchissable",               [],                    src),
        _E("519/P",   "ouvrage",      "ouvre",         None, None, "ponctuel",  3, "point de passage",                      [],                    src),
        _E("520/A",   "interdit",     "interdit",      None, None, None,        None, "zone interdite",                     [],                    src),
        _E("520/L",   "interdit",     "libre",         None, None, None,        None, "trait de limite (zone interdite)",   [],                    src),
        _E("521/A",   "batiment",     "infranchissable", None, "L1", "coin",    1, "bâtiment",                              [],                    src),
        _E("521/L",   "batiment",     "libre",         None, None, None,        None, "contour de bâtiment",                [],                    src),
        _E("521/P",   "batiment",     "infranchissable", None, None, "ponctuel", 2, "bâtiment, taille minimale",            [],                    src),
        _E("522/A",   "batiment",     "libre",         "V1", None, "coin",      2, "auvent, passage couvert",               [],                    src),
        _E("522/L",   "batiment",     "libre",         None, None, None,        None, "contour d'auvent",                   [],                    src),
        _E("522/P",   "batiment",     "infranchissable", None, None, "ponctuel", 3, "pilier",                               [],                    "IOF Control Descriptions 2024, 5.11"),
        _E("524/P",   "ouvrage",      "libre",         None, None, "ponctuel",  3, "grande tour",                           [],                    src),
        _E("525/P",   "ouvrage",      "libre",         None, None, "ponctuel",  3, "petite tour, affût",                    [],                    src),
        _E("526/P",   "ouvrage",      "libre",         None, None, "ponctuel",  4, "cairn, borne, petit monument",          [],                    src),
        _E("527/P",   "ouvrage",      "libre",         None, None, "ponctuel",  3, "mangeoire",                             [],                    src),
        _E("528/L",   "ouvrage",      "lent (2 s)",    None, "L2", "coin",      3, "élément linéaire particulier",          [],                    "implementation"),
        _E("529/L",   "ouvrage",      "infranchissable", None, "L2", "coin",    3, "élément linéaire infranchissable",      [],                    "implementation"),
        _E("530/P",   "ouvrage",      "libre",         None, None, "ponctuel",  3, "élément particulier (cercle)",          [],                    src),
        _E("531/P",   "ouvrage",      "libre",         None, None, "ponctuel",  3, "élément particulier (croix)",           [],                    src),
        _E("532/L",   "chemin",       "libre",         "V3", "L1", "extremite", 2, "escalier",                              [],                    src),
        # Ajouté à la norme en février 2024 : « cannot be crossed at full speed ». La classe V3 est
        # notre lecture, la norme ne donne pas de pourcentage.
        _E("533/A",   "ouvrage",      "libre",         "V3", None, None,        None, "zone avec obstacles",                   [],                    "ISSprOM 2019-2 (2024)"),
    ]
    return dict(rows)


# ---------------------------------------------------------------------------
# Surimpression (700) : seuls ces symboles changent le terrain ; les autres dessinent le circuit
# ---------------------------------------------------------------------------
def _closed(label_fr: str) -> tuple:
    return ("interdit", "interdit", None, None, label_fr)


_SECTION = ("ouvrage", "ouvre", "extremite", 2, "section de passage")
_POINT = ("ouvrage", "ouvre", "ponctuel", 3, "point de passage")

_OVERPRINT = {
    "ISOM 2017-2": {
        "708/L": _closed("limite hors-limites"), "709/A": _closed("zone hors limites"),
        "710/P": _POINT, "711/L": _closed("itinéraire interdit"),
        "711/P": _closed("itinéraire interdit (point)"),
    },
    "ISSprOM 2019": {
        "708/L": _closed("limite hors-limites"), "709/A": _closed("zone hors limites"),
        "710/L": _SECTION, "710/P": _POINT, "714/A": _closed("zone temporairement fermée"),
        "714/P": _closed("zone temporairement fermée (point)"),
    },
    "ISOM 2000": {
        "707/L": _closed("limite infranchissable"), "708/P": _POINT,
        "709/A": _closed("zone hors limites"), "710/A": _closed("zone dangereuse"),
        "711/P": _closed("itinéraire interdit"),
    },
    "ISSOM 2007": {
        "707/L": _closed("limite infranchissable"), "708/L": _SECTION, "708/P": _POINT,
        "709/A": _closed("zone hors limites (ISSOM 2007)"),
        "714/A": _closed("zone temporairement fermée"),
    },
}


def _overprint(standard: str) -> dict:
    return dict(
        _E(key, family, passability, None, None, site, obviousness, label_fr, [], standard)
        for key, (family, passability, site, obviousness, label_fr) in _OVERPRINT[standard].items()
    )


# ---------------------------------------------------------------------------
# Génération des normes anciennes par crossref + exceptions
# ---------------------------------------------------------------------------

def _kind_to_type(kind: str) -> str | None:
    """Convertit le kind OOM (A/L/P/C/T) en type de clé sémantique."""
    if kind in ("A", "C"):
        return "A"
    if kind == "L":
        return "L"
    if kind == "P":
        return "P"
    # T (texte), ignoré
    return None


def _lookup_sem(target_code: str, target_kind: str, sem_table: dict) -> dict | None:
    """Cherche la sémantique d'un code cible dans sem_table.

    Extrait le numéro principal du code cible, puis cherche la clé
    '<principal>/<type>' dans sem_table.
    Pour les C (combined → A), tente A d'abord, puis L.
    """
    principal = target_code.split(".")[0]
    t = _kind_to_type(target_kind)
    if t is None:
        return None

    # Pour les symboles C (combined), prendre A si disponible, sinon L
    if target_kind == "C":
        key_a = f"{principal}/A"
        key_l = f"{principal}/L"
        return sem_table.get(key_a) or sem_table.get(key_l)

    key = f"{principal}/{t}"
    return sem_table.get(key)


def _build_old_norm(
    old_symbols_path: Path,
    crossref_path: Path,
    new_sem_table: dict,
    exceptions: dict,
    old_source_name: str,
) -> dict:
    """Génère la table sémantique d'une ancienne norme.

    Paramètres :
        old_symbols_path : fichier JSON de la norme ancienne (liste de symboles)
        crossref_path    : crossref ancien→nouveau (code → code)
        new_sem_table    : table sémantique de la norme actuelle correspondante
        exceptions       : dict clé→entry pour les cas ambigus (override)
        old_source_name  : nom court de la norme ancienne pour les messages
    """
    with open(old_symbols_path, encoding="utf-8") as f:
        old_data = json.load(f)
    with open(crossref_path, encoding="utf-8") as f:
        crossref = json.load(f)

    # Construire un index code→kind pour la norme ancienne
    old_index: dict[str, str] = {s["code"]: s["kind"] for s in old_data["symbols"]}

    result: dict[str, dict] = {}
    skipped = []

    for sym in old_data["symbols"]:
        code = sym["code"]
        kind = sym["kind"]

        # Type géographique — ignorer T (texte/étiquette)
        geo_type = _kind_to_type(kind)
        if geo_type is None:
            continue

        # Clé dans la table résultat : numéro principal + / + type
        principal = code.split(".")[0]
        result_key = f"{principal}/{geo_type}"

        # Exception explicite (priorité maximale)
        if result_key in exceptions:
            result[result_key] = exceptions[result_key]
            continue

        # Clé précise (ex. "526.2/A") dans les exceptions
        precise_key = f"{code}/{geo_type}"
        if precise_key in exceptions and precise_key != result_key:
            result[precise_key] = exceptions[precise_key]
            # La clé générale sera gérée séparément via result_key

        # Chercher dans le crossref (d'abord code exact, puis tronqué au 1er niveau)
        target_code = crossref.get(code) or crossref.get(principal)
        if target_code is None:
            skipped.append((code, kind, "pas dans le crossref"))
            continue

        # Chercher la sémantique dans la table cible
        sem = _lookup_sem(target_code, kind, new_sem_table)
        if sem is None:
            skipped.append((code, kind, f"clé introuvable pour target={target_code}"))
            continue

        # Ne pas écraser une exception déjà placée sur la clé générale
        if result_key not in result:
            result[result_key] = sem

    # Injecter toutes les exceptions (y compris les clés précises absentes des symboles)
    for exc_key, exc_val in exceptions.items():
        result[exc_key] = exc_val

    if skipped:
        print(f"[{old_source_name}] symboles sans correspondance ({len(skipped)}):", file=sys.stderr)
        for code, kind, reason in skipped:
            print(f"  {code}/{kind} : {reason}", file=sys.stderr)

    return result


# ---------------------------------------------------------------------------
# Exceptions ISOM 2000 (A1 §4.1)
# ---------------------------------------------------------------------------
def _exceptions_isom2000() -> dict:
    src_impl = "implementation"
    src_i2000 = "ISOM 2000"

    def exc(family, passability_raw, speed, line, site, obviousness, label_fr, flags=None, source=src_impl):
        p, cp = _passability_fields(passability_raw)
        return _entry(family, p, speed, cp, line, site, obviousness, label_fr, flags or [], source)

    return {
        # 411/A : Forest runnable in one direction (3 variantes → valeur médiane V4)
        "411/A": exc("vegetation", "libre", "V4", None, None, None,
                     "forêt praticable dans une direction", ["directionnel"]),
        # 501/A et 501/L : Motorway → infranchissable, circulation
        "501/A": exc("chemin", "infranchissable", None, None, None, None,
                     "autoroute (surface)", ["circulation"]),
        "501/L": exc("chemin", "infranchissable", None, None, None, None,
                     "autoroute (bord)", ["circulation"]),
        # 526/A : Building → batiment, infranchissable (clé générale la plus restrictive)
        "526/A": exc("batiment", "infranchissable", None, "L1", "coin", 1,
                     "bâtiment (ISOM 2000)"),
        # 526/P : Building, minimum size
        "526/P": exc("batiment", "infranchissable", None, None, "ponctuel", 2,
                     "bâtiment, taille minimale (ISOM 2000)"),
        # 527/A : Settlement → interdit
        "527/A": exc("interdit", "interdit", None, None, None, None,
                     "agglomération (zone interdite)"),
        # 528/A : Permanently out of bounds → interdit (source ISOM 2000)
        "528/A": exc("interdit", "interdit", None, None, None, None,
                     "zone définitivement interdite", source=src_i2000),
        # 530/L : Ruin (et variante "no dashes") → comme 523/L ISOM 2017-2
        "530/L": exc("batiment", "libre", None, None, "coin", 3,
                     "ruine (ISOM 2000)"),
        # 531/L : Firing range → ouvrage, libre, danger
        "531/L": exc("ouvrage", "libre", None, None, None, None,
                     "champ de tir", ["danger"]),
        # 532/P : Grave → ouvrage, ponctuel, évidence 4
        "532/P": exc("ouvrage", "libre", None, None, "ponctuel", 4,
                     "tombe"),
    }


# ---------------------------------------------------------------------------
# Exceptions ISSOM 2007 (A1 §4.2)
# ---------------------------------------------------------------------------
def _exceptions_issom2007() -> dict:
    src_impl = "implementation"
    src_issom = "ISSOM 2007"

    def exc(family, passability_raw, speed, line, site, obviousness, label_fr, flags=None, source=src_impl):
        p, cp = _passability_fields(passability_raw)
        return _entry(family, p, speed, cp, line, site, obviousness, label_fr, flags or [], source)

    return {
        # 410/A : Vegetation very difficult to run → V5, FRANCHISSABLE (piège!)
        "410/A": exc("vegetation", "libre", "V5", None, None, None,
                     "végétation très difficile (ISSOM 2007, franchissable)"),
        # 410/L : même piège, bande lent 15s
        "410/L": exc("vegetation", "lent (15 s)", None, "L2", None, None,
                     "bande de végétation très difficile (ISSOM 2007)"),
        # 526/A : Building (526.1) → clé générale = sens le plus restrictif
        "526/A": exc("batiment", "infranchissable", None, "L1", "coin", 1,
                     "bâtiment (ISSOM 2007)"),
        # 526.2/A : Canopy → libre, V1, auvent (clé précise)
        "526.2/A": exc("batiment", "libre", "V1", None, "coin", 2,
                       "auvent (ISSOM 2007)"),
        # 526/P : Building, minimum size
        "526/P": exc("batiment", "infranchissable", None, None, "ponctuel", 2,
                     "bâtiment, taille minimale (ISSOM 2007)"),
        # 526.3/P : Pillar → emplacement de poste depuis les définitions de postes 2024 (5.11)
        "526.3/P": exc("batiment", "infranchissable", None, None, "ponctuel", 3,
                       "pilier (ISSOM 2007)"),
        # 529/L : Paved road; step; stairway → règle de largeur de trait (§2.5)
        #   Clé générale : famille chemin, libre, V1, L1, jonction, évidence 2
        "529/L": exc("chemin", "libre", "V1", "L1", "jonction", 2,
                     "chemin pavé / bord de zone pavée / escalier (ISSOM 2007)"),
        # 519/A : Passable wall, plan shape → ouvrage, libre, V4
        "519/A": exc("ouvrage", "libre", "V4", None, None, None,
                     "mur franchissable, plan (ISSOM 2007)"),
        # 521/A : Impassable wall, plan shape → ouvrage, infranchissable
        "521/A": exc("ouvrage", "infranchissable", None, None, None, None,
                     "mur infranchissable, plan (ISSOM 2007)"),
        # 528/A : Area with forbidden access → interdit (source ISSOM 2007)
        "528/A": exc("interdit", "interdit", None, None, None, None,
                     "zone interdite (ISSOM 2007)", source=src_issom),
    }


# ---------------------------------------------------------------------------
# Point d'entrée
# ---------------------------------------------------------------------------
def main() -> None:
    parser = argparse.ArgumentParser(description="Génère les 4 JSON de sémantique CO")
    parser.add_argument(
        "--out",
        type=Path,
        default=_DEFAULT_OUT,
        help=f"Répertoire de sortie (défaut : {_DEFAULT_OUT})",
    )
    args = parser.parse_args()

    out_dir: Path = args.out
    out_dir.mkdir(parents=True, exist_ok=True)

    # --- ISOM 2017-2 ---
    isom2017 = _build_isom2017_2()
    isom2017.update(_overprint("ISOM 2017-2"))
    _write(out_dir / "isom2017_2.json", isom2017)

    # --- ISSprOM 2019 ---
    issprom = _build_issprom2019()
    issprom.update(_overprint("ISSprOM 2019"))
    _write(out_dir / "issprom2019.json", issprom)

    # --- ISOM 2000 ---
    isom2000 = _build_old_norm(
        old_symbols_path=_STANDARDS_DIR / "isom2000.json",
        crossref_path=_STANDARDS_DIR / "crossref_isom2000.json",
        new_sem_table=isom2017,
        exceptions=_exceptions_isom2000(),
        old_source_name="ISOM 2000",
    )
    isom2000.update(_overprint("ISOM 2000"))
    _write(out_dir / "isom2000.json", isom2000)

    # --- ISSOM 2007 ---
    issom2007 = _build_old_norm(
        old_symbols_path=_STANDARDS_DIR / "issom2007.json",
        crossref_path=_STANDARDS_DIR / "crossref_issom2007.json",
        new_sem_table=issprom,
        exceptions=_exceptions_issom2007(),
        old_source_name="ISSOM 2007",
    )
    issom2007.update(_overprint("ISSOM 2007"))
    _write(out_dir / "issom2007.json", issom2007)

    print(f"4 fichiers JSON écrits dans {out_dir}")
    print(f"  isom2017_2.json  : {len(isom2017)} entrées")
    print(f"  issprom2019.json : {len(issprom)} entrées")
    print(f"  isom2000.json    : {len(isom2000)} entrées")
    print(f"  issom2007.json   : {len(issom2007)} entrées")


def _write(path: Path, data: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
    print(f"Écrit : {path} ({len(data)} entrées)")


if __name__ == "__main__":
    main()
