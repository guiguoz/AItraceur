"""Niveaux FFCO : ce qu'on a le droit de proposer à chaque couleur (étape 4.2).

Les valeurs et leurs sources sont dans `ffco_levels.json`. Une valeur `None` veut dire « sans
limite » ou « sans objet » à ce niveau, jamais zéro.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from pathlib import Path

from aitraceur.levels.formats import Format

_LEVELS_FILE = Path(__file__).with_name("ffco_levels.json")

PLAN = "plan"
TRACEUR = "traceur, "        # suivi de la date de sa réponse


class Color(str, Enum):
    VERT = "vert"
    BLEU = "bleu"
    JAUNE = "jaune"
    ORANGE = "orange"
    VIOLET = "violet"
    NOIR = "noir"


ORDER = (Color.VERT, Color.BLEU, Color.JAUNE, Color.ORANGE, Color.VIOLET, Color.NOIR)


@dataclass(frozen=True)
class Document:
    key: str
    title_fr: str
    edition: str | None
    file: str | None = None      # dans `docs/`
    url: str | None = None       # lu en ligne, sans copie dans le dépôt
    read_on: str | None = None


@dataclass(frozen=True)
class Citation:
    key: str
    doc: Document
    page: int
    quote: str
    table: bool = False          # tableau recopié à la suite, et non une phrase du texte

    @property
    def ref_fr(self) -> str:
        return f"{self.doc.title_fr}, p. {self.page}"


@dataclass(frozen=True)
class ParamInfo:
    """Description d'un paramètre, la même à tous les niveaux."""

    name: str
    kind: str                    # number | share | range | line | lines | speeds | bool | choice
    label_fr: str
    unit: str | None = None
    null_fr: str | None = None   # sens de `None` ; absent si la valeur est obligatoire
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class Param:
    name: str
    value: object
    source: str                  # clé de citation, "plan" ou "traceur, <date>"
    citation: Citation | None
    info: ParamInfo

    @property
    def source_fr(self) -> str:
        if self.citation is not None:
            return self.citation.ref_fr
        return "choix du plan" if self.source == PLAN else f"choix du {self.source}"


@dataclass(frozen=True)
class LevelSpec:
    color: Color
    fmt: Format
    difficulty_fr: str
    codes: tuple[str, ...]
    params: Mapping[str, Param]
    distance_km: tuple[float, float]
    distance_kind: str           # "effort" (100 m de montée = 1 km) | "course"
    distance_citation: Citation
    emphasis: str                # "choix" | "recherche_de_postes" | "choix_sous_pression"
    emphasis_citation: Citation
    mean_leg_m: tuple[float, float]      # longueur moyenne d'une jambe, en courant (choix du plan)

    def param(self, name: str) -> Param:
        if name not in self.params:
            raise KeyError(f"Paramètre inconnu en {self.fmt.value} {self.color.value} : {name!r}")
        return self.params[name]

    def get(self, name: str):
        return self.param(name).value

    @property
    def leg_length_m(self) -> tuple[float, float]:
        return self.get("leg_length_m")


@dataclass(frozen=True)
class AgeLimit:
    """Ligne du tableau des âges : couleur maximale, et durée maximale du vainqueur."""

    max_age: int
    color: Color
    color_if_acquired: Color
    max_winner_time_min: int


@dataclass(frozen=True)
class WinnerTime:
    """Temps du vainqueur au championnat de France, et couleur du circuit, pour un âge.
    Les mêmes pour les dames et les hommes ; repris par les Nationales et les championnats de
    ligue (règlement des compétitions 2027, art. 7)."""

    age: int
    minutes: tuple[float, float]
    color: Color
    citation: Citation


@dataclass(frozen=True)
class ClimbLimit:
    """Une recommandation (« ne devrait pas ») : un dépassement s'affiche, il n'interdit rien."""

    max_share: float             # montées ÷ longueur par l'itinéraire
    citation: Citation


@dataclass(frozen=True)
class MapLimit:
    """Carte de forêt pleine de chemins et sans relief : elle ne permet pas plus que `color`. Seuils
    à mi-chemin entre des cartes dont le traceur a donné le niveau (`docs/plan/A5_conseils_de_tracage.md`)."""

    color: Color
    far_m: float                     # « loin d'un chemin » commence là
    min_share_far: float             # part du terrain loin d'un chemin
    min_contours_km_per_km2: float
    source: str


@dataclass(frozen=True)
class CourseRule:
    """Une limite qui porte sur le circuit entier, commune à toutes les couleurs."""

    value: float | None          # `None` : sans objet
    source_fr: str               # référence du texte ; « choix du plan » si le chiffre n'en vient pas


@dataclass(frozen=True)
class CourseRules:
    min_spacing_m: CourseRule            # entre deux postes, à vol d'oiseau, balise de départ comprise
    min_spacing_similar_m: CourseRule    # entre deux postes sur des éléments semblables
    min_run_m: CourseRule                # entre deux postes, en courant
    min_turn_back_deg: CourseRule        # entre l'arrivée à un poste et le départ de ce poste
    cluster_radius_m: CourseRule
    max_cluster: CourseRule              # postes dans ce rayon autour d'un poste, lui compris
    max_group: CourseRule                # postes qui se suivent dans un même petit amas, permis une fois par circuit
    max_crossings: CourseRule            # entre jambes qui ne se suivent pas


@dataclass(frozen=True)
class EventCircuit:
    """Circuit d'un championnat de France : son nom, et les catégories qui le courent."""

    name: str
    categories: tuple[str, ...]          # « H60 » ; la première sert de référence
    outside: bool = False                # à prévoir, mais hors championnat


@dataclass(frozen=True)
class EventRules:
    championships: Mapping[Format, tuple[EventCircuit, ...]]
    colors: tuple[Color, ...]            # circuits exigés pour une journée de circuits de couleur
    findings: Mapping[str, str]          # règle de la vérification d'ensemble → citation


@dataclass(frozen=True)
class Levels:
    version: int
    citations: Mapping[str, Citation]
    specs: Mapping[tuple[Format, Color], LevelSpec]
    age_limits: tuple[AgeLimit, ...]
    age_citation: Citation
    winner_times: Mapping[Format, tuple[WinnerTime, ...]]
    climb_limit: ClimbLimit
    map_limit: MapLimit
    course_rules: Mapping[Format, CourseRules]
    remark_sources: Mapping[str, str]    # remarque du contrôle d'un circuit → citation
    events: EventRules

    def spec(self, color: Color, fmt: Format) -> LevelSpec:
        color, fmt = Color(color), Format(fmt)
        if (fmt, color) not in self.specs:
            known = ", ".join(c.value for c in ORDER if (fmt, c) in self.specs)
            source = self.specs[fmt, Color.BLEU].distance_citation.ref_fr
            raise ValueError(f"Pas de circuit {color.value} en {fmt.value} : les niveaux sont {known} ({source}).")
        return self.specs[fmt, color]

    def age_limit(self, age: int) -> AgeLimit | None:
        """Limite des jeunes ; `None` à partir de 19 ans."""
        return next((row for row in self.age_limits if age <= row.max_age), None)


def winner_time(levels: Levels, fmt: Format, age: int) -> WinnerTime | None:
    """Temps du vainqueur de cette catégorie ; `None` si le règlement n'en donne pas."""
    return next((t for t in levels.winner_times[Format(fmt)] if t.age == age), None)


def param_key(fmt: Format, color: Color, name: str) -> str:
    """Clé d'une valeur corrigée par le traceur. La longueur des étapes dépend du format ; les
    autres règles sont communes à la moyenne et à la longue distance."""
    scope = fmt.value if name == "leg_length_m" else fmt.domain
    return f"{scope}.{color.value}.{name}"


def load_levels(path: Path | None = None, overrides: Mapping[str, Mapping] | None = None) -> Levels:
    """Lit les niveaux. `overrides` : réponses du traceur, {param_key: {"value", "source"}} ;
    elles ne remplacent jamais une valeur tirée d'un texte de la FFCO."""
    raw = json.loads((path or _LEVELS_FILE).read_text(encoding="utf-8"))
    documents = {key: Document(key=key, **d) for key, d in raw["documents"].items()}
    citations = {
        key: Citation(key, documents[c["doc"]], c["page"], c["quote"], c.get("table", False))
        for key, c in raw["citations"].items()
    }
    infos = {
        name: ParamInfo(name, i["kind"], i["label_fr"], i.get("unit"), i.get("null_fr"), tuple(i.get("choices", ())))
        for name, i in raw["params"].items()
    }

    def make_param(fmt: Format, color: Color, name: str, entry: Mapping) -> Param:
        answer = (overrides or {}).get(param_key(fmt, color, name))
        if answer is not None and entry["source"] not in citations:
            entry = answer
        source = entry["source"]
        if source not in citations and source != PLAN and not source.startswith(TRACEUR):
            raise ValueError(f"{name} ({fmt.value} {color.value}) : source inconnue {source!r}")
        return Param(name, _frozen(entry["value"]), source, citations.get(source), infos[name])

    specs = {}
    for fmt in Format:
        f = raw["formats"][fmt.value]
        for color in ORDER:
            level = raw[fmt.domain].get(color.value)
            if level is None:
                continue
            entries = dict(level["params"])
            entries["leg_length_m"] = {"value": f["leg_length_m"][color.value], "source": f["leg_length_source"]}
            specs[fmt, color] = LevelSpec(
                color=color, fmt=fmt,
                difficulty_fr=level["difficulty_fr"], codes=tuple(level["codes"]),
                params={name: make_param(fmt, color, name, entry) for name, entry in entries.items()},
                distance_km=tuple(f["distance_km"][color.value]), distance_kind=f["distance_kind"],
                distance_citation=citations[f["distance_source"]],
                emphasis=f["emphasis"], emphasis_citation=citations[f["emphasis_source"]],
                mean_leg_m=tuple(f["mean_leg_m"]),
            )
    ages = raw["age_limits"]
    return Levels(
        version=raw["version"], citations=citations, specs=specs,
        age_limits=tuple(
            AgeLimit(r["max_age"], Color(r["color"]), Color(r["color_if_acquired"]), r["max_winner_time_min"])
            for r in ages["rows"]
        ),
        age_citation=citations[ages["source"]],
        winner_times={
            Format(fmt): tuple(sorted(
                (WinnerTime(age, tuple(row["min"]), Color(row["color"]), citations[table["source"]])
                 for row in table["rows"] for age in row["ages"]), key=lambda t: t.age,
            ))
            for fmt, table in raw["winner_times"].items()
        },
        climb_limit=ClimbLimit(raw["climb_limit"]["max_share"], citations[raw["climb_limit"]["source"]]),
        map_limit=MapLimit(**raw["map_limit"] | {"color": Color(raw["map_limit"]["color"])}),
        course_rules={fmt: _course_rules(raw["course_rules"], fmt, citations) for fmt in Format},
        remark_sources=dict(raw["remarks"]),
        events=EventRules(
            championships={
                Format(fmt): tuple(EventCircuit(c["name"], tuple(c["categories"]), c.get("outside", False)) for c in circuits)
                for fmt, circuits in raw["events"]["championships"].items()
            },
            colors=tuple(Color(c) for c in raw["events"]["colors"]), findings=dict(raw["events"]["findings"]),
        ),
    )


def _course_rules(raw: Mapping, fmt: Format, citations: Mapping[str, Citation]) -> CourseRules:
    """Règles de la ville ou de la forêt, puis ce qu'un format change."""
    changed = raw.get(fmt.value, {}) if fmt.value != fmt.domain else {}
    rules = {}
    for name, entry in {**raw[fmt.domain], **changed}.items():
        why = raw["why"].get(name)
        if entry["source"] in citations:
            source = citations[entry["source"]].ref_fr
        else:
            source = f"{citations[why].ref_fr} ; valeur : choix du plan" if why else "choix du plan"
        rules[name] = CourseRule(entry["value"], source)
    return CourseRules(**rules)


@lru_cache(maxsize=1)
def _official() -> Levels:
    return load_levels()


def level_spec(color: Color, fmt: Format) -> LevelSpec:
    """Niveau tel que livré, sans les réponses du traceur."""
    return _official().spec(color, fmt)


def course_rules(fmt: Format) -> CourseRules:
    return _official().course_rules[Format(fmt)]


def climb_limit() -> ClimbLimit:
    return _official().climb_limit


def map_limit() -> MapLimit:
    return _official().map_limit


def max_color_for_age(age: int, *, next_color_acquired: bool = False) -> Color:
    """Couleur maximale à cet âge (règles techniques FFCO, décembre 2025, p. 9).
    `next_color_acquired` : le jeune a déjà acquis le niveau suivant."""
    limit = _official().age_limit(age)
    if limit is None:
        return Color.NOIR
    return limit.color_if_acquired if next_color_acquired else limit.color


def check_value(info: ParamInfo, value: object) -> str | None:
    """Ce qui empêche `value` d'être une valeur de ce paramètre ; `None` si tout va bien."""
    if value is None:
        return None if info.null_fr is not None else "une valeur est obligatoire"
    kind = info.kind
    if kind == "bool":
        return None if isinstance(value, bool) else "oui ou non attendu"
    if kind == "number":
        return None if _is_number(value) and value >= 0 else "nombre positif attendu"
    if kind == "share":
        return None if _is_number(value) and 0 <= value <= 1 else "nombre entre 0 et 1 attendu"
    if kind == "range":
        ok = (isinstance(value, (list, tuple)) and len(value) == 2
              and all(map(_is_number, value)) and 0 <= value[0] < value[1])
        return None if ok else "deux nombres croissants attendus"
    allowed = {
        "line": _LINES, "lines": _LINES, "speeds": _SPEEDS, "choice": info.choices,
    }[kind]
    given = value if kind in ("lines", "speeds") else [value]
    ok = isinstance(given, (list, tuple)) and given and all(v in allowed for v in given)
    return None if ok else f"valeurs possibles : {', '.join(allowed)}"


_LINES = ("L1", "L2", "L3")
_SPEEDS = ("V1", "V2", "V3", "V4", "V5")


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _frozen(value: object) -> object:
    return tuple(value) if isinstance(value, list) else value
