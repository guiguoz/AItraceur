"""Ajoute backend/src au sys.path pour les imports aitraceur.*."""

import sys
from pathlib import Path

src = Path(__file__).parent.parent.parent / "src"
if str(src) not in sys.path:
    sys.path.insert(0, str(src))
