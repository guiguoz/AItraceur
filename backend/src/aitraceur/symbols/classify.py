"""
Lecture d'une carte : classement de ses symboles.
Associe une sémantique à chaque symbole du paquet, avec un statut traçable.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from aitraceur.mapmodel.package import MapPackage, MapSymbol
from aitraceur.symbols.detect import StandardDetection, detect_standard
from aitraceur.symbols.overrides import get_role_model
from aitraceur.symbols.roles import LineClass, Passability, SpeedClass, SymbolSemantics

_SEMANTICS_DIR = Path(__file__).parent / "semantics"
_HINTS_FILE = Path(__file__).parent / "name_hints.json"
# Symboles hors norme dont le traceur a confirmé le sens. Le nom fait partie de la clé, tel
# qu'OCAD l'enregistre (coupé à 32 caractères) : un même numéro peut changer de sens.
_CONFIRMED_FILE = Path(__file__).parent / "confirmed_symbols.json"

# Annexe A1 §2.5 : sous ces numéros, une ligne est un chemin pavé si elle est large d'au
# moins 0,30 mm, un simple bord de zone pavée sinon.
_PAVED_LINE_MAJOR = {"ISOM2017_2": 501, "ISSPROM2019": 501, "ISOM2000": 529, "ISSOM2007": 529}
_PAVED_LINE_WIDTH_MM = 0.30


@dataclass(frozen=True)
class SymbolReading:
    symbol: MapSymbol
    semantics: SymbolSemantics | None
    status: str     # "norme" | "herite" | "nom" | "conflit" | "confirme" | "corrige" | "inconnu" | "ignore"
    note: str


@dataclass(frozen=True)
class MapReading:
    detection: StandardDetection
    readings: Mapping[int, SymbolReading]
    n_unknown_symbols: int
    n_unknown_objects: int


def read_map(
    pkg: MapPackage,
    *,
    forced_standard: str | None = None,
    overrides: Mapping[int, str] = {},
) -> MapReading:
    """Classifie les symboles d'un paquet de carte.

    Paramètres
    ----------
    pkg              : paquet chargé par load_map_package()
    forced_standard  : norme imposée par le traceur (None = auto)
    overrides        : dict sym_num → nom de modèle de rôle (corrections traceur)
    """
    detection = detect_standard(pkg.symbols.values(), pkg.georef.scale)
    if forced_standard is not None:
        # Reconstruire une détection avec la norme forcée
        from aitraceur.symbols.detect import _ALL_STANDARDS
        detection = StandardDetection(
            standard=forced_standard,
            confidence=1.0,
            scores={s: (1.0 if s == forced_standard else 0.0) for s in _ALL_STANDARDS},
            evidence=("norme forcée par le traceur",),
            needs_confirmation=False,
        )

    standard = detection.standard
    semantics_table = _load_semantics(standard) if standard else {}
    hints = _load_hints()
    confirmed = _load_confirmed()

    readings: dict[int, SymbolReading] = {}
    n_unknown_sym = 0
    n_unknown_obj = 0

    for sym_num, sym in pkg.symbols.items():
        reading = _classify_symbol(sym, standard, semantics_table, hints, confirmed, overrides)
        readings[sym_num] = reading
        if reading.status in ("inconnu", "herite"):
            n_unknown_sym += 1
            n_unknown_obj += sym.n_objects

    return MapReading(
        detection=detection,
        readings=readings,
        n_unknown_symbols=n_unknown_sym,
        n_unknown_objects=n_unknown_obj,
    )


# ---------------------------------------------------------------------------
# Classification d'un symbole
# ---------------------------------------------------------------------------

def _classify_symbol(
    sym: MapSymbol,
    standard: str | None,
    semantics_table: dict[str, dict],
    hints: list[dict],
    confirmed: Mapping[tuple[str, str, str], dict],
    overrides: Mapping[int, str],
) -> SymbolReading:
    # 1. corrige
    if sym.sym_num in overrides:
        role_name = overrides[sym.sym_num]
        sem = get_role_model(role_name)
        return SymbolReading(
            symbol=sym,
            semantics=sem,
            status="corrige",
            note=f"rôle choisi par le traceur : {role_name}",
        )

    # 2. ignore — titre, cartouche (sous 100), mise en page (600-699) et parcours (700-799),
    # sauf les surimpressions
    # qui changent le terrain (elles sont dans la table de la norme, annexe A1 §2.7) et
    # les symboles de club dont le nom dit quelque chose (« zone interdite »).
    # Les numéros ≥ 800 sont des symboles de club : à confirmer.
    if (sym.major < 100 or 600 <= sym.major <= 799) and not _has_effect(sym, semantics_table, hints):
        return SymbolReading(
            symbol=sym, semantics=None, status="ignore",
            note=f"symbole de mise en page ou de parcours (numéro principal {sym.major})"
        )
    if sym.n_objects == 0:
        return SymbolReading(
            symbol=sym, semantics=None, status="ignore",
            note="aucun objet dans la carte"
        )

    # confirme — avant la norme, qui ne connaît pas ces symboles ou contredit leur nom
    for kind in sorted(sym.kinds):
        entry = confirmed.get((sym.code, kind, _normalize(sym.name).strip()))
        if entry is not None:
            return SymbolReading(
                symbol=sym, semantics=_dict_to_semantics(entry), status="confirme",
                note=entry["source"],
            )

    # 3 & 4. norme / herite
    if semantics_table:
        result = _lookup_semantics(sym, semantics_table, standard)
        if result is not None:
            sem, status, note = result
            # Conflit : le nom ferme un passage que la norme laisse ouvert. Une simple
            # différence de famille n'en est pas un : les noms officiels (« Falaise
            # infranchissable », « Marais peu visible ») en déclenchaient sur chaque carte.
            hint_role = _apply_hints(sym.name, hints, auto_only=True)
            hint_sem = get_role_model(hint_role) if hint_role and not hint_role.startswith("flag:") else None
            if sem is not None and hint_sem is not None and _disagree(sem, hint_sem):
                return SymbolReading(
                    symbol=sym,
                    semantics=_more_restrictive(sem, hint_sem),
                    status="conflit",
                    note=(
                        f"la norme dit « {sem.passability.value} » mais le nom suggère "
                        f"« {hint_role} » : le plus restrictif est appliqué"
                    ),
                )
            return SymbolReading(symbol=sym, semantics=sem, status=status, note=note)

    # 5. nom
    hint_role = _apply_hints(sym.name, hints, auto_only=False)
    if hint_role and not hint_role.startswith("flag:"):
        sem = get_role_model(hint_role)
        # auto = True uniquement pour "interdit" et "infranchissable"
        hint_entry = next((h for h in hints if h["role"] == hint_role), None)
        is_auto = hint_entry["auto"] if hint_entry else False
        status = "nom" if not is_auto else "nom"
        return SymbolReading(
            symbol=sym, semantics=sem, status="nom",
            note=f"déterminé par le nom (indice : {hint_role})"
        )

    # 6. inconnu
    return SymbolReading(symbol=sym, semantics=None, status="inconnu", note="")


def _has_effect(sym: MapSymbol, semantics_table: dict[str, dict], hints: list[dict]) -> bool:
    """Vrai si un symbole 600-799 décrit le terrain, d'après la norme ou d'après son nom."""
    if any(k.split("/")[0].split(".")[0] == str(sym.major) for k in semantics_table):
        return True
    role = _apply_hints(sym.name, hints, auto_only=True)
    return role is not None and not role.startswith("flag:")


def _lookup_semantics(
    sym: MapSymbol,
    semantics_table: dict[str, dict],
    standard: str | None,
) -> tuple[SymbolSemantics | None, str, str] | None:
    """Cherche la sémantique dans la table de la norme (étapes 3 et 4).

    Retourne (semantics, status, note) ou None si absent de la norme.
    """
    # Surface avant ligne : un étang dessiné avec son trait de rive reste un étang. L'ordre
    # d'un frozenset change d'un démarrage à l'autre, et le sens du symbole avec lui.
    kinds = sorted(sym.kinds)

    # Essais par ordre de précision : code_complet/kind → code_majeur/kind
    for kind in kinds:
        # Code complet (ex. "521.7/A")
        precise_key = f"{sym.code}/{kind}"
        if precise_key in semantics_table:
            sem = _dict_to_semantics(semantics_table[precise_key])
            sem = _apply_width_refinement(sym, sem, kind, standard)
            return sem, "norme", f"entrée {precise_key!r} dans la table {semantics_table.get('_standard', '')}"

    # Numéro principal (ex. "521/A")
    for kind in kinds:
        major_key = f"{sym.major}/{kind}"
        if major_key in semantics_table:
            sem = _dict_to_semantics(semantics_table[major_key])
            sem = _apply_width_refinement(sym, sem, kind, standard)
            return sem, "norme", f"entrée {major_key!r} dans la table"

    # Le numéro principal existe mais pas avec ce type → "herite"
    major_codes_in_table = {
        int(k.split("/")[0]) for k in semantics_table if "/" in k and k.split("/")[0].isdigit()
    }
    if sym.major in major_codes_in_table:
        return None, "herite", (
            f"numéro principal {sym.major} connu mais type {kinds} absent "
            f"→ pas de sémantique sûre"
        )

    return None


def _apply_width_refinement(
    sym: MapSymbol, sem: SymbolSemantics, kind: str, standard: str | None,
) -> SymbolSemantics:
    """Sépare les chemins pavés des bords de zone pavée, d'après la largeur du trait."""
    if (kind != "L" or sym.line_width_mm is None
            or sym.major != _PAVED_LINE_MAJOR.get(standard)):
        return sem
    if sym.line_width_mm < _PAVED_LINE_WIDTH_MM:
        return SymbolSemantics(
            family="chemin", passability=Passability.FREE,
            label_fr="bord de zone pavée", source=sem.source,
        )
    return SymbolSemantics(
        family="chemin", passability=Passability.FREE, speed=SpeedClass.V1,
        line=LineClass.L1, site="jonction", obviousness=2,
        label_fr="chemin pavé", source=sem.source,
    )


# ---------------------------------------------------------------------------
# Indices de nom
# ---------------------------------------------------------------------------

def _normalize(text: str) -> str:
    """Supprime les accents et met en minuscules."""
    return "".join(
        c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn"
    )


def _apply_hints(name: str, hints: list[dict], *, auto_only: bool) -> str | None:
    """Retourne le premier rôle qui correspond au nom (None si aucun)."""
    norm_name = _normalize(name)
    for hint in hints:
        if auto_only and not hint.get("auto", False):
            continue
        pattern_fr = hint.get("patterns_fr", "")
        pattern_en = hint.get("patterns_en", "")
        combined = f"(?:{pattern_fr})|(?:{pattern_en})" if pattern_fr and pattern_en else pattern_fr or pattern_en
        if combined and re.search(_normalize(combined), norm_name):
            return hint["role"]
    return None


# ---------------------------------------------------------------------------
# Sémantique la plus restrictive
# ---------------------------------------------------------------------------

_PASSABILITY_ORDER = {
    "interdit": 0,
    "infranchissable": 1,
    "lent": 2,
    "ouvre": 3,
    "libre": 4,
}


def _disagree(norm: SymbolSemantics, name: SymbolSemantics) -> bool:
    """Vrai si le nom (« interdit », « infranchissable ») ferme plus que la norme.

    Sauf si la norme en parle déjà : le trait qui borde un lac ou une zone interdite porte
    leur nom, sans être lui-même un obstacle.
    """
    if any(word in norm.label_fr for word in ("interdit", "infranchissable")):
        return False
    if name.passability is Passability.FORBIDDEN:
        return norm.passability is not Passability.FORBIDDEN
    return norm.passability not in (Passability.FORBIDDEN, Passability.IMPASSABLE)


def _more_restrictive(a: SymbolSemantics, b: SymbolSemantics) -> SymbolSemantics:
    ord_a = _PASSABILITY_ORDER.get(a.passability.value, 4)
    ord_b = _PASSABILITY_ORDER.get(b.passability.value, 4)
    return a if ord_a <= ord_b else b


# ---------------------------------------------------------------------------
# Chargement des ressources
# ---------------------------------------------------------------------------

def _load_semantics(standard: str) -> dict[str, dict]:
    _FILE_MAP = {
        "ISOM2017_2": "isom2017_2.json",
        "ISSPROM2019": "issprom2019.json",
        "ISOM2000": "isom2000.json",
        "ISSOM2007": "issom2007.json",
    }
    fname = _FILE_MAP.get(standard)
    if not fname:
        return {}
    path = _SEMANTICS_DIR / fname
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data


def _dict_to_semantics(d: dict) -> SymbolSemantics:
    return SymbolSemantics(
        family=d.get("family", ""),
        passability=Passability(d.get("passability", "libre")),
        speed=SpeedClass(d["speed"]) if d.get("speed") else None,
        cross_penalty_s=float(d.get("cross_penalty_s", 0.0)),
        line=LineClass(d["line"]) if d.get("line") else None,
        site=d.get("site"),
        obviousness=d.get("obviousness"),
        label_fr=d.get("label_fr", ""),
        flags=frozenset(d.get("flags", [])),
        source=d.get("source", ""),
    )


def _load_hints() -> list[dict]:
    return json.loads(_HINTS_FILE.read_text(encoding="utf-8"))


def _load_confirmed() -> dict[tuple[str, str, str], dict]:
    entries = json.loads(_CONFIRMED_FILE.read_text(encoding="utf-8"))
    return {(e["code"], e["kind"], _normalize(e["name"])): e["semantics"] for e in entries}
