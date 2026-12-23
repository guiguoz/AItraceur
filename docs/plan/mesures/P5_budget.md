# Durées de l'analyse des jambes (étape 5.8, K9)

`python tools/bench_routes.py <paquet.json>` sur la machine de mesure (4 cœurs, deux bancs à la fois) : 5 champs et
20 jambes tirées au hasard par carte. **À refaire sur le PC du traceur.** Médiane, puis valeur dépassée une fois sur dix.

| Carte | Emplacements | Carte prête | Un champ | Jambe à froid | Jambe, champs en mémoire | Un champ par emplacement |
|---|---|---|---|---|---|---|
| Grand-Crohot | 1 658 | 1,3 s | 0,13 s | 0,23 s (0,28) | 0,05 s (0,09) | 4 min |
| Ste Anne | 1 684 | 1,4 s | 0,19 s | 0,42 s (0,66) | 0,10 s (0,27) | 5 min |
| Montmirel | 1 905 | 1,6 s | 0,24 s | 0,49 s (0,61) | 0,06 s (0,09) | 8 min |
| Airelles | 2 535 | 2,2 s | 0,23 s | 0,47 s (0,75) | 0,10 s (0,14) | 10 min |
| Cerisy | 3 324 | 2,0 s | 0,28 s | 0,51 s (0,66) | 0,10 s (0,16) | 15 min |
| Forêt de Caen | 3 792 | 2,7 s | 0,31 s | 0,52 s (0,83) | 0,13 s (0,25) | 19 min |
| La Llose | 8 304 | 7,9 s | 0,58 s | 0,78 s (1,29) | 0,11 s (0,19) | 81 min |
| Dôme (ville) | 3 528 | 4,3 s | 0,91 s | 1,68 s (4,83) | 0,35 s (1,29) | 54 min |
| Folie-Couvrechef (ville) | 5 201 | 2,2 s | 0,74 s | 1,18 s (1,90) | 0,26 s (0,47) | 64 min |
| Bayeux (ville) | 12 398 | 14,0 s | 0,77 s | 2,58 s (4,01) | 0,43 s (1,09) | 159 min |

| Objectif du plan | Résultat |
|---|---|
| Jambe à froid ≤ 3 s | Tenu en médiane partout ; dépassé pour les longues jambes au Dôme et à Bayeux |
| Jambe avec les champs en mémoire ≤ 0,3 s | Tenu en forêt et à Folie-Couvrechef ; 0,35 s au Dôme, 0,43 s à Bayeux |
| Préparer tous les emplacements ≤ 3 min | **Non tenu**, même en divisant par trois cœurs, sauf à Grand-Crohot et Ste Anne |

**Décision proposée :** ne pas calculer un champ pour chaque emplacement. L'inspecteur n'en a pas besoin : la carte est
prête en 1 à 14 s et les champs se calculent à la demande. La phase 6 devra d'abord trier les emplacements (niveau,
espacement) et ne calculer que les champs des emplacements retenus, en parallèle. La largeur des cellules n'est pas touchée.
