"""Indicateur K1 : postes qu'un coureur parti du départ ne peut pas atteindre."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from pyproj import Transformer

from aitraceur.mapmodel.package import load_map_package
from aitraceur.sites.model import FOREST, SPRINT
from aitraceur.symbols.classify import read_map
from aitraceur.terrain.config import DEFAULT_CONFIG, is_sprint
from aitraceur.terrain.layers import build_terrain
from aitraceur.terrain.reach import compute_reachability, is_reachable, nearest_passable

LngLat = tuple[float, float]


def unreachable_counter(package_path: Path) -> Callable[[Sequence[LngLat]], int]:
    """Compteur pour une carte : points [départ, postes…, arrivée] -> nombre d'inaccessibles.

    Le terrain est recalculé depuis la carte, sans passer par la liste des emplacements : la
    mesure ne dépend pas de ce qu'elle vérifie.
    """
    pkg = load_map_package(package_path)
    reading = read_map(pkg)
    terrain = build_terrain(pkg, reading, allow_unresolved=True)
    everywhere = compute_reachability(terrain)
    config = SPRINT if is_sprint(reading.detection.standard) else FOREST
    radius_m = max(config.stand_radius_m, config.stand_radius_cells * terrain.grid.res_m)
    to_map = Transformer.from_crs("EPSG:4326", f"EPSG:{pkg.georef.epsg}", always_xy=True)

    def count(points: Sequence[LngLat]) -> int:
        # Seule compte la zone du départ : un poste de l'autre côté du canal est inaccessible.
        cell = nearest_passable(terrain.grid, everywhere.usable, to_map.transform(*points[0]), DEFAULT_CONFIG.start_search_m)
        reach = everywhere if cell is None else replace(everywhere, main_label=int(everywhere.labels[cell]), other_labels=())
        return sum(not is_reachable(terrain, reach, to_map.transform(*p), radius_m) for p in points)

    return count
