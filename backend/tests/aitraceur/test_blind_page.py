"""Comparaison à l'aveugle (étape 6.11) : la page ne dit rien, la clé dit tout."""

import json
import random

import pytest
from PIL import Image

from tools.blind_page import build, straight_m, tally

BRIEFS = [{"name": "bois", "label": "Moyenne distance jaune", "package": "bois.json", "format": "md", "distance_km": [1.8, 2.2]}]
OLD = [[2.000, 48.000], [2.004, 48.002], [2.000, 48.000]]
NEW = [[2.000, 48.000], [2.005, 48.003], [2.000, 48.000]]


def _moved(course, s):
    """Le même circuit, le poste décalé de quelques mètres : deux comparaisons ne montrent jamais le même."""
    return [course[0], [course[1][0] + s * 1e-4, course[1][1]], course[2]]


@pytest.fixture
def renders(tmp_path):
    Image.new("RGB", (1000, 800), "white").save(tmp_path / "bois.png")
    return {"bois.json": {"png": str(tmp_path / "bois.png"), "southWest": [47.995, 1.995], "northEast": [48.005, 2.010]}}


def _build(renders, seeds=(0, 1, 2, 3)):
    v2 = [{"name": "bois", "seed": s, "courses": [{"points": _moved(NEW, s)}]} for s in seeds]
    return build(BRIEFS, {"bois": {str(s): _moved(OLD, s) for s in seeds}}, v2, renders, list(seeds), random.Random(0))


def test_the_key_tells_where_the_new_engine_is(renders):
    maps, shown, key = _build(renders)
    assert len(maps) == 1 and len(shown) == len(key) == 4
    assert sorted(k["v2"] for k in key) == ["A", "A", "B", "B"]
    for pair, entry in zip(shown, key, strict=True):
        assert pair[entry["v2"]][1][0] > pair[{"A": "B", "B": "A"}[entry["v2"]]][1][0]      # le poste de NEW est plus à l'est


def test_the_page_gives_no_hint(renders):
    _, shown, _ = _build(renders)
    assert all(set(pair) == {"map", "text", "A", "B", "names", "sizes"} for pair in shown)
    assert "v2" not in json.dumps(shown) and "seed" not in json.dumps(shown)


def test_pairs_without_a_course_are_left_out(renders, capsys):
    v2 = [{"name": "bois", "seed": 0, "courses": []}]
    maps, shown, _ = build(BRIEFS, {"bois": {"0": OLD}}, v2, renders, [0], random.Random(0))
    assert maps == shown == []
    assert "laissée de côté" in capsys.readouterr().err


def test_tally():
    key = [{"n": 1, "v2": "A"}, {"n": 2, "v2": "B"}, {"n": 3, "v2": "A"}, {"n": 4, "v2": "A"}]
    found = tally(key, "1A 2A 3Nac 4Aa")
    assert (found["v2_wins"], found["chosen"], found["neither"]) == (2, 3, 1)
    assert found["k7"] == pytest.approx(2 / 3) and found["neither_share"] == 0.25
    assert found["motifs"] == {"amas de postes": 2, "jambes sans intérêt": 1}


def test_names_follow_their_course_and_old_courses_can_be_changed(renders):
    v2 = [{"name": "bois", "seed": 0, "courses": [{"points": NEW}]}]
    define = lambda brief: lambda course: ["rocher" if course == NEW else "trou"]
    _, shown, key = build(BRIEFS, {"bois": {"4": OLD}}, v2, renders, [0], random.Random(0), [4], define)
    side = key[0]["v2"]
    assert shown[0]["names"] == {side: ["rocher"], {"A": "B", "B": "A"}[side]: ["trou"]}


def test_the_same_course_is_never_shown_twice(renders):
    v2 = [{"name": "bois", "seed": s, "courses": [{"points": _moved(NEW, s)}]} for s in (0, 1)]
    with pytest.raises(ValueError, match="déjà montré"):
        build(BRIEFS, {"bois": {"0": OLD, "1": OLD}}, v2, renders, [0, 1], random.Random(0))


def test_a_brief_can_choose_its_pairs(renders):
    v2 = [{"name": "bois", "seed": s, "courses": [{"points": _moved(NEW, s)}]} for s in (10, 11)]
    brief = BRIEFS[0] | {"pairs": [[10, 4], [11, 2]]}
    _, shown, key = build([brief], {"bois": {"4": OLD, "2": _moved(OLD, 2)}}, v2, renders, [0], random.Random(0))
    assert sorted(k["seed"] for k in key) == [10, 11] and len(shown) == 2


def test_each_course_says_its_own_length(renders):
    _, shown, key = _build(renders, (0,))
    assert straight_m(NEW) == pytest.approx(1000, abs=5)
    assert shown[0]["sizes"][key[0]["v2"]] == "1,0 km, 1 poste"
