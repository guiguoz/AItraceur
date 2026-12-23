"""Coefficients de temps des catégories."""

import pytest

from aitraceur.levels.formats import Format
from aitraceur.levels.pace import category_pace, category_paces


@pytest.mark.parametrize("fmt", list(Format))
def test_h21_is_the_reference(fmt):
    paces = category_paces(fmt)
    assert category_pace(fmt, "H21").factor == 1
    assert len({p.category for p in paces}) == len(paces)
    assert all(p.factor >= 1 and p.n_races >= 1 and p.source_fr for p in paces)
    assert {p.reliability for p in paces} <= {"bonne", "moyenne", "faible", "référence"}


def test_forest_and_sprint_differ():
    assert category_pace(Format.MD, "D21").factor == category_pace(Format.LD, "D21").factor == 1.32
    assert category_pace(Format.SPRINT, "D21").factor == 1.17


def test_unknown_category():
    assert category_pace(Format.MD, "H10") is None      # aucune course relevée
    assert category_pace(Format.SPRINT, "D80") is None


def test_few_races_are_never_called_reliable():
    for fmt in Format:
        assert not [p for p in category_paces(fmt) if p.n_races <= 2 and p.reliability == "bonne"]
