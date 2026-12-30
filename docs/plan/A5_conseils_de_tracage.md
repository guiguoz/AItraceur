# Annexe A5 — Conseils des guides, des coureurs et des traceurs

Relevé fait le 24 décembre 2026, à la demande du traceur : « normalement tu aurais dû trouver ces astuces toi-même ».
Guides du dépôt relus en entier pour le traçage (TP, TAP, guides IOF forêt et sprint, manuel britannique) ; pages web lues par
extraits. À relire au début de chaque phase, avant de coder une règle.

État : **oui** = appliqué et testé ; **en partie** ; **non** ; **humain** = se juge sur le terrain, pas sur la carte.

## 1. Ville et forêt n'ont pas le même esprit

| | Sprint en ville | Forêt |
|---|---|---|
| Ce qui prime | « choix d'itinéraire sous une charge mentale et une pression du temps important » (GC p. 3) | Moyenne distance : « la recherche de postes » ; longue distance : « les choix d'itinéraire » (GC p. 3) |
| Trouver le poste | Ne doit pas être la difficulté (IOF sprint p. 8) | Est le principal défi en moyenne distance (TP p. 13, IOF forêt p. 8) |
| Lignes, points d'attaque et d'arrêt | Peu utiles : on lit rues, passages et murs | « La plupart des itinéraires » s'appuient dessus (TP p. 5) ; offerts aux jeunes, rendus discrets pour les confirmés |
| Limite | « Neither a puzzle, nor just track running » (IOF sprint p. 13), « no traps by intention » (p. 16) | Pas de poste caché ni de poste « bingo » (TP §3.5.4, manuel britannique p. 12-13) |

## 2. Conseils pour la ville

| Conseil | Source | État |
|---|---|---|
| Le moins possible de jambes où tout le monde passe au même endroit | IOF sprint p. 11 et 25 | oui : une jambe sans choix ni sortie trompeuse coûte (`is_dull`) |
| La sortie la plus évidente ne doit pas toujours être la bonne | IOF sprint p. 8, TP p. 12 | en partie : une telle jambe échappe à la pénalité, sans être recherchée |
| Changements de direction fréquents, petites boucles qui se croisent | IOF sprint p. 25 | oui : un trait croisé ne coûte plus en ville |
| Un angle serré peut poser un vrai problème | IOF sprint p. 16 et 25 | oui, à partir de 30°, si l'on repart par une autre rue |
| Pas d'aller-retour | Traceur, 24 décembre 2026 ; TP p. 10 | oui, en ville et en forêt (`comes_back`) |
| Un petit amas de 3 ou 4 postes, dans un parc par exemple | Traceur, 24 décembre 2026 ; TP p. 12 admet de remettre en question les principes en sprint | oui : une fois, postes qui se suivent (`max_group`) |
| Jambes de 120 à 180 m en moyenne | IOF sprint p. 25 | en partie : 100 à 220 m, choix du plan |
| Une longue jambe seulement si l'on y décide sans cesse | IOF sprint p. 14 et 25 | non : le nombre de décisions n'est pas mesuré |
| Jambes en diagonale des pâtés de maisons plutôt qu'à angle droit | IOF sprint p. 14 | non |
| Un itinéraire en S, que les coureurs évitent, ou un peu plus court qu'il n'en a l'air | IOF sprint p. 15-16 | non |
| Beaucoup de points de décision (un toutes les 6 à 9 s chez l'élite) | [Manuel britannique du sprint 2015](https://www.britishorienteering.org.uk/images/uploaded/downloads/officials_handbook_good%20sprint%20courses_2015.pdf) | non |
| Un poste qui oblige à lire juste après une partie rapide | [RF Coach, mai 2026](https://rf-coach.com/2026/05/25/) | non |
| Une jambe éprouve par le trajet, pas par un poste caché ; pas de postes « piège » | [Jury suisse, sprint 2021](https://archiv.swiss-orienteering.ch/de/news/verband/2075-bahnleger-wettbewerb-2021-habt-den-mut-kurze-sprint-bahnen-zu-legen.html) | en partie : la note porte sur les jambes ; la visibilité du poste n'est pas connue |
| Rester sous 10 à 15 minutes : deux tiers des circuits élite du concours étaient trop longs | Même jury, 2021 | oui : le temps du vainqueur fixe la longueur |
| Pas de poste au fond d'une impasse ni de circulation à double sens dans un passage étroit | [Jury suisse, sprint 2026](https://ocad.com/blog/wp-content/uploads/2026/02/Report_SwissOrienteeringCourseSettingCompetiteion2026.pdf) | en partie : pas d'aller-retour ; le croisement de coureurs n'est pas mesuré |
| Pas de passage illisible en courant (petit trou dans un mur, souterrain mal dessiné) | [Forum Attackpoint](http://www.attackpoint.org/discussionthread.jsp/message_815558) | en partie : largeur minimale de passage |

## 3. Conseils pour la forêt

| Conseil | Source | État |
|---|---|---|
| Moyenne distance : une longue jambe à choix, « suivant les possibilités », 800 à 1 000 m | TP p. 13 ; traceur | oui : une seule, si la carte offre un vrai choix |
| Longue distance : deux longues jambes ou plus, 10 à 15 % du circuit chacune | TP p. 14, IOF forêt p. 10-12 | oui, mais pas encore essayé sur une vraie carte |
| Pas de grande jambe à choix dès le départ | IOF forêt p. 12 (longue distance) | oui, aussi en moyenne distance |
| Des jambes courtes après une longue | IOF forêt p. 12 | oui : la suivante est au moins deux fois plus courte |
| Le chemin ne doit pas être nettement le plus rapide | TP p. 5, IOF forêt p. 12, cours danois (diapositive 120) | en partie : la jambe trop facile coûte, la nature des itinéraires n'est pas jugée (V39, V41) |
| Éviter les jambes à moitié longues sans choix | Formation suédoise 2026 | oui, à partir de 400 m |
| Le traceur lui-même doit hésiter entre les itinéraires d'une jambe à choix ; 500 m à 1 km | Cours danois (diapositive 40) | oui pour la longue jambe : deux itinéraires bien séparés et presque aussi rapides |
| Pas de « distance perdue » : une longue course jusqu'à une grande ligne d'arrêt, sans rien à lire | Manuel australien 2018 (`2_Course_Planning.pdf`), erreurs courantes | en partie : jambe trop facile ou sans choix pénalisée |
| Une longue jambe à choix, puis des jambes courtes et fines | Principes irlandais (`Appendix-A…`), niveau TD5 (p. 61) | en partie : la suivante est courte, pas forcément fine |
| « Eine gute Bahn stellt die Aufgabe auf den Teilstrecken und nicht an den Posten » ; trop de postes est le défaut le plus cité | [Jury suisse, moyenne distance 2023](https://archiv.swiss-orienteering.ch/de/news/verband/2531-bahnlegungswettbewerb-2023-die-wm-bahnen-sind-gelegt.html) | en partie : la note porte sur les jambes ; le nombre de postes n'est borné que par la longueur des jambes |
| Pas de postes en ligne qui coupent une jambe sans rien ajouter | Même jury, 2023 | oui, par le changement de direction |
| Rester exigeant jusqu'au dernier poste | Même jury, 2023 ; IOF forêt p. 9 et 12 | non |
| Une longue jambe ne donne pas d'office un bon choix : parfois « deux ou trois variantes ennuyeuses » | [Jury suisse, longue distance 2024](https://archiv.swiss-orienteering.ch/de/news/verband/2739-bahnlegungswettbewerb-2024-mit-konzept-zu-guten-bahnen.html) | en partie : il faut deux itinéraires séparés et presque aussi rapides ; leur intérêt n'est pas jugé (V39) |
| Les jambes techniques ne doivent pas toutes être courtes | Radek Novotny, formation autrichienne de mars 2024 | en partie : longueurs réparties |
| Pas de poste collé à une maison, une ferme ou un jardin | Bon sens : poste trouvé à 7 m d'une ferme sur Kûti, 24 décembre 2026 ; les propriétés privées sont interdites (RTS §4) | oui : 50 m au moins en forêt, choix du plan |
| Nombre de postes d'une moyenne distance | Championnats du monde 2025, finale hommes : 5,8 km et 18 postes, soit un tous les 320 m ([bulletin 4](https://eventor.orienteering.org/Documents/Event/9242/1/Bulletin-4)) | oui, par la longueur des jambes : 21 à 25 postes pour 7 à 8 km |
| Changer de direction à chaque poste | TP p. 8, IOF forêt p. 9 | oui |
| Pas de postes si proches que l'un devient le point d'attaque du suivant | IOF forêt p. 9 | en partie : deux jambes de moins de 150 m au plus |
| Mettre les moments décisifs en fin de course, quand la fatigue vient | IOF forêt p. 9 et 12, cours danois (diapositive 50) | non |
| Une jambe facile et rapide juste avant une difficile : « klassisk banläggningsfälla » | [Orienterare.nu](https://www.orienterare.nu/t/12631) ; TP p. 5 sur la survitesse en descente | non |
| Lignes d'arrêt, points d'attaque et d'appui, main courante, course à flanc | TP p. 5 et 11, TAP p. 2 | en partie : bornes par niveau ; pas encore dans l'intérêt (V39) |
| Ne pas monter une côte pour un seul poste et redescendre | Manuel britannique p. 10 | non : demande le relief |
| Répartir les longueurs de jambe | TP p. 3 et 8, IOF forêt p. 25 | oui, dans la note |
| Boucles papillon en longue distance | IOF forêt p. 11 | non |

### La carte limite le niveau

Remarque du traceur, 24 décembre 2026 : un énorme réseau de chemins sans relief ne permet pas un circuit noir, « violet au
mieux ». État : **oui** (E95). L'application mesure la carte à l'ouverture et annonce le niveau maximal. Un noir demandé
sur une carte trop facile est tracé et nommé violet ; le traceur peut autoriser le noir s'il connaît la carte.

| Ce que disent les textes | Source |
|---|---|
| « The vast majority of British terrain, particularly in England, does not support an entire course of TD5 difficulty legs » ; tracer d'abord les jambes les plus dures, puis le reste autour | [British Orienteering, circuits Green à Black](https://www.britishorienteering.org.uk/doc/resource-library/planning-courses/planning-green-courses) |
| Le niveau TD5 demande de lire un relief complexe ; là où le terrain ne le permet pas, tracer au niveau TD4, « the best that the terrain will allow » | [British Orienteering, annexe B 2015](https://www.britishorienteering.org.uk/images/uploaded/downloads/Appendix%20B%202015_v2.2.pdf) §2.2.3 ; même règle dans l'annexe irlandaise, AA6.3 |
| La difficulté est absolue, pas relative à la zone ; prévenir les participants | Guide écossais (`officials_handbook_…practicalguidance`), p. 10 |
| Aucun texte FFCO trouvé qui limite la couleur selon la carte ; la difficulté se règle en suivant les lignes de plus ou moins près | TP §3.9 |

| Carte | Chemins, sentiers et layons (km/km²) | À plus de 50 m d'un chemin | À plus de 100 m | Courbes (km/km²) |
|---|---|---|---|---|
| Forêt de Caen | 27,2 | 6 % | 0 % | 18,8 |
| Sainte-Anne II | 12,5 | 27 % | 10 % | 23,4 |
| Kûti | 7,4 | 48 % | 22 % | 41,9 |

Le traceur donne violet au mieux à la forêt de Caen et à Sainte-Anne, noir à Kûti (24 décembre 2026). D'où la règle : violet
au mieux si **à la fois** moins de 37 % du terrain est à plus de 50 m d'un chemin et la carte a moins de 32 km de courbes
par km². Chaque seuil est au milieu de l'écart entre Sainte-Anne et Kûti.

Limites : trois cartes seulement ; les courbes par km² dépendent de l'équidistance, que l'application ne lit pas ; pas de
maximum plus bas que violet ; une carte de ville n'est pas mesurée.

### Les remarques du traceur, le 28 décembre 2026

- **Le pré-poste.** Un poste de peu d'intérêt peut servir à bien placer le coureur avant le « chef-d'œuvre ». Les guides
  disent de même : « a few very good legs joined by short links designed to enhance the legs » (IOF, Guidelines for Forest
  Course Planning, juin 2020, §3.4.1 ; même phrase dans les Principes de traçage de la FFCO) ; un poste sert aussi à amener
  le coureur « to a better starting point for a good leg » (guide britannique). À faire rarement : le mieux reste d'avoir
  le plus possible d'interpostes de qualité.
- **Pas de jambe qui suit la route.** « 6-7 la route, non. » La fédération internationale dit de même : un itinéraire rapide
  ne doit pas être seulement un itinéraire par la route (Guidelines for Forest Course Planning, juin 2020, p. 12).
- **En violet et en noir, pas de poste sur un chemin**, et pas de jonction de chemins : trop facile. Le dernier poste fait
  exception, puisqu'une main courante doit mener à l'arrivée.
- **Des postes là où la carte est la plus riche en petit relief.** À éviter : des jambes qui traversent ces zones sans
  aucun poste dedans (même guide, p. 27).
- **Une masse à contourner.** « Je passe à l'ouest ou je passe à l'est » : la grande zone verte de la carte sert à créer un
  choix. État : oui.
- **Le flanc ou le chemin.** Rester à niveau, ou monter jusqu'au chemin et redescendre ; c'est la place du poste qui fait
  hésiter. État : oui, si le relief est chargé.
- **Une suite de petits interpostes en azimut** est intéressante, mais « un circuit ne peut pas être fait que de ça ».
  État : en partie, par la répartition des longueurs.
- **En ville, un petit amas doit déboussoler** : postes dans un même secteur, et traits qui se croisent. État : oui.
- **En ville, peu de postes dans les champs**, et un choix d'une rive à l'autre d'un bassin quand il y en a un. État : oui.
- **Éviter le bord de la carte.** Ni les RTS, ni le règlement 2027, ni les guides IOF lus n'en parlent : règle du traceur. État : oui, 20 m.
- **Un détour que personne ne prendrait n'est pas un choix.** État : oui, en ville.

## 4. L'arrivée

| Conseil | Source | État |
|---|---|---|
| Couloir balisé et obligatoire, au moins 3 m de large, 20 derniers mètres en ligne droite | Règlement des compétitions 2027 p. 22, RTS 12/2025 §3.2.2 | humain ; aucun texte ne fixe de longueur maximale |
| Couloir court | Traceur, 24 décembre 2026 : « beaucoup trop long » pour 300 m ; pratique suisse 100 à 500 m, Tasmanie et Écosse « le plus court possible » | oui : 150 m à courir au plus, ou le poste le plus proche |
| Il suit une main courante | Deux traceurs, 23 décembre 2026 | oui, en forêt |
| Légère montée, jamais de descente | RTS 12/2025 | non (V40) |
| Pas de poste de milieu de circuit collé à l'arrivée, en forêt | Traceur, 28 décembre 2026 (une question) ; aucun texte ne l'interdit | oui : 100 m, choix du plan |
| En ville aussi : ni poste de milieu de circuit, ni passage près de l'arrivée | Traceur, 30 décembre 2026 (« le risque c'est de pointer l'arrivée ») ; SPORTident AIR+, Information for organisers, p. 3 : « It is important to avoid that a runner passes the finish area accidentally with an activated SIAC » ; aucun texte lu ne donne de distance | oui : 60 m pour un poste, 15 m pour un itinéraire, choix du plan |
| Couloir plus court en ville | Traceur, 30 décembre 2026 (149 m remis en question) | oui : 100 m à courir au plus, choix du plan |
| En ville, repasser dans les mêmes rues : « c'est possible mais ça doit rester très rare sinon c'est pénible à courir » | Traceur, 30 décembre 2026 | oui : moins de 100 m par jambe, toutes les précédentes réunies, et 8 % du circuit au plus, choix du plan |
| En ville, ne pas enchaîner des jambes sans choix | Traceur, 30 décembre 2026 | oui : deux de suite au plus, et un choix avant le dernier poste (à partir du jaune) |
| En ville, un petit contournement n'est pas un choix : « où sont les choix ? » | Traceur, 30 décembre 2026 | oui : rien sous 25 m d'écart ou 30 % de la jambe courue ailleurs, compte plein à 50 m et 60 %, choix du plan |

## 5. Ce que disent les coureurs et les traceurs

- « Just accept a leg on your course if you would like to run it yourself » : Tiago Romão, traceur du circuit de l'année
  2013, environ 50 heures de travail. Thierry Gueorgiou, vainqueur : « I had almost forgotten that sprint races could be
  fun sometimes » ([World of O](http://news.worldofo.com/2013/11/29/course-of-the-year-2013-monsanto-evening-sprint)).
- Florian Howald, sur son meilleur circuit de 2017 : des choix intéressants « on almost every leg »
  ([World of O](http://news.worldofo.com/2017/11/17/howald-about-course-of-the-year-2017/)).
- Gueorgiou : quelques bonnes jambes à choix plutôt que beaucoup de postes, et technique dès le départ. Matthias Niggli
  (Suisse) : partir de deux ou trois bonnes longues jambes ; un circuit doit aussi être beau, par son rythme, ses angles et
  son nombre de postes ([formation autrichienne, mars 2024](https://www.oefol.at/wp-content/uploads/2024/03/Bahnlegung_Mittel_Langdistanz_Gernot.pdf)).
- Un coureur suédois : « Rättvisa banor är mycket viktigare än svåra », un circuit juste compte plus qu'un circuit difficile
  ([Orienterare.nu](https://www.orienterare.nu/t/12617)).
- Le coureur doit dire « what a fun challenge! », pas « what was that? »
  ([Attackpoint](http://www.attackpoint.org/discussionthread.jsp/message_815558)).

Les concours de traceurs de la fédération suisse (22 à 49 circuits jugés par an, trois jurés) ont été lus le 24 décembre
2026 par résumé automatique des pages, sauf les phrases entre guillemets ; les circuits gagnants en PDF n'ont pas encore
été étudiés. La page suisse « Bonnes pratiques » parle d'entraînement, pas de traçage.

## 6. Un vrai championnat comparé aux règles de l'application

Championnat de ligue de longue distance, forêt de Saint-Sever, 3 mai 2026 : 18 circuits, de 2,0 à 12,3 km, dans un fichier
Purple Pen fourni par le traceur. Mesuré le 24 décembre 2026 sous le trait seulement : la carte manque, donc ni itinéraires,
ni avis sur les jambes. Le fichier reste hors du dépôt.

| Règle de l'application | Dans ce championnat | Verdict |
|---|---|---|
| Couloir d'arrivée de 150 m à courir au plus | 104 m à vol d'oiseau, le même dernier poste pour tous | d'accord |
| Ne pas passer devant l'arrivée avant le dernier poste | Jamais | d'accord |
| Angle d'au moins 45° à un poste | 17 circuits sur 18 ; un seul angle plus fermé, 40°, sur un circuit loisir | d'accord |
| Deux jambes de moins de 150 m au plus, à partir d'orange | Aucune sur les trois plus longs ; 0 à 2 ensuite, 3 sur l'orange | d'accord, sauf l'orange |
| Ne pas repasser près d'un autre poste du circuit (règle ajoutée le même jour) | Aucun trait à moins de 60 m d'un autre poste | seuil tiré de là, en forêt |
| Montée de 4 % au plus | 2,0 à 3,6 % (montées écrites par le traceur du championnat) | d'accord |
| Longue distance : deux jambes de 1,5 km ou plus | Une seule (1662 et 1583 m) sur les deux plus longs, puis d'autres vers 1000 m | changé le 29 décembre : 1,5 km, ou un dixième du circuit ; toujours cherché, jamais exigé |
| Longueur maximale d'une jambe en longue distance : 300 m en vert, 450 m en bleu (choix du plan) | 387 et 553 m | changé le 29 décembre : 400 et 600 m |
| Un croisement d'itinéraires au plus | 5 traits croisés sur le plus long, 2 sur les deux suivants | changé le 29 décembre : trois en longue distance ; valeur à confirmer avec une carte |

Temps des vainqueurs (résultats publics du club, 24 catégories) : avec la distance, la montée et les coefficients par
catégorie, l'erreur médiane est de 9 %, une fois l'allure générale du jour réglée sur ces mêmes temps. H21 : 84 min pour 80 au règlement. Les catégories
qui partagent un circuit s'en éloignent beaucoup plus. Beaucoup de catégories ont moins de cinq classés.

Trois circuits de l'édition précédente (27 avril 2025, circuits C, D et G : 7,1, 5,7 et 4,5 km sous le trait), sur la même
carte, mesurés sur des scans fournis par le traceur (échelle tirée des lignes de nord, vérifiée sur la carte IGN) :
poste le plus proche d'un autre trait à 75, 88 et 90 m ; dernier poste à 67, 66 et 64 m de l'arrivée ; angle le plus fermé
81, 96 et 80° ; 1, 3 et 0 traits croisés ; jambe la plus longue 1127, 1023 et 862 m. Les trois premières règles sont confirmées,
les deux dernières contredites une seconde fois.

Le passage par un poste sur un interposte très complexe (traceur, 24 décembre 2026) n'a pas été trouvé dans les manuels lus
ni par une recherche rapide sur le web : la règle qui le permet repose sur la seule parole du traceur.

Sur les trois plus longs circuits de 2026 (12,3, 10,1 et 8,1 km), la plus longue jambe fait 14 à 17 % du circuit et la deuxième 9 à
12 %, comme le dit le guide IOF (10 à 15 %, p. 12). Deux éditions, mais un seul terrain. Les trois règles contredites ont été
assouplies le 29 décembre 2026, avant les premiers essais (V44).

Le même jour, le traceur rappelle qu'une longue distance peut avoir plusieurs grands interpostes, ou un seul très grand et décisif.
Les textes l'admettent (Principes de traçage, §3.10.3 ; guide IOF forêt, p. 12) : l'application accepte les deux.

## 7. Non lus, ou dépassés

Vérifié le 24 décembre 2026 sur les 17 fichiers renvoyés par le traceur, identiques à ceux du dépôt. Dépassés pour les
règles : RTS de mai 2025, guides IOF sprint de janvier et de juin 2020, manuel australien de 2018. `PISTE_Swiss…` décrit la
sélection de jeunes coureurs, pas le traçage.

Manuel suisse du traceur (`Bahnlegerhandbuch`, vendu sur papier) ; les forums français O-news et LBCO, et deux discussions
d'Attackpoint sur le sprint, qui refusent la lecture automatique ; aucun guide norvégien de course à pied trouvé. Le
« Handbok för banläggning » suédois parle d'orientation à VTT : ses longueurs (3 à 6 km) ne servent pas ici.

Autres sources : [formation suédoise 2026, 2e rencontre](https://www.orientering.se/media/il3hidoy/introduktionsutbildning-banläggning-2026-träff-2.pdf) ;
[cours danois 2018](https://do-f.dk/images/Uddannelse/Kort%20og%20baner/DOF%20akademiet%202018%20-Banelaegning%20C-staevner.pdf).
