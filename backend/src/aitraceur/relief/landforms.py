"""Formes du relief lues sur les courbes de niveau : rentrants et éperons.

Le coureur lit la carte : une forme n'existe ici que si une courbe la dessine. Une courbe qui pointe vers l'amont
dessine un rentrant, vers l'aval un éperon. Où est l'aval ? Les tirets de pente de la carte le disent ; sans eux,
l'altitude du terrain ; sans elle, une petite courbe fermée est une colline."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Literal

import numpy as np
import shapely
from shapely.geometry import LineString

from aitraceur.relief.dtm import Dtm
from aitraceur.routes.timefield import resample
from aitraceur.sites.shapes import merge_lines

XY = tuple[float, float]
Tick = tuple[float, float, float]
"""Tiret de pente : sa place, et où il pointe, donc l'aval, en degrés."""


@dataclass(frozen=True)
class LandformConfig:
    """Distances en mètres. Le virage de 60° sur 30 m vient du plan (phase 10, §3) ; le reste est source="implementation"."""

    step_m: float = 2.0
    arm_m: float = 15.0             # virage mesuré entre 15 m avant et 15 m après
    min_turn_deg: float = 60.0
    wide_arm_m: float = 30.0        # et encore visible à cette échelle : sinon, ce n'est qu'une ondulation du trait
    min_ring_m: float = 250.0       # une courbe fermée plus courte est une butte ou une cuvette
    tick_reach_m: float = 5.0
    probe_m: float = 6.0            # de chaque côté de la courbe, où l'on compare les altitudes
    min_rise_m: float = 0.3
    family_reach_m: float = 60.0    # deux virages semblables plus proches que cela, sur deux courbes, font une seule forme
    family_angle_deg: float = 45.0


FOREST = LandformConfig()


@dataclass(frozen=True)
class Landform:
    """Un virage net d'une courbe."""

    kind: Literal["rentrant", "éperon"]
    xy: XY                          # la pointe, sur la courbe
    points_deg: float               # où elle pointe : vers l'amont pour un rentrant
    turn_deg: float
    n_contours: int = 1             # courbes voisines qui dessinent la même forme, celle-ci comprise


def landforms(
    contours: Iterable[np.ndarray], ticks: Sequence[Tick] = (), dtm: Dtm | None = None, config: LandformConfig = FOREST,
) -> list[Landform]:
    lines = merge_lines([LineString(c) for c in contours])
    found: list[tuple[int, Landform]] = []
    for k, (line, drop) in enumerate(zip(lines, _downhill(lines, ticks, dtm, config), strict=True)):
        if drop == 0 or (line.is_ring and line.length < config.min_ring_m):
            continue
        for xy, toward, turn, side in _tips(line, config):
            found.append((k, Landform("éperon" if side == drop else "rentrant", xy, toward, turn)))
    return [replace(form, n_contours=_n_alike(form, k, found, config)) for k, form in found]


def _downhill(lines: Sequence[LineString], ticks: Sequence[Tick], dtm: Dtm | None, config: LandformConfig) -> list[int]:
    """Côté de l'aval, le même tout le long d'une courbe : 1 à gauche, −1 à droite, 0 si rien ne le dit."""
    votes = [0] * len(lines)
    if ticks and lines:
        places = shapely.points([t[:2] for t in ticks])
        found = shapely.STRtree(lines).query_nearest(places, max_distance=config.tick_reach_m, all_matches=False)
        for t, k in zip(*found, strict=True):
            at = lines[k].project(places[t])
            (ax, ay), (bx, by) = (lines[k].interpolate(max(0.0, at + d)).coords[0] for d in (-3.0, 3.0))
            down = math.radians(ticks[t][2])
            votes[k] += _sign((bx - ax) * math.cos(down) - (by - ay) * math.sin(down))
    return [_sign(v) or _drop_of(line, dtm, config) for line, v in zip(lines, votes, strict=True)]


def _drop_of(line: LineString, dtm: Dtm | None, config: LandformConfig) -> int:
    if dtm is not None:
        points = resample(np.asarray(line.coords)[:, :2], 10.0)
        along = np.diff(points, axis=0)
        left = np.column_stack([-along[:, 1], along[:, 0]]) / np.maximum(np.hypot(*along.T), 1e-9)[:, None] * config.probe_m
        middle = (points[1:] + points[:-1]) / 2
        rise = dtm.heights(middle - left) - dtm.heights(middle + left)
        rise = rise[np.isfinite(rise)]
        if len(rise) and abs(np.median(rise)) >= config.min_rise_m:
            return _sign(float(np.median(rise)))
    if line.is_ring:                                            # sans tiret vers le dedans, c'est une colline
        return -1 if shapely.is_ccw(line) else 1
    return 0


def _tips(line: LineString, config: LandformConfig) -> list[tuple[XY, float, float, int]]:
    """Virages nets : la pointe, la direction où elle pointe, l'angle, et de quel côté de la courbe elle est."""
    points = resample(np.asarray(line.coords)[:, :2], config.step_m)
    closed = line.is_ring
    if closed:
        points = points[:-1]
    n, wide = len(points), round(config.wide_arm_m / config.step_m)
    if n <= 2 * wide:
        return []
    turn, toward = _turns(points, round(config.arm_m / config.step_m), closed)
    far, _ = _turns(points, wide, closed)
    left = np.where(np.sign(far) == np.sign(turn), np.minimum(abs(turn), abs(far)), 0.0)
    tips = []
    while left.max() >= config.min_turn_deg:                    # le plus marqué d'abord, un seul par virage
        i = int(left.argmax())
        # Une courbe qui tourne à gauche pointe à droite.
        tips.append(((float(points[i, 0]), float(points[i, 1])), float(toward[i]), float(abs(turn[i])), -_sign(turn[i])))
        near = np.arange(i - wide, i + wide + 1)
        left[near % n if closed else near[(near >= 0) & (near < n)]] = 0.0
    return tips


def _turns(points: np.ndarray, arm: int, closed: bool) -> tuple[np.ndarray, np.ndarray]:
    """En chaque point : angle entre les deux branches, positif à gauche, et direction où pointe le virage."""
    before, after = points - np.roll(points, arm, axis=0), np.roll(points, -arm, axis=0) - points
    turn = np.degrees(np.arctan2(before[:, 0] * after[:, 1] - before[:, 1] * after[:, 0], (before * after).sum(axis=1)))
    if not closed:
        turn[:arm] = turn[len(points) - arm:] = 0.0
    out = _unit(before) - _unit(after)
    return turn, np.degrees(np.arctan2(out[:, 0], out[:, 1])) % 360


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.maximum(np.hypot(*v.T), 1e-9)[:, None]


def _sign(value: float) -> int:
    return int(value > 0) - int(value < 0)


def _n_alike(form: Landform, k: int, every: Sequence[tuple[int, Landform]], config: LandformConfig) -> int:
    """Combien de courbes voisines dessinent cette forme."""
    return 1 + len({
        j for j, other in every
        if j != k and other.kind == form.kind and math.dist(other.xy, form.xy) <= config.family_reach_m
        and abs((other.points_deg - form.points_deg + 180) % 360 - 180) <= config.family_angle_deg
    })
