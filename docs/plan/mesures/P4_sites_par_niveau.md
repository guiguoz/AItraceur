# Emplacements admis à chaque couleur (étape 4.4)

Une ligne par carte : `python tools/level_sites_report.py "Nom" carte.json`, depuis `backend/`.
Carte de ville : règles du sprint ; carte de forêt : règles de la moyenne et de la longue distance.
« — » : cette couleur n'existe pas dans ce format. Valeurs livrées, sans les réponses du traceur.

| Carte | Format | Emplacements | vert | bleu | jaune | orange | violet | noir | Refus en vert | Refus en bleu | Temps |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Forêt de Caen | ld | 3792 | 490 | 1428 | 3792 | 3792 | 3792 | 3792 | site_max_obviousness 3225, site_on_line 77 | site_max_obviousness 2363, site_max_dist_to_line_m 1 | 0.4 s |
| Sainte-Anne | ld | 1684 | 216 | 568 | 1684 | 1684 | 1684 | 1684 | site_max_obviousness 1429, site_on_line 38, site_max_dist_to_line_m 1 | site_max_obviousness 1113, site_max_dist_to_line_m 3 | 0.4 s |
| Kûti | ld | 3372 | 129 | 1608 | 3372 | 3372 | 3372 | 3372 | site_max_obviousness 3212, site_on_line 31 | site_max_obviousness 1756, site_max_dist_to_line_m 8 | 6.7 s |
| Port-en-Bessin | sprint | 5828 | — | 3233 | 3233 | 5828 | — | — | — | site_max_similar_nearby 2595 | 19.5 s |
| Bayeux | sprint | 12398 | — | 7873 | 7873 | 12398 | — | — | — | site_max_similar_nearby 4525 | 0.0 s |
| Le Dôme | sprint | 3528 | — | 2114 | 2114 | 3528 | — | — | — | site_max_similar_nearby 1414 | 0.0 s |
