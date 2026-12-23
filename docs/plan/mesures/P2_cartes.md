# Mesures P2 — Cartes OCD (A5)

Date : 2026-12-22  
Outils : `probe_ocd.mjs` · `ocd2package.mjs` · `read_map_report.py`

## Tableau récapitulatif

| Carte | Norme détectée | Confiance | Norme réelle | Échelle | EPSG | Sym | Obj | Classifiés | Inconnus | Ignorés |
|-------|---------------|-----------|-------------|---------|------|-----|-----|------------|---------|---------|
| `Dome_4000_V3.ocd` | ISSOM2007 | 0.32 | **ISSOM 2007** ✓ | 1:4000 | 2154 | 158 | 6 127 | 56 | **0** | 102 |
| `Küti.ocd` | ISOM2017_2 | 0.31 | **ISOM 2017-2** ✓ | 1:15000 | 3301 | 214 | 9 417 | 93 | 1 | 120 |
| `La Forêt de Caen 2022 modifiée.ocd` | ISOM2017_2 | 0.31 | **ISOM 2017-2** ✓ | 1:10000 | 2154 | — | — | 99 | **0** | 4 |
| `La Route de Ste Anne II.ocd` | ISOM2017_2 | 0.30 | **ISOM 2017-2** ✓ | 1:10000 | 2154 | 119 | 3 504 | 105 | 9 | 5 |
| `O18_PortenBessin_181126.ocd` | ISSprOM2019 | 0.26 | **ISSprOM 2019** ✓ | 1:5000 | 2154 | 291 | 9 718 | 131 | 1 | 159 |
| `O20_2023-bayeux-2203.ocd` | ISSprOM2019 | 0.25 | **ISSprOM 2019** ✓ | 1:4000 | 2154 | — | — | 81 | **0** | 95 |

✓ = norme confirmée par l'utilisateur

## Preuves de détection

### Dome_4000_V3.ocd — ISSOM2007
- 521 observé en surface → normes post-2017
- 526 observé en surface → normes pré-2017
- 528 observé en surface → normes pré-2017
- 529 observé en surface → normes pré-2017
- échelle ≤ 5000 → normes sprint
- 421 observé → ISSOM 2007

**Remarque** : signaux mixtes (521 post-2017 + 526/528/529 pré-2017). ISSOM2007 l'emporte car les preuves pré-2017 sont plus nombreuses. Norme confirmée par le traceur le 23 décembre 2026. (Une version précédente situait la carte en Ardèche : faux, son géoréférencement la place à Caen, vers 49,18° N, 0,35° O.)

### Küti.ocd — ISOM2017_2
- 521 observé en surface → normes post-2017
- 520 observé en surface → normes post-2017
- 109 observé en point → normes post-2017
- échelle ≥ 7500 → normes forêt
- 502, 503 ou 504 observé en ligne → ISOM (pas ISSprOM)

**Remarque** : EPSG 3301 (système estonien), grivation 0.143°. Symbole `1.5` inconnu (mise en page personnalisée estonienne).

### La Forêt de Caen 2022 modifiée.ocd — ISOM2017_2
- 521, 520, 109 → normes post-2017
- échelle ≥ 7500 → forêt
- 502/503/504 → ISOM

**Remarque** : 0 inconnu, 4 ignorés. Carte la plus propre.

### La Route de Ste Anne II.ocd — ISOM2017_2
- 521, 520, 109 → normes post-2017
- échelle ≥ 7500 → forêt
- 502/503/504 → ISOM

**Remarque** : 9 inconnus = symboles de mise en page personnalisés (num. 1.x, 2.x, 10.3 : flèches Nord, titre, cartouche, échelle). Normal pour une carte destinée à la publication.

### O18_PortenBessin_181126.ocd — ISSprOM2019
- 521, 520, 109 → normes post-2017
- échelle ≤ 5000 → sprint

**Remarque** : échelle 1:5000 (frontière sprint/forêt). 1 inconnu à identifier. Confiance basse (0.26) car aucun critère sprint vs ISSprOM fort.

### O20_2023-bayeux-2203.ocd — ISSprOM2019
- 521, 520, 109 → normes post-2017
- échelle ≤ 5000 → sprint

**Remarque** : 0 inconnu, confiance minimale (0.25 = seuil). Carte de sprint propre.

## Conclusion A5

- **Inconnus = 0** sur les 2 cartes confirmées (Bayeux, Caen) ✓
- Les cartes ISSOM2007 et ISSprOM2019 nécessitent les nouvelles entrées semantics ajoutées en A1 (707/708/710/711/714)
- **Critère 4 (ISSOM2007 olive interdit)** : applicable sur Dome_4000_V3.ocd (détecté ISSOM2007) ; à vérifier lors du benchmark C
- **Küti** et **Ste Anne** : cartes de référence pour tests futurs ISOM2017_2 forêt
- **Port-en-Bessin** : seule carte à échelle 1:5000 — utile pour tester `scale_min_separation()`
