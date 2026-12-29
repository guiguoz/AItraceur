"""
Stockage des paquets de carte v2.

Arborescence :
  {DATA_DIR}/maps/{map_id}/
    map_package.json.gz
    symbol_overrides.json
    forced_standard.txt
    observations.json              # observations de terrain du traceur (3.7)
    course_area.json               # zone de course dessinée, anneau [[lng, lat], …]
    flag_decisions.json            # cultures, voies ferrées, routes : « libre » ou « interdit »
    max_color.json                 # couleur maximale choisie par le traceur, à la place de la mesure
    terrain_<clé>.json.gz          # terrain et sites calculés, voir terrain_store.py
    fields/<clé>/                  # champs de temps des jambes, voir leg_store.py
  {DATA_DIR}/dtm/                  # dalles d'altitude de l'IGN, communes aux cartes, voir relief.py
  {DATA_DIR}/symbol_library.json   # corrections réutilisables, clé "nom|type"
  {DATA_DIR}/prefs/events.jsonl    # choix du traceur dans le nouveau générateur (6.12)
  {DATA_DIR}/levels_overrides.json # réponses du traceur sur les niveaux, clé levels.param_key
"""

from __future__ import annotations

import gzip
import json
import os
from pathlib import Path

_DEFAULT_DATA_DIR = Path(__file__).parent.parent.parent.parent / "data" / "local"


def _data_dir() -> Path:
    env = os.environ.get("AITRACEUR_DATA_DIR")
    return Path(env) if env else _DEFAULT_DATA_DIR


def map_dir(map_id: str) -> Path:
    return _data_dir() / "maps" / map_id


def dtm_dir() -> Path:
    return _data_dir() / "dtm"


def choices_file() -> Path:
    return _data_dir() / "prefs" / "events.jsonl"


def save_package(map_id: str, pkg_dict: dict) -> None:
    d = map_dir(map_id)
    d.mkdir(parents=True, exist_ok=True)
    gz_data = gzip.compress(json.dumps(pkg_dict).encode(), mtime=0)   # même carte, mêmes octets
    (d / "map_package.json.gz").write_bytes(gz_data)


def load_package(map_id: str) -> dict:
    gz = (map_dir(map_id) / "map_package.json.gz").read_bytes()
    return json.loads(gzip.decompress(gz))


def package_exists(map_id: str) -> bool:
    return (map_dir(map_id) / "map_package.json.gz").exists()


def save_overrides(map_id: str, overrides: dict[str, str | None]) -> None:
    d = map_dir(map_id)
    d.mkdir(parents=True, exist_ok=True)
    (d / "symbol_overrides.json").write_text(json.dumps(overrides), encoding="utf-8")


def load_overrides(map_id: str) -> dict[str, str | None]:
    p = map_dir(map_id) / "symbol_overrides.json"
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def save_forced_standard(map_id: str, standard: str | None) -> None:
    p = map_dir(map_id) / "forced_standard.txt"
    if standard is None:
        p.unlink(missing_ok=True)
    else:
        p.write_text(standard, encoding="utf-8")


def load_forced_standard(map_id: str) -> str | None:
    p = map_dir(map_id) / "forced_standard.txt"
    if not p.exists():
        return None
    return p.read_text(encoding="utf-8").strip() or None


def load_symbol_library() -> dict[str, str]:
    p = _data_dir() / "symbol_library.json"
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))


def save_symbol_library(library: dict[str, str]) -> None:
    p = _data_dir() / "symbol_library.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(library, indent=2), encoding="utf-8")


def load_levels_overrides() -> dict[str, dict]:
    p = _data_dir() / "levels_overrides.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_levels_overrides(overrides: dict[str, dict]) -> None:
    p = _data_dir() / "levels_overrides.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(overrides, ensure_ascii=False, indent=2), encoding="utf-8")


def load_json(map_id: str, name: str, default=None):
    p = map_dir(map_id) / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save_json(map_id: str, name: str, data) -> None:
    """Enregistre un réglage de carte ; `None` l'efface."""
    p = map_dir(map_id) / name
    if data is None:
        p.unlink(missing_ok=True)
    else:
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
