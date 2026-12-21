# CREDITS — Jeux de symboles OpenOrienteering Mapper

## Source

Fichiers `*.xmap` et `*.crt` issus du dépôt OpenOrienteering Mapper :
<https://github.com/OpenOrienteering/mapper/tree/main/symbol%20sets/>

Téléchargés le 2026-12-21 depuis le commit en tête de la branche `main`.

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
