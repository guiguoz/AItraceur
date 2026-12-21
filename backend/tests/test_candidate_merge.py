"""
1.6 — Tests de candidate_merge.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.services.generation.candidate_merge import merge_candidates


def _ring(pts):
    """Ferme un anneau si nécessaire."""
    r = list(pts)
    if r[0] != r[-1]:
        r.append(r[0])
    return r


SQUARE_RING = _ring([(5.50, 49.18), (5.52, 49.18), (5.52, 49.20), (5.50, 49.20)])


def test_candidate_in_forbidden_ring_is_excluded():
    """Un candidat supplémentaire à l'intérieur d'un anneau interdit est écarté."""
    inside = {"x": 5.51, "y": 49.19, "id": "inside"}
    base   = [{"x": 5.40, "y": 49.10, "id": "base"}]
    result = merge_candidates(base, [inside], [SQUARE_RING])
    ids = [c["id"] for c in result]
    assert "inside" not in ids, f"Le candidat interdit a été inclus : {ids}"
    assert "base" in ids


def test_duplicate_too_close_is_excluded():
    """Un doublon à moins de dedup_deg est écarté."""
    base   = [{"x": 5.40, "y": 49.10, "id": "base"}]
    near   = {"x": 5.40 + 0.00005, "y": 49.10, "id": "near"}  # < dedup_deg
    result = merge_candidates(base, [near], [])
    ids = [c["id"] for c in result]
    assert "near" not in ids


def test_valid_extra_is_kept():
    """Un candidat hors anneau interdit et non doublon est conservé."""
    base  = [{"x": 5.40, "y": 49.10, "id": "base"}]
    extra = {"x": 5.60, "y": 49.25, "id": "extra"}
    result = merge_candidates(base, [extra], [SQUARE_RING])
    ids = [c["id"] for c in result]
    assert "extra" in ids


def test_base_order_preserved():
    """L'ordre de base est préservé."""
    base  = [{"x": 5.0 + i * 0.01, "y": 49.0, "id": f"b{i}"} for i in range(5)]
    extra = [{"x": 5.60, "y": 49.25, "id": "extra"}]
    result = merge_candidates(base, extra, [])
    ids = [c["id"] for c in result]
    assert ids[:5] == ["b0", "b1", "b2", "b3", "b4"]
