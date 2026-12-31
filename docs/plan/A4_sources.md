# Annexe A4 — Sources, licences, références

## 1. Documents officiels du dépôt

Abréviations utilisées dans tout le plan. Pages = pages du PDF (couverture = 1), sauf le RTS, cité
par sa numérotation imprimée « n/12 ».

| Abr. | Fichier (`docs/`) | Organisme | Usage dans le plan |
|------|-------------------|-----------|--------------------|
| MF | `Méthode Fédérale - Edition 2016.pdf` | FFCO | Règles T1–T17 par couleur, sprint p. 10-13 (A2, phases 4 et 6) |
| GC | `Guide de mise en place des circuits de couleur 2024.pdf` | FFCO | Six couleurs, distances par format (A2 §2 et §6) |
| RTS | `RTS_CO_(Ed.mai2025)_b6e41MU.pdf` — *Règles techniques et de sécurité en CO* | FFCO | Âges et temps, distances minimales, dénivelé (A2, phases 6 et 7) |
| RTS 12/2025 | [Édition de décembre 2025](https://www.ffcorientation.fr/document/1783941185_6a54c8414c601/) (13 pages, modifiée par le Bureau directeur le 17 décembre 2025), non copiée dans le dépôt | FFCO | **Édition en vigueur**, lue en ligne le 23 décembre 2026. Remplace la précédente ; différences utiles au plan en §5 |
| TP | `TRACAGE PRINCIPES.pdf` | FFCO | Principes de traçage : qualité des interpostes, postes, lignes (phases 6 et 7) |
| TAP | `TRACAGE ASPECTS PRATIQUES.pdf` | FFCO | Types de lignes L1-L3, parcours vert, bleu, jaune (A1 §3, A2) |
| ISOM | `ISOM2017_2_FR_EN  (mars2022).pdf` | IOF (traduction FFCO) | Symboles, vitesses, dimensions minimales (A1, phases 3 et 5) |
| — | `ISOM2017_booklet-print_virallinen.pdf` | IOF | Référence de symboles (1re édition) |
| — | `IOF_Guidelines_for_Forest_Course_Planning_-_Jun_2020.pdf`, `IOF_Guidelines_for_Sprint_Course_Planning_-_Jun_2020.pdf`, `Course-planning-guidelines-Sprint-2020-upd-2022.pdf`, `Guidelines-for-Course-Planning_Sprint_IOF.pdf`, `2_Course_Planning.pdf`, `Appendix-A-Course-Planning-Principles.pdf` | IOF | Contexte international ; aucune règle de ce plan n'en dépend seule |
| — | `Guidelines-for-complex-urban-structures-last-update-2022-01-23.pdf` et sa traduction | IOF | Structures à plusieurs niveaux : référence pour leur modélisation future (hors plan) |
| — | `officials_handbook_orienteeringcourseplanning_practicalguidance.pdf` | — | Seule mention d'amas de postes (courses au score) : X03 |
| — | `PISTE_Swiss_Orienteering_Anleitung_2024_FINAL.pdf` | Swiss Orienteering | Non utilisé |

`docs controleur/` : `Mémento_du_Corps_Arbitral_(Ed.2023)`, `règles_techniques_et_de_sécurité_en_CO_(Ed.juin2023)` (édition
antérieure du RTS : le plan cite celle de mai 2025), `woc_manual_version_december-2019`,
`officials_handbook…` (doublon), et `20241209_WL_FeuerungskontrolleurIn_Fz.pdf`, **hors sujet**
(règlement suisse des contrôleurs de combustion) : à retirer du dépôt et du corpus (phase 1).

Non disponible : ISSprOM 2019 (valeur du passage minimal à vérifier, V03) ; « Guide du Traceur FFCO
2023 » cité par `ffco_categories.json` (V04). Droit de diffusion des PDF : V16.

## 2. Projets et données

| Source | Licence | Usage |
|--------|---------|-------|
| [OpenOrienteering Mapper](https://github.com/OpenOrienteering/mapper) — jeux de symboles `symbol sets/src/*.xmap`, tables `*.crt` | GPL-3.0 | Numéros, noms et types des symboles des quatre normes ; correspondances entre normes (A1). Seules des données factuelles en sont tirées. |
| [lidar-o](https://github.com/guiguoz/lidar-o) (même auteur) | celle du dépôt | Gabarit `assets/ISOM 2017-2_10000.omap`, noms de symboles FFCO réels (`scripts/mappings/*.yaml`), conversion `.omap` (`src/omap_writer.py`), convergence des méridiens (`src/init_terrain.py`), discipline de mesure (`src/qa.py`, `docs/bilan_v0.md`). |
| [ocad2geojson](https://github.com/perliedman/ocad2geojson) 2.1.20 | AGPL-3.0-or-later | Lecture des fichiers OCAD (navigateur et Node). |
| [StreetO](https://github.com/jcundill/streeto) | voir le dépôt | Exemple existant de génération de circuits urbains (consulté en juillet). |
| MNT LiDAR HD, IGN — [fiche data.gouv.fr](https://www.data.gouv.fr/datasets/mnt-lidar-hd) | Licence Ouverte 2.0 (mention de l'IGN obligatoire) | Relief, phase 10. |
| Livelox — [conditions d'utilisation](https://www.livelox.com/UserAgreement) (7 août 2026), [API publique](https://www.livelox.com/Documentation/Api), [robots.txt](https://www.livelox.com/robots.txt) | collecte automatique interdite hors API autorisée ; droits des cartes et circuits réservés aux organisateurs | Phase 1 (retrait du client), phase 9 §7 (voies permises) ; registre E34. |

## 3. Bibliothèques (licences à reconfirmer à l'ajout de chaque dépendance)

| Bibliothèque | Licence | Phase |
|--------------|---------|-------|
| numpy, scipy, scikit-image, shapely | BSD | 3, 5 |
| pyproj | MIT | 2 |
| PyMuPDF (déjà dans `requirements.txt`) | AGPL-3.0 | 4, 8 |
| xgboost (déjà présent) | Apache-2.0 | 9 |
| numba (si solveur anisotrope) | BSD-2 | 10 |
| OR-Tools (optionnel) | Apache-2.0 | après 6 |
| SDK Python `mcp` | MIT | 8 |
| FastAPI, React, Leaflet | MIT, MIT, BSD-2 | existant |
| MapLibre GL JS (si rendu navigateur) | BSD-3 | 11 |
| Tauri 2 | MIT ou Apache-2.0 | 11 |
| PyInstaller | GPL-2.0 avec exception pour les programmes produits | 11 |
| Ollama (installé par le traceur, non embarqué) ; modèles : licence propre à chaque modèle | MIT ; variable | 8 |

Toute bibliothèque ajoutée doit être compatible avec l'AGPL-3.0 du projet et figurer dans
`CREDITS.md`.

## 4. Références consultées (web, novembre 2026)

- Code de la propriété intellectuelle, art. L122-5-3 (fouille de textes et de données) : la copie à
  des fins de fouille est permise sur des œuvres licitement accessibles, sauf opposition de l'auteur,
  « notamment par des procédés lisibles par machine » pour les contenus publiés en ligne —
  traduction consultée : <https://french-business-law.com/french-legislation-art/article-l122-5-3-of-the-french-intellectual-property-code>

- Albert & Sárközy, « Route planning on orienteering maps with least-cost path analysis »,
  *Proceedings of the ICA*, 2021 — coûts par classe de végétation, grille de 1 m, calage sur des
  itinéraires d'experts : <https://ica-proc.copernicus.org/articles/4/4/2021/ica-proc-4-4-2021.pdf>
- COBRA (Chalmers) — itinéraires sur grille de 10 m, allure par symbole et pente :
  <https://mldv.m2.chalmers.se/cobra/about>
- Borrego Ramos, « Optimal route planning for orienteering: branch-and-cut with terrain cost
  surfaces and fatigue », 2026 (itinéraire du coureur, pas traçage) :
  <https://optimization-online.org/2026/08/optimal-route-planning-for-orienteering-branch-and-cut-with-terrain-cost-surfaces-and-fatigue/>
- Comparatifs de modèles locaux et d'appels d'outils (indicatifs, à refaire en phase 8) :
  <https://localaimaster.com/blog/best-ollama-models-tool-calling>,
  <https://insiderllm.com/guides/function-calling-local-llms/>

## 5. Textes en vigueur, vérifiés le 23 décembre 2026

Demande du traceur (23 décembre 2026) : tracer d'après les derniers règlements. À revérifier au début
de chaque phase et avant chaque version. Lus en ligne, sans copie dans le dépôt.

| Texte | Édition en vigueur | Ce qui compte pour le traçage |
|-------|--------------------|-------------------------------|
| Règles techniques et de sécurité, FFCO | [décembre 2025](https://www.ffcorientation.fr/document/1783941185_6a54c8414c601/) | §3.2.3 a : distances entre postes inchangées. §3.2.2 d : durée maximale **du vainqueur** par âge ; ligne 17-18 ans ajoutée (120 min, orange, ou violet si le niveau est acquis) ; un jeune qui a acquis la couleur suivante peut la courir ; violet et noir à partir de 15 ans. À appliquer en phase 4 |
| Règles de compétition, IOF | [1er janvier 2026](https://metodika.ceskyorientak.cz/upload/2026/10/IOF-Rules-2026.pdf) | 19.4 : en sprint, 25 m de course et 15 m à vol d'oiseau ; annexe 2, 3.5.5 : distance de course mesurée autour des bâtiments, sans contrainte de plus pour des éléments semblables ; 3.5.6 : l'emplacement et le point marqué sur la carte doivent être indiscutables |
| Définitions de postes, IOF | [2024](https://oksyd.dk/Dokumenter/IOF%20Control%20Descriptions%202024.pdf), [résumé FFCO](https://www.ffcorientation.fr/document/1785514118_6a6cc886af100/) | 5.11 : un pilier qui soutient un toit est un poste possible (nouveau) ; 12.1 : côté d'un élément, exemple « Building, east side » (déjà dans [l'édition 2018](https://www.vosges.ffcorientation.fr/media/cms_page_media/6665/D%C3%A9finition%20des%20postes%202018_ec7dJ7d.pdf)) ; si la colonne C ne suffit pas à lever l'ambiguïté, l'élément ne convient pas (nouveau) |
| ISSprOM 2019-2 | révision du 1er février 2024, [nouveautés selon la FFCO](https://www.ffcorientation.fr/document/1785514118_6a6cc88666073/) | nouveaux symboles 105.2 (mur de soutènement en terre), 533 (zone avec obstacles), 715 (reprise après changement de carte) |
| Règlement des compétitions, FFCO | [2027, édition de décembre 2026](https://www.ffcorientation.fr/document/1783941184_6a54c840f284f/), transmis par le traceur ; remplace l'édition 2026 | XII.2.3, p. 21 : dénivelé de 4 % au plus ; XII.2.5, p. 22 : distances entre postes « définie par la réglementation IOF » (30 m, 60 m entre éléments semblables ; sprint 25 m de course et 15 m en ligne droite) ; **temps du vainqueur et couleur par catégorie** : sprint art. 2.3 p. 33, moyenne distance art. 3 p. 33, longue distance art. 4 p. 34, nuit art. 5 p. 35, relais art. 8.2 et 8.3 p. 36, clubs art. 9.4 p. 39 ; art. 7 p. 35 : mêmes temps pour les Nationales et les championnats de ligue. Sprint, moyenne et longue distance sont dans `ffco_levels.json` (`winner_times`) |
| Guide des experts et organisateurs, formats Sprint, FFCO | [2026](https://www.ffcorientation.fr/media/cms_page_media/6118/Guide_experts_organisateurs_formats_sprint_CO%C3%A0pied.pdf) | p. 30 à 33 : traversées de route, angles, collisions entre coureurs (p. 31 : vitesse, largeur de la voie, angle mort), sans aucun chiffre |
| Traceur régional, FFCO | [2026](https://www.ffcorientation.fr/media/cms_page_media/81/Traceur_R%C3%A9gional_COPied.pdf) | aucun chiffre par couleur |
| Guide de mise en place des circuits de couleur, FFCO | [décembre 2024](https://www.ffcorientation.fr/media/cms_page_media/72/Guide%20de%20mise%20en%20place%20des%20circuits%20de%20couleur%202024.pdf) | toujours l'édition la plus récente trouvée ; longueurs par couleur et format |
| Méthode fédérale, FFCO | 2016 | toujours l'édition la plus récente trouvée ; règles T et S |

**Temps de course** (demande du traceur, 23 décembre 2026) : on raisonne en temps du vainqueur, et la
longueur s'y ajuste. Le Guide des circuits de couleur 2024 (p. 4) renvoie à ce règlement : ses distances « peuvent être
modulées afin de respecter les temps de course « cible » du vainqueur ». Le tableau des Règles techniques
(§3.2.2 d) donne des durées **maximales** pour les jeunes, pas des cibles. Le D/H21 de moyenne distance
a deux valeurs dans le règlement 2027 : 30 à 35 min (p. 29) et 35 min (p. 33) ; on garde l'article 3.

Textes de l'IOF lus chez des fédérations ou des organisateurs qui les hébergent, faute d'accès
automatique au site de l'IOF.
