"""
candidate_merge — fusion de listes de candidats postes avec filtre OOB et déduplication.
"""
from __future__ import annotations

from typing import Any


def _ray_cast(lat: float, lng: float, ring: list) -> bool:
    n, inside = len(ring), False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > lat) != (yj > lat)) and (
            lng < (xj - xi) * (lat - yi) / (yj - yi) + xi
        ):
            inside = not inside
        j = i
    return inside


def _point_in_rings(lng: float, lat: float, forbidden_rings: list[list]) -> bool:
    """Vrai si (lng, lat) est à l'intérieur de l'un des anneaux interdits."""
    for ring in forbidden_rings:
        if ring and _ray_cast(lat, lng, ring):
            return True
    return False


def merge_candidates(
    base: list[dict[str, Any]],
    extra: list[dict[str, Any]],
    forbidden_rings: list[list],
    dedup_deg: float = 0.00009,
    limit: int = 800,
) -> list[dict[str, Any]]:
    """Fusionne `extra` dans `base` en écartant les doublons et les points interdits.

    Un candidat de `extra` est écarté si :
    - il est dans un anneau de `forbidden_rings`, ou
    - il est à moins de `dedup_deg` degrés d'un candidat déjà dans le résultat.

    L'ordre de `base` est préservé ; `extra` est appended.
    Le total est tronqué à `limit`.
    """
    merged: list[dict[str, Any]] = list(base)
    for cp in extra:
        ox, oy = cp.get("x", 0), cp.get("y", 0)
        if _point_in_rings(ox, oy, forbidden_rings):
            continue
        if any(
            abs(p.get("x", 0) - ox) < dedup_deg and abs(p.get("y", 0) - oy) < dedup_deg
            for p in merged
        ):
            continue
        merged.append(cp)
        if len(merged) >= limit:
            break
    return merged
