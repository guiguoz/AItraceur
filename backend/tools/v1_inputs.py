"""Écrit les entrées du moteur v1 tirées d'un paquet de carte (pont 3.9), sans serveur.

Usage depuis backend/ :
    python tools/v1_inputs.py carte.json entrees.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from aitraceur.mapmodel.package import load_map_package  # noqa: E402
from aitraceur.symbols.classify import read_map  # noqa: E402
from api.v2 import terrain_store  # noqa: E402
from api.v2.v1_bridge import build_v1_inputs  # noqa: E402


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    package_path, out_path = sys.argv[1:]
    pkg = load_map_package(Path(package_path))
    reading = read_map(pkg)
    inputs = build_v1_inputs(pkg, reading, terrain_store.compute(pkg, reading))
    Path(out_path).write_text(json.dumps(inputs), encoding="utf-8")
    print({name: len(values) for name, values in inputs.items()})


if __name__ == "__main__":
    main()
