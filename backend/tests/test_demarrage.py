"""Le serveur doit démarrer avec la seule commande documentée, sans réglage de la machine."""
import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).parent.parent


def test_server_module_loads_from_backend_folder():
    """« uvicorn src.main:app » depuis backend/ : pytest ajoute backend/src au chemin de
    recherche, ce qui masquait un import impossible en vrai."""
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    code = (
        "from src.main import app; "
        "paths = app.openapi()['paths']; "
        "assert '/api/v2/maps' in paths and '/api/v2/maps/{map_id}/v1-inputs' in paths"
    )
    run = subprocess.run(
        [sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True,
    )
    assert run.returncode == 0, run.stderr[-2000:]
