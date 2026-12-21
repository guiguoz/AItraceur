"""
Détection de la norme cartographique à partir des symboles observés.
Algorithme déterministe — 0,6 × couverture + 0,4 × tests discriminants.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from aitraceur.mapmodel.package import MapSymbol

_STANDARDS_DIR = Path(__file__).parent / "standards"
_RULES_FILE = Path(__file__).parent / "detect_rules.json"

_ALL_STANDARDS = ("ISOM2017_2", "ISSPROM2019", "ISOM2000", "ISSOM2007")

# Norme → fichier JSON de référence
_STD_FILE: dict[str, str] = {
    "ISOM2017_2": "isom2017_2.json",
    "ISSPROM2019": "issprom2019.json",
    "ISOM2000": "isom2000.json",
    "ISSOM2007": "issom2007.json",
}

# Un symbole "C" (combiné) vaut "A" et "L" pour la couverture
_KIND_C_EXPANDS: dict[str, set[str]] = {"C": {"A", "L"}}


@dataclass(frozen=True)
class StandardDetection:
    standard: str | None
    confidence: float
    scores: Mapping[str, float]
    evidence: tuple[str, ...]
    needs_confirmation: bool


def detect_standard(symbols: Iterable[MapSymbol], scale: int) -> StandardDetection:
    """Détecte la norme cartographique la plus probable.

    Paramètres
    ----------
    symbols : symboles du paquet de carte (au moins un objet chacun)
    scale   : dénominateur de l'échelle (ex. 4000, 10000)
    """
    ref_tables = _load_ref_tables()
    rules = _load_rules()

    # Filtrer : symboles avec au moins un objet et code principal 100-599
    active = [
        s for s in symbols
        if s.n_objects > 0 and 100 <= s.major <= 599
    ]

    # Ensemble des (major, kind) observés
    observed: set[tuple[int, str]] = set()
    for sym in active:
        for k in sym.kinds:
            observed.add((sym.major, k))

    # --- Couverture ---
    coverage: dict[str, float] = {}
    for std, ref in ref_tables.items():
        ref_set: set[tuple[int, str]] = set()
        for entry in ref:
            ref_kinds = _KIND_C_EXPANDS.get(entry["kind"], {entry["kind"]})
            for rk in ref_kinds:
                ref_set.add((entry["major"], rk))
        if not ref_set:
            coverage[std] = 0.0
        else:
            matching = sum(1 for pair in observed if pair in ref_set)
            coverage[std] = matching / len(ref_set) if observed else 0.0

    # --- Tests discriminants ---
    sym_kind_set: set[tuple[int, str]] = observed  # alias
    sym_all: set[int] = {s.major for s in active}

    points: dict[str, float] = {s: 0.0 for s in _ALL_STANDARDS}
    max_points: float = 0.0
    evidence_list: list[str] = []

    for rule in rules:
        cond = rule["condition"]
        triggered = _eval_condition(cond, sym_kind_set, sym_all, scale)
        if not triggered:
            continue
        evidence_list.append(rule["description"])
        supporters = set(rule.get("supports", []))
        contradictors = set(rule.get("contradicts", []))
        for std in _ALL_STANDARDS:
            if std in supporters:
                points[std] += 1.0
            elif std in contradictors:
                points[std] -= 1.0
        max_points += 1.0

    # Normaliser les points dans [0, 1] : max(0, points) / max_points
    if max_points > 0:
        norm_points = {s: max(0.0, points[s]) / max_points for s in _ALL_STANDARDS}
    else:
        norm_points = {s: 0.0 for s in _ALL_STANDARDS}

    # --- Score final ---
    scores: dict[str, float] = {
        s: 0.6 * coverage[s] + 0.4 * norm_points[s]
        for s in _ALL_STANDARDS
    }

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)

    if not ranked:
        return StandardDetection(
            standard=None, confidence=0.0, scores=scores,
            evidence=(), needs_confirmation=True
        )

    best_std, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0
    confidence = best_score - second_score

    # Pas de norme si couverture trop faible
    if coverage[best_std] < 0.05:
        return StandardDetection(
            standard=None, confidence=0.0, scores=scores,
            evidence=tuple(evidence_list), needs_confirmation=True
        )

    needs_confirmation = confidence < 0.10 or coverage[best_std] < 0.60

    return StandardDetection(
        standard=best_std,
        confidence=round(confidence, 4),
        scores={s: round(v, 4) for s, v in scores.items()},
        evidence=tuple(evidence_list),
        needs_confirmation=needs_confirmation,
    )


# ---------------------------------------------------------------------------
# Helpers privés
# ---------------------------------------------------------------------------

def _eval_condition(
    cond: dict,
    sym_kind_set: set[tuple[int, str]],
    sym_all: set[int],
    scale: int,
) -> bool:
    if "scale_max" in cond:
        if scale > cond["scale_max"]:
            return False
    if "scale_min" in cond:
        if scale < cond["scale_min"]:
            return False

    if "sym" in cond:
        sym = cond["sym"]
        if "kind" in cond:
            return (sym, cond["kind"]) in sym_kind_set
        return sym in sym_all

    if "sym_any" in cond:
        syms = cond["sym_any"]
        if "kind" in cond:
            kind = cond["kind"]
            return any((s, kind) in sym_kind_set for s in syms)
        return any(s in sym_all for s in syms)

    # Condition sans symbole : toujours vraie si le filtre d'échelle passe
    return True


def _load_ref_tables() -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {}
    for std, fname in _STD_FILE.items():
        raw = json.loads((_STANDARDS_DIR / fname).read_text(encoding="utf-8"))
        entries = []
        for s in raw["symbols"]:
            code = s["code"]
            major = int(code.split(".")[0]) if "." in code else int(code)
            entries.append({"major": major, "kind": s["kind"]})
        result[std] = entries
    return result


def _load_rules() -> list[dict]:
    return json.loads(_RULES_FILE.read_text(encoding="utf-8"))["rules"]
