"""site_projection — ramène les postes du moteur v1 sur de vrais emplacements (étape 3.9).

Le moteur v1 déplace ses postes au hasard pendant la recherche : rien ne garantit qu'ils
finissent sur un élément de la carte que l'on peut atteindre. Chaque poste rendu est donc
déplacé sur l'emplacement valable le plus proche, ou retiré s'il n'y en a pas tout près.
"""
from __future__ import annotations

import math

from src.services.generation.geo_utils import M_PER_DEG_LAT, m_per_deg_lng
from src.services.generation.registry_zones import is_registry

# Distance maximale de déplacement. source="plan §3.9"
MAX_MOVE_M = {"sprint": 30.0, "forest": 80.0}
# Distance minimale à vol d'oiseau entre deux postes. source="RTS FFCO déc. 2025, §3.2.3 a"
MIN_GAP_M = {"sprint": 15.0, "forest": 30.0}
# Un poste imposé par le traceur est reconnu à sa position. source="implementation"
_SAME_PLACE_M = 1.0


def site_points(body: dict) -> list[tuple[float, float]]:
    """Emplacements valables de la requête (lng, lat) ; vide si la carte n'est pas lue par le registre."""
    if not is_registry(body):
        return []
    points = body.get("site_points")
    if points is None:   # requête enregistrée avant l'étape 3.9 : les candidats en tiennent lieu
        points = [(c["x"], c["y"]) for c in body.get("candidate_points") or []]
    return [(float(p[0]), float(p[1])) for p in points]


def project_controls(
    controls: list[dict],
    sites: list[tuple[float, float]],
    mode: str,
    *,
    keep: list[tuple[float, float]] = (),
) -> tuple[list[dict], int, int]:
    """Postes ramenés sur les emplacements, nombre de déplacés, nombre de retirés.

    `controls` : dictionnaires avec « x » et « y » (lng, lat). `keep` : points choisis par le
    traceur, jamais déplacés. Un départ ou une arrivée trop loin de tout emplacement reste en
    place : on ne peut pas l'enlever.
    """
    if not sites or not controls:
        return controls, 0, 0
    kx, ky = m_per_deg_lng(controls[0]["y"]), M_PER_DEG_LAT

    def dist(a, b) -> float:
        return math.hypot((a[0] - b[0]) * kx, (a[1] - b[1]) * ky)

    def is_kept(c: dict) -> bool:
        return bool(c.get("reused")) or any(dist((c["x"], c["y"]), k) <= _SAME_PLACE_M for k in keep)

    ends = ("start", "finish")
    places: dict[int, tuple[float, float]] = {}
    n_projected = 0
    # Points choisis par le traceur, puis départ et arrivée (qui peuvent se toucher), puis postes.
    for k, c in enumerate(controls):
        if is_kept(c):
            places[k] = (c["x"], c["y"])
    for k in sorted(set(range(len(controls))) - set(places), key=lambda k: (controls[k].get("type") not in ends, k)):
        here = (controls[k]["x"], controls[k]["y"])
        is_end = controls[k].get("type") in ends
        near = sorted((d, s) for s in sites if (d := dist(here, s)) <= MAX_MOVE_M[mode])
        place = next(
            ((d, s) for d, s in near
             if is_end or all(dist(s, other) >= MIN_GAP_M[mode] for other in places.values())),
            (0.0, here) if is_end else None,
        )
        if place is not None:
            places[k] = place[1]
            n_projected += place[0] > _SAME_PLACE_M
    out = [
        {**c, "x": places[k][0], "y": places[k][1]} for k, c in enumerate(controls) if k in places
    ]
    if len(out) < len(controls):
        out = [{**c, "order": n + 1} if "order" in c else c for n, c in enumerate(out)]
    return out, n_projected, len(controls) - len(out)


def straight_length_m(controls: list[dict]) -> float:
    """Longueur à vol d'oiseau, de poste en poste."""
    return sum(
        math.hypot((b["x"] - a["x"]) * m_per_deg_lng((a["y"] + b["y"]) / 2), (b["y"] - a["y"]) * M_PER_DEG_LAT)
        for a, b in zip(controls, controls[1:])
    )
