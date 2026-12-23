"""Une carte d'essai et tout ce que les phases 2 à 4 en tirent, pour les tests d'itinéraires."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from aitraceur.mapmodel.package import MapPackage, load_map_package
from aitraceur.routes.cost import cost_grid
from aitraceur.sites.lines import LineIndex
from aitraceur.symbols.classify import MapReading, read_map
from aitraceur.terrain.layers import Terrain, build_terrain


@dataclass(frozen=True)
class World:
    pkg: MapPackage
    reading: MapReading
    terrain: Terrain
    lines: LineIndex
    cost: np.ndarray

    @property
    def grid(self):
        return self.terrain.grid


def world_of(pkg_dict: dict, standard: str | None = None) -> World:
    """`standard` : norme imposée, pour une carte trop pauvre pour qu'on la reconnaisse."""
    pkg = load_map_package(pkg_dict)
    reading = read_map(pkg, forced_standard=standard)
    terrain = build_terrain(pkg, reading)
    return World(pkg, reading, terrain, LineIndex(pkg, reading, terrain.mapped_geom), cost_grid(terrain))
