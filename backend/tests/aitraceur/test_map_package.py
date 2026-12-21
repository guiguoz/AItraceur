"""Tests du lecteur Python MapPackage (étapes 2.3.3 et 2.3.4)."""

import json
import gzip
import pytest

from aitraceur.mapmodel.package import (
    load_map_package,
    to_wgs84,
    MAP_PACKAGE_SCHEMA,
    MapPackage,
    MapObject,
    MapSymbol,
    GeoRef,
)
from tests.aitraceur.fixtures.maps import village, bois


# ---------------------------------------------------------------------------
# Cartes synthétiques — chargement de base
# ---------------------------------------------------------------------------

def test_village_issprom_loads():
    pkg = load_map_package(village("ISSPROM2019"))
    assert isinstance(pkg, MapPackage)


def test_village_issom_loads():
    pkg = load_map_package(village("ISSOM2007"))
    assert isinstance(pkg, MapPackage)


def test_bois_loads():
    pkg = load_map_package(bois())
    assert isinstance(pkg, MapPackage)


def test_village_has_19_objects():
    pkg = load_map_package(village("ISSPROM2019"))
    assert len(pkg.objects) == 19


def test_bois_has_13_objects():
    pkg = load_map_package(bois())
    assert len(pkg.objects) == 13


# ---------------------------------------------------------------------------
# Géométries valides
# ---------------------------------------------------------------------------

def test_all_surfaces_valid_village():
    pkg = load_map_package(village("ISSPROM2019"))
    for obj in pkg.objects:
        if obj.kind == "A":
            assert obj.geom.is_valid, f"Surface invalide : objet {obj.index} (sym={obj.sym_num})"


def test_all_surfaces_valid_bois():
    pkg = load_map_package(bois())
    for obj in pkg.objects:
        if obj.kind == "A":
            assert obj.geom.is_valid, f"Surface invalide : objet {obj.index}"


# ---------------------------------------------------------------------------
# Schéma inconnu → ValueError
# ---------------------------------------------------------------------------

def test_wrong_schema_raises():
    bad = {**village(), "schema": "unknown/schema"}
    with pytest.raises(ValueError, match="Schéma inconnu"):
        load_map_package(bad)


def test_missing_field_raises():
    pkg_dict = village()
    del pkg_dict["georef"]
    with pytest.raises(ValueError, match="Champ obligatoire manquant"):
        load_map_package(pkg_dict)


# ---------------------------------------------------------------------------
# GeoRef non géoréférencé
# ---------------------------------------------------------------------------

def test_village_not_georeferenced():
    pkg = load_map_package(village())
    assert pkg.georef.georeferenced is False
    assert pkg.georef.epsg is None


def test_to_wgs84_raises_if_not_georef():
    pkg = load_map_package(village())
    with pytest.raises(ValueError, match="géoréférencée"):
        to_wgs84(pkg, [(100.0, 200.0)])


# ---------------------------------------------------------------------------
# to_wgs84 sur un paquet géoréférencé (Lambert-93)
# ---------------------------------------------------------------------------

def test_to_wgs84_georef():
    """Vérifie la conversion Lambert-93 → WGS84 sur un paquet géoréférencé."""
    pkg_dict = village()
    pkg_dict["georef"] = {
        "georeferenced": True,
        "epsg": 2154,
        "scale": 4000,
        "easting": 456000.0,
        "northing": 6903000.0,
        "grivation_deg": 0.0,
    }
    pkg = load_map_package(pkg_dict)
    # Coordonnée connue : centre approximatif France (Lambert-93 ~700000, 6600000 → ~lng 2°, lat 46°)
    result = to_wgs84(pkg, [(700000.0, 6600000.0)])
    assert len(result) == 1
    lng, lat = result[0]
    # Très approximatif — juste vérifier que la conversion s'effectue dans les bonnes plages
    assert 0.0 < lng < 5.0, f"lng inattendu : {lng}"
    assert 44.0 < lat < 48.0, f"lat inattendu : {lat}"


# ---------------------------------------------------------------------------
# Lecture JSON brut + gzip
# ---------------------------------------------------------------------------

def test_load_from_json_string():
    pkg_dict = bois()
    pkg = load_map_package(json.dumps(pkg_dict))
    assert len(pkg.objects) == 13


def test_load_from_gzip_bytes():
    pkg_dict = village()
    gz_bytes = gzip.compress(json.dumps(pkg_dict).encode())
    pkg = load_map_package(gz_bytes)
    assert len(pkg.objects) == 19


# ---------------------------------------------------------------------------
# Inventaire des symboles
# ---------------------------------------------------------------------------

def test_symbols_dict_keyed_by_sym_num():
    pkg = load_map_package(village())
    for sym_num, sym in pkg.symbols.items():
        assert sym_num == sym.sym_num


def test_bois_symbols_include_foret():
    pkg = load_map_package(bois())
    assert 405000 in pkg.symbols
    sym = pkg.symbols[405000]
    assert "A" in sym.kinds
    assert sym.n_objects == 1
