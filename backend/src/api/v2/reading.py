"""Lecture d'une carte enregistrée : paquet + norme forcée + corrections du traceur.

Point de passage unique : le panneau « Lecture de la carte » et le pont v1 doivent voir
exactement la même carte.
"""

from __future__ import annotations

import unicodedata

from aitraceur.mapmodel.package import MapPackage, MapSymbol, load_map_package
from aitraceur.symbols.classify import MapReading, read_map
from api.v2 import storage


def library_key(sym: MapSymbol) -> str:
    """Clé « nom normalisé|type » d'une correction réutilisable d'une carte à l'autre."""
    folded = unicodedata.normalize("NFD", sym.name.casefold())
    name = "".join(c for c in folded if unicodedata.category(c) != "Mn")
    return f"{' '.join(name.split())}|{','.join(sorted(sym.kinds))}"


def effective_overrides(map_id: str, pkg: MapPackage) -> dict[int, str]:
    """Rôles choisis par le traceur : pour cette carte, sinon retenus d'une autre.

    Un choix enregistré à null sur cette carte écarte la correction retenue.
    """
    local = storage.load_overrides(map_id)
    library = storage.load_symbol_library()
    out: dict[int, str] = {}
    for sym_num, sym in pkg.symbols.items():
        key = str(sym_num)
        role = local[key] if key in local else library.get(library_key(sym)) if sym.name.strip() else None
        if role is not None:
            out[sym_num] = role
    return out


def read_stored_map(map_id: str) -> tuple[MapPackage, MapReading, dict[int, str]]:
    """Renvoie le paquet, sa lecture et les rôles choisis par le traceur."""
    pkg = load_map_package(storage.load_package(map_id))
    overrides = effective_overrides(map_id, pkg)
    reading = read_map(
        pkg, forced_standard=storage.load_forced_standard(map_id), overrides=overrides,
    )
    return pkg, reading, overrides
