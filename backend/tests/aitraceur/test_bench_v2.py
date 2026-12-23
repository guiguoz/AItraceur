"""Banc du moteur v2 (étape 6.10), sur la petite forêt d'essai."""

import json

import pytest
from pyproj import Transformer

from aitraceur.evalbench import bench_v2
from aitraceur.legs.catalog import CatalogConfig
from tests.aitraceur.fixtures.maps import bois
from tests.aitraceur.test_access import E0, EPSG, N0, _georeferenced

SMALL = CatalogConfig(max_sites=30, workers=0)


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    folder = tmp_path_factory.mktemp("banc")
    (folder / "bois.json").write_text(json.dumps(_georeferenced(bois())), encoding="utf-8")
    to_wgs = Transformer.from_crs(f"EPSG:{EPSG}", "EPSG:4326", always_xy=True).transform
    west, south = to_wgs(E0, N0)
    east, north = to_wgs(E0 + 600, N0 + 400)
    start = to_wgs(E0 + 300, N0 + 200)
    (folder / "briefs.json").write_text(json.dumps([{
        "name": "bois", "package": "bois.json", "format": "md", "color": "jaune", "start": start, "finish": start,
        "bbox": [west, south, east, north], "distance_km": [0.8, 1.6],
    }]), encoding="utf-8")
    return folder


def test_a_run_measures_every_proposal(folder, monkeypatch):
    make = bench_v2.Bench.catalog
    monkeypatch.setattr(bench_v2.Bench, "catalog", lambda self, seed: make(self, seed, SMALL))
    briefs = bench_v2.read_briefs(folder / "briefs.json")
    bench_v2.run(briefs, folder, [0], [0.0, 0.3], folder / "out", twice=True)
    rows = [json.loads(line) for line in (folder / "out" / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["temperature"] for r in rows] == [0.0, 0.3]
    for row in rows:
        assert row["courses"], row["reason"]
        assert row["identical"] and row["catalog_identical"]
        for course in row["courses"]:
            assert course["unreachable_hits"] == 0
            assert course["legs_ok"] == course["legs"] and not course["problems"]
            assert 800 <= course["length_m"] <= 1600
    table = (folder / "out" / "summary.md").read_text(encoding="utf-8").splitlines()
    assert len(table) == 4 and table[2].startswith("| bois | 0.0 | 0 |")
