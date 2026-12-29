"""API v2 — niveaux FFCO : règles par format et couleur, réponses du traceur (étape 4.5)."""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import date
from pathlib import Path

from aitraceur.levels.ffco import (
    ORDER,
    TRACEUR,
    Citation,
    Color,
    Levels,
    LevelSpec,
    Param,
    check_value,
    load_levels,
    param_key,
)
from aitraceur.levels.formats import Format
from aitraceur.levels.pace import CategoryPace, category_paces
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from api.v2 import storage

router = APIRouter(prefix="/api/v2/levels", tags=["levels-v2"])

_DOCS_DIR = Path(__file__).parents[4] / "docs"

# Réglages du moteur v1 pour chaque niveau : échelle britannique, nombre de postes, temps du
# vainqueur en minutes. Moyenne distance : table provisoire de la phase 1 ; autres formats :
# ordres de grandeur de `data/ffco_categories.json`. source="implementation"
_V1_SETTINGS = {
    Format.SPRINT: {Color.BLEU: ("TD2", 10, 12), Color.JAUNE: ("TD3", 12, 14), Color.ORANGE: ("TD3", 15, 14)},
    Format.MD: {
        Color.VERT: ("TD1", 8, 25), Color.BLEU: ("TD2", 10, 32), Color.JAUNE: ("TD3", 12, 47),
        Color.ORANGE: ("TD4", 15, 65), Color.VIOLET: ("TD5", 18, 50), Color.NOIR: ("TD5", 22, 67),
    },
    Format.LD: {
        Color.VERT: ("TD1", 9, 40), Color.BLEU: ("TD2", 12, 45), Color.JAUNE: ("TD3", 14, 57),
        Color.ORANGE: ("TD4", 17, 72), Color.VIOLET: ("TD5", 20, 85), Color.NOIR: ("TD5", 22, 90),
    },
}


class ParamBody(BaseModel):
    format: Format
    color: Color
    name: str
    value: bool | int | float | str | list[float] | list[str] | None


def current_levels() -> Levels:
    """Niveaux avec les réponses du traceur."""
    return load_levels(overrides=storage.load_levels_overrides())


def spec_or_404(fmt: Format, color: Color) -> LevelSpec:
    try:
        return current_levels().spec(color, fmt)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Lecture
# ---------------------------------------------------------------------------

@router.get("")
def get_levels() -> dict:
    """Tous les niveaux, du plus facile au plus difficile, les limites d'âge, les temps du vainqueur
    et les coefficients de temps des catégories."""
    levels = current_levels()
    return {
        "levels": [_spec_out(levels.specs[fmt, c]) for fmt in Format for c in ORDER if (fmt, c) in levels.specs],
        "age_limits": {
            "rows": [
                {
                    "max_age": r.max_age, "color": r.color.value,
                    "color_if_acquired": r.color_if_acquired.value,
                    "max_winner_time_min": r.max_winner_time_min,
                }
                for r in levels.age_limits
            ],
            "source": _citation_out(levels.age_citation),
        },
        "winner_times": {
            fmt.value: {
                "rows": [{"age": t.age, "minutes": list(t.minutes), "color": t.color.value} for t in times],
                "source": _citation_out(times[0].citation),
            }
            for fmt, times in levels.winner_times.items()
        },
        "category_paces": {fmt.value: [pace_out(p) for p in category_paces(fmt)] for fmt in Format},
    }


@router.get("/documents/{key}")
def get_document(key: str) -> FileResponse:
    """Texte de la FFCO cité par les niveaux, à ouvrir dans le navigateur."""
    docs = {c.doc.key: c.doc for c in current_levels().citations.values()}
    doc = docs.get(key)
    path = _DOCS_DIR / doc.file if doc is not None and doc.file else None
    if path is None or not path.exists():
        raise HTTPException(status_code=404, detail=f"Document absent : {key!r}")
    return FileResponse(path, media_type="application/pdf", content_disposition_type="inline", filename=path.name)


@router.get("/{fmt}/{color}")
def get_level(fmt: Format, color: Color) -> dict:
    return _spec_out(spec_or_404(fmt, color))


# ---------------------------------------------------------------------------
# Réponses du traceur
# ---------------------------------------------------------------------------

@router.put("/params")
def put_param(body: ParamBody) -> dict:
    """Remplace un « choix du plan ». Une valeur tirée d'un texte de la FFCO ne se change pas."""
    spec = spec_or_404(body.format, body.color)
    param = spec.params.get(body.name)
    if param is None:
        raise HTTPException(status_code=404, detail=f"Règle inconnue à ce niveau : {body.name!r}")
    if param.citation is not None:
        raise HTTPException(status_code=409, detail=f"Cette valeur vient de la FFCO ({param.source_fr}).")
    problem = check_value(param.info, body.value)
    if problem:
        raise HTTPException(status_code=422, detail=f"{param.info.label_fr} : {problem}.")
    overrides = storage.load_levels_overrides()
    overrides[param_key(body.format, body.color, body.name)] = {
        "value": body.value, "source": f"{TRACEUR}{date.today().isoformat()}",
    }
    storage.save_levels_overrides(overrides)
    return _param_out(spec_or_404(body.format, body.color).param(body.name))


# ---------------------------------------------------------------------------
# Mise en forme
# ---------------------------------------------------------------------------

def _spec_out(spec: LevelSpec) -> dict:
    v1_level, v1_controls, v1_minutes = _V1_SETTINGS[spec.fmt][spec.color]
    return {
        "format": spec.fmt.value,
        "color": spec.color.value,
        "difficulty_fr": spec.difficulty_fr,
        "codes": spec.codes,
        "distance_km": spec.distance_km,
        "distance_kind": spec.distance_kind,
        "distance_source": _citation_out(spec.distance_citation),
        "emphasis": spec.emphasis,
        "emphasis_source": _citation_out(spec.emphasis_citation),
        "params": [_param_out(p) for p in spec.params.values()],
        "v1_technical_level": v1_level,
        "v1_target_controls": v1_controls,
        "v1_winning_time_minutes": v1_minutes,
    }


def pace_out(pace: CategoryPace) -> dict:
    return asdict(pace)


def _param_out(param: Param) -> dict:
    info = param.info
    return {
        "name": param.name, "value": param.value,
        "kind": info.kind, "label_fr": info.label_fr, "unit": info.unit, "null_fr": info.null_fr,
        "source": param.source, "source_fr": param.source_fr,
        "citation": _citation_out(param.citation) if param.citation is not None else None,
    }


def source_out(source_fr: str, levels: Levels) -> dict:
    """Référence d'une règle, et l'adresse de sa page s'il s'agit d'un texte que l'on peut ouvrir."""
    return {"source_fr": source_fr, "source_url": cited_url(source_fr, levels)}


def cited_url(text: str, levels: Levels) -> str | None:
    """Adresse de la page que cite `text` : « …, 100 m au plus en bleu (Méthode fédérale, p. 5) »."""
    cited = next((c for c in levels.citations.values() if re.search(re.escape(c.ref_fr) + r"(?!\d)", text)), None)
    return _page_url(cited) if cited is not None else None


def _page_url(citation: Citation) -> str:
    """Adresse complète d'un texte en ligne, ou chemin sur ce serveur."""
    doc = citation.doc
    return f"{f'{router.prefix}/documents/{doc.key}' if doc.file else doc.url}#page={citation.page}"


def _citation_out(citation: Citation) -> dict:
    doc = citation.doc
    return {
        "ref_fr": citation.ref_fr, "edition": doc.edition, "quote": citation.quote,
        "is_table": citation.table, "url": _page_url(citation),
    }
