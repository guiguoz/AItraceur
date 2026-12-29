# Phase 6 : moteur « jambes d'abord » contre moteur en service

**Date :** 2026-12-23. Banc : `python -m src.aitraceur.evalbench.run v2`. Sept demandes sur six cartes, trois graines. Le moteur en service (« actuel ») a tourné par l'application, cinq graines par demande.
Les deux moteurs ont le même départ, la même arrivée et la même distance demandée.

**Deuxième version**, après les remarques de deux traceurs (angles, postes collés, retours, couloir d'arrivée) et la
correction des aplats blancs, qui a fait recalculer Kûti pour les deux moteurs. Sans tirage au sort. Les chiffres de la
première version sont dans l'historique de ce fichier.
Aucun circuit n'est rangé dans le dépôt : cartes et circuits réels n'y entrent pas.

## Les circuits

Valeurs médianes ; « pire » est la plus mauvaise valeur. *Amas* : nombre de postes dans un rayon de 60 m en ville, 150 m en
forêt. *Croisements* : traits qui se coupent. *Couverture* : part des 16 cases de la zone qui ont un poste. *Fin tassée* :
longueur moyenne des trois dernières jambes comparée au reste du circuit ; loin sous 1, la fin est bâclée.

| Circuit | Moteur | Circuits | Postes | Longueur (m) | Amas (K2) | pire | Croisements (K3) | Allers-retours | Couverture (K4) | Fin tassée | pire |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Forêt de Caen jaune | actuel | 5 | 12 | 3440 | 2 | 4 | 0 | 0 | 0,38 | 0,85 | 0,72 |
| Forêt de Caen jaune | nouveau | 9 | 10 | 3198 | 2 | 2 | 0 | 0 | 0,31 | 0,88 | 0,56 |
| Forêt de Caen MD | actuel | 5 | 18 | 6755 | 3 | 3 | 0 | 0 | 0,56 | 0,67 | 0,67 |
| Forêt de Caen MD | nouveau | 9 | 24 | 7703 | 2 | 2 | 0 | 0 | 0,75 | 1,12 | 0,94 |
| Kûti | actuel | 5 | 18 | 8471 | 1 | 2 | 0 | 0 | 0,25 | 1,70 | 0,87 |
| Kûti | nouveau | 9 | 24 | 7943 | 2 | 2 | 0 | 0 | 0,31 | 1,11 | 0,99 |
| Ste Anne II | actuel | 5 | 18 | 7053 | 2 | 4 | 0 | 0 | 0,50 | 1,26 | 0,66 |
| Ste Anne II | nouveau | 9 | 23 | 7229 | 2 | 2 | 1 | 0 | 0,56 | 1,02 | 0,76 |
| Bayeux | actuel | 5 | 16 | 2801 | 2 | 3 | 1 | 0 | 0,25 | 0,55 | 0,55 |
| Bayeux | nouveau | 9 | 16 | 2946 | 1 | 1 | 0 | 0 | 0,19 | 1,09 | 0,89 |
| Dôme | actuel | 5 | 16 | 2953 | 2 | 3 | 0 | 0 | 0,31 | 1,41 | 0,80 |
| Dôme | nouveau | 9 | 15 | 2802 | 2 | 2 | 1 | 0 | 0,25 | 1,10 | 0,99 |
| Port-en-Bessin | actuel | 5 | 15 | 2827 | 3 | 4 | 4 | 1 | 0,19 | 0,66 | 0,55 |
| Port-en-Bessin | nouveau | 9 | 15 | 2733 | 2 | 2 | 1 | 0 | 0,12 | 1,15 | 0,96 |

## Les règles

*K1* : passages comptés dans une zone interdite. *K6* : jambes conformes au niveau. *Refusés* : circuits proposés auxquels
« Vérifier mon circuit » trouve un défaut. *Ressemblance* : part de jambes communes entre propositions.

| Circuit | K1 | K6 | Refusés | Ressemblance | Meilleure note | Circuits rendus | Catalogue (s) | Assemblage (s) |
|---|---|---|---|---|---|---|---|---|
| Forêt de Caen jaune | 0 | 101 / 101 | 0 | 0,01 | 0,756 | 9 sur 9 | 97 | 2 |
| Forêt de Caen MD | 0 | 215 / 215 | 0 | 0,01 | 0,890 | 9 sur 9 | 180 | 15 |
| Kûti | 0 | 221 / 221 | 0 | 0,01 | 0,876 | 9 sur 9 | 82 | 12 |
| Ste Anne II | 0 | 212 / 212 | 0 | 0,00 | 0,902 | 9 sur 9 | 146 | 14 |
| Bayeux | 0 | 155 / 155 | 0 | 0,04 | 0,751 | 9 sur 9 | 132 | 5 |
| Dôme | 0 | 148 / 148 | 0 | 0,04 | 0,725 | 9 sur 9 | 70 | 6 |
| Port-en-Bessin | 11 | 149 / 149 | 0 | 0,02 | 0,746 | 9 sur 9 | 141 | 6 |

## Lecture

- **K1, zones interdites : 0 sauf à Port-en-Bessin (11 passages).** Même cause qu'à la première version : le poste est sur
  l'élément lui-même et le compteur mesure 1,5 m, moins que l'application pour les symboles épais. Le critère « K1 = 0 »
  n'est donc **pas atteint à la lettre**.
- **K6 : atteint partout**, aucun circuit refusé. **K5 (deux calculs identiques)** : vérifié sur Kûti et le Dôme avec cette version (une graine), et sur les sept
  demandes avec la version précédente.
- **K2 : atteint**, jamais plus de deux postes dans le rayon ; le moteur actuel va jusqu'à quatre.
- **K3, croisements : 0,38 par circuit en moyenne contre 0,91.** C'était 0,25 avant les corrections : les nouvelles règles
  (angles, jambes courtes, retours) laissent moins de choix. Médiane 1 à Sainte-Anne et au Dôme, contre 0 pour l'actuel.
- **K4, couverture : le critère « meilleur » n'est pas atteint partout.** Mieux à Kûti, à Sainte-Anne et à la Forêt de Caen
  en moyenne distance ; moins bien en ville (Bayeux, Dôme, Port-en-Bessin) et sur le jaune de la Forêt de Caen (0,31 contre 0,38).
- **Fin du circuit : pas de fin bâclée en médiane** (0,88 à 1,15) ; pire cas 0,56, sur le jaune de la Forêt de Caen.
- **Jambes de moins de 150 m en forêt : deux au plus** par circuit. Angle le plus fermé : 45°.
- **K9** (machine de calcul, pas le PC du traceur) : catalogue de 70 à 181 s, assemblage de 2 à 17 s. **La Forêt de Caen en
  moyenne distance dépasse 3 min d'une seconde** sur deux graines ; à mesurer sur le PC du traceur.
- **Alignement** : 0 à 1,5 % des postes ont moins de 20° de changement de direction.

## Vitesse après le calcul compilé (24 décembre 2026)

Mêmes demandes, trois graines (quatre à Bayeux), même machine à quatre cœurs, relief non compté. Médianes, en secondes. Les
tableaux ci-dessus gardent la version du 23 décembre : les circuits seront mesurés de nouveau quand le traceur les aura critiqués.

| Circuit | Catalogue, avant | Catalogue, après | Le plus long | Assemblage, avant | Assemblage, après |
|---|---|---|---|---|---|
| Forêt de Caen jaune | 97 | 57 | 57 | 2 | 3 |
| Forêt de Caen MD | 180 | 79 | 84 | 15 | 15 |
| Kûti | 82 | 49 | 51 | 12 | 18 |
| Ste Anne II | 146 | 60 | 63 | 14 | 18 |
| Bayeux | 132 | 78 | 114 | 5 | 9 |
| Dôme | 70 | 36 | 41 | 6 | 9 |
| Port-en-Bessin | 141 | 89 | 89 | 6 | 9 |

K9 (3 minutes et 20 secondes) tient partout sur cette machine. D'autres calculs ont tourné en même temps par moments : ces
durées sont plutôt trop longues que trop courtes. L'assemblage est plus lent qu'avant, avec les règles ajoutées le 24 décembre.

## Expérience 6.9 : tirage au sort ou non

Faite sur la première version, non refaite. Critère écrit avant : prendre un tirage de 0,3 si la ressemblance baisse d'au moins 0,1 sans perdre plus de 0,02 sur la
meilleure note. La ressemblance est déjà de 0,015 sans tirage (0,017 avec) : elle ne peut pas baisser de 0,1. La note ne
bouge pas (0,815 dans les deux cas). **Décision : pas de tirage (0).**

## Limites

- Trois graines et sept demandes, au lieu des cinq graines et deux demandes par carte du plan.
- Le relief n'est pas compté ici : ni montées, ni tour des collines (`P6_relief.md`).
- Ces mesures ne disent pas si un circuit est bon : c'est la porte K7, jugée par le traceur à l'aveugle.
