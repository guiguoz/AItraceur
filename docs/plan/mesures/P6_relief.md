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

## Limites

- Les itinéraires sont cherchés à plat, puis classés montées comprises : un détour qui évite une
  colline n'est vu que s'il est déjà parmi les itinéraires trouvés.
- La porte « dénivelé » de la phase 10 (trois circuits dont le traceur connaît le dénivelé, écart de
  moins de 15 %) reste à passer.
- Une descente ne fait ni gagner ni perdre de temps.
- Une dalle demandée au pas de 2 m diffère de la moyenne des points à 50 cm de 3 cm en médiane, 80 cm
  au 99e centile (talus).
- 85 dalles en 57 s avec quatre téléchargements à la fois ; 1 Mo par km².
