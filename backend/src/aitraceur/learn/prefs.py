"""Trace des choix du traceur (étape 6.12). Rien n'est appris ici : c'est la matière de la phase 9."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from aitraceur.levels.ffco import Color
from aitraceur.levels.formats import Format

ENGINE = "v2-p6"
"""À changer quand les notes ou les règles changent : les choix ne se comparent qu'à moteur égal."""

KINDS = {
    "adopted": "proposition adoptée ; offered : les autres propositions",
    "replaced": "poste remplacé ; offered : le circuit d'avant, place : le rang du poste",
    "leg_chosen": "jambe choisie en pas à pas ; site_ids : départ et arrivée de la jambe, offered : toutes les jambes montrées",
    "checked": "circuit du traceur vérifié ; ok : le verdict",
}


@dataclass(frozen=True)
class Choice:
    kind: str
    map_id: str
    fmt: Format
    color: Color
    site_ids: tuple[str, ...]                         # le circuit ou la jambe, départ et arrivée compris
    offered: tuple[tuple[str, ...], ...] = ()         # ce que le traceur avait sous les yeux et n'a pas pris
    category: str | None = None
    place: int | None = None
    ok: bool | None = None

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"Choix inconnu : {self.kind!r}")


def append_choice(path: Path, choice: Choice, *, when: datetime | None = None) -> None:
    """Une ligne de plus dans le fichier ; rien n'y est jamais réécrit."""
    row = {"at": (when or datetime.now(UTC)).isoformat(timespec="seconds"), "engine": ENGINE, **asdict(choice)}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_choices(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []
