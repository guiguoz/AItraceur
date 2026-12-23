"""Génère les tables de référence des quatre normes CO depuis les fichiers OpenOrienteering Mapper.

Usage :
    python backend/tools/build_symbol_refs.py <dossier_oom> [--out <dossier_sortie>]

<dossier_oom> doit contenir :
    src/ISOM 2017-2_15000.xmap
    src/ISSprOM 2019_4000.xmap
    src/ISOM2000_15000.xmap
    src/ISSOM_5000.xmap
    ISOM2000-ISOM 2017-2.crt
    ISSOM-ISSprOM 2019.crt

Sorties dans <dossier_sortie> (défaut : backend/src/aitraceur/symbols/standards/) :
    isom2017_2.json, issprom2019.json, isom2000.json, issom2007.json
    crossref_isom2000.json, crossref_issom2007.json
    CREDITS.md
"""

import sys
import re
import json
import argparse
import xml.etree.ElementTree as ET
from pathlib import Path
from datetime import date

NS = "http://openorienteering.org/apps/mapper/xml/v2"
TYPE_TO_KIND = {"1": "P", "2": "L", "4": "A", "8": "T", "16": "C"}
_HTML_TAG = re.compile(r"<[^>]+>")


def _strip_html(text: str) -> str:
    return _HTML_TAG.sub("", text).strip()


def parse_xmap(path: Path) -> list[dict]:
    """Retourne la liste des symboles {code, kind, name_en} du fichier xmap."""
    tree = ET.parse(path)
    root = tree.getroot()
    symbols_el = root.find(f"{{{NS}}}barrier/{{{NS}}}symbols")
    if symbols_el is None:
        raise ValueError(f"Élément <symbols> introuvable dans {path}")
    result = []
    for sym in symbols_el:
        sym_type = sym.get("type", "")
        kind = TYPE_TO_KIND.get(sym_type)
        if kind is None:
            continue
        code = sym.get("code", "")
        name = _strip_html(sym.get("name", ""))
        if not code:
            continue
        result.append({"code": code, "kind": kind, "name_en": name})
    return result


def parse_crt(path: Path) -> dict[str, str]:
    """Retourne un dict {ancien_code: nouveau_code} depuis un fichier .crt OOM.

    Format CRT : chaque ligne non-commentaire = 'nouveau_code  ancien_code'.
    """
    mapping: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        new_code, old_code = parts[0], parts[1]
        mapping[old_code] = new_code
    return mapping


def build_standard(standard_id: str, source_file: str, symbols: list[dict]) -> dict:
    return {
        "standard": standard_id,
        "source": source_file,
        "symbols": symbols,
    }


def write_credits(out_dir: Path, download_date: str) -> None:
    credits = f"""\
# CREDITS — Jeux de symboles OpenOrienteering Mapper

## Source

Fichiers `*.xmap` et `*.crt` issus du dépôt OpenOrienteering Mapper :
<https://github.com/OpenOrienteering/mapper/tree/main/symbol%20sets/>

Téléchargés le {download_date} depuis le commit en tête de la branche `main`.

## Licence

Les fichiers source sont publiés sous licence **GNU General Public License v3.0** (GPL-3.0)
par Kai Pastor et les contributeurs d'OpenOrienteering.

Les fichiers JSON produits par `build_symbol_refs.py` constituent une compilation
dérivée des fichiers source et sont distribués sous la même licence.

## Fichiers utilisés

| Fichier source | Sortie |
|----------------|--------|
| `src/ISOM 2017-2_15000.xmap` | `isom2017_2.json` |
| `src/ISSprOM 2019_4000.xmap` | `issprom2019.json` |
| `src/ISOM2000_15000.xmap` | `isom2000.json` |
| `src/ISSOM_5000.xmap` | `issom2007.json` |
| `ISOM2000-ISOM 2017-2.crt` | `crossref_isom2000.json` |
| `ISSOM-ISSprOM 2019.crt` | `crossref_issom2007.json` |
"""
    (out_dir / "CREDITS.md").write_text(credits, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("oom_dir", help="Dossier contenant les fichiers OOM")
    parser.add_argument(
        "--out",
        default="backend/src/aitraceur/symbols/standards",
        help="Dossier de sortie (défaut : backend/src/aitraceur/symbols/standards)",
    )
    args = parser.parse_args()

    oom = Path(args.oom_dir)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    # --- tables de référence ---
    specs = [
        ("ISOM2017_2", oom / "src" / "ISOM 2017-2_15000.xmap", "isom2017_2.json"),
        ("ISSPROM2019", oom / "src" / "ISSprOM 2019_4000.xmap", "issprom2019.json"),
        ("ISOM2000", oom / "src" / "ISOM2000_15000.xmap", "isom2000.json"),
        ("ISSOM2007", oom / "src" / "ISSOM_5000.xmap", "issom2007.json"),
    ]
    for std_id, xmap_path, out_name in specs:
        symbols = parse_xmap(xmap_path)
        data = build_standard(std_id, xmap_path.name, symbols)
        out_path = out / out_name
        out_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )
        print(f"{out_name}: {len(symbols)} symboles")

    # --- tables de correspondance ---
    crossref_specs = [
        (oom / "ISOM2000-ISOM 2017-2.crt", "crossref_isom2000.json"),
        (oom / "ISSOM-ISSprOM 2019.crt", "crossref_issom2007.json"),
    ]
    for crt_path, out_name in crossref_specs:
        mapping = parse_crt(crt_path)
        (out / out_name).write_text(
            json.dumps(mapping, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(f"{out_name}: {len(mapping)} entrées")

    # --- CREDITS.md ---
    write_credits(out, date.today().isoformat())
    print("CREDITS.md écrit")


if __name__ == "__main__":
    main()
