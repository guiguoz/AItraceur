# Mesures P3 — le moteur v1 nourri par le terrain et les sites (étape 3.10)

Date : 2026-12-23

## Comment

- Mêmes sept circuits demandés, mêmes graines 0 à 4, même machine que `P2_apres.md`, hors ligne :
  35 rejoues, 0 erreur. Seul ce qui décrit la carte change.
- « Avant » : entrées de la phase 2 (après confirmation des symboles pour Bayeux et Kûti).
  « Après » : zones, sites et projection des postes de la phase 3.
- L'échelle de la carte est ajoutée aux captures de Port-en-Bessin (1:5 000) et de Kûti (1:15 000).
  Pour les autres, elle est celle de référence du moteur v1 : la donner ne change rien.
- Avant et après sont comptés contre le **même** terrain, celui de la phase 3.
- Un point est inatteignable (K1) s'il est sur un terrain coupé du reste, ou si le terrain principal
  ne passe pas tout près (1,5 m en ville, 4 à 6 m en forêt selon la finesse de la grille). Départ et arrivée compris. Le
  terrain est recalculé depuis la carte, sans utiliser la liste des sites.

Pour refaire la mesure, avec les paquets de carte nommés comme les captures :

```
python tools/v1_inputs.py carte.json entrees.json
node ../frontend/scripts/refreshCapture.mjs capture.json entrees.json captures_p3/capture.json
python -m src.aitraceur.evalbench.run v1 --captures captures_p3 --packages cartes --seeds 0 1 2 3 4 --out ../runs/p3
```

Les 35 rejoues ont été lancées une par une, trois à la fois, avec les mêmes fonctions de rejeu et de
mesure ; la commande ci-dessus a été vérifiée sur une capture.

## Postes au mauvais endroit (graines 0 à 4)

| Carte | Inatteignables avant | après | En zone interdite après | Dans un bâtiment après | Postes demandés | obtenus |
|---|---|---|---|---|---|---|
| Bayeux | 0 2 2 2 2 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 16 | 16 14 16 16 16 |
| Dôme | 0 0 7 7 0 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 16 | 15 16 15 16 16 |
| Port-en-Bessin | 1 2 2 2 6 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 16 | 15 15 13 16 15 |
| Forêt de Caen MD | 1 3 4 4 4 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 18 | 18 18 18 18 18 |
| Forêt de Caen Jaune | 1 1 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 12 | 12 12 12 12 12 |
| Kûti | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 18 | 18 18 18 18 17 |
| Ste Anne II | 3 3 3 10 10 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 18 | 18 18 18 18 18 |

**K1 = 0 sur les 35 rejoues** : le critère 2 est tenu.

## Qualité des circuits (médianes sur cinq graines)

| Carte | Longueur demandée | avant | après | Régularité des jambes avant | après | Paires < 30 m avant | après | Croisements avant | après | Allers-retours avant | après | Couverture avant | après |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Bayeux | 2800 m | 3301 | 2801 | 0.53 | 0.30 | 1 | 0 | 0 | 1 | 0 | 0 | 0.19 | 0.25 |
| Dôme | 2800 m | 3178 | 2953 | 0.48 | 0.45 | 1 | 0 | 0 | 0 | 1 | 0 | 0.25 | 0.31 |
| Port-en-Bessin | 2800 m | 3174 | 2827 | 0.25 | 0.30 | 0 | 2 | 0 | 4 | 0 | 1 | 0.25 | 0.19 |
| Forêt de Caen MD | 7300 m | 7834 | 6755 | 0.27 | 0.42 | 0 | 0 | 0 | 0 | 0 | 0 | 0.75 | 0.56 |
| Forêt de Caen Jaune | 3000 m | 3412 | 3440 | 0.32 | 0.35 | 0 | 0 | 0 | 0 | 0 | 0 | 0.25 | 0.38 |
| Kûti | 7300 m | 7812 | 7304 | 0.47 | 0.49 | 0 | 0 | 0 | 0 | 1 | 1 | 0.38 | 0.31 |
| Ste Anne II | 7300 m | 6561 | 7053 | 0.50 | 0.42 | 0 | 0 | 0 | 0 | 1 | 0 | 0.62 | 0.50 |

- Longueurs plus proches de la demande sur cinq circuits (Bayeux, Dôme, Port-en-Bessin, Kûti,
  Ste Anne II), et inchangée en Forêt de Caen Jaune. En Forêt de Caen MD, l'écart passe de 7 % en
  trop à 7 % en moins, avec des jambes moins régulières.
- **Port-en-Bessin est moins bon** : quatre croisements et deux paires de postes à moins de 30 m
  (permises en sprint à partir de 15 m), et il manque un à trois postes sur quatre graines.
- Il manque aussi un poste sur quelques graines du Dôme et de Kûti, et deux sur une graine de
  Bayeux. Le moteur v1 avait posé ces postes loin de tout élément, ou au même endroit qu'un autre
  (E49) : ils sont retirés, pas inventés ailleurs. La réponse le dit (`n_removed`).

## Première mesure, avant correction

La première série avait K1 = 0 mais perdait beaucoup de postes : 9 sur 18 à Ste Anne II, 12 sur 16 au
Dôme (médianes). Le moteur v1 cherchait jusque dans la marge blanche de la carte (E69). Le pont lui
interdit maintenant ce qui entoure le terrain dessiné.
