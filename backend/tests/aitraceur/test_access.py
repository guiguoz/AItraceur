"""Tests de l'indicateur K1 (étape 3.10)."""

import json

from pyproj import Transformer

from aitraceur.evalbench.access import unreachable_counter
from tests.aitraceur.fixtures.maps import village

EPSG = 2154
E0, N0 = 700_000.0, 6_600_000.0


def _georeferenced(pkg: dict) -> dict:
    def move(c):
        return [c[0] + E0, c[1] + N0] if isinstance(c[0], (int, float)) else [move(x) for x in c]

    pkg["objects"] = [{**o, "c": move(o["c"])} for o in pkg["objects"]]
    x0, y0, x1, y1 = pkg["bbox"]
    pkg["bbox"] = [x0 + E0, y0 + N0, x1 + E0, y1 + N0]
    pkg["georef"].update(georeferenced=True, epsg=EPSG, easting=E0, northing=N0)
    return pkg


def test_counts_the_points_nobody_can_reach(tmp_path):
    path = tmp_path / "village.json"
    path.write_text(json.dumps(_georeferenced(village())), encoding="utf-8")
    to_wgs = Transformer.from_crs(f"EPSG:{EPSG}", "EPSG:4326", always_xy=True)
    street, corner, yard = (to_wgs.transform(E0 + x, N0 + y) for x, y in [(100, 75), (150, 90), (160, 30)])
    count = unreachable_counter(path)
    assert count([street, corner, street]) == 0
    assert count([street, yard, corner, yard, street]) == 2
