# Terrain et emplacements des cartes d'essai (étape 3.10)

Une ligne par carte : `python tools/terrain_report.py "Nom" carte.json`, depuis `backend/`.
Le temps comprend la grille, les zones et les emplacements, sans la lecture du paquet.

| Carte | Résolution | Grille | Temps de construction | Composantes | Sites valables | Refusés (par motif) | Passages étroits |
|---|---|---|---|---|---|---|---|
| Dôme | 0.50 m | 3984 × 5183 | 3.9 s | 102 | 3528 | interdit 5674, inaccessible 125, bord_de_carte 39 | 1 |
| Bayeux | 0.50 m | 5220 × 5854 | 11.8 s | 266 | 12398 | interdit 18648, inaccessible 413, hors_zone 58, multi_niveaux 44, bord_de_carte 8 | 4 |
| Forêt de Caen | 2.00 m | 1023 × 1054 | 2.5 s | 4 | 3792 | bord_de_carte 44, interdit 40 | 0 |
| Kûti | 3.00 m | 1405 × 1222 | 1.7 s | 4 | 3372 | interdit 62, bord_de_carte 32 | 0 |
| Ste Anne II | 2.00 m | 1230 × 960 | 0.9 s | 6 | 1684 | bord_de_carte 70, inaccessible 21, interdit 14 | 0 |
| Port-en-Bessin | 0.50 m | 8645 × 13631 | 19.9 s | 318 | 5828 | interdit 9027, inaccessible 470, bord_de_carte 23, multi_niveaux 2 | 25 |
