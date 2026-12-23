# Mesures P2 — avant / après le registre de symboles (étape 2.10)

Date : 2026-12-23

## Comment

- Les sept captures `p1_with_arrival` du 20 décembre sont rejouées telles quelles (« avant »),
  puis avec les entrées du registre (« après »). Départ, arrivée, catégorie, distance et nombre
  de postes sont les mêmes : seules changent les zones, les bâtiments, les lignes et les candidats.
- Même moteur, même machine (Linux, Python 3.13), hors ligne, graines 0 à 4 : 70 rejoues, 0 erreur.
- Les postes sont comptés, **avant comme après**, contre les zones interdites et les bâtiments du
  registre. Un poste sur le bord (moins de 0,15 m) n'est pas « dedans ».
- Norme détectée automatiquement, sans correction du traceur (les six normes ont été confirmées par le traceur).
- Entrées fabriquées par `backend/tools/v1_inputs.py` puis `frontend/scripts/refreshCapture.mjs`,
  qui utilise la fonction de l'application : pas besoin de refaire les captures à la main.

## Postes au mauvais endroit (graines 0 à 4)

| Carte | Zones interdites avant | après | Bâtiments avant | après |
|---|---|---|---|---|
| Bayeux | 0 0 0 0 0 | 0 0 0 0 0 | 3 0 3 3 1 | 0 0 0 0 0 |
| Dôme | 6 7 2 2 2 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 |
| Port-en-Bessin | 1 1 1 0 0 | 0 0 0 0 0 | 1 1 1 0 0 | 0 0 0 0 0 |
| Forêt de Caen MD | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 |
| Forêt de Caen Jaune | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 |
| Kûti | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 |
| Ste Anne II | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 | 0 0 0 0 0 |

Sprints avec au moins un poste mal placé : **12 sur 15 avant, 0 sur 15 après**. Le critère 3 est
tenu, avec des normes toutes confirmées par le traceur.

## Qualité des circuits (médianes sur cinq graines)

| Carte | Longueur demandée | avant | après | Régularité des jambes avant | après | Paires < 30 m avant | après | Croisements avant | après | Allers-retours avant | après | Couverture avant | après |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Bayeux | 2800 m | 3298 | 2551 | 0.29 | 0.38 | 2 | 0 | 2 | 1 | 1 | 0 | 0.25 | 0.25 |
| Dôme | 2800 m | 2693 | 3178 | 0.25 | 0.48 | 0 | 1 | 0 | 0 | 0 | 1 | 0.25 | 0.25 |
| Port-en-Bessin | 2800 m | 3050 | 3174 | 0.23 | 0.25 | 0 | 0 | 1 | 0 | 0 | 0 | 0.19 | 0.25 |
| Forêt de Caen MD | 7300 m | 6754 | 7834 | 0.36 | 0.27 | 0 | 0 | 0 | 0 | 0 | 0 | 0.56 | 0.75 |
| Forêt de Caen Jaune | 3000 m | 3164 | 3412 | 0.36 | 0.32 | 0 | 0 | 0 | 0 | 0 | 0 | 0.31 | 0.25 |
| Kûti | 7300 m | 8338 | 7367 | 0.55 | 0.37 | 0 | 0 | 0 | 0 | 0 | 1 | 0.31 | 0.38 |
| Ste Anne II | 7300 m | 7202 | 6561 | 0.47 | 0.50 | 0 | 0 | 0 | 0 | 0 | 1 | 0.50 | 0.62 |

Pas d'amélioration partout : au Dôme, les jambes sont moins régulières et le circuit est plus long que
demandé ; à Ste Anne, il est plus court. Le moteur v1 reste gelé ; ces points relèvent des phases 3 à 6.

## Contrôle après confirmation des symboles

Les symboles confirmés par le traceur (`confirmed_symbols.json`) et la correction des étangs de
Bayeux (E63) changent les entrées de Bayeux et de Kûti ; celles de Port-en-Bessin sont identiques.
Les deux cartes ont été rejouées, graines 0 à 4 :

| Carte | Postes mal placés | Longueur demandée | Longueur (médiane) | Régularité des jambes |
|---|---|---|---|---|
| Bayeux | 0 0 0 0 0 | 2800 m | 3301 (2551 au-dessus) | 0.53 (0.38) |
| Kûti | 0 0 0 0 0 | 7300 m | 7812 (7367 au-dessus) | 0.47 (0.37) |

Le critère 3 reste tenu. Longueur et régularité varient beaucoup pour un petit changement
d'entrées : même constat que V32, à traiter à partir de la phase 3.

## Reproductibilité

Graine 0 rejouée après les mesures, à chaud : tracé identique sur 7 captures sur 7.

## Limites

- « Avant » a été mesuré avant le retrait de l'ancienne route de zones interdites (commit `4240ee8`).
- Les durées ne sont pas comparables à celles du PC du traceur : autre machine.
- Pas de relief IGN (hôte non accessible), comme dans les passes hors ligne précédentes.
- La carte « La Forêt de Caen 2022 modifiée (05-2026).ocd » a la même emprise que la carte des
  captures et n'a pas changé depuis juillet 2026 : même version.
