# Phase 6 : moteur « jambes d'abord » contre moteur en service

**Date :** 2026-12-23. Banc : `python -m src.aitraceur.evalbench.run v2`. Sept demandes sur six cartes, trois graines,
deux réglages de tirage. Le moteur en service (« actuel ») a tourné par l'application, cinq graines par demande.
Les deux moteurs ont le même départ, la même arrivée et la même distance demandée.

Les catalogues viennent du passage complet ; l'assemblage a été refait sur ces mêmes catalogues après la correction
des postes alignés et des croisements. Aucun circuit n'est rangé dans le dépôt : cartes et circuits réels n'y entrent pas.

## Les circuits

Valeurs médianes ; « pire » est la plus mauvaise valeur. *Amas* : nombre de postes dans un rayon de 60 m en ville, 150 m en
forêt. *Croisements* : traits qui se coupent. *Couverture* : part des 16 cases de la zone qui ont un poste. *Fin tassée* :
longueur moyenne des trois dernières jambes comparée au reste du circuit ; loin sous 1, la fin est bâclée.

| Circuit | Moteur | Circuits | Postes | Longueur (m) | Amas (K2) | pire | Croisements (K3) | Allers-retours | Couverture (K4) | Fin tassée | pire |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Forêt de Caen jaune | actuel | 5 | 12 | 3440 | 2 | 4 | 0 | 0 | 0,38 | 0,85 | 0,72 |
| Forêt de Caen jaune | nouveau | 9 | 11 | 3203 | 2 | 2 | 0 | 0 | 0,38 | 1,48 | 0,79 |
| Forêt de Caen MD | actuel | 5 | 18 | 6755 | 3 | 3 | 0 | 0 | 0,56 | 0,67 | 0,67 |
| Forêt de Caen MD | nouveau | 9 | 24 | 7784 | 2 | 2 | 0 | 0 | 0,75 | 0,97 | 0,79 |
| Kûti | actuel | 5 | 18 | 7304 | 2 | 2 | 0 | 1 | 0,31 | 0,76 | 0,75 |
| Kûti | nouveau | 9 | 23 | 7929 | 2 | 2 | 0 | 0 | 0,31 | 1,18 | 0,88 |
| Ste Anne II | actuel | 5 | 18 | 7053 | 2 | 4 | 0 | 0 | 0,50 | 1,26 | 0,66 |
| Ste Anne II | nouveau | 9 | 22 | 7325 | 2 | 2 | 0 | 0 | 0,56 | 0,97 | 0,74 |
| Bayeux | actuel | 5 | 16 | 2801 | 2 | 3 | 1 | 0 | 0,25 | 0,55 | 0,55 |
| Bayeux | nouveau | 9 | 15 | 2938 | 1 | 1 | 0 | 0 | 0,19 | 0,96 | 0,80 |
| Dôme | actuel | 5 | 16 | 2953 | 2 | 3 | 0 | 0 | 0,31 | 1,41 | 0,80 |
| Dôme | nouveau | 9 | 15 | 2765 | 2 | 2 | 1 | 0 | 0,25 | 1,16 | 0,64 |
| Port-en-Bessin | actuel | 5 | 15 | 2827 | 3 | 4 | 4 | 1 | 0,19 | 0,66 | 0,55 |
| Port-en-Bessin | nouveau | 9 | 15 | 2783 | 2 | 2 | 0 | 0 | 0,12 | 1,32 | 0,93 |

## Les règles

*K1* : passages comptés dans une zone interdite. *K6* : jambes conformes au niveau. *Refusés* : circuits proposés auxquels
« Vérifier mon circuit » trouve un défaut. *K5* : deux calculs identiques donnent le même résultat.
*Ressemblance* : part de jambes communes entre propositions.

| Circuit | Tirage | K1 | K6 | Refusés | K5 | Ressemblance | Meilleure note | Circuits rendus | Catalogue (s) | Assemblage (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| Forêt de Caen jaune | 0,0 | 0 | 107 / 107 | 0 | True | 0,00 | 0,771 | 9 sur 9 | 83 | 3 |
| Forêt de Caen jaune | 0,3 | 0 | 106 / 106 | 0 | True | 0,00 | 0,769 | 9 sur 9 | 83 | 4 |
| Forêt de Caen MD | 0,0 | 0 | 221 / 221 | 0 | True | 0,00 | 0,909 | 9 sur 9 | 162 | 14 |
| Forêt de Caen MD | 0,3 | 0 | 218 / 218 | 0 | True | 0,01 | 0,906 | 9 sur 9 | 162 | 16 |
| Kûti | 0,0 | 0 | 215 / 215 | 0 | True | 0,01 | 0,877 | 9 sur 9 | 78 | 13 |
| Kûti | 0,3 | 0 | 218 / 218 | 0 | True | 0,01 | 0,874 | 9 sur 9 | 78 | 15 |
| Ste Anne II | 0,0 | 0 | 212 / 212 | 0 | True | 0,01 | 0,930 | 9 sur 9 | 122 | 15 |
| Ste Anne II | 0,3 | 0 | 222 / 222 | 0 | True | 0,01 | 0,932 | 9 sur 9 | 122 | 17 |
| Bayeux | 0,0 | 0 | 154 / 154 | 0 | True | 0,04 | 0,751 | 9 sur 9 | 109 | 4 |
| Bayeux | 0,3 | 0 | 152 / 152 | 0 | True | 0,01 | 0,750 | 9 sur 9 | 109 | 6 |
| Dôme | 0,0 | 0 | 150 / 150 | 0 | True | 0,04 | 0,725 | 9 sur 9 | 62 | 5 |
| Dôme | 0,3 | 0 | 152 / 152 | 0 | True | 0,06 | 0,726 | 9 sur 9 | 62 | 6 |
| Port-en-Bessin | 0,0 | 15 | 146 / 146 | 0 | True | 0,01 | 0,739 | 9 sur 9 | 120 | 5 |
| Port-en-Bessin | 0,3 | 16 | 149 / 149 | 0 | True | 0,02 | 0,746 | 9 sur 9 | 120 | 6 |

## Lecture

- **K1, zones interdites : 0 sauf à Port-en-Bessin (15 passages, 16 avec tirage).** Chaque fois, le poste est sur l'élément
  lui-même (clôture, coin de bâtiment) et le coureur se tient à 1,55 à 2,45 m de l'axe ; le compteur mesure 1,5 m, l'application
  permet plus pour les symboles épais. Tous ces postes sont accessibles. Le critère « K1 = 0 » n'est donc **pas atteint à la
  lettre** : c'est le compteur qui diffère, pas un itinéraire qui traverse.
- **K5 et K6 : atteints partout.** Même résultat à chaque double calcul, toutes les jambes conformes, aucun circuit refusé.
- **K2 : atteint**, jamais plus de deux postes dans le rayon ; le moteur actuel va jusqu'à quatre.
- **K3, croisements : 0,25 par circuit en moyenne contre 0,91.** Une exception : le Dôme, médiane 1 contre 0.
- **K4, couverture : meilleure ou égale en forêt, moins bonne en ville** (Bayeux 0,19 contre 0,25 ; Dôme 0,25 contre 0,31 ;
  Port-en-Bessin 0,12 contre 0,19). Le critère « K4 meilleur » n'est **pas atteint en ville**. Les cases y sont comptées sur
  toute la carte ; la cause (jambes plus courtes, règles sur les longues jambes) n'a pas été mesurée séparément.
- **Fin du circuit : pas de fin bâclée en médiane** (0,96 à 1,48 selon la demande) ; pire cas 0,64 au Dôme. Le moteur actuel est à 0,55 à
  Bayeux, 0,66 à Port-en-Bessin et 0,67 à la Forêt de Caen.
- **Forêt : plus de postes** (22 à 24 contre 18 sur trois demandes en noir) et une longueur dans la fourchette demandée.
- **K9** (mesuré sur la machine de calcul, pas sur le PC du traceur) : catalogue de 62 à 177 s, sous 3 min ; assemblage de 3 à 18 s,
  sous 20 s. La marge est faible en forêt de moyenne distance ; un passage antérieur a donné 203 s sur la Forêt de Caen, machine chargée.
- **Alignement** : 0 à 1 % des postes ont moins de 20° de changement de direction (5 à 11 % en ville avant correction).

## Expérience 6.9 : tirage au sort ou non

Critère écrit avant : prendre un tirage de 0,3 si la ressemblance baisse d'au moins 0,1 sans perdre plus de 0,02 sur la
meilleure note. La ressemblance est déjà de 0,015 sans tirage (0,017 avec) : elle ne peut pas baisser de 0,1. La note ne
bouge pas (0,815 dans les deux cas). **Décision : pas de tirage (0).**

## Limites

- Trois graines et sept demandes, au lieu des cinq graines et deux demandes par carte du plan.
- Le relief n'est pas compté ici : ni montées, ni tour des collines (`P6_relief.md`).
- Ces mesures ne disent pas si un circuit est bon : c'est la porte K7, jugée par le traceur à l'aveugle.
