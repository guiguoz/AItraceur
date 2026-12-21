"""
1.5 — Tests du module geo_utils.
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import math
import random
from src.services.generation.geo_utils import m_per_deg_lng, offset_lnglat, M_PER_DEG_LAT


def test_m_per_deg_lng_caen():
    """m_per_deg_lng(49.18) ≈ 72 760 ± 50 (Caen)."""
    result = m_per_deg_lng(49.18)
    assert abs(result - 72_760) < 50, f"Caen: {result:.1f} (attendu ~72 760)"


def test_m_per_deg_lng_marseille():
    """m_per_deg_lng(43.60) ≈ 80 615 ± 50 (Marseille)."""
    result = m_per_deg_lng(43.60)
    assert abs(result - 80_615) < 50, f"Marseille: {result:.1f} (attendu ~80 615)"


def test_offset_lnglat_geodesic_error():
    """offset_lnglat puis distance géodésique : erreur < 0,5 % pour 100 m dans les 4 directions."""
    try:
        from pyproj import Geod
    except ImportError:
        import pytest; pytest.skip("pyproj non disponible")

    geod = Geod(ellps="WGS84")
    lng0, lat0 = 5.50, 49.18
    for dx_m, dy_m in [(100, 0), (-100, 0), (0, 100), (0, -100)]:
        new_lng, new_lat = offset_lnglat(lng0, lat0, dx_m, dy_m)
        _, _, dist_m = geod.inv(lng0, lat0, new_lng, new_lat)
        expected_m = math.sqrt(dx_m**2 + dy_m**2)
        err_pct = abs(dist_m - expected_m) / expected_m * 100
        assert err_pct < 0.5, (
            f"dx={dx_m} dy={dy_m}: dist={dist_m:.3f}m vs {expected_m:.3f}m (err {err_pct:.3f}%)"
        )


def test_mutate_random_walk_isotropy():
    """400 appels à _mutate_random_walk : chaque quadrant ≥ 15 %."""
    # On instancie GeneticAlgorithm avec un config minimal
    from src.services.generation.genetic_algo import GeneticAlgorithm, GenerationConfig
    cfg = GenerationConfig(
        bounding_box={"min_x": 5.4, "min_y": 49.1, "max_x": 5.6, "max_y": 49.3},
        target_length_m=2000,
        target_controls=10,
        circuit_type="sprint",
    )
    ga = GeneticAlgorithm(cfg)

    rng_seed = 42
    random.seed(rng_seed)
    controls = [(5.50, 49.18), (5.50, 49.18), (5.50, 49.18)]  # poste central modifiable

    quadrants = {"NE": 0, "NW": 0, "SE": 0, "SW": 0}
    n = 400
    for _ in range(n):
        orig = controls[:]
        result = ga._mutate_random_walk(list(controls), [])
        dx = result[1][0] - controls[1][0]
        dy = result[1][1] - controls[1][1]
        if dx >= 0 and dy >= 0:
            quadrants["NE"] += 1
        elif dx < 0 and dy >= 0:
            quadrants["NW"] += 1
        elif dx >= 0 and dy < 0:
            quadrants["SE"] += 1
        else:
            quadrants["SW"] += 1

    for q, count in quadrants.items():
        pct = count / n * 100
        assert pct >= 15, f"Quadrant {q} sous-représenté : {pct:.1f}% < 15%"


def test_no_72600_in_src():
    """La chaîne '72600' n'apparaît plus dans backend/src (hors aitraceur_proto)."""
    src_root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
    found = []
    for dirpath, dirnames, filenames in os.walk(src_root):
        dirnames[:] = [d for d in dirnames if d != "aitraceur_proto"]
        for fname in filenames:
            if not fname.endswith(".py"):
                continue
            fpath = os.path.join(dirpath, fname)
            with open(fpath, encoding="utf-8", errors="ignore") as f:
                for lineno, line in enumerate(f, 1):
                    if "72600" in line:
                        found.append(f"{fpath}:{lineno}: {line.rstrip()}")
    assert not found, "Occurrences de '72600' trouvées :\n" + "\n".join(found)
