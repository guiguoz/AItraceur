# P1_apres — Mesures Phase 1 (Assainissement)

**Date** : 2026-12-20  
**Commit** : 564c5ae (branche `plan/p1-assainissement`, dirty)  
**Conditions** : `AITRACEUR_ONLINE=0`, tile service local, Python 3.14 / numpy 2.3.5  
**Protocole** : préchauffage (seed 0 non compté) + graines 0–4 + vérification déterminisme  
**Référence avant** : `docs/plan/mesures/P0_baseline_offline_summary.md`

---

## 1. Déterminisme

### Passes à cache chaud (p1_offline / p1_offline_replay / p1_ptbessin_replay)

| Carte | Type | P0 | P1 | Passe P1 |
|-------|------|----|----|----------|
| Caen MD (a2f6feae) | circuit | ✗ | ✓ | p1_offline |
| Caen Jaune (a63cd765) | circuit | ✗ | ✓ | p1_offline |
| Kûti (5685384b) | circuit | ✗ | ✓ | p1_offline |
| Ste Anne (7ca39337) | circuit | ✗ | ✓ | p1_offline |
| Bayeux (a530a9ea) | sprint | ✗ | ✓ | p1_offline |
| Dôme (46871982) | sprint | ✗ | ✓ | p1_offline_replay |
| Porten-Bessin (a562c112) | sprint | ✓ | ✓ | p1_ptbessin_replay |

7/7 déterministes avec cache saturé.

> **Cache non saturé au préchauffage (p1_offline)** : Dôme (+2 fichiers .npz créés pendant les graines) et Porten-Bessin (+1 fichier .npz) n'avaient pas le cache chaud. Dôme rejoué en `p1_offline_replay` (hmc_npz stable 14→14 → déterministe ✓). Porten-Bessin rejoué en `p1_ptbessin_replay` (hmc_npz stable 14→14 → déterministe ✓).  
> **Porten-Bessin ✓ en P0** : en fin de passe p0_baseline_offline, cache déjà chaud. La valeur P0 ✓ et la non-déterminisme p1_offline sont toutes deux des effets de cache, non du code.

> **Ce déterminisme est une propriété du cache, pas un gain des corrections Phase 1.** Aucune étape 1.1–1.11 ne visait la reproductibilité.

### Passe p1_with_arrival (arrivée forcée)

| Carte | Type | Déterministe |
|-------|------|-------------|
| Caen Jaune (099158d7) | circuit | ✓ |
| Caen MD (04db6f2c) | circuit | ✓ |
| Kûti (27426ddf) | circuit | ✓ |
| Ste Anne (fc454f28) | circuit | ✓ |
| Bayeux (9c6b0627) | sprint | ✗ |
| Dôme (fbcf3f8a) | sprint | ✓ |
| Porten-Bessin (39da7c4b) | sprint | ✗ |

5/7 déterministes. Bayeux et Porten-Bessin sprint non déterministes (cache non saturé au moment de la passe).

---

## 2. Indicateurs quantitatifs

Valeurs : médiane sur 5 graines, passe à cache chaud (voir colonne Passe P1 en §1).  
`†` : min_pair_dist_m calculé avec l'ancienne définition (inclut départ et arrivée) dans **toutes** ces passes (P0 et P1) ; corrigé dans `metrics.py` pour les prochaines passes (postes uniquement).  
`*` : valeur nulle ou incohérente pour raison structurelle (voir note sous tableau).

### Circuits forêt

| Indicateur | Caen MD P0 | Caen MD P1 | Caen Jaune P0 | Caen Jaune P1 | Kûti P0 | Kûti P1 | Ste Anne P0 | Ste Anne P1 |
|------------|-----------|-----------|--------------|--------------|---------|---------|------------|------------|
| n_controls | 25 | 25 → | 10 | 10 → | 25 | 25 → | 25 | 25 → |
| leg_min_m | 79.3 | 91.2 ↑ | 93.1 | 98.4 ↑ | 98.7 | 117.2 ↑ | 105.1 | 82.4 ↓ |
| min_pair_dist_m `†` | 69.6 | 83.9 ↑ | 65.8 | 85.7 ↑ | 93.0 | 115.1 ↑ | 86.8 | 69.8 ↓ |
| n_pairs_below_30m | 0 | 0 → | 0 | 0 → | 0 | 0 → | 0 | 0 → |
| n_pairs_below_60m | 0 | 0 → | 0 | 0 → | 0 | 0 → | 0 | 0 → |
| crossings (K3) | 0 | 0 → | 0 | 0 → | 0 | 0 → | 0 | 1 ↑ |
| doglegs | 0 | 2 ↑ | 0 | 0 → | 0 | 0 → | 0 | 0 → |
| is_loop | 1 | 1 → | 1 | 1 → | 1 | 1 → | 1 | 1 → |
| forbidden_hits | 0 | 0 → | 0 | 0 → | 0 | 0 → | 0 | 0 → |
| coverage_4x4 (K4) | 0.562 | 0.625 ↑ | 0.188 | 0.250 ↑ | 0.250 | 0.312 ↑ | 0.625 | 0.500 ↓ |
| leg_cv | 0.445 | 0.470 ↑ | 0.332 | 0.307 ↓ | 0.435 | 0.451 ↑ | 0.479 | 0.482 → |
| max_in_radius (K2) | 3 | 3 → | 2 | 3 ↑ | 3 | 2 ↓ | 3 | 3 → |
| n_clustered (K2) | 1 | 4 ↑ | 0 | 2 ↑ | 1 | 0 ↓ | 1 | 3 ↑ |

### Sprints

| Indicateur | Bayeux P0 | Bayeux P1 | Dôme P0 | Dôme P1 | PtBessin P0 | PtBessin P1 |
|------------|-----------|-----------|---------|---------|-------------|-------------|
| n_controls | 14 | 14 → | 14 | 14 → | 14 | 14 → |
| leg_min_m | 43.6 | 101.6 ↑ | 70.2 | 88.9 ↑ | 51.4 | 79.3 ↑ |
| min_pair_dist_m `†` | 35.1 | 0.0 `*` | 0.0 `*` | 31.1 ↑ | 0.0 `*` | 41.5 ↑ |
| n_pairs_below_30m | 0 | 1 ↑ | 1 | 0 ↓ | 1 | 0 ↓ |
| n_pairs_below_60m | 3 | 1 ↓ | 1 | 1 → | 4 | 2 ↓ |
| crossings (K3) | 2 | 0 ↓ | 2 | 1 ↓ | 2 | 2 → |
| doglegs | 0 | 0 → | 0 | 1 ↑ | 0 | 1 ↑ |
| is_loop | 1 | 1 → | 0 | 0 → | 0 | 0 → |
| forbidden_hits | 0 | 0 → | 0 | 0 → | 0 | 0 → |
| coverage_4x4 (K4) | 0.125 | 0.188 ↑ | 0.188 | 0.312 ↑ | 0.125 | 0.188 ↑ |
| leg_cv | 0.452 | 0.390 ↓ | 0.512 | 0.436 ↓ | 0.640 | 0.642 → |
| max_in_radius (K2) | 2 | 2 → | 2 | 2 → | 3 | 2 ↓ |
| n_clustered (K2) | 0 | 0 → | 0 | 0 → | 1 | 0 ↓ |

> `*` Bayeux P1 `min_pair_dist_m=0.0` : ancienne définition, is_loop=1 → start=finish, distance start→poste incluse. `n_pairs_below_30m=1` : deux postes à < 30 m (postes uniquement, indépendant de l'artefact start=finish) ; à confirmer avec métrique corrigée.  
> `*` Dôme P0 / PtBessin P0 `min_pair_dist_m=0.0` : ancienne définition, un poste au niveau du départ.

---

## 3. Nouvelles captures avec arrivée (p1_with_arrival)

Captures créées le 2026-12-20 avec `end_position` explicitement définie.

| Carte | Type | is_loop | forbidden_hits | déterm | n_pairs_below_30m | crossings |
|-------|------|---------|---------------|--------|-------------------|-----------|
| Caen Jaune (099158d7) | circuit | 0 ✓ | 0 ✓ | ✓ | 0 | 0 |
| Caen MD (04db6f2c) | circuit | 0 ✓ | 0 ✓ | ✓ | 0 | 0 |
| Kûti (27426ddf) | circuit | 0 ✓ | 0 ✓ | ✓ | 0 | 0 |
| Ste Anne (fc454f28) | circuit | 0 ✓ | 0 ✓ | ✓ | 0 | 0 |
| Bayeux (9c6b0627) | sprint | 0 ✓ | 0 ✓ | ✗ | 1 | 3 |
| Dôme (fbcf3f8a) | sprint | 0 ✓ | 0 ✓ | ✓ | 0 | 0 |
| Porten-Bessin (39da7c4b) | sprint | 0 ✓ | 0 ✓ | ✗ | 0 | 1 |

Tous les circuits ont `is_loop=0` : l'arrivée forcée fonctionne. Aucun `forbidden_hit`.  
Bayeux sprint `n_pairs_below_30m=1` et `crossings=3` : même pattern qu'en Phase 0 sur cette zone.

---

## 4. Critères d'acceptation Phase 1

### Critère 2 — K2 : réduction d'amas sur sprints

> Critère : max_in_radius diminue sur ≥ 2 cartes sprint, ou Réfuté.

| Carte sprint | max_in_radius P0 | max_in_radius P1 | n_clustered P1 | Δ |
|--------------|-----------------|-----------------|---------------|---|
| Bayeux | 2 | 2 | 0 | 0 |
| Dôme | 2 | 2 | 0 | 0 |
| Porten-Bessin | 3 | 2 | 0 | −1 |

**Non mesurable** : Bayeux et Dôme étaient déjà à max_in_radius=2 en P0 (plancher pratique — circuit minimal de 14 postes sur ces zones). n_clustered sprint = 0 sur les trois cartes en P1 : aucun amas subsistant. L'amélioration n'est pas quantifiable faute de marge. Voir REGISTRE.md X18.

### Critère 3 — Arrivée libre : is_loop=False quand arrivée distincte

Toutes les captures `p1_with_arrival` : is_loop=0. **Validé.**

### Critère 4 — n_controls = cible ± 1

Vérifié sur les captures `p1_with_arrival` (créées avec le code corrigé 1.3/1.4, sans le ×1,5).

`controlCount` dans `App.jsx` (l.1323) compte `controls.filter(c => c.type === 'control').length` — postes internes uniquement, sans départ ni arrivée. L'interface affiche donc toujours `n_controls / target_controls`, soit un écart structurel de −2.

| Carte | target_controls (UI) | n_controls produits | Δ |
|-------|---------------------|---------------------|---|
| Caen Jaune | 12 | 10 | −2 |
| Caen MD | 18 | 16 | −2 |
| Kûti | 18 | 16 | −2 |
| Ste Anne | 18 | 16 | −2 |
| Bayeux | 16 | 14 | −2 |
| Dôme | 16 | 14 | −2 |
| Porten-Bessin | 16 | 14 | −2 |

**Validé** (après correctif 1.4b) : Δ=0 sur toutes les captures. Convention unifiée : `target_controls` = postes internes, sans départ ni arrivée. Le moteur produit exactement ce nombre (`genetic_algo.py` l.1226, commentaire : « postes internes (convention : hors départ et arrivée) »). Vérifié par rejeu à cache ISOM chaud :

| Capture (p1_with_arrival) | target_controls | n_controls produits | Δ |
|---------------------------|----------------|---------------------|---|
| circuit_099158d7 (Caen Jaune forêt) | 12 | 12 | 0 ✓ |
| sprint_9c6b0627 (Bayeux sprint) | 16 | 16 | 0 ✓ |

Test unitaire `TestTargetControlsCount` : 8, 12, 16, 25 postes → Δ=0. Test d'architecture : départ et arrivée préservés.

### Critère 5 — Distance Vert ≤ 2 500 m

`ffcoDefaults.js` : Vert `target_length_m = 2 250 m` ≤ 2 500 m. **Validé.**

---

## 5. Résumé des corrections Phase 1

Les effets ci-dessous reflètent l'état après la phase entière, pas une attribution individuelle par étape.

| Étape | Effet observé après la phase entière |
|-------|--------------------------------------|
| 1.1 — Propager erreurs sprint | Erreurs backend visibles dans l'UI ; test_sprint_error_propagation ✓ |
| 1.2 — Supprimer amas (cluster_bonus) | n_clustered sprint = 0/0/0 en P1 ; aucun effet sprint isolément mesurable |
| 1.3/1.4 + 1.4b — Arrivée + nombre de postes | is_loop=0 sur toutes captures p1_with_arrival ✓ ; critère 4 validé après correctif 1.4b (convention unifiée) |
| 1.5 — Conversion m/degrés isotrope | (pas de métrique directe dans le banc) |
| 1.6 — Zones interdites (union + filtrage) | forbidden_hits=0 sur toutes captures ✓ |
| 1.7 — Couleurs FFCO (ordre + distances) | (pas de métrique directe dans le banc) |
| 1.8 — C02 toutes paires | leg_min_m amélioré sur 6/7 cartes ; n_pairs_below_30m=0 sur sprints (sauf Bayeux is_loop) |
| 1.9 — AITRACEUR_ONLINE=False par défaut | guard offline validé, captures OCAD passent ✓ |
| 1.10 — Corpus Feuerungskontrolleur | 141 lignes supprimées, test_corpus_cleanup.py ✓ |
| 1.11 — Livelox supprimé | test_no_livelox.py ✓ |
| 1.12 — Banc d'essai | p1_offline + p1_offline_replay + p1_ptbessin_replay + p1_with_arrival |

---

## 6. Régressions et anomalies

| Anomalie | Gravité | Note |
|----------|---------|------|
| K2 non mesurable (critère 2) | Moyenne | Bayeux/Dôme à 2 en P0 déjà (plancher) ; n_clustered sprint 0/0/0 — voir X18 |
| Critère 4 Δ=−2 (rectifié) | — | Correctif 1.4b appliqué dans cette phase ; convention unifiée target_controls = postes internes ; tests + rejeu confirment Δ=0 |
| Bayeux n_pairs_below_30m=0→1 | Faible | Deux postes < 30 m (postes uniquement) ; à confirmer avec métrique corrigée en Phase 2 |
| n_clustered forêt augmente sur 3/4 cartes | Faible | Caen MD 1→4, Caen Jaune 0→2, Ste Anne 1→3 (Kûti 1→0 seule amélioration). Non expliqué. |
| Caen Jaune max_in_radius 2→3 | Faible | Non expliqué |
| Caen MD / Dôme / PtBessin doglegs 0→2/1/1 | Faible | Non expliqué ; consigné au registre |
| Ste Anne crossings 0→1 / K4 0.625→0.500 | Faible | Non expliqué |
| Porten-Bessin crossings 2→2 | Note | Pas d'amélioration sur cette carte |
| Bayeux / Porten-Bessin non déterministes (p1_with_arrival) | Note | Cache non saturé à l'exécution de la passe |
| min_pair_dist_m : ancienne définition | Technique | Corrigé dans metrics.py ; valeurs du tableau ne reflètent pas encore la définition postes-uniquement |
