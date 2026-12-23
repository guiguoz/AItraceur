# Emplacements admis à chaque couleur (étape 4.4)

Une ligne par carte : `python tools/level_sites_report.py "Nom" carte.json`, depuis `backend/`.
Carte de ville : règles du sprint ; carte de forêt : règles de la moyenne et de la longue distance.
« — » : cette couleur n'existe pas dans ce format. Valeurs livrées, avec les réponses du traceur du 23 décembre 2026.

| Carte | Format | Emplacements | vert | bleu | jaune | orange | violet | noir | Refus en vert | Refus en bleu | Temps |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Bayeux | sprint | 12398 | — | 7873 | 7873 | 12398 | — | — | — | site_max_similar_nearby 4525 | 0.0 s |
| Le Dôme | sprint | 3528 | — | 2114 | 2114 | 3528 | — | — | — | site_max_similar_nearby 1414 | 0.0 s |
| Port-en-Bessin | sprint | 5828 | — | 4303 | 4303 | 5828 | — | — | — | site_max_similar_nearby 1525 | 0.0 s |
| Forêt de Caen | ld | 3792 | 576 | 1699 | 3792 | 3792 | 3792 | 3792 | site_max_obviousness 3152, site_on_line 64 | site_max_obviousness 2092, site_max_dist_to_line_m 1 | 0.6 s |
| Sainte-Anne | ld | 1684 | 260 | 660 | 1684 | 1684 | 1684 | 1684 | site_max_obviousness 1388, site_on_line 35, site_max_dist_to_line_m 1 | site_max_obviousness 1021, site_max_dist_to_line_m 3 | 0.4 s |
| Kûti | ld | 3372 | 138 | 1671 | 3372 | 3372 | 3372 | 3372 | site_max_obviousness 3203, site_on_line 31 | site_max_obviousness 1693, site_max_dist_to_line_m 8 | 0.4 s |
