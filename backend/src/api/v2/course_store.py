"""Catalogues de jambes et calculs de circuits, en tâche de fond (étape 6.8)."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, replace

from fastapi import HTTPException

from aitraceur.courses.map_issue import MapIssue, away_from_waiting, with_issue
from aitraceur.legs.catalog import (
    LegCatalog,
    build_catalog,
    guided_for,
    reach_m,
    widen,
)
from aitraceur.levels.ffco import LevelSpec
from aitraceur.routes.context import LegContext, build_context
from aitraceur.routes.timefield import XY
from aitraceur.sites.model import Site
from api.v2 import leg_store, terrain_store
from api.v2.leg_store import PreparedMap
from api.v2.reading import read_stored_map
from api.v2.terrain_store import MapNotReady

_MAX_TASKS = 50
_MAX_CATALOGS = 4

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class StoredCatalog:
    id: str
    base: tuple                        # tout ce qui l'a produit, sauf les postes imposés
    map_id: str
    state: str
    catalog: LegCatalog
    epsg: int
    reach_m: float                     # longueur de circuit pour laquelle il a été calculé
    wide: LegCatalog                   # avec les jambes ajoutées ensuite autour des circuits proposés
    issue: MapIssue | None = None      # prise de carte à part du départ
    tried: frozenset[tuple[int, int]] = frozenset()    # paires déjà essayées pour cela


_catalogs: OrderedDict[str, StoredCatalog] = OrderedDict()
_building = threading.Lock()           # un seul catalogue à la fois : il occupe déjà tous les cœurs
_context: tuple[tuple, LegContext] | None = None


def course_context(map_id: str, prepared: PreparedMap, spec: LevelSpec, issue: MapIssue | None = None) -> LegContext:
    """Contexte du niveau, sans la rue de la prise de carte si le traceur la ferme."""
    return with_issue(_level_context(map_id, prepared, spec), issue)


def _level_context(map_id: str, prepared: PreparedMap, spec: LevelSpec) -> LegContext:
    """Contexte avec les coûts « en suivant les lignes » de ce niveau (vert et bleu)."""
    global _context
    guided = guided_for(spec)
    if not guided:
        return prepared.ctx
    key = (*prepared.key, id(prepared), tuple(sorted(guided.items())))
    if _context is None or _context[0] != key:
        pkg, reading, _ = read_stored_map(map_id)
        _context = key, build_context(pkg, reading, prepared.terrain, prepared.data.sites, guided=guided, dtm=prepared.ctx.dtm)
    return _context[1]


def catalog_for(
    map_id: str, spec: LevelSpec, start: XY, finish: XY, required: list[Site], max_course_m: float,
    progress: Callable[[int, int], None], issue: MapIssue | None = None,
) -> StoredCatalog:
    """Le catalogue de cette demande : gardé en mémoire, sinon calculé (une à deux minutes)."""
    prepared = leg_store.prepared_map(map_id)
    params = {name: repr(p.value) for name, p in spec.params.items()}
    reach = reach_m(max_course_m)
    base = (
        prepared.key, spec.fmt.value, spec.color.value, json.dumps(params, sort_keys=True), start, finish, reach,
        issue and (issue.xy, issue.closed_cells is not None),
    )
    ids = [s.id for s in required]
    with _building:
        key = next((k for k, c in _catalogs.items() if c.base == base and _holds(c.catalog, ids)), None)
        if key is None:
            key = hashlib.sha256(repr((base, ids)).encode()).hexdigest()[:16]
            catalog = build_catalog(
                course_context(map_id, prepared, spec, issue), terrain_store.line_index(map_id),
                away_from_waiting(prepared.data.sites, issue, keep=ids), spec,
                start_xy=start, finish_xy=finish, max_course_m=reach, required=required, progress=progress,
            )
            _catalogs[key] = StoredCatalog(key, base, map_id, prepared.key[1], catalog, prepared.data.epsg, reach, catalog, issue)
            while len(_catalogs) > _MAX_CATALOGS:
                _catalogs.popitem(last=False)
        _catalogs.move_to_end(key)
        return _catalogs[key]


def widened(stored: StoredCatalog, pairs: set[tuple[int, int]], progress: Callable[[int, int], None]) -> LegCatalog:
    """Le catalogue de départ et les jambes de ces paires, rien d'autre : une même demande donne les mêmes circuits, même
    si d'autres ont élargi le catalogue entre-temps. Une paire déjà essayée n'est pas refaite."""
    prepared = leg_store.prepared_map(stored.map_id)
    with _building:
        now = _catalogs.get(stored.id, stored)
        if missing := pairs - now.tried:
            wide = widen(
                now.wide, missing, course_context(stored.map_id, prepared, stored.catalog.spec, stored.issue),
                terrain_store.line_index(stored.map_id),
                max_course_m=stored.reach_m, progress=progress,
            )
            now = replace(now, wide=wide, tried=now.tried | missing)
            if stored.id in _catalogs:
                _catalogs[stored.id] = now
    legs = {k: leg for k, leg in now.wide.legs.items() if k in stored.catalog.legs or k in pairs or k[::-1] in pairs}
    return replace(stored.catalog, legs=legs)


def _holds(catalog: LegCatalog, required_ids: list[str]) -> bool:
    """Garder un poste d'un circuit proposé ne demande aucun nouveau calcul : il est déjà dedans."""
    return set(required_ids) <= {s.id for s in catalog.sites}


def stored_catalog(map_id: str, catalog_id: str) -> StoredCatalog | None:
    """`None` si le serveur a redémarré, ou si la carte a changé depuis."""
    found = _catalogs.get(catalog_id)
    if found is None or found.map_id != map_id or found.state != terrain_store.state_key(map_id):
        return None
    return found


# ---------------------------------------------------------------------------
# Tâches de fond
# ---------------------------------------------------------------------------

_tasks: OrderedDict[str, dict] = OrderedDict()


def start(map_id: str, work: Callable[[Callable[[str, int, int], None]], dict]) -> dict:
    """Lance `work(tell)` ; `tell(étape, fait, total)` donne l'avancement."""
    task = {
        "task_id": uuid.uuid4().hex, "map_id": map_id, "status": "processing", "stage_fr": "Préparation de la carte",
        "done": 0, "total": 0, "result": None, "error": None,
    }
    _tasks[task["task_id"]] = task
    while len(_tasks) > _MAX_TASKS:
        _tasks.popitem(last=False)

    def tell(stage_fr: str, done: int = 0, total: int = 0) -> None:
        task.update(stage_fr=stage_fr, done=done, total=total)

    def run() -> None:
        try:
            result = work(tell)
        except HTTPException as exc:
            task.update(status="error", error=exc.detail)
        except (MapNotReady, ValueError) as exc:
            task.update(status="error", error=str(exc))
        except Exception as exc:       # la tâche ne doit pas rester « en cours » pour toujours
            log.exception("Calcul de circuit interrompu")
            task.update(status="error", error=f"Le calcul a échoué : {exc}")
        else:
            task.update(result=result, status="done")

    threading.Thread(target=run, daemon=True).start()
    return dict(task)


def task(map_id: str, task_id: str) -> dict | None:
    found = _tasks.get(task_id)
    return dict(found) if found is not None and found["map_id"] == map_id else None
