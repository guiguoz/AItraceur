"""Définition de poste (symboles IOF) d'un emplacement : quel élément, et où se trouve la balise.

Les cases sont celles de l'IOF : C, lequel de plusieurs éléments semblables ; D, l'élément ; E, sa nature ou le second
élément ; F, croisement, jonction ou coude ; G, la place de la balise. Une case reste vide quand la règle le permet.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from scipy.spatial import cKDTree

from aitraceur.mapmodel.package import MapPackage
from aitraceur.sites.extract import element_name
from aitraceur.sites.model import XY, Site
from aitraceur.symbols.classify import MapReading
from aitraceur.terrain.config import is_sprint
from aitraceur.terrain.layers import usable_semantics

_DATA = Path(__file__).with_name("definitions.json")

WAYS_FR = ("nord", "nord-est", "est", "sud-est", "sud", "sud-ouest", "ouest", "nord-ouest")
MIDDLE = "0.5"
SPECIAL_ITEM = "6.1"            # sens fixé par l'organisateur : à expliquer aux coureurs
_WHICH_WAY = "0.1"
_RUINED, _CROSSING, _JUNCTION, _BEND = "8.11", "10.1", "10.2", "11.1"
_SIDE, _INSIDE, _OUTSIDE, _TIP, _END, _FOOT = "12.1", "12.4", "12.5", "12.6", "12.7", "12.11"
_TIP_MAX_DEG = 45.0             # définitions de postes 2024, 12.4 et 12.6 : en dessous de 45°, c'est une pointe
_SOLID = ("5.11", "3.1")        # bâtiment, eau infranchissable
_CLIFF = "2.1"                  # 12.11 : à une falaise, la balise est au pied, sans qu'on ait à le dire

# Rayon du cercle de poste sur le terrain. Forêt : 75 m de large (ISOM 2017-2, symbole 703). Ville : 6 mm au 1:4 000.
_CIRCLE_M = {"sprint": 12.0, "foret": 37.5}
_NEAR_EDGE = 0.75               # implementation : au-delà, l'autre élément est « près du bord du cercle » et ne trompe pas
_CLEAR_DEG = 67.5               # implementation : « le plus au nord » se voit au premier coup d'œil
_SAME_PLACE_M = 1.0             # implementation


@dataclass(frozen=True)
class Mark:
    """Un symbole de définition. `way` : direction sur la feuille, de 0 (nord) à 7 (nord-ouest) par huitièmes de tour."""
    number: str
    way: int | None = None


@dataclass(frozen=True)
class Definition:
    element: Mark                       # D
    nature: Mark | None = None          # E
    meeting: Mark | None = None         # F
    where: Mark | None = None           # G
    which: Mark | None = None           # C
    text_fr: str = ""
    note_fr: str | None = None          # ce que le traceur doit regarder


class Definitions:
    """Définitions des postes d'une carte. Les directions sont celles de la feuille, dont le haut est au nord magnétique."""

    def __init__(self, pkg: MapPackage, reading: MapReading, sites: Sequence[Site]) -> None:
        self._turn_deg = pkg.georef.grivation_deg
        self._radius_m = _NEAR_EDGE * _CIRCLE_M["sprint" if is_sprint(reading.detection.standard) else "foret"]
        # Un emplacement que l'application refuse reste un élément que le coureur voit ; un élément absent du terrain, non.
        spots = [(s.xy, self._plain(s)) for s in sites if s.rejected not in ("terrain_absent", "symbole_a_confirmer")]
        spots += self._small_features(pkg, reading, sites)
        self._spots = [(xy, d) for xy, d in spots if d is not None]
        self._tree = cKDTree([xy for xy, _ in self._spots]) if self._spots else None

    def of(self, site: Site) -> Definition | None:
        """`None` si l'élément n'a pas de symbole connu."""
        plain = self._plain(site)
        if plain is None:
            return None
        others = self._alike(site.xy, plain)
        which = _which([self._on_sheet(o, site.xy) for o in others])
        notes = []
        if plain.element.number == SPECIAL_ITEM:
            notes.append("objet particulier : à expliquer aux coureurs")
        if others and which is None:
            notes.append("plusieurs éléments semblables dans le cercle : à vérifier")
        return replace(plain, which=which, text_fr=_text(site, plain, which), note_fr=" ; ".join(notes) or None)

    def _plain(self, site: Site) -> Definition | None:
        """Tout sauf la case C."""
        numbers, ruined = element_numbers()
        marks = [Mark(numbers[name]) for name in site.elements if name in numbers]
        if not marks:
            return None
        if site.kind in ("jonction", "croisement"):
            # Les deux éléments sont donnés même s'ils sont pareils (10.1 et 10.2).
            different = list(dict.fromkeys(marks))
            if len({m.number.split(".")[0] for m in different}) == 1:
                different.sort(key=lambda m: int(m.number.split(".")[1]))       # la route avant le chemin, avant le layon
            one, two = (different * 2)[:2]
            return Definition(one, two, Mark(_CROSSING if site.kind == "croisement" else _JUNCTION))
        return Definition(
            marks[0],
            nature=Mark(_RUINED) if site.elements[0] in ruined else None,
            meeting=Mark(_BEND) if site.kind == "coude" else None,
            where=self._where(site, marks[0]),
        )

    def _where(self, site: Site, element: Mark) -> Mark | None:
        if site.kind == "pied":
            return None if element.number == _CLIFF else Mark(_FOOT)
        if site.kind == "cote" and site.access_bearing_deg is not None:
            return Mark(_SIDE, self._way(site.access_bearing_deg))
        if site.points_to_deg is None:
            return None
        way = self._way(site.points_to_deg)
        if site.kind == "extremite":
            return Mark(_END, way)
        if site.kind != "coin":
            return None
        if site.wedge_deg is not None and site.wedge_deg < _TIP_MAX_DEG:
            return Mark(_TIP, way)
        # Le coureur est dedans s'il se tient entre les deux côtés de l'angle. S'il est sur l'angle même, il est dedans
        # aussi, sauf quand l'élément est plein : il ne peut pas être dans une maison.
        if site.access_bearing_deg is None:
            inside = element.number not in _SOLID
        else:
            inside = _gap(site.access_bearing_deg, site.points_to_deg + 180) < (site.wedge_deg or 0.0) / 2
        return Mark(_INSIDE if inside else _OUTSIDE, way)

    def _way(self, bearing_deg: float) -> int:
        return round((bearing_deg - self._turn_deg) / 45) % 8

    def _on_sheet(self, a: XY, b: XY) -> float:
        """Direction de a vers b sur la feuille, en degrés."""
        return (math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) - self._turn_deg) % 360

    def _alike(self, xy: XY, plain: Definition) -> list[XY]:
        """Les autres endroits du cercle qui auraient la même définition."""
        found: list[XY] = []
        for k in sorted(self._tree.query_ball_point(xy, self._radius_m)) if self._tree is not None else ():
            other, definition = self._spots[k]
            if definition == plain and all(math.dist(other, p) > _SAME_PLACE_M for p in (xy, *found)):
                found.append(other)
        return found

    def _small_features(self, pkg, reading, sites) -> list[tuple[XY, Definition | None]]:
        """Rochers, arbres… : l'application ne garde qu'un emplacement quand deux se touchent presque ; le coureur en voit deux."""
        semantics, _ = usable_semantics(reading, allow_unresolved=True)
        numbers, _ = element_numbers()
        absent = {s.object_index for s in sites if s.rejected == "terrain_absent"}
        out = []
        for obj in pkg.objects:
            sem = semantics.get(obj.sym_num)
            if obj.kind != "P" or sem is None or not sem.site or obj.geom is None or obj.geom.is_empty:
                continue
            number = numbers.get(element_name(sem))
            if number is not None and (obj.object_index is None or obj.object_index not in absent):
                out.append(((obj.geom.x, obj.geom.y), Definition(Mark(number))))
        return out


def _which(from_others_deg: Sequence[float]) -> Mark | None:
    """Case C : « le plus au nord », ou « celui du milieu ». `None` s'il est seul, ou si aucune direction n'est nette."""
    if not from_others_deg:
        return None
    worst, way = min((max(_gap(a, 45 * way) for a in from_others_deg), way) for way in range(8))
    if worst <= _CLEAR_DEG:
        return Mark(_WHICH_WAY, way)
    if len(from_others_deg) == 2 and _gap(*from_others_deg) >= 180 - _CLEAR_DEG:
        return Mark(MIDDLE)
    return None


def _gap(a_deg: float, b_deg: float) -> float:
    return abs((a_deg - b_deg + 180) % 360 - 180)


_WHERE_FR = {_INSIDE: "angle intérieur", _OUTSIDE: "angle extérieur", _TIP: "pointe"}


def _text(site: Site, plain: Definition, which: Mark | None) -> str:
    text = site.label_fr
    if plain.where is not None and plain.where.way is not None:
        text += f", {_WHERE_FR.get(plain.where.number, 'au')} {WAYS_FR[plain.where.way]}"
    if which is not None:
        text += ", celui du milieu" if which.number == MIDDLE else f", le plus au {WAYS_FR[which.way]}"
    return text.replace("au est", "à l'est").replace("au ouest", "à l'ouest")


@lru_cache(maxsize=1)
def element_numbers() -> tuple[dict[str, str], frozenset[str]]:
    """Nom de l'élément → numéro de la colonne D ; et les éléments en ruine."""
    data = json.loads(_DATA.read_text(encoding="utf-8"))
    return data["elements"], frozenset(data["ruined"])
