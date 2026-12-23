"""Revue de calage avec le traceur (étape 4.6) : ce que la FFCO ne chiffre pas.

Usage depuis backend/ :
    python tools/calage.py        # questions, avec les valeurs en vigueur

Une réponse passe par `PUT /api/v2/levels/params` pour l'essayer, puis s'inscrit dans
`ffco_levels.json` avec `"source": "traceur, <date>"` pour être livrée à tous.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from aitraceur.levels.ffco import Color, Levels, load_levels  # noqa: E402
from aitraceur.levels.formats import Format  # noqa: E402

VERT, BLEU, JAUNE, ORANGE, VIOLET, NOIR = Color


@dataclass(frozen=True)
class Question:
    """Une question de l'annexe A2 §7 (11 et 12 ajoutées en phase 4), et les règles concernées."""

    text: str
    names: tuple[str, ...]
    colors: tuple[Color, ...]
    fmt: Format = Format.MD       # la moyenne et la longue distance partagent ces règles


QUESTIONS = (
    Question("Jusqu'à quelle distance d'un chemin (ou d'une autre ligne) un poste bleu est-il « à proximité » ?",
             ("site_max_dist_to_line_m",), (BLEU,)),
    Question("À quelle distance maximale du poste doit se trouver le point d'attaque ?",
             ("attack_max_m",), (BLEU, JAUNE)),
    Question("Au-delà de quelle distance une ligne derrière le poste n'arrête-t-elle plus le coureur ?",
             ("catching_max_m",), (BLEU, JAUNE, ORANGE)),
    Question("Combien de changements de direction sans poste, entre deux postes d'un circuit vert ?",
             ("max_unmarked_turns_leg",), (VERT,)),
    Question("En vert, un seul itinéraire est permis : à partir de quel écart une variante n'en est-elle plus une ?",
             ("single_route_min_extra",), (VERT,)),
    Question("En sprint, quel angle compte comme un changement de direction ?",
             ("turn_angle_deg",), (BLEU, JAUNE, ORANGE), Format.SPRINT),
    Question("Quels terrains peut-on faire traverser à chaque couleur ?",
             ("speed_classes_allowed",), (VERT, BLEU, JAUNE, ORANGE, VIOLET, NOIR)),
    Question("Allure de chaque couleur par rapport au noir (temps multiplié par).",
             ("pace_factor",), (VERT, BLEU, JAUNE, ORANGE, VIOLET, NOIR)),
    Question("Falaises et ravines (classe L3) : un circuit bleu peut-il les suivre ?",
             ("handrail_classes",), (BLEU,)),
    Question("Part des postes violets sans ligne d'arrêt.", ("catching_absent_min_share",), (VIOLET,)),
    Question("Un petit objet (arbre, rocher, butte) collé au chemin convient-il en vert et en bleu ? À moins de combien ?",
             ("site_beside_line_m",), (VERT, BLEU)),
    Question("En sprint bleu et jaune, combien d'éléments semblables tolérer à moins de 30 m du poste ?",
             ("site_max_similar_nearby",), (BLEU, JAUNE), Format.SPRINT),
)


def _text(value: object, unit: str | None) -> str:
    return ", ".join(value) if isinstance(value, tuple) else f"{value} {unit or ''}".rstrip()


def lines(levels: Levels) -> list[str]:
    out = []
    for n, q in enumerate(QUESTIONS, start=1):
        out.append(f"{n}. {q.text}")
        for name in q.names:
            for color in q.colors:
                p = levels.spec(color, q.fmt).param(name)
                value = p.info.null_fr if p.value is None else _text(p.value, p.info.unit)
                out.append(f"   {color.value} : {value} ({p.source_fr})")
    return out


if __name__ == "__main__":
    print("\n".join(lines(load_levels())))
