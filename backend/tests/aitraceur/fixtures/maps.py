"""
Cartes d'essai synthétiques pour les tests de Phase 2.
Coordonnées en mètres, carte non géoréférencée (epsg=null).
Réutilisées jusqu'en phase 6.
"""

from __future__ import annotations

import hashlib
import json

from aitraceur.mapmodel.package import MAP_PACKAGE_SCHEMA


# ---------------------------------------------------------------------------
# Helpers internes
# ---------------------------------------------------------------------------

def _rect(xmin: float, ymin: float, xmax: float, ymax: float) -> list:
    """Anneau extérieur d'un rectangle (5 points, sens anti-horaire)."""
    return [
        [xmin, ymin],
        [xmax, ymin],
        [xmax, ymax],
        [xmin, ymax],
        [xmin, ymin],
    ]


def _closed_line(*pts: tuple[float, float]) -> list:
    """Ligne fermée (dernier point = premier)."""
    coords = list(pts)
    if coords[-1] != coords[0]:
        coords.append(coords[0])
    return coords


def _make_package(
    *,
    standard: str,
    scale: int,
    symbols: list[dict],
    objects: list[dict],
) -> dict:
    """Construit un dict paquet de carte minimal non géoréférencé."""
    sym_lookup: dict[int, dict] = {s["sym_num"]: s for s in symbols}

    # Calcul bbox
    xs, ys = [], []
    for obj in objects:
        _collect_xy(obj["c"], xs, ys)
    xmin = min(xs) if xs else 0.0
    ymin = min(ys) if ys else 0.0
    xmax = max(xs) if xs else 0.0
    ymax = max(ys) if ys else 0.0

    return {
        "schema": MAP_PACKAGE_SCHEMA,
        "source": {
            "format": "synthetic",
            "file_name": f"{standard.lower()}_test.json",
            # Une empreinte par carte : l'API range les paquets par empreinte.
            "sha256": hashlib.sha256(
                json.dumps([standard, scale, symbols, objects], sort_keys=True).encode()
            ).hexdigest(),
            "parser": "fixtures/maps.py",
            "ocad_version": None,
        },
        "georef": {
            "georeferenced": False,
            "epsg": None,
            "scale": scale,
            "easting": 0.0,
            "northing": 0.0,
            "grivation_deg": 0.0,
        },
        "bbox": [xmin, ymin, xmax, ymax],
        "symbols": symbols,
        "objects": [
            {**obj, "i": i} for i, obj in enumerate(objects)
        ],
        "n_unknown_symbols": 0,
    }


def _collect_xy(coords, xs: list, ys: list) -> None:
    if not coords:
        return
    if isinstance(coords[0], (int, float)):
        xs.append(coords[0])
        ys.append(coords[1])
    else:
        for c in coords:
            _collect_xy(c, xs, ys)


# ---------------------------------------------------------------------------
# Symboles ISSprOM 2019
# ---------------------------------------------------------------------------

_ISSPROM2019_SYMBOLS: dict[int, str] = {
    401000: "Terrain découvert",
    501000: "Zone pavée",
    515000: "Mur infranchissable",
    516000: "Clôture franchissable",
    518000: "Clôture infranchissable",
    520000: "Zone interdite d'accès",
    521000: "Bâtiment",
    522000: "Auvent",
    522001: "Pilier",
    311000: "Fontaine",
    417000: "Arbre remarquable",
    709000: "Zone fermée (surimpression)",
}

_ISSOM2007_SYMBOLS: dict[int, str] = {
    401000: "Terrain découvert",
    521001: "Mur infranchissable",
    522000: "Clôture franchissable",
    524000: "Clôture infranchissable",
    526002: "Auvent",
    526003: "Pilier",
    528001: "Zone interdite d'accès",
    526001: "Bâtiment",
    529000: "Zone pavée",
    312000: "Fontaine",
    418000: "Arbre remarquable",
    709000: "Zone fermée (surimpression)",
}


def _make_sym(sym_num: int, kind: str, name: str, n_objects: int = 1) -> dict:
    major = sym_num // 1000
    minor = sym_num % 1000
    code = f"{major}.{minor}"
    return {
        "sym_num": sym_num,
        "code": code,
        "major": major,
        "minor": minor,
        "name": name,
        "sym_type": None,
        "kinds": [kind],
        "line_width_mm": None,
        "n_objects": n_objects,
    }


# ---------------------------------------------------------------------------
# village()
# ---------------------------------------------------------------------------

def village(standard: str = "ISSPROM2019", gap_m: float = 1.5) -> dict:
    """
    Carte de sprint synthétique 200 m × 150 m à l'échelle 1:4000.

    Paramètres
    ----------
    standard : "ISSPROM2019" | "ISSOM2007"
    gap_m    : largeur de la brèche dans MUR_1 / MUR_2 (0 = mur continu)
    """
    if standard not in ("ISSPROM2019", "ISSOM2007"):
        raise ValueError(f"standard inconnu : {standard!r}")

    is_sprint = standard == "ISSPROM2019"

    # --- Codes selon la norme ---
    if is_sprint:
        s = _ISSPROM2019_SYMBOLS
        PAVE = 501000
        LIBRE = 401000
        OLIVE = 520000
        BATIMENT = 521000
        AUVENT = 522000
        PILIER = 522001
        MUR_I = 515000
        CLOTURE_F = 516000
        CLOTURE_I = 518000
        FONTAINE = 311000
        ARBRE = 417000
        FERME = 709000
    else:
        s = _ISSOM2007_SYMBOLS
        PAVE = 529000
        LIBRE = 401000
        OLIVE = 528001
        BATIMENT = 526001
        AUVENT = 526002
        PILIER = 526003
        MUR_I = 521001
        CLOTURE_F = 522000
        CLOTURE_I = 524000
        FONTAINE = 312000
        ARBRE = 418000
        FERME = 709000

    # --- Objets ---
    half_gap = gap_m / 2.0

    objects = [
        # surfaces
        {"oi": 1,  "s": PAVE,     "k": "A", "c": [_rect(0,  60, 200,  90)]},   # RUE_EO
        {"oi": 2,  "s": PAVE,     "k": "A", "c": [_rect(90,  0, 110, 150)]},   # RUE_NS
        {"oi": 3,  "s": LIBRE,    "k": "A", "c": [_rect(0,   0,  90,  60)]},   # PARC_O
        {"oi": 4,  "s": LIBRE,    "k": "A", "c": [_rect(110, 0, 200,  60)]},   # PARC_E
        {"oi": 5,  "s": OLIVE,    "k": "A", "c": [_rect(0,  90,  90, 150)]},   # OLIVE_NO
        {"oi": 6,  "s": OLIVE,    "k": "A", "c": [_rect(110,90, 200, 150)]},   # OLIVE_NE
        {"oi": 7,  "s": BATIMENT, "k": "A", "c": [_rect(30, 105,  60, 135)]},  # B1
        {"oi": 8,  "s": BATIMENT, "k": "A", "c": [_rect(130, 90, 170, 125)]},  # B2
        {"oi": 9,  "s": AUVENT,   "k": "A", "c": [_rect(92, 100, 108, 112)]},  # AUVENT
        {"oi": 10, "s": FERME,    "k": "A", "c": [_rect(0,   60,  15,  90)]},  # FERME
        # lignes
        {"oi": 11, "s": MUR_I,    "k": "L", "c": [[0, 60], [45 - half_gap, 60]]},          # MUR_1
        {"oi": 12, "s": MUR_I,    "k": "L", "c": [[45 + half_gap, 60], [90, 60]]},          # MUR_2
        {"oi": 13, "s": MUR_I,    "k": "L", "c": [[90, 0], [90, 60]]},                       # MUR_3
        {"oi": 14, "s": CLOTURE_I,"k": "L", "c": _closed_line((140,15),(180,15),(180,45),(140,45))},  # ENCLOS
        {"oi": 15, "s": CLOTURE_F,"k": "L", "c": [[110, 30], [140, 30]]},                    # CLOTURE
        # points
        {"oi": 16, "s": FONTAINE, "k": "P", "c": [40, 30]},    # FONTAINE_O
        {"oi": 17, "s": FONTAINE, "k": "P", "c": [160, 30]},   # FONTAINE_ENCLOS
        {"oi": 18, "s": ARBRE,    "k": "P", "c": [125, 48]},   # ARBRE
        {"oi": 19, "s": PILIER,   "k": "P", "c": [100, 106]},  # PILIER
    ]

    # Compter n_objects par symbole
    counts: dict[int, int] = {}
    for obj in objects:
        sym = obj["s"]
        counts[sym] = counts.get(sym, 0) + 1

    KIND_BY_SYM: dict[int, str] = {
        PAVE: "A", LIBRE: "A", OLIVE: "A", BATIMENT: "A", AUVENT: "A",
        FERME: "A",
        MUR_I: "L", CLOTURE_F: "L", CLOTURE_I: "L",
        FONTAINE: "P", ARBRE: "P", PILIER: "P",
    }

    symbols = [
        _make_sym(sym_num, KIND_BY_SYM[sym_num], s[sym_num], counts.get(sym_num, 0))
        for sym_num in sorted(counts.keys())
    ]

    return _make_package(
        standard=standard,
        scale=4000,
        symbols=symbols,
        objects=objects,
    )


# ---------------------------------------------------------------------------
# bois()
# ---------------------------------------------------------------------------

def bois() -> dict:
    """Carte de forêt synthétique 600 m × 400 m à l'échelle 1:10000, ISOM 2017-2."""

    objects = [
        {"oi": 1,  "s": 405000, "k": "A", "c": [_rect(0,   0, 600, 400)]},   # FORET
        # Deux chemins entiers qui se croisent en (300,200) sans sommet commun
        {"oi": 2,  "s": 505000, "k": "L", "c": [[0, 200], [600, 200]]},       # CHEMIN_EO
        {"oi": 3,  "s": 505000, "k": "L", "c": [[300, 0], [300, 400]]},       # CHEMIN_NS
        {"oi": 4,  "s": 301000, "k": "A", "c": [_rect(420, 40, 560, 160)]},   # LAC
        {"oi": 5,  "s": 401000, "k": "A", "c": [_rect(400, 250, 500, 350)]},  # CLAIRIERE
        {"oi": 6,  "s": 406000, "k": "A", "c": [_rect(50,  220, 250, 380)]},  # LENT
        {"oi": 7,  "s": 408000, "k": "A", "c": [_rect(80,  20,  220, 180)]},  # MARCHE
        {"oi": 8,  "s": 204000, "k": "P", "c": [150, 300]},                   # ROCHER_1
        {"oi": 9,  "s": 205000, "k": "P", "c": [350, 260]},                   # ROCHER_2
        {"oi": 10, "s": 109000, "k": "P", "c": [540, 300]},                   # BUTTE
        {"oi": 11, "s": 111000, "k": "P", "c": [60, 100]},                    # DEPRESSION
    ]

    _BOIS_SYM_NAMES: dict[int, tuple[str, str]] = {
        # sym_num : (kind, nom)
        405000: ("A", "Forêt ouverte"),
        505000: ("L", "Chemin"),
        301000: ("A", "Eau"),
        401000: ("A", "Terrain découvert"),
        406000: ("A", "Course ralentie"),
        408000: ("A", "Végétation impénétrable"),
        204000: ("P", "Rocher"),
        205000: ("P", "Gros rocher"),
        109000: ("P", "Petite butte"),
        111000: ("P", "Dépression"),
    }

    counts: dict[int, int] = {}
    for obj in objects:
        sym = obj["s"]
        counts[sym] = counts.get(sym, 0) + 1

    symbols = [
        _make_sym(sym_num, _BOIS_SYM_NAMES[sym_num][0], _BOIS_SYM_NAMES[sym_num][1], counts.get(sym_num, 0))
        for sym_num in sorted(counts.keys())
    ]

    return _make_package(
        standard="ISOM2017_2",
        scale=10000,
        symbols=symbols,
        objects=objects,
    )


# ---------------------------------------------------------------------------
# bois_t() — jonction en T (extremité d'un chemin dans l'intérieur d'un autre)
# ---------------------------------------------------------------------------

def bois_t() -> dict:
    """Deux chemins formant un T : CHEMIN_EO (horizontal) + CHEMIN_T (vertical
    dont l'extrémité inférieure tombe en (100,200), intérieur de CHEMIN_EO).

    CHEMIN_EO : (0,200) → (600,200)   — extrémités (0,200) et (600,200)
    CHEMIN_T  : (100,0) → (100,200)   — extrémité inf. (100,200) = intérieur de CHEMIN_EO

    _find_line_junctions doit détecter la jonction en T :
      • (100,200) n'est PAS dans les extrémités de CHEMIN_EO → n'est pas skippé
      • (100,200) EST une extrémité de CHEMIN_T → condition AND = False → jonction détectée
    """
    _SYM_CHEMIN = 505000

    objects = [
        {"oi": 1, "s": 405000,    "k": "A", "c": [_rect(0, 0, 600, 400)]},  # FORET (surface portante)
        {"oi": 2, "s": _SYM_CHEMIN, "k": "L", "c": [[0, 200], [600, 200]]},  # CHEMIN_EO
        {"oi": 3, "s": _SYM_CHEMIN, "k": "L", "c": [[100, 0], [100, 200]]},  # CHEMIN_T
    ]

    _SYM_NAMES = {
        405000:    ("A", "Forêt ouverte"),
        _SYM_CHEMIN: ("L", "Chemin"),
    }

    counts: dict[int, int] = {}
    for obj in objects:
        sym = obj["s"]
        counts[sym] = counts.get(sym, 0) + 1

    symbols = [
        _make_sym(sym_num, _SYM_NAMES[sym_num][0], _SYM_NAMES[sym_num][1], counts.get(sym_num, 0))
        for sym_num in sorted(counts.keys())
    ]

    return _make_package(
        standard="ISOM2017_2",
        scale=10000,
        symbols=symbols,
        objects=objects,
    )


# ---------------------------------------------------------------------------
# croix() — deux chemins dans une végétation lente (phase 5)
# ---------------------------------------------------------------------------

def croix() -> dict:
    """600 m × 400 m au 1:10 000, ISOM 2017-2. Tout est lent hors des deux chemins, qui se
    croisent en (300, 200) : l'itinéraire le plus rapide suit les chemins."""
    names = {408000: ("A", "Végétation, marche"), 505000: ("L", "Chemin")}
    objects = [
        {"oi": 1, "s": 408000, "k": "A", "c": [_rect(0, 0, 600, 400)]},
        {"oi": 2, "s": 505000, "k": "L", "c": [[0, 200], [600, 200]]},   # CHEMIN_EO
        {"oi": 3, "s": 505000, "k": "L", "c": [[300, 0], [300, 400]]},   # CHEMIN_NS
    ]
    symbols = [_make_sym(num, *names[num], sum(o["s"] == num for o in objects)) for num in sorted(names)]
    return _make_package(standard="ISOM2017_2", scale=10000, symbols=symbols, objects=objects)


# ---------------------------------------------------------------------------
# place() — un ou plusieurs bâtiments sur une place pavée (phase 5)
# ---------------------------------------------------------------------------

def place(*buildings: tuple[float, float, float, float], width: float = 120, height: float = 80,
          walls: tuple = ()) -> dict:
    """Place pavée au 1:4 000, ISSprOM 2019. `buildings` : rectangles (xmin, ymin, xmax, ymax) ;
    `walls` : murs infranchissables, listes de points."""
    names = {501000: "A", 515000: "L", 521000: "A"}
    objects = [{"oi": 1, "s": 501000, "k": "A", "c": [_rect(0, 0, width, height)]}]
    objects += [{"oi": 10 + i, "s": 521000, "k": "A", "c": [_rect(*b)]} for i, b in enumerate(buildings)]
    objects += [{"oi": 50 + i, "s": 515000, "k": "L", "c": [list(p) for p in w]} for i, w in enumerate(walls)]
    used = sorted({o["s"] for o in objects})
    symbols = [
        _make_sym(num, names[num], _ISSPROM2019_SYMBOLS[num], sum(o["s"] == num for o in objects)) for num in used
    ]
    return _make_package(standard="ISSPROM2019", scale=4000, symbols=symbols, objects=objects)
