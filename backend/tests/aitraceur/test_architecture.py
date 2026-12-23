"""Tests d'architecture du moteur v2 (backend/src/aitraceur/).

Ces tests vérifient les invariants structurels définis dans docs/plan/03_REGLES_DE_TRAVAIL.md §8.
Ils s'appliquent à tous les fichiers .py de src/aitraceur/ sauf evalbench/replay_v1.py,
autorisé par exception à importer src.main (plan §0.8).
"""
import ast
from pathlib import Path

AITRACEUR_SRC = Path(__file__).parent.parent.parent / "src" / "aitraceur"

# Exception explicite : replay_v1.py est autorisé à importer src.main
REPLAY_EXCEPTION = AITRACEUR_SRC / "evalbench" / "replay_v1.py"

FORBIDDEN_IMPORTS = {
    "fastapi", "sqlalchemy", "requests",
    "src.services", "src.api", "src.main", "src.aitraceur_proto",
}


def _python_files(root: Path, exclude: Path | None = None) -> list[Path]:
    return [
        p for p in root.rglob("*.py")
        if not any(part == "__pycache__" for part in p.parts)
        and p != exclude
    ]


def _top_level_module(name: str) -> str:
    return name.split(".")[0]


def _full_module(name: str) -> str:
    return name


def _collect_imports(path: Path) -> list[str]:
    """Renvoie les noms complets importés (top-level ou dotted)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except SyntaxError:
        return []
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.append(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return names


def test_engine_has_no_forbidden_imports() -> None:
    """Aucun fichier de src/aitraceur/ n'importe fastapi, sqlalchemy, requests,
    src.services, src.api, src.main ou src.aitraceur_proto.
    Exception : evalbench/replay_v1.py peut importer src.main.
    """
    violations: list[str] = []
    for py_file in _python_files(AITRACEUR_SRC, exclude=REPLAY_EXCEPTION):
        for imp in _collect_imports(py_file):
            top = _top_level_module(imp)
            full = _full_module(imp)
            for forbidden in FORBIDDEN_IMPORTS:
                if full == forbidden or full.startswith(forbidden + ".") or top == forbidden:
                    rel = py_file.relative_to(AITRACEUR_SRC.parent.parent)
                    violations.append(f"{rel}: importe '{imp}' (interdit : '{forbidden}')")
    assert not violations, "Imports interdits détectés :\n" + "\n".join(violations)


def test_no_global_random() -> None:
    """Aucun appel random.<fn>( ni np.random.<fn>( hors default_rng() / Random(
    dans src/aitraceur/.
    """
    import re

    # Cherche random.xxx( ou np.random.xxx( mais pas random.Random( ni np.random.default_rng(
    pattern = re.compile(
        r"\b(?:random\.|np\.random\.)(\w+)\s*\(",
    )
    allowed_suffixes = {"Random", "default_rng", "seed"}  # constructeurs/initialiseurs acceptés

    violations: list[str] = []
    for py_file in _python_files(AITRACEUR_SRC):
        try:
            source = py_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for lineno, line in enumerate(source.splitlines(), start=1):
            for m in pattern.finditer(line):
                fn = m.group(1)
                if fn not in allowed_suffixes:
                    rel = py_file.relative_to(AITRACEUR_SRC.parent.parent)
                    violations.append(f"{rel}:{lineno}: appel aléatoire global '{m.group()}'")
    assert not violations, "Appels aléatoires globaux détectés :\n" + "\n".join(violations)


def test_no_symbol_tables_outside_registry() -> None:
    """Dans src/aitraceur/ (hors symbols/) et src/api/v2/ (hors v1_bridge.py),
    aucun container (Set/List/Tuple/Dict) ne contient ≥ 3 entiers en [100, 799].

    Ces tables indiqueraient des numéros de symboles ISOM hardcodés hors du registre.
    """
    API_V2 = AITRACEUR_SRC.parent / "api" / "v2"
    SYMBOLS_DIR = AITRACEUR_SRC / "symbols"
    V1_BRIDGE = API_V2 / "v1_bridge.py"

    def _sym_ints_in_container(node) -> list[int]:
        if isinstance(node, (ast.Set, ast.List, ast.Tuple)):
            elts = node.elts
        elif isinstance(node, ast.Dict):
            elts = [k for k in node.keys if k is not None]
        else:
            return []
        return [
            e.value for e in elts
            if isinstance(e, ast.Constant) and isinstance(e.value, int)
            and 100 <= e.value <= 799
        ]

    violations: list[str] = []

    files_to_check: list[Path] = []
    # src/aitraceur/ hors symbols/
    for f in AITRACEUR_SRC.rglob("*.py"):
        if any(p == "__pycache__" for p in f.parts):
            continue
        if f.is_relative_to(SYMBOLS_DIR):
            continue
        files_to_check.append(f)
    # src/api/v2/ hors v1_bridge.py
    if API_V2.exists():
        for f in API_V2.rglob("*.py"):
            if any(p == "__pycache__" for p in f.parts):
                continue
            if f == V1_BRIDGE:
                continue
            files_to_check.append(f)

    for py_file in files_to_check:
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            sym_ints = _sym_ints_in_container(node)
            if len(sym_ints) >= 3:
                rel = py_file.relative_to(AITRACEUR_SRC.parent.parent)
                violations.append(
                    f"{rel}:{getattr(node, 'lineno', '?')} — "
                    f"table de {len(sym_ints)} entiers [100-799] : {sym_ints[:6]}"
                )
    assert not violations, (
        "Numéros de symboles ISOM hardcodés hors du registre :\n"
        + "\n".join(violations)
    )


def test_no_silent_except() -> None:
    """Aucun bloc except dont le corps est uniquement pass dans src/aitraceur/."""
    violations: list[str] = []
    for py_file in _python_files(AITRACEUR_SRC):
        try:
            tree = ast.parse(py_file.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                body = node.body
                if len(body) == 1 and isinstance(body[0], ast.Pass):
                    rel = py_file.relative_to(AITRACEUR_SRC.parent.parent)
                    violations.append(f"{rel}:{node.lineno}: except silencieux (pass seul)")
    assert not violations, "Excepts silencieux détectés :\n" + "\n".join(violations)


def test_no_british_scale_in_v2() -> None:
    """L'échelle TD1–TD5 du moteur v1 n'entre pas dans le moteur v2 : le référentiel est celui des
    couleurs FFCO. Seuls la passerelle et les réglages v1 de l'API la connaissent."""
    import re

    api_v2 = AITRACEUR_SRC.parent / "api" / "v2"
    allowed = {api_v2 / "v1_bridge.py", api_v2 / "levels.py"}
    # `replay_v1.py` appelle le moteur v1, avec ses paramètres.
    allowed.add(REPLAY_EXCEPTION)
    files = [p for root in (AITRACEUR_SRC, api_v2) for ext in ("*.py", "*.json") for p in root.rglob(ext)]
    assert len(files) > 30
    found = [
        str(p.relative_to(AITRACEUR_SRC.parent)) for p in files
        if p not in allowed and re.search(r"\bTD[1-5]\b|technical_level", p.read_text(encoding="utf-8"))
    ]
    assert found == []
