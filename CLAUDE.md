# CLAUDE.md — AItraceur

Instructions pour assistants IA travaillant sur ce projet.

---

## Plan en cours

Le projet suit le plan de `docs/plan/` (lire `00_LISEZ-MOI.md`).
Règles de travail : `docs/plan/03_REGLES_DE_TRAVAIL.md` — à lire avant toute modification.
État d'avancement : `docs/plan/comptes-rendus/`. Faits établis ou réfutés : `docs/plan/REGISTRE.md`.

## Deux moteurs

- Moteur v1 (ancien, accessible par le commutateur ; seul à travailler sans carte lue) : `backend/src/services/generation/`. Gelé : corrections listées dans le
  plan uniquement. La sélection est faite par `_default_scoring` ; `evaluate_fitness` n'est qu'une
  télémétrie.
- Moteur v2 (par défaut en sprint, moyenne et longue distance) : `backend/src/aitraceur/`. Ne dépend ni de FastAPI ni de `src.services`.

---

## Démarrage rapide

```bash
# Backend (Python 3.11+)
cd backend && uvicorn src.main:app --reload   # → port 8000

# Frontend (Node 18+)
cd frontend && npm run dev                    # → port 5173

# Tile Service (requis pour rendu OCAD)
cd backend/tile-service && node server.js     # → port 8089
```

L'utilisateur accède au frontend sur **5173**. Le backend est sur **8000**, le tile service sur **8089**.

---

## Fichiers critiques

| Fichier | Rôle |
|---------|------|
| `backend/src/main.py` | FastAPI, ~47 endpoints — point d'entrée backend |
| `backend/src/services/generation/genetic_algo.py` | Algorithme génétique multi-objectifs |
| `backend/src/services/learning/ocad_patch_scorer.py` | `CnnPatchScorer` + `HeatmapCache` |
| `backend/src/services/controleur/controleur.py` | `ControleurSprint`, checks C01–C16 IOF/FFCO |
| `backend/src/services/optimization/route_analyzer.py` | RouteAnalyzer, A* NetworkX |
| `backend/data/models/control_scorer_cnn.onnx` | Modèle CNN V4 en prod (6.1 MB) |
| `frontend/src/App.jsx` | Composant React principal |
| `frontend/src/components/MapViewer.jsx` | Leaflet, tiles, contrôles |
| `backend/tile-service/server.js` | Rendu OCAD `.ocd` → PNG tiles |

---

## Architecture clé

### Pattern Task-Status (génération sprint async)

La génération sprint prend ~35s — trop long pour une requête HTTP synchrone.

```
POST /api/v1/generation/generate-sprint
  → {task_id, status: "processing"}   # retour immédiat <100ms

GET /api/v1/generation/sprint-status/{task_id}
  → polling 2s frontend, max 150s
```

`_sprint_tasks` est un dict en mémoire — perdu au restart uvicorn.

### CNN Scorer V4

Le scorer principal est un **MobileNetV3-Small** exporté en ONNX.

```python
# ocad_patch_scorer.py
CnnPatchScorer.load()                        # charge control_scorer_cnn.onnx via onnxruntime
build_heatmap_cache(cnn_scorer=cnn)          # branche CNN si .onnx présent
# Fallback automatique → XGBoost V3 si .onnx absent
```

- **Modèle** : `backend/data/models/control_scorer_cnn.onnx`
- **Métriques** : F1=0.814, Recall=0.919 (epoch 18, 20 epochs total)
- **Dataset** : 428k patches PNG 256×256 (RG2 UK + Vikazimut FR)
- **Entraînement** : `backend/scripts/train_control_scorer_kaggle.py` (Kaggle GPU T4)

### HeatmapCache

Avant chaque génération GA, une grille de scores CNN est précalculée sur toute la bbox :
- Source : OCAD tile service (priorité) ou MapAnt (fallback forêt)
- Lookup O(1) dans le GA → rend l'évaluation fitness rapide
- `build_heatmap_cache()` dans `ocad_patch_scorer.py`
- Actif sur `/generate-circuit` (forêt/MD/LD) **et** `/generate-sprint`
- `get_top_candidates(0.40)` filtre les pixels `forbidden_mask` avant de retourner les top-40%

### ElevationCache

Avant chaque génération GA, une grille 30×30 d'altitudes est précomputée via IGN API :
- `build_elevation_cache(bbox)` dans `lidar_manager.py` — ~900 points, batches IGN, ~10-15s
- `estimate_dplus(controls)` → D+ estimé O(N postes) sans requête réseau
- Fallback silencieux si IGN inaccessible — terme G fitness désactivé
- Actif sur `/generate-circuit` **et** `/generate-sprint`

### map_scale — Propagation échelle OCAD

L'échelle de la carte OCAD est lue par `readMapScale()` (`services/mapScale.js` : réglages du fichier, sinon système de coordonnées) et propagée jusqu'au `GenerationConfig` :

```
OcadUploader.scale → App.jsx ocadScale → request body map_scale
  → _sprint_impl / _circuit_impl → GenerationRequest.map_scale → GenerationConfig.map_scale
```

- `leg_m` est en **mètres terrain** (Haversine WGS84) → cibles terme L correctes telles quelles
- `map_scale` adapte `min_control_separation_m` (equity score) et `min_control_distance` (fallback GA) via `scale_min_separation()` (module-level `genetic_algo.py`) : `ceil(base × scale/ref)`, refs IOF sprint=4000 / md=10000 / ld=15000, clamp [15-80m] sprint / [40-150m] md+ld. LD vétérans 1:10000 → clamp bas 40m. Alias "forest"/"foret" → md.
- Terme L inchangé — distances IOF (250/600/2000m) indépendantes de l'échelle

### Génération GA — sélection réelle (constat C2)

La sélection des circuits est faite par `_default_scoring` (`genetic_algo.py` l.3061-3414).
`evaluate_fitness` n'est appelée qu'une fois par génération, sur le meilleur circuit, à titre de
**télémétrie** ; elle n'a jamais piloté la génération (aucun appelant ne passe `scoring_function`
depuis le premier commit `bca5db2`, 2026-02-26).

Voir `docs/plan/01_ETAT_DES_LIEUX.md` §C2 et `docs/plan/REGISTRE.md` (E02, X01).

### GA — Opérateur de croisement : Segment Crossover spatial (2026-04-27)

`_segment_crossover()` remplace `_ox_crossover()` (OX TSP). L'OX traitait les coordonnées WGS84 comme des symboles de permutation — deux postes géographiquement proches étaient traités comme complètement différents.

**Algorithme :**
1. Choisir un point de coupe aléatoire `cut` dans les contrôles internes (hors départ/arrivée)
2. Ancre = `inner1[cut-1]` (dernier contrôle du premier segment de P1)
3. Trouver `j = argmin distance(ancre, inner2[k])` — le point de jonction naturel dans P2
4. Rotation de `inner2` : `rotation = (j - cut + 1) % inner_n` → `inner2_rot[cut-1] == inner2[j]`
5. `child1 = inner1[:cut] + inner2_rot[cut:]` (longueur garantie par construction)
6. `child2 = inner2_rot[:cut] + inner1[cut:]`

Départ et arrivée (`controls[0]`, `controls[-1]`) préservés depuis chaque parent respectif. Complexité O(inner_n) par paire ≈ O(8) — négligeable. `_ox_crossover()` conservé dans le code, non appelé.

**Prérequis boucles papillon LD satisfait.** Prochaine étape : terme fitness figure-8 + check contrôleur.

### Boucle traceur ↔ contrôleur

```
GA génère circuit
  → ControleurSprint.check() (C01–C16 IOF/FFCO)
  → corrections automatiques si violations
  → max 5 itérations
  → retourne dialogue JSON + rapport final
```

---

## Conventions

- **OCAD optionnel** : l'app fonctionne sans `.ocd` — bbox = viewport Leaflet
- **`force_mode`** : `None` (Auto) / `"urban"` / `"forest"` — écrase la détection IA
- **Tile service sans état** : restart = toutes les cartes perdues (re-upload `.ocd` requis)
- **SQLite** par défaut (`aitraceur.db`) — pas besoin de Docker en dev
- **`global_score`** est dans [0, 100] — diviser par 100 pour obtenir [0, 1]

### Carte OCAD → moteur v1 (registre de symboles, phase 2)

- À l'ouverture d'un `.ocd`, le frontend envoie un paquet de carte (`services/mapPackage.js`) à
  `POST /api/v2/maps`. Le panneau « Lecture de la carte » montre la norme reconnue et le sens donné à
  chaque symbole ; le traceur peut corriger, et retenir la correction pour ses autres cartes.
- `GET /api/v2/maps/{id}/terrain` et `/sites` : terrain, zones interdites, infranchissables et
  inaccessibles, emplacements de poste possibles ou refusés avec leur motif. Calcul rangé avec la
  carte (`terrain_store.py`), refait seulement si la carte, un choix du traceur ou le code change.
  Affiché par `TerrainLayersPanel.jsx` et `TerrainOverlay.jsx`.
- Les observations de terrain du navigateur sont envoyées à `PUT /api/v2/maps/{id}/observations` :
  un élément absent ou inaccessible n'est plus un emplacement de poste.
- Génération et complétion demandent `GET /api/v2/maps/{id}/v1-inputs`
  (`backend/src/api/v2/v1_bridge.py`) : zones où l'on ne peut pas courir (hors carte compris),
  bâtiments, lignes, emplacements.
- Après la génération, `services/generation/site_projection.py` ramène chaque poste sur un
  emplacement valable (30 m au plus en ville, 80 m en forêt) ou le retire ; la réponse donne
  `n_projected` et `n_removed`.
- Carte non lue ou norme non reconnue → message au traceur, jamais de génération sans zones.
- `stratifiedSample` (`services/generationParams.js`) garde 600 candidats, répartis par secteur et par type.
- `building_polygons` est à part : intérieur interdit, coins et murs utilisables comme postes.
- Règles de tracé : `docs/plan/A4_sources.md` §5 donne les éditions en vigueur, à revérifier à chaque phase.
- Aucun chiffre de règle sans source : `backend/src/aitraceur/levels/ffco_levels.json` cite le texte et la page,
  ou dit « choix du plan ».
- Aucun numéro de symbole en dur hors de `backend/src/aitraceur/symbols/` (tests d'architecture).

### Niveaux FFCO (phase 4)

- Un circuit a un `format` (`sprint`, `md`, `ld`) et une couleur (`color`) : vert à noir en forêt, bleu, jaune ou
  orange en sprint. L'échelle TD1-TD5 n'est plus dans l'interface ; elle reste interne au moteur v1
  (`v1_technical_level`, fourni par l'API).
- `backend/src/aitraceur/levels/` : données et citations (`ffco_levels.json`), lecture (`ffco.py`), tri des
  emplacements par couleur (`sites_filter.py`, avec `sites/lines.py` pour la distance aux lignes).
- `GET /api/v2/levels` et `/api/v2/levels/{format}/{couleur}` ; `/api/v2/levels/documents/{clé}` ouvre le PDF ;
  `PUT /api/v2/levels/params` enregistre un réglage du traceur (jamais à la place d'un texte FFCO).
- `GET /api/v2/maps/{id}/sites?format=&color=` ajoute `allowed` et le motif de refus à chaque emplacement.
  Le moteur v2 l'applique ; le moteur v1, non.
- Interface : `LevelPicker.jsx`, `LevelSheet.jsx`, `services/levels.js`.

### Temps et itinéraires (phase 5)

- `backend/src/aitraceur/routes/` : coût (`cost.py`), champ de temps (`timefield.py`), itinéraires différents
  (`alternatives.py`), mesures (`features.py`), `analyze_leg` (`leg.py`), données d'une carte (`context.py`).
  Distances en mètres réels ; temps à l'allure de référence, multipliés à l'affichage seulement par le
  coefficient de la catégorie (`levels/pace.py`, `category_times.json` ; H21 = 1). La couleur ne donne pas d'allure.
- `POST /api/v2/maps/{id}/prepare` (tâche de fond) puis `POST /api/v2/maps/{id}/leg` ; une seule carte en mémoire
  (`leg_store.py`), champs rangés dans `fields/` du dossier de la carte.
- Interface : `LegInspector.jsx`, `LegOverlay.jsx`, `services/legs.js`. Des mesures, aucun avis sur la jambe.
- `routes/fastfield.py` : champ de temps, tracé et temps en ligne droite compilés par numba, huit fois plus vite. Sans numba,
  les versions de scikit-image et de numpy servent, avec les mêmes résultats : garder les deux d'accord (`test_fastfield.py`).
- Les temps servent à comparer deux itinéraires : la vitesse de base n'est pas calée sur de vraies courses.
- Relief : `relief/` (dalles, montées, contrôle de la place de la carte) et `api/v2/relief.py`, seul endroit qui
  télécharge (IGN, à la demande du traceur, dans `{DATA_DIR}/dtm/`). Sans dalles, ou si les courbes de la carte ne
  suivent pas le terrain, tout marche à plat et l'interface le dit. 100 m de montée comptent comme 1 km de plat.
- Temps du vainqueur par catégorie : `winner_times` de `ffco_levels.json` (règlement des compétitions 2027). Il prime
  sur la longueur ; le moteur v1 n'en tient pas compte.

### Moteur « jambes d'abord » (phase 6)

- Ordre du calcul : emplacements du niveau → **catalogue** des jambes conformes et notées (`legs/catalog.py`,
  `fit.py`, `interest.py`) → **assemblage** par faisceau (`courses/assemble.py`) → retouche (`courses/polish.py`).
  Les règles d'un circuit entier sont dans `courses/constraints.py` (`Rulebook.violations` vérifie tout, sans croire
  l'assembleur) ; « Vérifier mon circuit » est `courses/check.py`.
- La demande est un `CourseBrief`. Avec une catégorie, le temps du vainqueur fixe la longueur ; sinon la distance du
  guide. **Longueur annoncée** = sous le trait (`length_m`), **distance à courir** = par les itinéraires (`run_m`) :
  ne jamais comparer la seconde à une distance publiée.
- Les poids de l'intérêt et de la note sont gelés pendant la phase 6.
- Ville et forêt n'ont pas les mêmes règles de tracé : lire `docs/plan/A5_conseils_de_tracage.md` avant d'en changer une.
- Une carte de forêt pleine de chemins et sans relief ne permet pas plus que violet (`levels/map_limit.py`, seuils dans
  `ffco_levels.json`). Les demandes sont ramenées à cette couleur dans `api/v2/courses.py` ; `PUT …/max-color` : choix du traceur.
- API : `api/v2/courses.py` et `course_store.py` ; quatre catalogues au plus, en mémoire, perdus au redémarrage. Un
  catalogue prend une à deux minutes et occupe tous les cœurs sauf un ; l'assemblage, quelques secondes ; la seconde recherche
  (`courses/improve.py`), moins d'une minute : `widen` ajoute au catalogue les jambes autour des circuits proposés, puis `Improver`
  remplace un à trois postes à la fois. `course_store.widened` garde les jambes ajoutées sans changer le résultat d'une même demande.
- En violet et noir, le relief et la roche prennent d'abord leur place dans le catalogue (`ground_share`), avant les buissons.
- Interface : `CoursePanel.jsx`, `CourseOverlay.jsx`, `LegCard.jsx`, `services/courses.js`, derrière le commutateur
  « Nouveau générateur » / « Ancien générateur ». Porte K7 franchie le 29 décembre 2026 (18 choix sur 19), longue
  distance jugée bonne le même jour : `engineFor` ouvre le nouveau dès que la carte est lue. Un choix fait à la main est gardé.
- Longue distance : jusqu'à trois grands interpostes, ou un seul très grand (20 % du circuit au plus), et un vers la fin (`LONG_LEGS`).
- Ce que l'application évite de proposer (`Rulebook.n_unwanted`) vient des critiques du traceur ; elle ne le reproche pas à un
  circuit dessiné par le traceur. Tableau des remarques : `docs/plan/comptes-rendus/P6.md`.
- `Rulebook.questions` : ce qu'une jambe donne à trancher (`masse`, `relief`, `bassin`), atouts recherchés par l'assemblage. Le banc et la
  page de critique ont besoin des dalles (`dtm_dir`, `--dtm`) ; sans elles, tout est à plat.
- En ville : trous de haie illisibles fermés, papier blanc du bord retiré, deux postes au plus loin des maisons ; sans départ connu,
  deux grandes zones sans lien sont admises (`Reachability.usable`).
- En ville, le générateur se tient loin de l'arrivée (60 m pour un poste, 15 m pour un itinéraire), repasse très peu dans les mêmes rues
  (`goes_round`, `reruns_too_much`) et n'enchaîne pas plus de deux jambes sans choix (`n_flat_runs`). Un choix en ville demande deux rues vraiment
  différentes (`_town_choice` : 25 à 50 m d'écart).
- En ville seulement, une jambe choisie montre ses itinéraires avec leur distance (`townWays`) ; pas de temps, rien en forêt.
- Postes lus sur le relief (`relief/landforms.py`, `sites/extract.py`) : rentrants dont la pointe porte un tiret de pente (violet et noir
  seulement, `site_reentrants`), petites courbes fermées, pied des falaises et talus courts. Le paquet de carte doit porter l'angle des points
  (`a`) et le côté des barbes (`tag_side`) : une carte ouverte avant le 28 décembre 2026 est à rouvrir.
- « Vérifier mon circuit » : `courses/check.py` juge ; `courses/remarks.py` ajoute ce qui est à regarder sur place (raccourci interdit tentant,
  routes, passage dans les deux sens, coureurs qui peuvent se heurter en ville, symbole non lu), sans changer le verdict. Chaque règle citée renvoie à sa page (`source_url`).
- En sprint orange, le générateur cherche jusqu'à trois jambes pièges (`legs/traps.py`, `Rulebook.trap`) : l'itinéraire qui attire est le plus lent. Cela dépend de la jambe
  d'avant. C'est un atout de la recherche, pas de la note.
- Prise de carte à part du départ : `courses/map_issue.py` (`circuit.mapIssue` dans l'éditeur, `map_issue` et `close_way` dans la demande,
  `POST …/map-issue` pour le cheminement). La rue fermée est retirée des coûts par `with_issue` ; moteur v2 seulement.
- « Exporter vers OCAD » : `io/iofxml.py`, `POST /api/v2/courses/export`, `ExportPanel.jsx`. Même forme que les exports d'OCAD 2020
  (millimètres comptés vers le haut) ; ni définitions, ni dénivelé. « Avec les définitions des postes » : `io/ocad_project.py` remplit une
  copie d'un projet `.ocd` vide (`POST /api/v2/courses/export-project`) ; `sites/definitions.py` choisit les symboles, `definitions.json` les
  numéros IOF. Un nouvel élément de carte doit y être ajouté (test).
- Choix du traceur : `{DATA_DIR}/prefs/events.jsonl` (`learn/prefs.py`), ajout seul, sur ce poste.
- Mesures : `python -m src.aitraceur.evalbench.run v2` ; comparaison à l'aveugle : `tools/blind_page.py` ;
  critique jambe par jambe : `tools/review_page.py`.

### Complétion de circuit + intercalation (App.jsx)

Quand le circuit validé est sous la distance cible :
1. `handleCompleteCircuit` appelle `/generate-circuit` avec `required_controls` (postes existants) + params OCAD complets
2. `assignInsertionPositions` attribue à chaque suggestion l'`insertAfterId` de la jambe géométriquement la plus proche (`pointToSegmentDist`, filtre MIN_LEG_M=30m)
3. `handleValidateSuggestion` insère par `insertAfterId` (pas en fin de liste)
4. `AISuggestionPanel` affiche "↕ intercaler entre X → Y"

---

## Re-entraîner le CNN

Les 4 datasets Kaggle sont sur le compte `guillaumelemigre` :
- `aitraceur-rg2-pos`, `aitraceur-rg2-neg`
- `aitraceur-vikazimut-pos`, `aitraceur-vikazimut-neg`

Scripts locaux :
- `backend/scripts/prepare_kaggle_datasets.py` — prépare les 4 dossiers depuis les patches locaux
- `backend/scripts/train_control_scorer_kaggle.py` — script d'entraînement avec resume/checkpoint

Le notebook Kaggle embarque le script inline (`%%writefile train_cnn.py`) pour éviter les problèmes de montage en commit mode.

---

## Backlog (par priorité)

| Priorité | Tâche |
|----------|-------|
| ~~Moyenne~~ | ~~Segment Crossover spatial (remplacer OX TSP)~~ — ✅ `_segment_crossover()` implémenté 2026-04-27 |
| ~~Moyenne~~ | ~~Décalage cercles CO sur carte OCAD~~ — ✅ `applyGrivation: true` dans `server.js` (2026-04-29) |
| Basse | Mode Compétition (plusieurs circuits partagent des balises) |
| Basse | Intercalation V2 : algorithme TSP cheapest-insertion (backend) pour ordre optimal des postes de complétion |

### Améliorations IOF/FFCO — hors scope actuel

Issues identifiées lors de l'audit du document IOF/FFCO (avril 2026) mais non implémentées :

| Sujet | Complexité | Prérequis |
|-------|-----------|-----------|
| **Boucles papillon LD** — vérifier et favoriser les formes en 8 (IOF LD §4.4) | Haute — terme fitness figure-8 + check contrôleur | ~~Segment Crossover~~ ✅ — prérequis satisfait ; reste : terme fitness butterfly + validation contrôleur |
| ~~**Scalabilité carte**~~ — ✅ `scale_min_separation()` — refs IOF sprint=4000/md=10000/ld=15000, `ceil`, clamp, alias forest→md | Implémenté 2026-04-25 | — |
| **Proximité arène/spectateurs sprint** (C17 IOF §3.2) — ≥1 poste visible depuis start/finish | Moyenne — nécessite coordonnées arène dans requête | Paramètre `arena_coords` optionnel dans `GenerationRequest` |
| **Apprentissage supervisé sur circuits référence** — fine-tuner le CNN sur des circuits d'experts annotés | Haute — dataset annoté requis (WRE/IOF) | CNN V4 déjà base solide (F1=0.814) |
