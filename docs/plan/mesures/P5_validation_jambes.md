# Jambes annotées par le traceur : ce que mesure le moteur (étape 5.6)

`python tools/validate_leg_facts.py mesurer <annotations> <paquet.json>` pour chaque carte, puis `rapport`.
214 jambes annotées, 3 écartées (un bout est hors du terrain dessiné, ou pas d'itinéraire). Forêt : 115 « suivi », 51 « attaque ». Ville (Caen, Folie-Couvrechef) : 45.

## Forêt : « suivi » ou « attaque » ?

Aire sous la courbe ROC de la part courue le long d'une ligne, et intervalle à 95 %.
0,5 = hasard, 1 = sans erreur ; seuil 0,75.

| Lignes comptées | Itinéraire le plus rapide | Meilleur des itinéraires qui se valent |
|---|---|---|
| nettes (L1) | 0.74 (0.67 à 0.81) | 0.74 (0.66 à 0.81) |
| nettes et moins nettes (L1, L2) | 0.76 (0.67 à 0.84) | 0.78 (0.70 à 0.85) |
| toutes (L1 à L3) | 0.67 (0.58 à 0.75) | 0.68 (0.60 à 0.76) |

Par carte, lignes L1 et L2, meilleur des itinéraires qui se valent :

| Carte | suivi | attaque | Aire |
|---|---|---|---|
| airelles | 14 | 9 | 0.71 |
| cerisy | 22 | 7 | 0.62 |
| grochot | 18 | 7 | 0.92 |
| llose | 17 | 16 | 0.90 |
| montmirel | 27 | 7 | 0.74 |
| steanne | 17 | 5 | 0.72 |

Dernier passage sans ligne avant le poste, plus de 50 m (seuil : 70 % des « attaque ») :

| Lignes comptées | « attaque » | « suivi » |
|---|---|---|
| nettes (L1) | 90% | 77% |
| nettes et moins nettes (L1, L2) | 71% | 60% |
| toutes (L1 à L3) | 31% | 43% |

## Ville : combien de choix ?

Corrélation de rang entre le nombre dit par le traceur et `n_choices` : **0.51** (seuil 0,5).

| Le traceur dit | 1 trouvé | 2 trouvés | 3 ou plus |
|---|---|---|---|
| évident | 14 | 3 | 2 |
| deux variantes | 4 | 1 | 3 |
| plusieurs | 4 | 3 | 11 |

Importance du choix selon le traceur et faible écart de temps : 0.43 sur 34 jambes (sans seuil).
