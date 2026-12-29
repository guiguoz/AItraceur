# Relief : couverture, justesse, effet

23 décembre 2026. Dalles de l'IGN (`data.geopf.fr`, WMS-Raster), Lambert-93, un point tous les 2 m.
Couche `IGNF_LIDAR-HD_MNT_ELEVATION.ELEVATIONGRIDCOVERAGE.LAMB93`, complétée au besoin par
`ELEVATION.ELEVATIONGRIDCOVERAGE.HIGHRES` (RGE ALTI).

## Couverture et place des cartes

L'altitude doit être constante le long d'une courbe de niveau de la carte. « Écart » : écart-type le
long d'une courbe, médiane des courbes. « Rapport » : cet écart, divisé par celui de la carte décalée
de 100 m.

| Carte | Couverte par le LiDAR HD | Écart | Rapport |
|---|---|---|---|
| Montmirel | 100 % | 0,1 m | 0,05 |
| Port-en-Bessin | 88 % (le reste est en mer) | 0,5 m | 0,16 |
| Grand-Crohot | 100 % | 0,4 m | 0,21 |
| La Llose | 100 % | 2,2 m | 0,22 |
| Sainte-Anne | 100 % | 1,2 m | 0,25 |
| Forêt de Caen | 100 % | 0,8 m | 0,38 |
| Cerisy | 100 % | 0,7 m | 0,42 |
| Dôme | 100 % | 0,5 m | 0,53 |
| Couvrechef | 100 % | 0,6 m | 0,53 |
| Bayeux | 100 % | 0,8 m | 0,60 |
| **Airelles** | 100 % | **12,9 m** | **1,16** |

Airelles n'est pas à sa place : aucun décalage jusqu'à 2,4 km, avec ou sans rotation, ne fait
coïncider ses courbes avec le terrain. L'application écarte le relief au-delà de 0,8 et le dit.
Küti (Estonie) est hors de la zone de l'IGN.

## Effet sur les jambes

25 jambes de 200 à 700 m tirées au hasard par carte :

| Carte | Montée médiane | Maximum | Part du temps | Autre itinéraire en tête, montées comptées |
|---|---|---|---|---|
| Montmirel | 7 m | 45 m | 12 % | 1 sur 25 |
| Forêt de Caen | 6 m | 29 m | 11 % | 2 sur 25 |

## Comparaison avec une montre

Quatre courses du traceur (deux dans le Pilat, un sprint plat en ville, une longue distance), enregistrées par une Suunto 5 Peak. Les traces ne sont pas dans
le dépôt.

| Course | Longueur | Montre | IGN le long de la trace | IGN, avec le retard de la montre |
|---|---|---|---|---|
| Bessat | 7,9 km | 169 m | 257 m | 180 m (retard de 54 s) |
| Saint-Genest | 6,6 km | 160 m | 310 m | 180 m (retard de 80 s) |
| Sprint | 3,5 km | 20 m | 49 m | 20 m (retard de 33 s) |
| Longue distance | 11,9 km | 171 m | 426 m | 197 m (retard de 90 s) |

La dernière colonne applique au relief un retard du premier ordre, réglé pour coller au mieux au profil
de la montre ; dans le Pilat, l'écart-type entre les deux profils passe alors de 8,7 à 3,7 m et de 11,7
à 6,0 m. La montre lisse donc les montées courtes et ne peut pas servir de référence.

L'erreur du GPS n'explique pas l'écart : avec 3 à 5 m d'erreur ajoutés à la trace, la montée de l'IGN
change de 3 % au plus (mesuré sur les trois premières courses). Au sprint, le profil de la montre, compté comme celui de l'IGN (bosses d'un mètre
et plus), donne 48 m : le relief n'invente pas de montées.

### Circuit H45 du championnat de France de longue distance 2026 (Claudon)

L'organisateur annonce 8,89 km et 290 m de montée. Les 17 postes, lus sur des captures d'écran du
traceur, ont été calés sur sa trace GPS (échelle, rotation, position) : ils tombent à 24 m au plus de
la trace, et le circuit mesure 8,81 km sous le trait.

| De poste en poste | Longueur | Montée IGN |
|---|---|---|
| Tout droit | 8,8 km | 379 m |
| Itinéraire logique : distance + 10 × montée la plus petite, sans la végétation | 9,2 km | **279 m** (−4 %) |
| Trace du coureur | 11,8 km | 426 m |

Avec d'autres réglages (lissage de 20 à 60 m, bosses de 1 à 5 m), l'itinéraire logique donne 248 à
282 m, soit −3 à −14 %. La porte des 15 % est passée sur ce circuit ; elle en demande trois.

Autre recoupement, sans montre : des trajets de 900 m tirés au hasard, montées et descentes comptées par
l'IGN, contre les courbes de niveau franchies sur la carte (5 m chacune).

| Carte | Trajets | IGN ÷ courbes | Corrélation |
|---|---|---|---|
| Montmirel | 55 | 1,14 | 0,91 |
| Forêt de Caen | 54 | 0,91 | 0,92 |

Ce recoupement n'est pas tout à fait indépendant : ces courbes ont pu être tirées d'un relevé de l'IGN.
Aucun réglage n'a été changé.

## Limites

- Les itinéraires sont cherchés à plat, puis classés montées comprises : un détour qui évite une
  colline n'est vu que s'il est déjà parmi les itinéraires trouvés.
- La porte « dénivelé » de la phase 10 (écart de moins de 15 % sur trois circuits connus) est passée
  à Claudon et sur trois des six circuits de Grimbosq (voir plus bas), pas sur le violet long : elle reste ouverte.
- Dans une ville plate, les petites bosses pèsent lourd : 49 m de montée ajoutent 14 % au temps du sprint
  ci-dessus (34 m si l'on ne compte que les bosses de 3 m et plus). À revoir avec de vrais temps (V36).
- Une descente ne fait ni gagner ni perdre de temps.
- Une dalle demandée au pas de 2 m diffère de la moyenne des points à 50 cm de 3 cm en médiane, 80 cm
  au 99e centile (talus).
- 85 dalles en 57 s avec quatre téléchargements à la fois ; 1 Mo par km².

## Une vraie course : moyenne distance de Grimbosq, 2 mai 2026

Carte et circuits du traceur, temps par interposte publiés, sans nom de coureur. Itinéraires, montées et temps calculés
par un autre fil du projet avec le code de cette branche (commit `fe7c9b6`) ; corrélations refaites ici depuis son
tableau. Temps réel d'un interposte : médiane des premiers (cinq en violet, deux en orange, trois en jaune).

| Circuit | Interpostes | Corrélation à plat | avec les montées | Erreur moyenne à plat | avec les montées | Montée calculée | annoncée |
|---|---|---|---|---|---|---|---|
| Violet long | 24 | 0,82 | 0,95 | 20 % | 13 % | 164 m | 115 m (+43 %) |
| Violet court | 18 | 0,84 | 0,90 | 20 % | 14 % | 93 m | 80 m (+17 %) |
| Orange | 17 | 0,62 | 0,61 | 38 % | 32 % | 89 m | 85 m (+5 %) |
| Jaune | 16 | 0,75 | 0,79 | 30 % | 25 % | 59 m | 65 m (−9 %) |
| Bleu (*) | | | | | | 67 m | 55 m (+22 %) |
| Vert (*) | | | | | | 60 m | 55 m (+9 %) |

(*) Donnés par l'autre fil, sans tableau par interposte.

L'erreur est comptée après avoir multiplié tous les temps du circuit par un même nombre, pour qu'ils aient le bon total.

- Compter les montées rapproche nettement des temps réels en violet. Rien à conclure en orange et en jaune : trop peu de
  coureurs.
- La montée est à moins de 15 % de l'annonce pour trois circuits sur six. Le violet long est loin ; l'annonce peut être
  fausse, l'itinéraire logique du traceur peut être un autre. À revoir avec lui.
- Une seule course : aucun réglage n'est changé.

## Le tour de la colline : combien de jambes changeraient ? (V38, plan de la phase 10 §2)

L'application cherche les itinéraires à plat, puis compte les montées : l'itinéraire qui contourne un sommet peut lui
échapper. `tools/slope_routes.py` refait la recherche en comptant chaque montée dans le sens de la marche, sur 60 jambes
de 200 à 900 m tirées au hasard par carte. Une jambe « change » si un itinéraire vraiment différent fait gagner plus de 3 %.

| Carte | Jambes qui changent | Gain médian | Plus grand gain |
|---|---|---|---|
| Montmirel | 6 sur 60 (10 %) | 0,9 % | 18 % |
| Grochot | 7 sur 60 (12 %) | 2,3 % | 10 % |
| Forêt de Caen | 2 sur 60 (3 %) | 0,6 % | 5 % |
| Cerisy | 0 sur 60 | 0,8 % | 9 % |
| Ste Anne II | 0 sur 60 | 0,3 % | 3 % |

Le plan demandait une recherche sensible à la pente au-delà de 15 % : aucune carte n'y est. Mais sur les deux cartes les
plus vallonnées, une jambe sur dix environ a un meilleur itinéraire que l'application ne montre pas. À décider avec le
traceur, qui l'a demandé (V39). Limites : jambes au hasard et non jambes de circuit ; 60 par carte.
