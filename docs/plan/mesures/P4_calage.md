# Revue de calage des niveaux (étape 4.6)

`python tools/calage.py`, depuis `backend/`, imprime les questions et les valeurs en service.
Questions envoyées au traceur le 23 décembre 2026, avec deux captures de la Forêt de Caen (vert et bleu).
**Réponse du traceur, le 23 décembre 2026 : « ok » à toutes les valeurs proposées.** Le message regroupait la forêt puis la ville : son numéro diffère de celui de l'outil.

| Outil | Message | Réglage | Valeur avant la réponse | Proposée | Réponse |
|---|---|---|---|---|---|
| 1 | 1 | Distance du poste à une ligne, bleu | 30 m | 30 m | oui |
| 2 | 2 | Point d'attaque, bleu / jaune | 50 / 150 m | la même | oui |
| 3 | 3 | Ligne d'arrêt, bleu / jaune / orange | 50 / 100 / 150 m | la même | oui |
| 4 | 4 | Changements de direction sans poste, vert | 1 | 1 | oui |
| 5 | 5 | Variante qui ne compte plus, vert | + 50 % | + 50 % | oui |
| 6 | 11 | Angle d'un changement de direction, sprint | 45° | 45° | oui |
| 7 | 6 | Terrains traversés | V1-V2 vert et bleu, V3 jaune et orange, V4 violet, V5 noir | les mêmes | oui |
| 8 | 7 | Allure par rapport au noir | 2,5 / 2,2 / 1,9 / 1,5 / 1,25 / 1 ; sprint 2 / 1,5 / 1,2 | les mêmes ; sprint non présenté | oui en forêt ; sprint à confirmer en phase 5 |
| 9 | 8 | Falaises et ravines suivables en bleu | oui | oui | oui |
| 10 | 9 | Postes violets sans ligne d'arrêt | un tiers | un tiers | oui |
| 11 | 10 | Petit objet collé au chemin, vert et bleu | non | oui, à 5 m au plus | oui |
| 12 | 12 | Éléments semblables à moins de 30 m, sprint bleu et jaune | 2 | 2 | oui |

## Effet mesuré

- Question 1, Forêt de Caen, bleu : 1 404 emplacements admis à 5 m, 1 429 à 50 m. Le réglage compte peu.
- Question 11, valeur livrée de 5 m, emplacements de plus en vert et en bleu : Forêt de Caen 86 et 271, Sainte-Anne 44 et 92,
  Kûti 9 et 63. Surtout des petits arbres et des petites buttes. À 10 m, l'effet serait 3 à 6 fois plus fort.
- Question 12, Le Dôme, limite de 1, 2, 3 ou 5 : 1 618, 2 114, 2 441, 2 846 emplacements admis.
