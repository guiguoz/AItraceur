"""Mode compétition (étape 12.1) : écarts de temps par catégorie, vérification d'ensemble."""

from dataclasses import replace
from itertools import pairwise

import pytest

from aitraceur.events import check as ev
from aitraceur.events.check import EventCourse, check_event, turning
from aitraceur.events.plan import asked_colors, category_fits
from aitraceur.legs.catalog import place
from aitraceur.levels.ffco import Color, load_levels, winner_time
from aitraceur.levels.formats import Format
from tests.aitraceur.fixtures.catalogs import entry

LEVELS = load_levels()


def course(name, points, *, color=Color.VIOLET, labels=None, categories=(), drawn=None, routes=None, element=False):
    """Circuit en ligne droite. `points` : départ, postes, arrivée. `element` : postes sur un élément reconnu."""
    n = len(points)
    sites = [
        replace(place(f"{x:g}:{y:g}" if element else f"point-{k}", (labels or {}).get(k, f"{name} {k}"), (x, y)), sym_num=int(element))
        for k, (x, y) in enumerate(points)
    ]
    legs = [entry(k, k + 1, (routes or {}).get(k, [a, b])) for k, (a, b) in enumerate(pairwise(points))]
    assert len(sites) == n
    return EventCourse(name, color, category_fits(LEVELS, Format.LD, categories), tuple(sites), tuple(drawn or points), tuple(legs))


def rules(courses, **options):
    return [f.rule for f in check_event(courses, options.pop("fmt", Format.LD), LEVELS, **options).findings]


FAR = [(0, 0), (500, 0), (500, 500), (0, 500), (0, 100)]
SHIFTED = [(0, 0), (700, 0), (700, 700), (0, 700), (0, 100)]


# --- Catégories ---

def test_a_circuit_shared_by_two_categories():
    d60, d65 = category_fits(LEVELS, Format.LD, ["D60", "D65"])
    assert d60.asked_min == d65.asked_min == (50, 50) and d60.color is Color.VIOLET
    assert d60.estimated_min < 50 < d65.estimated_min            # l'écart est partagé
    assert d60.gap_min == d65.gap_min == 0                       # et il est petit
    h70, h80 = category_fits(LEVELS, Format.LD, ["H70", "H80"])
    assert h70.gap_min < 0 < h80.gap_min                         # celui-ci ne se rattrape pas


def test_fits_of_a_traced_circuit():
    (h16,) = category_fits(LEVELS, Format.LD, ["H16"], reference_min=100)
    assert h16.estimated_min == pytest.approx(112) and h16.gap_min == pytest.approx(62)
    (h10,) = category_fits(LEVELS, Format.LD, ["H10"], reference_min=20)
    assert h10.asked_min == (20, 20) and h10.estimated_min is None and h10.gap_min == 0
    assert category_fits(LEVELS, Format.LD, []) == ()


def test_categories_of_different_levels():
    assert asked_colors(category_fits(LEVELS, Format.LD, ["H16", "H18", "H60"])) == (Color.VIOLET, Color.NOIR)


@pytest.mark.parametrize("fmt", list(Format))
def test_championship_circuits_follow_the_regulation(fmt):
    """Chaque âge du règlement a son circuit, chez les dames et les hommes, d'une seule couleur."""
    circuits = LEVELS.events.championships[fmt]
    entered = [c for circuit in circuits for c in circuit.categories]
    assert set(entered) == {f"{sex}{t.age}" for t in LEVELS.winner_times[fmt] for sex in "DH"}
    for circuit in circuits:
        assert len({winner_time(LEVELS, fmt, int(c[1:])).color for c in circuit.categories}) == 1
    assert len({c.name for c in circuits}) == len(circuits)


# --- Vérification d'ensemble ---

def test_circuits_that_do_not_meet():
    away = [(x + 3000, y) for x, y in FAR]
    found = check_event([course("A", FAR), course("B", away)], Format.LD, LEVELS)
    assert found.findings == () and found.n_visits == len(found.places) == found.n_single == 6


@pytest.mark.parametrize(("gap", "labels", "expected"), [
    (20, {}, [ev.CLOSE]), (45, {}, []), (45, {2: "rocher"}, [ev.CLOSE]), (61, {2: "rocher"}, []),
])
def test_two_controls_too_close_on_two_circuits(gap, labels, expected):
    other = [(0, 0), (900, 100), (500 + gap, 500), (300, 900), (0, 100)]
    found = check_event([course("A", FAR, labels=labels), course("B", other, labels=labels)], Format.LD, LEVELS).findings
    faults = [f for f in found if f.is_fault]
    assert [f.rule for f in faults] == expected
    if faults:
        assert "Poste 2 de « A », et poste 2 de « B »" in faults[0].detail_fr and faults[0].merge
        assert faults[0].source_fr == "Traçage – Principes, p. 10"


def test_a_pair_already_judged_with_its_own_circuit():
    """Les deux postes sont sur A : c'est « Vérifier mon circuit » qui le dit."""
    a = course("A", [(0, 0), (500, 0), (500, 500), (520, 500), (0, 100)])
    b = course("B", [(0, 0), (520, 500), (900, 900), (0, 100)])
    assert ev.CLOSE not in rules([a, b])


def test_the_start_flag_counts():
    b = course("B", [(3000, 0), (15, 10), (3000, 600), (3000, 100)])
    (fault,) = [f for f in check_event([course("A", FAR), b], Format.LD, LEVELS).findings if f.rule == ev.CLOSE]
    assert fault.detail_fr.startswith("Départ de « A », et poste 1 de « B »") and not fault.merge


def test_in_town_the_run_counts():
    a, b = course("A", FAR), course("B", [(0, 0), (900, 0), (518, 500), (0, 900), (0, 100)])
    assert ev.CLOSE not in rules([a, b], fmt=Format.SPRINT, run_m=lambda p, q: 40)
    assert ev.CLOSE in rules([a, b], fmt=Format.SPRINT, run_m=lambda p, q: 20)


def test_same_element_drawn_twice():
    """Deux clics à 6 m l'un de l'autre sur le même rocher : un poste, mais deux numéros dans OCAD."""
    a = course("A", FAR, element=True)
    b = course("B", FAR, element=True, drawn=[FAR[0], (506, 0), *FAR[2:]])
    found = check_event([a, b], Format.LD, LEVELS)
    (twice,) = [f for f in found.findings if f.is_fault]
    assert twice.rule == ev.APART and twice.merge and "à 6 m" in twice.detail_fr
    assert len(found.places) == 3 and found.n_visits == 6 and found.n_single == 0


def test_a_common_first_control():
    b = [FAR[0], FAR[1], (900, 300), (900, 900), FAR[4]]
    (first,) = [f for f in check_event([course("A", FAR), course("B", b)], Format.LD, LEVELS).findings if f.rule == ev.FIRST]
    assert not first.is_fault and "« A » et « B »" in first.detail_fr and first.source_fr.startswith("Mémento du corps arbitral")


def test_the_same_leg_run_both_ways():
    a, b = course("A", FAR), course("B", [(0, 0), *FAR[3:0:-1], (0, 100)])
    found = check_event([a, b], Format.LD, LEVELS).findings
    both = [f for f in found if f.rule == ev.BOTH_WAYS]
    assert any("1 → 2 de « A », et 2 → 3 de « B »" in f.detail_fr and "sur 500 m" in f.detail_fr for f in both)
    assert not any(f.is_fault for f in found)
    # Les postes communs ne redisent pas la même chose ; à celui-ci, A arrive du départ et B repart vers l'arrivée.
    assert [f.detail_fr[:36] for f in found if f.rule == ev.OPPOSITE] == ["Poste 1 de « A » et 3 de « B » : « A"]
    assert ev.BOTH_WAYS not in rules([a, replace(a, name="B")])            # la même jambe, dans le même sens


def test_circuits_that_turn_against_the_others():
    turned = [(x + 3000, y) for x, y in [FAR[0], *FAR[3:0:-1], FAR[4]]]
    away = [(x + 9000, y) for x, y in FAR]
    a, b, c = course("A", FAR), course("B", turned), course("C", away)
    assert turning(a) > 0.15 > -0.15 > turning(b)
    (turn,) = check_event([a, b, c], Format.LD, LEVELS).findings
    assert turn.rule == ev.TURN and turn.detail_fr.startswith("« B » tourne dans le sens des aiguilles")
    straight = course("D", [(5000, 0), (5500, 0), (6000, 10), (5000, 100)])
    assert abs(turning(straight)) < 0.15 and rules([a, straight]) == []     # pas de sens net : rien à dire


def test_arriving_where_another_circuit_leaves():
    """Au poste commun, B repart vers l'ouest, d'où vient A."""
    a = course("A", [(0, 0), (500, 0), (800, 700), (0, 900)])
    b = course("B", [(900, -800), (500, 0), (100, 30), (0, 900)])
    found = [f for f in check_event([a, b], Format.LD, LEVELS).findings if f.rule == ev.OPPOSITE]
    assert len(found) == 1 and "« A » arrive par où « B » repart" in found[0].detail_fr


def test_levels_of_the_categories():
    away = [(x + 3000, y) for x, y in FAR]
    mixed = course("X", FAR, categories=["H16", "H18"])
    easy = course("Y", away, color=Color.ORANGE, categories=["H60"])
    one, two = check_event([mixed, easy], Format.LD, LEVELS).findings
    assert one.detail_fr == "« X » réunit des catégories de niveaux différents : H16 en violet ; H18 en noir."
    assert two.detail_fr == "« Y » est orange ; le règlement demande violet pour H60."


def test_colours_required_for_a_colour_event():
    courses = [course("A", FAR, color=Color.VERT), course("B", [(x + 3000, y) for x, y in FAR], color=Color.BLEU)]
    (missing,) = check_event(courses, Format.MD, LEVELS, color_event=True).findings
    assert missing.detail_fr == "Il manque un circuit jaune, orange et violet."
    assert rules(courses) == []


def test_a_leg_without_a_route():
    a = course("A", FAR)
    assert check_event([replace(a, legs=(None,) * 4), course("B", SHIFTED)], Format.LD, LEVELS).places


def test_long_lists_are_cut():
    names = [course(f"C{k}", FAR) for k in range(8)]
    (first,) = [f for f in check_event(names, Format.LD, LEVELS).findings if f.rule == ev.FIRST]
    assert "« C3 » et 4 autres" in first.detail_fr
