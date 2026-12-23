# L'échelle change-t-elle les temps de course ? (demande du traceur, 23 décembre 2026)

**Non : 100 m réels sur un chemin prennent 21,8 s sur les douze cartes, du 1:4 000 au 1:15 000.**

Deux contrôles, sur chaque carte :

1. Dans le fichier OCAD, distance sur le papier et distance au sol entre deux points éloignés : leur rapport est
   l'échelle écrite dans le fichier.
2. Dans le moteur, un tronçon droit d'environ 58 m : temps calculé, divisé par la distance géodésique (WGS84)
   entre ses deux bouts. Allure de référence, sans facteur de niveau.

| Carte | Échelle | Rapport papier / sol | Cellule | 100 m de chemin | 100 m de forêt ou d'herbe facile |
|---|---|---|---|---|---|
| Bayeux | 1:4 000 | 4 000 | 0,5 m | 21,8 s | 26,7 s |
| Dôme | 1:4 000 | 4 000 | 0,5 m | 21,8 s | 26,7 s |
| Caen, Folie-Couvrechef | 1:4 000 | 4 000 | 0,5 m | 21,8 s | 26,7 s |
| Port-en-Bessin | 1:5 000 | 5 000 | 0,5 m | 21,8 s | 26,7 s |
| Forêt de Caen | 1:10 000 | 10 000 | 2 m | 21,8 s | 26,7 s |
| Route de Ste Anne | 1:10 000 | 10 000 | 2 m | 21,8 s | 26,7 s |
| Cerisy | 1:10 000 | 10 000 | 2 m | 21,8 s | 26,7 s |
| Montmirel | 1:10 000 | 10 000 | 2 m | 21,8 s | 27,8 s (une petite ligne lente franchie) |
| Airelles | 1:10 000 | 10 000 | 2 m | 21,9 s | 26,7 s |
| La Llose | 1:10 000 | 10 000 | 2 m | 21,9 s | 26,7 s |
| Grand-Crohot | 1:15 000 | 15 000 | 3 m | 21,8 s | 26,7 s |
| Küti | 1:15 000 | 15 000 | 3 m | 21,8 s | 26,7 s |

Airelles et La Llose : 0,1 % d'écart, dû à la projection Lambert-93, pas à l'échelle.

L'échelle agit seulement sur la finesse du calcul (taille des cellules) et sur la largeur au sol d'un trait.
Test : `test_time_does_not_depend_on_the_scale_of_the_map` (4 échelles, même terrain).

Limite : l'application croit l'échelle écrite dans le fichier. Si elle y est fausse, toutes les distances le sont.
