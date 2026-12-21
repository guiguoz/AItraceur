"""
API v2 — Routes des cartes (étape 2.6).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, UploadFile
from pydantic import BaseModel

from api.v2 import storage
from aitraceur.mapmodel.package import load_map_package, MAP_PACKAGE_SCHEMA
from aitraceur.symbols.classify import read_map

router = APIRouter(prefix="/api/v2/maps", tags=["maps-v2"])


# ---------------------------------------------------------------------------
# Modèles de réponse
# ---------------------------------------------------------------------------

class UploadResponse(BaseModel):
    map_id: str
    created: bool
    n_objects: int


class SymbolReadingOut(BaseModel):
    sym_num: int
    code: str
    name: str
    kinds: list[str]
    n_objects: int
    family: str | None
    passability: str | None
    speed: str | None
    line: str | None
    site: str | None
    status: str
    note: str


class StandardDetectionOut(BaseModel):
    standard: str | None
    confidence: float
    scores: dict[str, float]
    evidence: list[str]
    needs_confirmation: bool


class MapReadingOut(BaseModel):
    map_id: str
    detection: StandardDetectionOut
    symbols: list[SymbolReadingOut]
    n_unknown_symbols: int
    n_unknown_objects: int


class ForceStandardBody(BaseModel):
    standard: str | None


class SymbolOverrideBody(BaseModel):
    role: str | None
    remember: bool = False


class SymbolOverrideResponse(BaseModel):
    sym_num: int
    status: str
    role: str | None


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("", response_model=UploadResponse)
async def upload_map(package: UploadFile) -> UploadResponse:
    """Valide et enregistre un paquet de carte."""
    raw = await package.read()
    try:
        pkg_dict = _parse_package_bytes(raw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    sha256 = pkg_dict.get("source", {}).get("sha256", "")
    if not sha256 or len(sha256) < 16:
        raise HTTPException(status_code=422, detail="source.sha256 manquant ou trop court")

    map_id = sha256[:16]
    created = not storage.package_exists(map_id)
    if created:
        storage.save_package(map_id, pkg_dict)

    pkg = load_map_package(pkg_dict)
    return UploadResponse(map_id=map_id, created=created, n_objects=len(pkg.objects))


@router.get("/{map_id}/reading", response_model=MapReadingOut)
async def get_reading(map_id: str) -> MapReadingOut:
    """Retourne la lecture de la carte (détection + symboles classés)."""
    _assert_exists(map_id)
    pkg_dict = storage.load_package(map_id)
    pkg = load_map_package(pkg_dict)

    forced = storage.load_forced_standard(map_id)
    overrides_raw = storage.load_overrides(map_id)
    overrides = {int(k): v for k, v in overrides_raw.items()}

    reading = read_map(pkg, forced_standard=forced, overrides=overrides)

    det = reading.detection
    detection_out = StandardDetectionOut(
        standard=det.standard,
        confidence=det.confidence,
        scores=dict(det.scores),
        evidence=list(det.evidence),
        needs_confirmation=det.needs_confirmation,
    )

    symbols_out = []
    for sym_num, r in sorted(reading.readings.items()):
        sem = r.semantics
        symbols_out.append(SymbolReadingOut(
            sym_num=sym_num,
            code=r.symbol.code,
            name=r.symbol.name,
            kinds=sorted(r.symbol.kinds),
            n_objects=r.symbol.n_objects,
            family=sem.family if sem else None,
            passability=sem.passability.value if sem else None,
            speed=sem.speed.value if sem and sem.speed else None,
            line=sem.line.value if sem and sem.line else None,
            site=sem.site if sem else None,
            status=r.status,
            note=r.note,
        ))

    return MapReadingOut(
        map_id=map_id,
        detection=detection_out,
        symbols=symbols_out,
        n_unknown_symbols=reading.n_unknown_symbols,
        n_unknown_objects=reading.n_unknown_objects,
    )


@router.put("/{map_id}/standard")
async def force_standard(map_id: str, body: ForceStandardBody) -> dict:
    """Force ou libère la norme d'une carte."""
    _assert_exists(map_id)
    _KNOWN = {"ISOM2017_2", "ISSPROM2019", "ISOM2000", "ISSOM2007", None}
    if body.standard not in _KNOWN:
        raise HTTPException(status_code=422, detail=f"Norme inconnue : {body.standard!r}")
    storage.save_forced_standard(map_id, body.standard)
    return {"map_id": map_id, "standard": body.standard}


@router.put("/{map_id}/symbols/{sym_num}", response_model=SymbolOverrideResponse)
async def override_symbol(
    map_id: str, sym_num: int, body: SymbolOverrideBody
) -> SymbolOverrideResponse:
    """Corrige le rôle d'un symbole."""
    _assert_exists(map_id)
    overrides = storage.load_overrides(map_id)

    if body.role is None:
        overrides.pop(str(sym_num), None)
        status = "supprime"
    else:
        from aitraceur.symbols.overrides import get_role_model
        if get_role_model(body.role) is None:
            raise HTTPException(status_code=422, detail=f"Modèle de rôle inconnu : {body.role!r}")
        overrides[str(sym_num)] = body.role
        status = "corrige"

    storage.save_overrides(map_id, overrides)

    if body.remember and body.role is not None:
        pkg_dict = storage.load_package(map_id)
        pkg = load_map_package(pkg_dict)
        sym = pkg.symbols.get(sym_num)
        if sym:
            library = storage.load_symbol_library()
            key = f"{sym.name}|{','.join(sorted(sym.kinds))}"
            library[key] = body.role
            storage.save_symbol_library(library)

    return SymbolOverrideResponse(sym_num=sym_num, status=status, role=body.role)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _assert_exists(map_id: str) -> None:
    if not storage.package_exists(map_id):
        raise HTTPException(status_code=404, detail=f"Carte inconnue : {map_id!r}")


def _parse_package_bytes(raw: bytes) -> dict:
    import gzip, json
    try:
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        data = json.loads(raw)
    except Exception as exc:
        raise ValueError(f"Paquet JSON invalide : {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("Le paquet doit être un objet JSON")
    schema = data.get("schema")
    if schema != MAP_PACKAGE_SCHEMA:
        raise ValueError(
            f"Schéma inconnu : {schema!r} (attendu {MAP_PACKAGE_SCHEMA!r})"
        )
    return data
