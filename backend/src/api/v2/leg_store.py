"""Ce qu'il faut pour analyser les jambes d'une carte, préparé une fois et gardé en mémoire (étape 5.7).

Une seule carte à la fois : ses champs de temps peuvent occuper plusieurs centaines de Mo. Ils sont
aussi rangés dans le dossier de la carte, sous une empreinte de tout ce qui peut les changer.
"""

from __future__ import annotations

import shutil
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field

from aitraceur.relief.placement import contours, usable_dtm
from aitraceur.routes.context import LegContext, build_context
from aitraceur.terrain.layers import Terrain
from pyproj import Transformer

from api.v2 import storage, terrain_store
from api.v2.reading import read_stored_map
from api.v2.terrain_store import MapNotReady, TerrainData

FIELDS = "fields"
_MAX_TASKS = 50


@dataclass(frozen=True)
class PreparedMap:
    key: tuple[str, str]
    data: TerrainData
    terrain: Terrain
    ctx: LegContext
    lock: threading.Lock = field(default_factory=threading.Lock)   # les champs gardés ne se partagent pas

    def to_map(self, lnglat) -> tuple[float, float]:
        """Longitude et latitude → mètres sur la carte."""
        return Transformer.from_crs("EPSG:4326", f"EPSG:{self.data.epsg}", always_xy=True).transform(*lnglat)


_current: PreparedMap | None = None
_lock = threading.Lock()


def is_prepared(map_id: str) -> bool:
    return _current is not None and _current.key == (map_id, terrain_store.state_key(map_id))


def prepared_map(map_id: str) -> PreparedMap:
    """Carte prête pour l'analyse des jambes ; recalculée si quelque chose a changé."""
    global _current
    with _lock:
        if is_prepared(map_id):
            return _current
        key = (map_id, terrain_store.state_key(map_id))
        _current = None                            # libère la mémoire avant de préparer l'autre carte
        data = terrain_store.terrain_data(map_id)
        pkg, reading, _ = read_stored_map(map_id)
        terrain = terrain_store.usable_terrain(pkg, reading, **terrain_store.choices(map_id))
        folder = storage.map_dir(map_id) / FIELDS
        dtm, _ = usable_dtm(storage.dtm_dir(), data.geoms["mapped"], data.epsg, contours(pkg, reading))
        ctx = build_context(pkg, reading, terrain, data.sites, dtm=dtm,
                            cache_dir=folder, cache_key=key[1])
        _drop_old_fields(folder, ctx)
        _current = PreparedMap(key, data, terrain, ctx)
        return _current


def forget(map_id: str) -> None:
    """La carte sera préparée de nouveau : son relief vient d'arriver."""
    global _current
    with _lock:
        if _current is not None and _current.key[0] == map_id:
            _current = None


def _drop_old_fields(folder, ctx: LegContext) -> None:
    """Efface les champs calculés pour un état précédent de la carte."""
    if folder.exists():
        for old in folder.iterdir():
            if old != ctx.fields.folder:
                shutil.rmtree(old)


# ---------------------------------------------------------------------------
# Préparation en tâche de fond
# ---------------------------------------------------------------------------

_tasks: OrderedDict[str, dict] = OrderedDict()


def start_preparation(map_id: str) -> dict:
    task = {"task_id": uuid.uuid4().hex, "map_id": map_id, "status": "processing", "error": None}
    _tasks[task["task_id"]] = task
    while len(_tasks) > _MAX_TASKS:
        _tasks.popitem(last=False)
    if is_prepared(map_id):
        task["status"] = "done"
    else:
        threading.Thread(target=_prepare, args=(task,), daemon=True).start()
    return dict(task)


def _prepare(task: dict) -> None:
    try:
        prepared_map(task["map_id"])
    except MapNotReady as exc:
        task.update(status="error", error=str(exc))
    except Exception as exc:   # la tâche ne doit pas rester « en cours » pour toujours
        task.update(status="error", error=f"La préparation de la carte a échoué : {exc}")
        raise
    else:
        task["status"] = "done"


def preparation(map_id: str, task_id: str) -> dict | None:
    task = _tasks.get(task_id)
    return dict(task) if task is not None and task["map_id"] == map_id else None
