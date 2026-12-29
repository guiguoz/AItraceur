"""Page où le traceur critique les circuits, jambe par jambe (étape 6.11)."""

import pytest
from PIL import Image

from tools.review_page import best_course, panel


def test_the_best_course_of_every_seed_is_shown():
    rows = [
        {"name": "bois", "temperature": 0, "courses": [{"score": 0.5}, {"score": 0.4}]},
        {"name": "bois", "temperature": 0, "courses": [{"score": 0.7}]},
        {"name": "bois", "temperature": 0.1, "courses": [{"score": 0.9}]},
        {"name": "ville", "temperature": 0, "courses": [{"score": 0.8}]},
    ]
    assert best_course(rows, "bois") == {"score": 0.7}
    assert best_course(rows, "mer") is None


def test_routes_are_drawn_on_the_same_piece_of_map(tmp_path):
    """Un itinéraire qui fait un grand détour reste dans l'image."""
    Image.new("RGB", (1000, 800), "white").save(tmp_path / "bois.png")
    renders = {"bois.json": {"png": str(tmp_path / "bois.png"), "southWest": [47.995, 1.995], "northEast": [48.005, 2.010]}}
    raw = {"name": "bois", "label": "Moyenne distance noire", "package": "bois.json", "format": "md"}
    course = {"points": [[2.000, 48.000], [2.004, 48.000]], "length_m": 298.0}
    legs = [{"m": 298, "routes": [{"xy": [[2.000, 48.000], [2.002, 48.004], [2.004, 48.000]], "m": 940, "more": 0}]}]
    found = panel(raw, course, legs, renders, 7)
    width, height = found["size"]
    route = found["legs"][0]["routes"][0]["xy"]
    assert all(0 <= x <= width and 0 <= y <= height for x, y in route)
    assert route[0] == pytest.approx(found["points"][0]) and route[-1] == pytest.approx(found["points"][1])
    assert found["km"] == 0.3 and not found["town"]
    assert found["id"] == 7                                              # les remarques suivent le circuit, pas sa place
    assert panel(raw | {"format": "sprint"}, course, legs, renders, 0)["town"]
    assert found["was"] == [] and panel(raw | {"was": [{"id": 5, "legs": 16}]}, course, legs, renders, 12)["was"][0]["id"] == 5
