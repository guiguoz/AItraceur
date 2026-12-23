"""Projection des postes du moteur v1 sur les emplacements de la carte (étape 3.9)."""

import math

import pytest

from src.services.generation.geo_utils import M_PER_DEG_LAT, m_per_deg_lng
from src.services.generation.site_projection import project_controls, site_points, straight_length_m

LNG0, LAT0 = -0.70, 49.27


def at(x, y):
    return (LNG0 + x / m_per_deg_lng(LAT0), LAT0 + y / M_PER_DEG_LAT)


def control(x, y, order=1, **extra):
    lng, lat = at(x, y)
    return {"x": lng, "y": lat, "type": "control", "order": order, **extra}


def places(controls):
    return [(round((c["x"] - LNG0) * m_per_deg_lng(LAT0)), round((c["y"] - LAT0) * M_PER_DEG_LAT))
            for c in controls]


SITES = [at(0, 0), at(100, 0), at(110, 0), at(200, 0)]


def test_control_goes_to_the_nearest_site():
    out, moved, removed = project_controls([control(92, 5)], SITES, "sprint")
    assert (places(out), moved, removed) == ([(100, 0)], 1, 0)


def test_control_on_a_site_does_not_count_as_moved():
    out, moved, removed = project_controls([control(100, 0.2)], SITES, "sprint")
    assert (places(out), moved, removed) == ([(100, 0)], 0, 0)


@pytest.mark.parametrize("mode, kept", [("sprint", 0), ("forest", 1)])
def test_too_far_from_any_site(mode, kept):
    out, _, removed = project_controls([control(100, 60)], SITES, mode)
    assert (len(out), removed) == (kept, 1 - kept)


def test_two_controls_never_share_a_place_nor_come_too_close():
    """110 est à 10 m de 100 : trop près en sprint (15 m). Le second poste est retiré."""
    out, _, removed = project_controls([control(99, 0), control(105, 3, order=2)], SITES, "sprint")
    assert (places(out), removed) == ([(100, 0)], 1)


def test_orders_are_renumbered_after_a_removal():
    out, _, _ = project_controls(
        [control(0, 0, 1), control(100, 60, 2), control(200, 0, 3)], SITES, "sprint")
    assert [c["order"] for c in out] == [1, 2]


def test_points_chosen_by_the_user_stay():
    out, moved, removed = project_controls([control(60, 60)], SITES, "sprint", keep=[at(60, 60)])
    assert (places(out), moved, removed) == ([(60, 60)], 0, 0)
    out, _, _ = project_controls([control(60, 60, reused=True)], SITES, "sprint")
    assert places(out) == [(60, 60)]


def test_start_and_finish_are_moved_but_never_removed():
    circuit = [control(95, 0, 1, type="start"), control(200, 5, 2), control(96, 0, 3, type="finish"),]
    out, moved, _ = project_controls(circuit, SITES, "sprint")
    assert (places(out), moved) == ([(100, 0), (200, 0), (100, 0)], 3)
    out, moved, removed = project_controls([control(500, 500, type="start")], SITES, "sprint")
    assert (places(out), moved, removed) == ([(500, 500)], 0, 0)


def test_nothing_changes_without_a_registry_map():
    body = {"candidate_points": [{"x": 1, "y": 2}]}
    assert site_points(body) == []
    controls = [control(3, 3)]
    assert project_controls(controls, [], "sprint") == (controls, 0, 0)


def test_site_points_come_before_the_sample():
    body = {"zones_source": "registry", "candidate_points": [{"x": 1, "y": 2}], "site_points": [[3, 4], [5, 6]]}
    assert site_points(body) == [(3.0, 4.0), (5.0, 6.0)]
    del body["site_points"]
    assert site_points(body) == [(1.0, 2.0)]


def test_straight_length():
    assert straight_length_m([control(0, 0), control(30, 40), control(30, 140)]) == pytest.approx(150, rel=1e-3)
    assert math.isclose(straight_length_m([control(0, 0)]), 0)
