# Temps du vainqueur par catégorie

Demande du traceur (23 décembre 2026) : raisonner en temps de course, avec un coefficient par
catégorie tiré de courses réelles, à la place du coefficient par couleur du plan.

- **Coefficient** : temps du vainqueur de la catégorie, comparé à celui de H21, à distance et
  dénivelé égaux (100 m de montée comptés comme 1 km). Le niveau propre à chaque course (terrain,
  météo) est estimé en même temps.
- **Données** : 11 courses françaises de 2017 à 2026, pages et PDF publics, sans nom de coureur. En
  sprint, le dénivelé manque pour Orléans et Vert-Saint-Denis.
- **Contrôle en forêt** : une course retirée et prédite avec les autres, erreur médiane 8 %, 8 temps
  sur 10 à moins de 15 %. Longue distance de Saint-Sever 2026, non utilisée dans le calcul : 6 %.
- **Limites** : distances publiées, en principe en ligne droite ; chiffres lus par un outil, sans
  relecture ligne par ligne. D/H10 n'ont aucune donnée : l'application prend H21 par défaut.
- L'application signale les catégories qui reposent sur une ou deux courses, et celles dont la
  fiabilité est faible.

## Forêt

| Catégorie | Coefficient | Courses | Fiabilité |
|---|---|---|---|
| H12 | 1,21 | 6 | faible |
| D12 | 1,62 | 5 | faible |
| H14 | 1,2 | 7 | moyenne |
| D14 | 1,38 | 6 | moyenne |
| H16 | 1,12 | 7 | moyenne |
| D16 | 1,38 | 6 | bonne |
| H18 | 1,13 | 7 | moyenne |
| D18 | 1,39 | 6 | bonne |
| H20 | 1,08 | 7 | moyenne |
| D20 | 1,36 | 6 | bonne |
| H21 | 1 | 7 | référence |
| D21 | 1,32 | 6 | bonne |
| H35 | 1,12 | 6 | moyenne |
| D35 | 1,47 | 5 | moyenne |
| H40 | 1,19 | 5 | bonne |
| D40 | 1,51 | 5 | faible |
| H45 | 1,17 | 5 | moyenne |
| D45 | 1,44 | 5 | faible |
| H50 | 1,24 | 6 | moyenne |
| D50 | 1,78 | 5 | moyenne |
| H55 | 1,26 | 6 | bonne |
| D55 | 1,79 | 5 | moyenne |
| H60 | 1,47 | 6 | moyenne |
| D60 | 1,98 | 6 | moyenne |
| H65 | 1,58 | 6 | moyenne |
| D65 | 2,07 | 6 | bonne |
| H70 | 1,8 | 4 | bonne |
| D70 | 2,44 | 4 | moyenne |
| H75 | 2,16 | 4 | moyenne |
| D75 | 2,79 | 3 | faible |
| H80 | 3,01 | 4 | faible |
| D80 | 5,19 | 1 | faible |

## Sprint

| Catégorie | Coefficient | Courses | Fiabilité |
|---|---|---|---|
| H14 | 1,09 | 3 | moyenne |
| D14 | 1,31 | 3 | moyenne |
| H16 | 1,02 | 3 | moyenne |
| D16 | 1,2 | 3 | moyenne |
| H18 | 1,06 | 4 | bonne |
| H20 | 1,06 | 4 | bonne |
| D18 | 1,32 | 4 | bonne |
| D20 | 1,32 | 4 | bonne |
| H21 | 1 | 4 | référence |
| H35 | 1 | 4 | référence |
| D21 | 1,17 | 4 | bonne |
| D35 | 1,17 | 4 | bonne |
| H40 | 1,09 | 2 | moyenne |
| H45 | 1,09 | 2 | moyenne |
| D40 | 1,39 | 2 | moyenne |
| D45 | 1,39 | 2 | moyenne |
| H50 | 1,19 | 2 | moyenne |
| H55 | 1,19 | 2 | moyenne |
| D50 | 1,42 | 2 | moyenne |
| D55 | 1,42 | 2 | moyenne |
| H60 | 1,38 | 1 | faible |
| H65 | 1,38 | 1 | faible |
| D60 | 1,48 | 1 | faible |
| D65 | 1,48 | 1 | faible |
| H70 | 1,52 | 1 | faible |
| H75 | 1,52 | 1 | faible |
| D70 | 2,03 | 1 | faible |
| D75 | 2,03 | 1 | faible |
