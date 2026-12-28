# kinito-serveur

Serveur multijoueur des jeux de soirée (FastAPI + WebSocket), publié sur Render.

## Organisation

- `serveur.py` : réseau, salons, et **registre des jeux** (`JEUX`). Chaque jeu y est déclaré une fois
  (message de démarrage, actions, reprise après coupure, départ, retour, arrivée en cours de partie,
  minuteurs, nombre de joueurs). Ajouter un jeu = ajouter une entrée.
- `jeux/<jeu>.py` : la partie en ligne de chaque jeu (actions reçues, minuteurs, messages envoyés).
  `jeux/table.py` : ce qu'ils partagent (salons en mémoire, envois). Aucun n'importe `serveur.py`.
- Moteurs de règles purs, testables hors ligne : `picolopoly.py`, `menteur.py`, `casino.py`, `undercover.py`
  (mots dans `undercover_mots.py` : familles « classique » et « trash »), `telephone.py` (Gribouillophone :
  chiffres dans `telephone_config.json`, phrases de départ dans `telephone_phrases.py`), `conquete.py` (Royaumes : chiffres
  dans `conquete_config.json`, cartes dans `conquete_cartes.json`, fabriquées par `conquete_cartes.py`), `justepinte.py` (Le Juste Pinte : chiffres dans
  `justepinte_config.json`, questions dans `justepinte_questions.py`), `quidenous.py` (Qui de nous ? : chiffres dans
  `quidenous_config.json`, cartes dans `quidenous_cartes.py`), `distribution.py` (gorgées données à qui on veut,
  commun à ces deux jeux), `tournee.py` (La Tournée : chiffres dans
  `tournee_config.json`, plateaux dans `tournee_plateaux.json` fabriqués par `tournee_plateaux.py`, mini-jeux dans
  `tournee_minijeux.json`), `loupgarou.py` (Loup-Garou : chiffres dans `loupgarou_config.json`), `pichenette.py`
  (Pichenette FC : règles et physique, chiffres et formations dans `pichenette_config.json`), `mime.py` (Le Mime du
  comptoir : chiffres dans `mime_config.json`, mots dans `mime_mots.py`), `baratin.py` (Le Baratin : chiffres
  dans `baratin_config.json`, questions et sources dans `baratin_questions.py`), `bombe.py` (La Bombe : chiffres dans `bombe_config.json`, syllabes dans `bombe_syllabes.json`,
  dictionnaire lu par `bombe_mots.py`), `petitbac.py` (Le Petit Bac du
  comptoir : chiffres dans `petitbac_config.json`, catégories et lettres dans `petitbac_categories.py`, réponses
  identiques dans `petitbac_mots.py`), `pacte.py` (Le Pacte : chiffres et clauses dans
  `pacte_config.json`), `bourse.py` (La Bourse du comptoir : chiffres dans `bourse_config.json`),
  `casse.py` (Le Casse : cibles, objectifs et chiffres dans `casse_config.json`), `blackout.py` (Black-out : chiffres dans `blackout_config.json`), `patrons.py` (Les Patrons de bar : chiffres dans `patrons_config.json`), `comptoirs.py` (La Guerre des comptoirs, le tournoi), `comptoirs_duel.py` (un duel) et `comptoirs_robot.py` (le cerveau des bots) : cartes, bars et chiffres dans `comptoirs_config.json`, `coupdefeu.py` (Le Coup de feu : boutons dans `coupdefeu_carte.py`, chiffres dans `coupdefeu_config.json`), `faussaire.py` (Le Faussaire : chiffres dans `faussaire_config.json`, mots par thème dans `faussaire_mots.py`), `curseur.py` (Le Curseur : chiffres dans `curseur_config.json`, paires dans `curseur_paires.py`), `eclair.py` (Les Épreuves éclair : chiffres dans
  `eclair_config.json`, mini-jeux de `tournee_minijeux.json`).
- `couches.py` : contrat des **couches parallèles** d'une soirée (l'Enquête), qui tournent à côté des jeux.
- `stockage.py` : sauvegarde durable (Postgres Neon si `DATABASE_URL` est défini, sinon mémoire). Le serveur ne doit
  jamais planter à cause de la base.
- `bots.py` : cerveaux des bots du mode test, un par jeu, purs. La place à table et la boucle de jeu des bots sont dans
  `serveur.py` (section BOTS). Un nouveau jeu devrait avoir son cerveau.
- `album.py` : l'album de la soirée (podium, plus gros buveur, pire trahison, dessins), une page à partager. Voir « Album de la soirée ».
- `profils.py` : profils des joueurs (identifiant unique, points, classements, amis), moteur pur ; chiffres dans
  `profils_config.json`, routes HTTP dans `profils_routes.py`.
- `signalements.py` : les boutons « Ça bugue » et « Trop long » (réception, sauvegarde, liste).
- `protection.py` : garde-fous (débit, taille, connexions par IP).

## Une soirée, ses tables

- Une soirée a un code de 4 lettres (`ABCD`), qui est aussi sa table 1. Ses autres tables sont
  `ABCD-2` … `ABCD-9` (8 places chacune) : chacune est un salon complet, avec son jeu.
  `GET /soiree/{code}` liste les tables, `GET /soiree/{code}/nouvelle-table` en ouvre une.
- Un prénom n'est qu'à une table à la fois : s'asseoir à une autre le fait quitter la première.
- Les couches (l'Enquête) appartiennent à la soirée : elles voient les joueurs et les victoires
  de toutes les tables.

- Qui est là : `/soiree/{code}?nom=Lea` compte Léa présente sur l'accueil (30 s sans nouvelles : plus
  comptée ; `&table=` donne sa table) ; `presents` réunit les joueurs des tables (avec le jeu), ceux qui ont l'Enquête
  ouverte et l'accueil, avec la table de chacun pour la rejoindre d'un toucher.
- Changer de jeu : une page de jeu se connecte avec `?page=<jeu>`. Si elle arrive à une table dont la partie
  (d'un autre jeu) n'a plus aucun joueur actif, cette partie abandonnée est close : la table repasse en salle
  d'attente du nouveau jeu (`attente` dans `/soiree`), au lieu de renvoyer le joueur dans l'ancien jeu.
- Défaites : `signaler` annonce aussi à la table `table_resultat` (perdants, gagnants, gorgées) ; les pages
  jouent l'animation (commun/soiree.js).

## Une table = un salon

- Le même code sert toute la soirée. **Règle unique de lancement** : en salle d'attente le jeu démarre ;
  le même jeu en cours ne se relance que s'il est fini ; un autre jeu le remplace (le nombre de joueurs
  est vérifié avant, pour ne pas détruire la partie en cours). Le serveur diffuse alors
  `{"type": "salon_jeu", "jeu", "titre", "page"}`.
- Remplacer un autre jeu **pas fini** exige `"remplacer": true` (envoyé par le site seulement après confirmation) ; sinon seul
  le demandeur reçoit un refus et la partie continue (`lancer_jeu`).
- `GET /salon/{code}` donne aussi `depuis` (secondes) et `fini` ; `GET /soiree/{code}` donne les présents, `couches_en_cours`,
  `couches_finies` (préfixe → `{id, texte}` pendant 15 min : le résultat à montrer dans les jeux) et `jeux` (jeu → `[min, max]` joueurs).
- **Vote pour le jeu suivant** (`vote.py`) : `vote_proposer` ouvre un vote de 25 s à la table (`vote_ouvert` : 3 jeux au hasard pour le
  nombre de présents, les derniers joués en dernier recours, et « on continue » si la partie n'est pas finie). `vote_voter {id, choix}`,
  modifiable ; `vote_etat` ne donne que le nombre de votants. `vote_fin` : le gagnant passe en salle d'attente chez tous et la partie
  s'arrête. Partie en cours : il faut plus de la moitié de la table, et l'égalité garde la partie. 20 s entre deux votes ; bots exclus.
- `{"type": "retour_salon"}` ramène tout le monde en salle d'attente (`salon_retour`).
- `GET /salon/{code}` : joueurs, jeu en cours, page à ouvrir, couches actives, bots (voir plus bas).
- Picopoly : `pp_demarrer` prend `difficulte` et `duree` (30, 45 ou 60 minutes ; toute autre valeur donne 60). `pp_etat`
  renvoie les deux.
- Picopoly, gorgées et vitesse : les cibles par heure supposent 60 s par tour. Loyers, taxes, miroir, double et
  crémaillère suivent la durée moyenne mesurée dans la partie (`PP_RYTHME_*`), car un tour dure de 25 s à 90 s selon les
  échanges et la roulette. Mesuré avec les bots en normal, à 30 s par tour : 103 gorgées par heure avant, 53 après.
- Picopoly, échanges : `pp_proposer_echange` (`cible`, `donne`, `recoit`, `argent_donne`, `argent_recu`) part à tout
  moment, même pendant le tour d'un autre, et ne bloque personne. `pp_etat.offres` donne celles en cours (`id`, `reste` en
  secondes) ; la cible envoie `pp_repondre_echange` (`id`, `valeur`), l'auteur peut `pp_annuler_echange`. Une seule offre à
  la fois par joueur, 3 par tour, 60 s de vie. Événements : `pp_offre`, puis `pp_echange` (`accepte`, et `raison` :
  `refus`, `annule`, `expire`, `caduc`). Un échange ne rend pas de temps au joueur attendu, mais il peut régler sa dette.
- Au Casino et à Picopoly, on s'assoit en pleine partie tant qu'il y a moins de 8 présents assis. Au-delà on regarde,
  dans l'ordre d'arrivée : la place qui se libère va au premier qui attend (tout de suite au Casino, à la prochaine
  arrivée à Picopoly). Même règle au Juste Pinte et à Qui de nous ? : l'arrivant joue dès la manche en cours, avec
  les points du dernier des présents (`jp_ajouter_joueur`, `qn_ajouter_joueur`). Le retour d'un joueur renvoie l'état à toute la table (Casino, La Tournée).

### Retardataires

Règle commune : l'arrivant part au niveau du dernier des présents, et entre au premier moment qui ne fausse rien.
`asseoir_spectateurs` (`jeux/table.py`) assoit ceux qui attendent, dans l'ordre d'arrivée ; `X_asseoir` (`jeux/<jeu>.py`)
choisit le moment. Kinito ajoute la place directement (`serveur.py`) ; pendant une réponse, celui à qui l'annonce a été
faite (`reacteur`) reste le même. Buckshot (`bt_asseoir`), table pleine : on s'assoit à la manche suivante si une place
s'est libérée, ou tout de suite si tous les joueurs assis sont partis.

| Jeu | Quand il entre | Avec quoi |
|---|---|---|
| Kinito, Buckshot, Casino, Picopoly | tout de suite | voir ci-dessus |
| La Bombe | tout de suite, la bombe viendra à son tour | points du dernier |
| Juste Pinte, Qui de nous ? | tout de suite | points du dernier, au moins 20 s pour répondre (`delais.arrivee`) |
| Le Baratin | tout de suite | points du dernier, au moins 30 s ; rien à boire pour la question en cours s'il ne répond pas |
| Royaumes | tout de suite, en dernier du tour de table | pièces du dernier ; il faut 6 régions par joueur (`regions_par_joueur_min`) et deux tours restants |
| BeerBattle | tout de suite, tant que personne n'est éliminé | verre moyen, main neuve, case libre au hasard ; 6 au plus sur le petit plateau |
| La Tournée | au prochain lancer de dés | pièces et capsules du dernier, sans objet |
| Cal 12 | à la donne suivante | barillet déjà entamé, comme la moyenne des vivants |
| Undercover | pendant la lecture, sinon au tour suivant | rôle caché Civil ou Undercover, jamais Mr White ; `retardataires` dans l'état : `repartition` reste celle du départ |
| Le Pacte | tout de suite comme indic si la place est libre, sinon à la manche suivante | points du dernier, un cœur |
| La Bourse du comptoir | tout de suite, avec un tuyau | la fortune du dernier, en argent |
| Black-out | tout de suite | une copie de l'entreprise du dernier : argent et centrales |
| Les Patrons de bar | tout de suite | une copie du bar du dernier : caisse, cave, équipe, travaux et étoiles |
| La Guerre des comptoirs | au duel suivant | les points du dernier |
| Le Faussaire | au tableau suivant (il regarde celui en cours) | les points du dernier |
| Le Curseur | tout de suite, dans l'équipe la moins nombreuse | aucun point à lui : le score est celui de l'équipe ; on ne l'attend pas pour le bilan en cours |
| Le Coup de feu | tout de suite, même en plein service, avec un poste | les points du dernier |
| Pichenette FC | au tir suivant | à la place d'un absent, sinon à deux (un par équipe) : les équipes restent égales |
| Le Petit Bac du comptoir | tout de suite | points du dernier ; au moins 20 s pour écrire ; on ne l'attend pas pendant le contrôle et le vote |
| Gribouillophone | tant que chacun écrit sa phrase | son album ; ensuite il regarde, et vote à la révélation sans qu'on l'attende |
| Loup-Garou | avant la première nuit : tous les rôles sont redistribués | ensuite il suit avec les fantômes : un rôle ajouté se devinerait, ou fausserait le compte des loups |
| Enquête | jusqu'à la fin, en choisissant un portrait (`renfort`) | jamais tueur, ni accusable ; copies de plis déjà distribués, autant que le joueur qui en a le moins |

### Fin de partie au Buckshot, révélation au Kinito

- Buckshot : 5 manches (`BT_MANCHES`), gorgées doublées à la dernière, puis phase `fin` et `perdants` (index de ceux qui ont
  le plus bu, parmi les présents). `bt_etat` donne `manche`, `manches`, `double`. Une cartouche sur trois au moins est réelle
  (`BT_PART_REELLES`) : le serveur corrige un chargement plus bas. Rejouer : `bt_demarrer` en phase `fin`.
- Kinito : `fin_manche` donne `index_annonceur` et `index_accusateur`. Après un « Menteur ! » (`score_reel` connu), la page montre
  les dés, et `table_resultat` porte `delai` (ms) pour ne pas les couvrir.
- Kinito, pari : pendant la réaction, ceux qui n'annoncent ni ne répondent envoient `{"type": "pari", "choix": "ment" | "vrai"}`,
  une fois par annonce. Seul le parieur reçoit `pari_pose`. Jugé seulement après un « Menteur ! » (`paris` dans `fin_manche`) :
  bon, il donne une gorgée ; mauvais, il la boit. Si l'annonce est acceptée, les paris sont annulés.

### Joueur inactif (Kinito, Buckshot, BeerBattle)

Ces trois jeux n'ont pas de chrono. Un joueur présent que la table attend et qui ne fait rien pendant 90 s
(`DELAI_INACTIF`, `jeux/inactif.py`) perd son tour : au Kinito la manche repart du suivant, au Buckshot un autre
charge ou tire, au BeerBattle son pion est placé au hasard ou son tour passe. Le délai repart à chacun de ses gestes,
pas à ceux des autres.

| Message (serveur) | Contenu |
|---|---|
| `tour_bientot_passe` | `secondes` : au joueur attendu seul, 20 s avant |
| `tour_passe` | `nom`, `index` : à tous, juste avant l'état |

### BeerBattle et Cal 12 : des parties plus courtes

Mesuré avec les bots à 8 joueurs : BeerBattle passe d'environ 33 à 18 min, Cal 12 d'environ 15 à 11 min.

- **BeerBattle, dernière tournée** (`jeux/beerbattle.py`) : quand chaque joueur en lice et présent a fini 4 tours
  (`BB_TOURS_AVANT_TOURNEE`), tout le monde boit 2 gorgées (`BB_GORGEES_TOURNEE`) à la fin de chacun de ses tours, tour passé
  pour inactivité compris. Exception : le seul présent face à des absents ne boit pas, il va gagner (`BB_DELAI_SEUL`).
  `bb_etat` porte `tour`, `tours_avant_tournee`, `derniere_tournee` et `gorgees_tournee`.
- **BeerBattle, `bb_coup`** (à tous, juste avant l'état qui l'applique) : `auteur` (null pour la tournée), `cible`, `gorgees`,
  `nature` (`cc_mains_nues`, `cc_gorgee`, `arme`, `as`, `joker`, `tournee`), `gros` (8 gorgées et plus, `BB_GROS_COUP`), `ko`.
  La page affiche en grand les coups `gros` ou `ko`.
- **Pari des éliminés** (`paris.py`, les deux jeux) : un joueur sorti mise sur le prochain à sortir (`bb_parier` / `mt_parier`,
  `cible`), une seule fois jusqu'à la prochaine sortie. Juste : il donne une gorgée, à l'oral ; faux : il la boit. À tous :
  `bb_paris` / `mt_paris` (`paris` : parieur vers cible, aussi dans l'état), puis `bb_paris_resultat` ou `revelation.paris`
  (`gagnants`, `perdants`). Au BeerBattle, cette gorgée ne compte pas dans les verres.
- **Cal 12** (`menteur.py`) : barillet de 4 coups au lieu de 6 si la partie commence à 6 joueurs ou plus. Il ne change pas en
  cours de partie ; la page lit `chambres` dans `mt_etat`.

## Fin et classement d'un jeu en Grande Soirée (`jeux/classement.py`, `suivi.py`)

`ouvrir(code)` juste après le lancement ajoute `etat["suivi"]` ; sans lui, les jeux se comportent comme d'habitude.
`arreter(code)` (temps écoulé) laisse finir la manche en cours, `forcer(code)` coupe net, et la fonction donnée à
`brancher_fin` reçoit le classement, une seule fois, même si le jeu finit de lui-même.

| Jeu | On s'arrête à la fin... | Premier |
|---|---|---|
| Kinito | de la manche | le moins de manches perdues, puis le plus de duels gagnés, puis les paris |
| Buckshot | de la manche | le verre le moins rempli, puis le plus de gorgées servies aux autres |
| BeerBattle | du tour de table | en lice avec le verre le moins rempli, puis les éliminés, dernier sorti devant |
| Cal 12 | de la manche | en vie avec le moins de tirs, puis duels gagnés, puis les éliminés, dernier tombé devant |
| Juste Pinte | de la question | les points, puis les réponses dans le mille |
| Qui de nous ? | de la carte | les bons paris, puis ceux que les autres ont ratés |
| Undercover | du tour (une élimination) | le camp gagnant, à égalité ; partie pas finie : le camp qui a perdu la plus petite part des siens |
| Mime du comptoir | quand les deux équipes ont eu autant de tours | l'équipe gagnante, à égalité |
| Le Baratin | de la question | les points, puis les joueurs piégés |
| La Bombe | de la bombe (elle explose vite) | les points, puis le moins d'explosions |
| Les Enchères | du lot | les points, puis le plus d'enchères tenues, puis le moins de ratées |
| Le Pacte | de la manche | les points, puis les cœurs, puis la plus grosse rafle, puis le moins de gorgées |
| La Bourse du comptoir | de la séance | la fortune, puis les joueurs bernés, puis le moins de gorgées |
| Black-out | de la saison | la fortune (centrales à moitié prix), puis les MW vendus, puis le moins de gorgées |
| Les Patrons de bar | de la soirée | la valeur du bar (voir sa section) |
| La Guerre des comptoirs | du duel | les points (mises gagnées et bons paris), puis les duels gagnés |
| Le Faussaire | du tableau | les points, puis les fois où il s'est échappé en Faussaire, puis les bons votes |
| Le Curseur | quand les deux équipes ont eu autant de tours | l'équipe gagnante, à égalité |
| Le Coup de feu | le service en cours est le dernier | selon ce que chacun a apporté : ingrédients donnés, commandes servies, erreurs |
| Épreuves éclair | de l'épreuve | les points, puis les épreuves gagnées |

- **Égalité** : même place, et la suivante est sautée (1, 1, 3).
- **Absent** à la fin et pendant plus de la moitié du jeu : `parti`, derrière tous les autres. Une coupure ne coûte rien.
- **Manche ratée** (Kinito, Buckshot) : elle compte comme la moyenne de la table. Partir ou arriver tard n'avantage pas.
- **Retardataire à Cal 12** : en Grande Soirée, il ne s'assoit plus après la première élimination.
- Un nouveau jeu classé = `X_arreter(code, forcer)`, `X_rangs(etat)`, un appel à `cloturer` à la fin, une ligne dans `JEUX_CLASSES`.

## Objets joués pendant un jeu, en Grande Soirée (`jeux/objets.py`)

Le moteur de la soirée tient la poche et appelle `objets.jouer(...)` ; chaque jeu déclare les siens avec `objets.declarer(...)`.
Un objet refusé (mauvais moment) reste en poche. Un objet secret n'est jamais annoncé à la table.

| Jeu | Objet | Effet | Quand | Secret |
|---|---|---|---|---|
| Kinito | Dés pipés | Rejoue ses dés une fois (jamais 31 ni 51) | Entre le lancer et l'annonce | oui |
| Buckshot | Œil de lynx | Voit la prochaine cartouche | À son tour de tirer | oui |
| BeerBattle | Nouvelle donne | Change toutes ses cartes (deux au moins) | Au début de son tour | non |
| Cal 12 | Oreille fine | Sait si son prochain tir est la balle | Pendant une manche, en vie | oui |
| La Bombe | Patate chaude | Refile la bombe à qui on veut, sans écrire de mot | Quand on tient la bombe | non |
| Le Pacte | L'avocat | Trahir ne coûte qu'un cœur, partager en rapporte deux | Pendant la négociation, si on a un partenaire | oui |
| La Bourse du comptoir | Le carnet d'adresses | Un tuyau de plus pour cette séance | Pendant le marché | oui |
| Black-out | La grenouille météo | La vraie météo de la saison, pour soi seul | Pendant le marché | oui |
| Les Patrons de bar | La voyante du coin | Le vrai nombre de clients et la surprise du soir, pour soi seul | Pendant la journée | oui |
| La Guerre des comptoirs | L'antisèche | Toute la main de l'adversaire, pour soi seul | Pendant son duel | oui |
| Le Faussaire | La loupe | Artiste : le nom d'un innocent. Faussaire : la première lettre du mot | Pendant le dessin ou le vote, si on joue ce tableau | oui |
| Le Curseur | Le manomètre | De quel côté de l'aiguille est la zone, pour soi seul | Quand son équipe règle l'aiguille, sauf le Brasseur | oui |
| Le Coup de feu | Le tablier du chef | Ses points comptent double pendant 30 secondes | Pendant un service | oui |
| Épreuves éclair | Coup double | Ses points de la prochaine épreuve comptent double | Entre deux épreuves, sauf avant la finale | non |

Exploits qui font gagner un objet au podium (champ `exploit` de `X_rangs`) : 3 menteurs démasqués au Kinito, se viser 4 fois à blanc
au Buckshot, 2 joueurs éliminés à BeerBattle, 3 duels gagnés à Cal 12, ne jamais exploser (ou un mot de 12 lettres) à La Bombe, passer 2 fois de dernier d'une épreuve à premier de la
suivante aux Épreuves éclair (3 fois à 4 joueurs ou moins).

## Grande Soirée (préfixe `gs_`)

Un mode qui enchaîne les jeux à une table : pièces selon la place, paris secrets, défis, étoiles, vols, objets, un vainqueur.
`grande_soiree.py` : les règles (moteur pur, joueurs connus par leur prénom). `grande_soiree_config.json` : tous les chiffres et
les réglages par niveau. `grande_soiree_couche.py` : une couche (`gs`) sauvegardée comme l'Enquête, mais qui tient UNE table ; sa
`Regie` lance, arrête et ferme les jeux. `jeux/classement.py` rend le classement, `jeux/objets.py` tient les objets propres aux jeux.

- Phases : `attente`, `pause`, `lancement`, `jeu`, `fin_jeu`, `podium`, `vols`, puis `pause` de nouveau, et `final`.
- Tant qu'elle est lancée, aucun jeu ne se lance, ne se vote ni ne se quitte à la main à cette table (`_soiree_tient`).
- `gs_creer` porte `jeux`, les jeux que la page de l'hôte sait ouvrir : le programme, les choix et les remplacements restent dedans.
  Sans ce champ (page d'avant les nouveaux jeux), seuls les huit premiers sortent. Un nouveau jeu peut donc être mis en ligne avant sa page.
- `gs_etat` : seul message d'état, complet, avec la partie privée `moi`. Il part avant la fermeture d'un jeu.
- Verrous : la table d'abord, la soirée ensuite. La couche tourne sous celui de la soirée, elle ne touche donc jamais à la table :
  elle rend un ordre (`{"faire": ...}`) que la `Regie` exécute dans une tâche à part.
- Les pièces d'un pari ne bougent qu'au podium, pour que la mise reste secrète.
- `vols` : 20 s avant les mises, seulement si quelqu'un peut voler ; elle finit dès que les voleurs ont joué ou passé.
- Le jeu ne finit pas 4 min après l'heure : il est classé d'office. Redémarrage : retour à la pause du jeu interrompu, mises gardées,
  sans chrono, l'hôte relance. Retardataire : au niveau du dernier. Classement final : aux étoiles,
  les pièces départagent ; le premier du dernier jeu gagne une étoile (`etoile_dernier_jeu`).
- Hors Grande Soirée, chaque jeu se lance avec un niveau (Tranquille, Facile, Moyenne, Hardcore) : la page joint `"niveau"` et
  `lancer_jeu` y ajoute les doses (`doses_du_niveau`, `doses.py`), prises dans `niveaux_config.json` si le jeu y est, sinon ici.
  `salon_jeu` porte ce niveau, que chaque page garde pour le jeu suivant. Sans `niveau`, gorgées d'origine. Kinito, Picopoly,
  Casino, Guerre des comptoirs et Enquête ont leurs propres réglages.
  La Tournée : le niveau remplace les gorgées du plateau, qui ne règle plus que la difficulté du jeu (petits niveaux :
  le dernier du mini-jeu ne boit qu'un tour sur `minijeu_tous`). Royaumes : avec un niveau, la vitesse ne multiplie plus les
  gorgées (petits niveaux : une région perdue sur `regions`). Mesuré par bots (10 / 15 / 25 / 50 et plus), de 2 à 8 joueurs :
  La Tournée 7 à 15 / 9 à 22 / 16 à 44 / 50 à 135 ; Royaumes 7 à 14 / 15 à 23 / 20 à 36 / 40 à 100.
- Gorgées : le niveau joint `"doses"` au message de lancement de chaque jeu (`niveaux.<niveau>.jeux.<jeu>`, lu par `doses.py`) ;
  sans lui, un jeu garde ses gorgées habituelles. L'état public du jeu porte `doses`, et les pages affichent ces chiffres.
  À BeerBattle et Buckshot, le verre et le classement ne changent pas : on boit `gorgees` tous les `coups` encaissés.
  Kinito : `pourcent` du tableau (0 = la difficulté), `cul_sec` et Cal 12 `balle` : 0 = un vrai cul sec.
  Mesuré par bots (8 / 12 / 20 / 50 visées par personne et par heure, pauses comprises) , de 4 à 8
  joueurs : 9 à 12 / 11 à 15 / 19 à 22 / 44 à 50. `doses` est rangé par taille de table (la plus grande qui ne dépasse pas le
  nombre de présents, `pour_la_table`) : à 4, chacun est servi deux fois plus souvent qu'à 8, donc par plus petites doses. Hardcore : « quasiment une gorgée par minute » de jeu (Enzo), soit 50 par heure avec les pauses. `python tests/soiree_rythme.py` le revérifie, `python tests/soiree_equilibre.py` vérifie pièces et étoiles.
- Pièces : tout est multiple de `pas` (5), prix, gains, défis et mises. Un ex aequo touche la moyenne arrondie, une mise de 7 devient 5.
  Pour changer un chiffre, garder un multiple de `pas`.
- `"rejouer": true` : un jeu fini avec au moins `rejouer_min` secondes d'avance est relancé, et les places s'additionnent.
- Objets des jeux de parole : La fourchette (Juste Pinte, deux bornes pour soi seul), Roue de secours (Qui de nous, second pari
  sur la carte), Encore un mot (Undercover, un joueur redonne un indice avant le vote, rien sur les rôles) et Rallonge (Mime,
  10 s de plus). La règle est dans `X_objet` de chaque moteur, hors de ses actions : seul `jeux/objets.py` l'appelle.
- Choix du prochain jeu (phase `choix`, entre les vols et les mises, 15 s, config `choix`) : certaines pauses, la table vote, ou le dernier
  ou le premier choisit entre trois jeux ; jamais à la première, toujours par vote pour le dernier jeu. Sans réponse, le hasard. L'objet
  d'un jeu qui ne se jouera plus est échangé contre un objet qui sert partout, à chaque pause et dès que l'hôte change le programme.
- Étoiles bonus : 2 critères tirés parmi ceux de `bonus_fin` à la fin (`stats` par joueur ; ceux d'un jeu viennent du champ `comptes` de son `X_rangs`) ; à trois ex aequo ou plus, le critère ne sort pas.
- Essais : `python tests/grande_soiree_essai.py`. En local : `GS_JEU=60 GS_PAUSE=30 python tests/serveur_essai.py`.

## Bots du mode test (pseudo Admin01)

Un pseudo de test (`PSEUDOS_TEST` dans `serveur.py`, aujourd'hui `Admin01`, majuscules indifférentes)
assis à une table peut y ajouter des bots qui jouent contre lui. Le site le fait depuis l'onglet 🧪.

- `GET /salon/{code}/bots/ajouter?par=Admin01` : un bot (« Bot Léa », prénom libre dans toute la soirée)
  s'assoit à la table. En pleine partie, il entre comme n'importe quel arrivant (si le jeu le permet).
- `GET /salon/{code}/bots/retirer?par=Admin01&nom=Bot%20Léa` : il part comme un joueur qui ferme sa page.
- Les deux répondent `{"bots": [...], "bots_jeux": [...], "jeu"}` (403 si `par` n'est pas un pseudo de test
  assis à cette table, 409 si la table est pleine). `GET /salon/{code}` donne aussi `bots` et `bots_jeux`.
- Pour les jeux, un bot est un joueur ordinaire (une place, un index) dont la « connexion » est un faux
  WebSocket (`WsBot`) : chaque message reçu réveille sa boucle (`vie_bot`), qui demande au cerveau du jeu
  (`bots.py`) quoi faire, attend un temps de réflexion, puis joue sous le verrou du salon par
  `traiter_message`, exactement comme un téléphone.
- Un cerveau ne lit que ce que le joueur voit (l'état public, sa main, ses dés, ses messages privés) ;
  exception assumée au Juste Pinte, où le bot connaît la réponse à un bruit près (joueur plus ou moins cultivé).
- Tous les jeux de table ont un cerveau (`bots.CERVEAUX`). Quelques choix :
  - Loup-Garou : tous les rôles, à partir de sa seule vue secrète (`lg_vue`) ; la meute s'accorde sur une proie.
  - Casino : c'est Admin01 qui choisit la table (roulette, blackjack, poker), les bots misent et jouent.
  - Pichenette FC : le bot essaie quelques tirs avec la vraie physique (sans connaître les visées adverses),
    garde le meilleur et le joue avec un peu de maladresse ; avec un coéquipier, il valide sa formation sans la changer.
  - La Tournée : les mini-jeux se jouent sur les téléphones, le bot envoie un score crédible (fourchette de
    joueur moyen) à la fin du temps du mini-jeu.
  - Undercover : un bot ne parle pas, il touche « J'ai parlé » puis vote au hasard ; Mr White tente un mot.
  - Gribouillophone : phrases de la banque, gribouillis au hasard, votes au hasard ; Admin01 (l'hôte) mène
    la révélation.
  - Le Mime du comptoir : le bot trouve, passe ou fait une faute au hasard, sans lire le mot ; il attend 25 à 40 s
    avant de lancer les équipes, pour laisser les humains choisir la leur.
  - Le Baratin : le bot reprend un mensonge de la maison, connaît la vraie réponse une fois sur vingt et vote au hasard.
  - La Bombe : le bot cherche un mot courant parmi les exemples de la syllabe, plus ou moins vite, et se trompe parfois.
    Il ne connaît pas la durée de la mèche.
  - Le Pacte : le bot partage ou trahit selon la confiance et le passé de son partenaire, avec une part de hasard.
  - La Bourse du comptoir : le bot suit son tuyau, les prix, la surchauffe et la réputation des autres, et ment deux fois sur cinq.
  - Black-out : le bot regarde ce qui manque à la ville, la météo annoncée et sa caisse, puis choisit son chantier et son prix.
  - Les Patrons de bar : le bot estime la foule qui viendra chez lui, règle son prix, ses fûts et son équipe, et sabote parfois le premier.
  - La Guerre des comptoirs : le bot essaie ses coups contre des réponses imaginées, sans lire la main d'en face, et double quand il se croit devant.
  - Le Faussaire : le bot dessine une courbe au hasard (visible en direct) et vote un peu plus souvent juste qu'au hasard. Il ne dessine pas vraiment le mot : une partie avec des bots sert à essayer l'écran, pas à deviner.
  - Le Coup de feu : les bots n'entendent pas les cris, ils réagissent avec un retard et des oublis réglés à la main. Leur commande s'écrit sur les écrans.
  - Le Curseur : le bot qui devine vise près de la zone, avec une erreur, puisqu'il n'entend pas l'indice ; ses résultats ne disent rien de la difficulté pour des humains.
  - Kinito, BeerBattle, Buckshot : certaines étapes reviennent à un humain (« Nouvelle manche » du Kinito).
  Un jeu sans cerveau laisserait ses bots assis sans jouer (le panneau du site le signale).
- Les bots ne retiennent pas un salon : sans humain présent (`personne_a_table`), ils arrêtent de jouer, les
  minuteurs s'arrêtent et le salon se libère comme d'habitude. Ils ne comptent pas parmi les présents de la
  soirée pour les couches (l'Enquête n'en fait pas des suspects).

## Couches parallèles

Une couche a un préfixe (`enq_` pour l'Enquête) : ses messages lui sont routés quel que soit le jeu.
Elle connaît les joueurs par leur **nom**. Les jeux signalent leurs résultats par un seul point,
`signaler(code, jeu, type, gagnants, perdants, details)` : fin de manche (Kinito, Buckshot),
victoire (BeerBattle, Menteur, Picopoly), fin de jeu (remplacement ou retour au salon).
Une couche survit à la libération du salon (son code n'est pas redonné) et au redémarrage du serveur.
Sa création est annoncée à toutes les pages déjà ouvertes. Hôte parti (Enquête et Bingo) : `enq_main` / `bng_main`
donne la main à l'inscrit qui la demande, refusé (`enq_erreur` / `bng_erreur`) si l'hôte est encore dans la soirée
ou si le demandeur n'est pas inscrit. Le tirage des récipients n'est pas concerné.

Couches actuelles : Enquête (`enq`, `enquete_couche.py`, packs `enquetes/*.json`, chiffres dans `enquete_config.json`), Bingo
de soirée (`bng`, `bingo_couche.py`, `bingo_cases.json`, `bingo_config.json`) et tirage des récipients (`rcp`,
`recipients_couche.py`, moteur `recipients.py`), sans onglet dans les jeux. Leurs pages ouvrent
`/ws-soiree/{code}/{nom}?page=...` : une connexion par prénom et par page. Le plafond de gorgées est commun aux couches
(`Couche.gorgees_heure`).

**Gorgées du Bingo** : l'hôte choisit un niveau (`bng_config niveau`, ou `bng_creer niveau`), valeurs dans
`bingo_config.json` (`gorgees.niveaux`, avant le multiplicateur de la vitesse). Moyenne, le défaut : une ligne distribue
2, la grille 5, le vainqueur 5, un BINGO refusé boit 2. Le Bingo s'ajoute aux autres jeux : il vise environ un
cinquième de leur rythme (estimation, les événements d'une soirée ne se simulent pas).

**Alertes dans les jeux** : `soiree_alerte {couche, texte, bouton, urgent, duree, fin?}` part à la place à table des joueurs
concernés (`alerter_tables`, jamais aux bots). Bingo : lancement, jury, résultat, fin. Enquête : ouverture, nouveau pli, gorgées,
événements, fin. `urgent` = on attend ce joueur pendant `duree` secondes. `fin` = identifiant du résultat final (affiché une fois).
Une alerte ne dit jamais un secret : elle peut s'afficher sur un téléphone posé sur la table.

## Profils, points, classements et amis

Facultatif : sans profil, on joue comme avant (et on figure au classement de la soirée sous son prénom).

- **Identifiant** `#Enzo26` choisi une fois (3 à 16 lettres sans accent, chiffres ou `_`, majuscules indifférentes), nom
  modifiable. Pas de code secret (choix d'Enzo) : l'identifiant ouvre le compte. Il n'est donc **jamais envoyé aux
  autres joueurs**, qui se désignent par un numéro public (`pub`).
- **Un seul téléphone à la fois**, le premier garde la place ; elle se libère avec « Se déconnecter » ou après `session`
  secondes sans nouvelles (180). Exception (choix d'Enzo) : le téléphone qui a créé le profil le reprend toujours. S'il ne
  l'a pas ouvert depuis une semaine (téléphone perdu, mémoire effacée par Safari), le suivant prend ce rôle.
- **À qui vont les points** : la page donne toutes les 30 s son prénom et sa soirée (`/profil/signe`), le serveur relie
  (soirée, prénom) au compte. Les jeux n'en savent rien : `signaler` suffit, un nouveau jeu est compté sans rien ajouter.
- **Barème** selon la durée réelle (participer / gagner) : moins de 10 min 1 / 3, 25 min 2 / 6, 50 min 4 / 10, au-delà
  6 / 16. Si plus de la moitié de la table gagne, « gagner » vaut moitié moins. Rien sous une minute, seul à table, ou
  avec un bot. Les règles affichées par le site (`commun/profil.js`) recopient ces chiffres.
- **Jeux sans fin** (Kinito, Buckshot, Casino) : comptes faits toutes les 15 min, ou quand la table s'arrête. Gagne celui
  qui a le moins de manches perdues ou de gorgées par manche, ou le plus gros gain de jetons. Le Casino signale chaque
  coup (`coup`, sans animation), sauf en tournoi : c'est alors une partie avec une fin et un vainqueur.
- **Classements** : la soirée (toutes ses tables, repart de zéro après 12 h sans partie comptée) et le général (profils), par
  **saison** : il repart de zéro les 21 décembre, mars, juin et septembre (heure de Paris), les saisons passées restent
  consultables. Le total affiché sur le profil, lui, est à vie.
  Ces points sont séparés des PE de l'Enquête.
- **Amis** : on s'ajoute quand on est dans la même soirée (`proches`), l'autre accepte. On voit ensuite où il joue.
- Routes : `POST /profil/creer`, `GET /profil`, `POST /profil/signe`, `POST /profil/amis`, `POST /profil/quitter`,
  `GET /classement?soiree=ABCD`. Le téléphone s'identifie par l'en-tête `X-Profil: identifiant:jeton`.
- Base : clés `compte:<identifiant>` et `scores:<soirée>`. Base injoignable : profils fermés, rien n'est écrasé.

## Album de la soirée (`album.py`)
Une page à partager le lendemain (`album.html` du site). Rien n'est demandé aux jeux pendant la partie : `signaler` note chaque
partie finie, la Grande Soirée ses vols, ses paris et son classement. Une partie en cours n'y est jamais, donc aucun secret.
- `GET /soiree/{code}` donne `album` : l'identifiant de l'album de ce soir, `null` tant qu'aucune partie n'est finie.
  `GET /album/{id}` : `existe`, `debut`, `fin`, `joueurs`, `podium`, `buveurs`, `trahisons`, `dessins`, `parties`.
  `existe: false` avec `attente: true` : la base ne répond pas encore, la page réessaie.
- L'identifiant (24 caractères au hasard) ne donne ni le code de la soirée, ni l'identifiant d'un profil (il ouvrirait le compte).
  Toute personne qui a le lien voit l'album : que des prénoms.
- Podium : le classement de la Grande Soirée si elle est allée au bout, sinon les points de la soirée, sinon les victoires.
- Gorgées : celles que les jeux comptent, paris compris. Une gorgée distribuée à la voix n'est à personne.
- Trahisons, de la pire à la moins grave : étoile volée, plus grosse rafle du Pacte (`etat["pire"]`), au moins 3 larcins sans se
  faire prendre au Casse, pièces volées.
- Dessins : au Gribouillophone, les deux qui ont eu le plus de réactions et le plus mal compris ; au Faussaire, `etat["chef_d_oeuvre"]`.
  Six au plus sur la page, douze gardés.
- Même code sans partie depuis 12 h : nouvel album. Les parties avec des bots ne comptent que s'il n'y a rien d'autre.
- Base : `album:<id>` (gardé sans limite), `albumcourant:<CODE>` (le temps de la soirée). Sans base, pas de lien.
- Un nouveau jeu : ses gorgées sont lues dans `etat["gorgees"]` ; s'il les compte autrement, l'ajouter dans `gorgees_de`. Un beau coup
  bas ou un dessin : `trahison_de`, `dessins_de`.

## Signalements « Ça bugue » et « Trop long » (`signalements.py`)

- `POST /signaler` : `{id, genre: "bug"|"long", jeu, table, nom, age, ecran, appareil, erreurs}`. En HTTP et non par la
  connexion du jeu, qui est peut-être justement en panne. `id` (16 chiffres hexadécimaux) évite les doublons quand le téléphone
  renvoie ; `age` = secondes depuis l'appui. Le serveur ajoute la durée de la partie, son étape et le nombre de présents.
  Réponse 400 : à ne pas renvoyer. Tout autre échec : le téléphone garde le signalement et réessaie.
- `GET /signalements?soirees=ABCD,EFGH` (8 au plus) : la liste, ouverte à qui a le code de la soirée, même des jours après.
  Tant que la partie signalée tourne, son étape et ce qui était à l'écran sont masqués (`en_cours`) : ce peut être un secret.
- Base : une clé `signal:<soirée>:<id>` par signalement, jamais réécrite ni effacée. Base muette : gardés en mémoire, puis
  écrits dès qu'elle répond.

## Tirage des récipients (Nouvel An, préfixe `rcp_`)

Couche de soirée (`recipients.py` moteur pur, `recipients_couche.py`, chiffres `recipients_config.json`).
Chacun apporte un récipient à donner à quelqu'un qui boira dedans ; le tirage se fait **à l'avance**,
sur le code de la soirée, et sert encore le soir même (le code reste pris tant que le tirage existe).
Le métier du badge est purement visuel, sans effet en jeu.

- Page `tirage.html` du site, connexion `/ws-soiree/{code}/{nom}?page=tirage`.
- Le métier est **facultatif mais demandé** (un métier du catalogue, ou `autre` avec son intitulé `libre`) : le receveur
  en a besoin pour choisir le récipient, et l'organisateur reçoit la liste. `metier_ok` (faux si non indiqué) dans chaque participant de `rcp_etat`.
- `rcp_creer` (l'organisateur, crée la couche), `rcp_rejoindre`, `rcp_badge`
  (`metier` : identifiant du catalogue du site, `libre` : libellé ≤ 28 car., `photo` : data URL JPEG/WebP
  ≤ 14 000 car., `""` pour l'effacer), `rcp_renommer {nom, qui?}` (changer son prénom, ou celui de `qui` pour l'organisateur : même place, même receveur, refusé si déjà pris, `/` remplacé par `-` ; `rcp_renomme` à l'ancien prénom, et `renomme_en` dans `rcp_moi` d'un téléphone qui revient avec l'ancien), `rcp_quitter` (avant le tirage), `rcp_vu` (« j'ai découvert mon tirage »), `rcp_etat`.
- Organisateur seulement : `rcp_exclure {nom}` (avant le tirage), `rcp_hote {nom}` (passer la main),
  `rcp_tirer` (3 à 20 inscrits), `rcp_annuler` (retour aux inscriptions, tirage perdu),
  `rcp_desister {nom}` (après le tirage, avant la révélation : la chaîne se raccorde, seul celui qui lui donnait change de
  receveur, `receveur_change` dans son `rcp_moi`), `rcp_revenir {nom}` (il reprend sa place ; `absents` dans `rcp_moi` de l'organisateur),
  `rcp_reveler` (paire suivante), `rcp_tout_reveler`, `rcp_cacher` (révélation remise à zéro, tirage gardé), `rcp_fermer`.
- Tirage : une seule boucle au hasard (`secrets`) A → B → C → … → A : jamais soi-même, jamais d'échange
  A ↔ B. La révélation suit la chaîne. Inscriptions fermées après le tirage (l'organisateur annule pour ajouter quelqu'un).
- Envois : `rcp_etat` public (phase, participants avec badge et `vu`, paires déjà révélées), `rcp_moi`
  privé (mêmes clés pour tous : `donne_a` = SON receveur seulement), `rcp_paire` à chaque révélation,
  `rcp_arrivee`, `rcp_tirage_fait`, `rcp_tirage_annule`, `rcp_erreur`.
- Métiers et photos **cachés** aux autres jusqu'à la révélation (`metier`/`photo` à `null` dans `rcp_etat`) : chacun reçoit
  son badge (`badge`) et celui de son receveur (`donne_a_metier`, `donne_a_libre`, `donne_a_photo`) dans `rcp_moi` ;
  l'organisateur seul reçoit la liste (`metiers`, `null` pour les autres). Une paire révélée dévoile les deux badges.
- Pas d'onglet dans les jeux (`en_cours` faux). Les métiers déjà dévoilés sont repris dans `GET /soiree/{code}` (`badges` : prénom → métier).
- Identité = prénom (comme partout) : un prénom tapé autrement (casse, espaces) retrouve son tirage.
  Sauvegardé (`stockage.py`) et oublié 45 jours après sa création ou à `rcp_fermer`.

## Enquête (jeu fil conducteur)

- `enquete.py` : moteur pur (salle d'attente, portraits, réglages, tirage secret, ouverture, fin).
- `enquete_couche.py` : la couche « enq » de la soirée. `enquete_config.json` : tous les chiffres.
  `enquetes/*.json` : un pack par univers (ajouter un univers ne touche pas au moteur).
- Connexion dédiée `/ws-soiree/{code}/{prénom}` : les couches parlent aux joueurs par ici, à côté de
  leur place à une table (la page de l'Enquête s'ouvre par-dessus un jeu sans lui voler sa connexion).
- Points d'enquête (PE, table `pe` de `enquete_config.json`), gagnés aux jeux comptés à cette vitesse :
  - Kinito 1 toutes les 3 manches non perdues, Buckshot 1 au moins pénalisé de la manche, Cal 12 et Undercover 1
    par victoire, BeerBattle 2 par victoire ;
  - au temps (`palier`) : 1 PE par quart d'heure de partie à **chaque** joueur de la table, plus `bonus_victoire` aux
    gagnants : 2 à Picopoly, au Casino, à La Tournée et à Royaumes ; 1 au Loup-Garou, à Pichenette FC, au Juste
    Pinte, à Qui de nous ? et aux auteurs des meilleurs dessins du Gribouillophone (événement `meilleur`, sans
    perdants ni animation de défaite). Une partie finie ne compte plus
    (`fini` de la table) : rester sur l'écran de fin ne rapporte rien.
  - Avec un bot à la table (`bots` de la table et de l'événement), rien ne compte, même s'il part avant la fin.
- Témoin anonyme : toutes les `bonus_toutes` secondes (± `bonus_alea`), un indice offert à un joueur
  tiré au sort, tueur compris, jamais deux fois de suite le même. Hors plafond horaire.
- Contre-expertise (`enq_expertise`, paiement `pe` ou `gorgee`) : tampon permanent « authentique » ou
  « falsifié » sur un indice lu de son archive ; compte comme une consultation (même chrono).
- Sabotages (tueur seul, `enq_charge` puis `enq_sabotage`) : fausse piste (remplacement du prochain
  indice de la cible, ou détournement du prochain Témoin), interception (pli retenu 10 min), écoute
  (dernier indice de la cible), fausse rumeur (une par partie, sur un innocent). 3 charges au plus,
  délai entre deux sabotages, détection qui baisse avec le temps ; l'annonce « interférence » et la
  fausse rumeur sortent après un délai aléatoire. Rumeurs ambiantes (`rumeurs_toutes`) en bruit de fond.
  La console (`console` dans la vue privée) vaut `None` pour tous les autres.
- Événements d'ambiance (programme secret tiré au lancement, nombre et durée selon la vitesse, jamais
  deux à la fois ni deux fois de suite le même) : coupure (archive verrouillée, plis illisibles,
  détection /2), découverte (indice vrai publié à tous), alerte (délai d'accusation /2, gorgées
  d'accusation ratée x2), brouhaha (rumeurs plus fréquentes, une fausse rumeur gratuite), interrogatoire
  (2 joueurs désignés : `enq_repondu` devant tous, ou `enq_refuser` et des gorgées ; le silence jusqu'au bout compte comme un refus), marée (PE doublés).
- Gorgées : vitesse x dosage (doux 0,5, normal 1, corsé 1,5), unité libre (mode sans alcool). Plafond
  par heure et par joueur (sans par défaut, ou 6, 12, 20) : au-delà, chaque gorgée non bue devient 1 min de handicap
  (archive et accusations bloquées). Récap de fin : gorgées bues et converties par joueur.
- Pénalités visibles par tous (`gorgees_publiques`, activé par défaut) : chaque gorgée imposée apparaît
  dans l'état public (`penalites`) jusqu'à ce que le joueur confirme (`enq_bu`). Contrepartie : on sait
  qui a raté une accusation (jamais son contenu). Un sabotage ne fait jamais boire le tueur.
- Trois univers (`enquetes/manoir.json`, `station.json`, `velvet.json`) : 8 lieux, 8 armes, 12 portraits,
  plan (avec `decor` pour le thème 3D du site), textes du narrateur. Validés au chargement (textes complets,
  modèles qui se remplissent) ; contractions « de le » -> « du » après insertion d'un nom.
- Vitesse Démo (10 min) pour tester seul : chronos courts, 3 événements d'1 min, PE automatiques pour tous
  (`pe_auto_heure`), joueurs fictifs qui jouent toutes les `tic_bots` secondes.
- Joueurs fictifs (`enq_bot_ajouter` / `enq_bot_retirer`, hôte, salle d'attente) : pour tester seul.
  Ils gagnent `bot_pe_heure` PE par heure et jouent avec `jouer_bot`, qui ne voit que ce qu'un vrai joueur
  verrait (ses plis, les découvertes, le retour de ses accusations, déduit façon Mastermind). Le même
  moteur sert au simulateur `tests/simulation.py`.
- Stock d'indices vide : ceux déjà donnés aux autres circulent (`_circulants`), sinon plus rien n'arrivait dès la moitié de la partie.
  « Dossier épuisé » seulement quand plus personne ne peut rien apprendre.
- Équilibre (simulation, 4 PE/h) : l'entraide pèse plus que tout, sans elle le tueur gagne toujours. En Soirée, il gagne à
  50 % d'entraide 54 % (4 joueurs), 49 % (6), 32 % (8), 30 % (12) ; à 25 %, 53 % (6) et 67 % (8). Marathon à 12 : 7 %.
- Non-fuite : l'état public n'a jamais la solution ni le tueur avant la fin ; la vue privée a les
  mêmes clés pour tous ; solution et console factices, de même forme, pour les enquêteurs
  (`tests/enquete_essai.py`, `tests/non_fuite_essai.py`).

## Casino (roulette, blackjack, poker, préfixe `cs_`)

- 1 à 8 joueurs, tous à la même table, 1000 jetons chacun. Règles dans `casino.py`, réseau et minuteurs dans `jeux/casino.py`.
- `cs_demarrer` : `intensite` (`doux`, `normal`, `corse` ; `normal` si absent ou inconnu), rappelée dans `cs_etat`.
- **Gorgées** (`CS_INTENSITES`) : rien sous 50 jetons perdus (100 en doux), puis 1 par tranche entamée de 200 / 100 / 50, 3 / 6 / 10
  au plus ; 1 à distribuer par 400 / 200 / 100 gagnés. Mesuré avec les bots à la roulette, par heure et par joueur :
  environ 17 bues en doux, 55 en normal, 75 en corsé (115 avec l'ancien barème, qui faisait boire dès 10 jetons).
- **Temps** : 30 s pour miser et pour jouer au blackjack, 20 s pour parler au poker. Le poker est conseillé jusqu'à 5
  joueurs (`regles.poker_conseil`) : c'est un conseil affiché, pas une limite.
- **Retour au hall** (`cs_hall`) : un vote, à plus de la moitié des présents (`votes_hall`, `votes_requis`). Revoter retire sa voix.
  On vote quand on veut ; la table bouge entre deux coups. Une voix s'efface à la fin du coup suivant. Les bots suivent le premier vote.
- **Blackjack** : tout le monde joue en même temps, chacun à son chrono (`limites`, `courantes` dans l'état). `cs_etat` part donc
  joueur par joueur : `delai`, `table.courant` et `main_courante` sont ceux du destinataire ; `table.a_jouer` donne tous ceux qui jouent encore.
- **Tournoi** (`cs_demarrer` avec `mode: "tournoi"`, 2 joueurs au moins) : 20 min dès la première table choisie, le coup en cours se
  finit, puis `phase: "fin"` et `tournoi.gagnants`. Blinds du poker : 10/20, 20/40, 30/60, 50/100, 100/200, un cran toutes les 4 min
  (la mise minimum après le flop suit la grosse blind).
  Gagne le meilleur bilan (jetons moins recharges) parmi ceux qui ont joué au moins la moitié des coups, même déconnectés à la fin : sinon, ne jamais miser
  serait la meilleure tactique. Signalé comme une `victoire` (profils : une partie, Enquête : bonus), sans compter coup par coup.
  Toute la table partie : le chrono du tournoi attend le premier retour.
- **Coupures** : au poker et au blackjack, qui revient retrouve un chrono entier, une seule fois par décision (wifi qui saute en boucle).

## Undercover

- 3 à 15 joueurs. Civils (même mot), Undercover (mot proche, sans le savoir), Mr White (aucun mot).
  Les indices se donnent **à l'oral** : la page gère la lecture du mot, l'ordre de parole, le vote, le mot
  de Mr White, les gorgées et les points.
- `uc_demarrer` : `famille` (`classique`, `trash`, `melange`), `undercover` et `white` (nombre de chaque).
  Réglage conseillé par `uc_repartition(n)` ; un réglage invalide (aucun infiltré, ou pas plus de Civils
  que d'infiltrés) est remplacé par le conseillé.
- Actions : `uc_pret`, `uc_fini` (l'orateur a parlé), `uc_voter` (`cible`, modifiable jusqu'à la fin du
  compte à rebours), `uc_prolonger` (« +1 min », voir « Fin d'un vote oral »), `uc_deviner` (`mot`, Mr White éliminé), `uc_parier` (voir « Pari des éliminés »). Égalité : les ex aequo redonnent un indice, revote, puis
  le sort. Le mot de Mr White tolère accents, articles, pluriel et une ou deux fautes, mais pas le mot
  de l'Undercover.
- Secret : `uc_etat` n'a jamais les mots ni les rôles des vivants avant la fin ; chacun reçoit son mot
  par `uc_mot`. Les points (2 / 6 / 10) et les paires déjà jouées suivent d'une partie à l'autre du salon.

## Pari des éliminés (Undercover et Loup-Garou, règle dans `paris.py`)

- `uc_parier` / `lg_parier` (`cible`) : un éliminé parie sur le prochain à sortir au vote. Un pari posé ne change plus.
  Bon : il donne 1 gorgée à qui il veut, à l'oral. Faux : il la boit (`UC_GORGEES_PARI`, `gorgees.pari`).
- Undercover : pendant les indices et le vote, réglé à l'élimination (`elimination.paris`). Loup-Garou : pendant le
  débat, réglé au verdict (`annonce.paris`) ; si personne ne sort, les paris sont annulés sans gorgée.
- Secret : l'état public dit qui a parié (`a_parie`), jamais sur qui, car un fantôme connaît les rôles. Chacun ne
  reçoit que son pari (`pari` dans `uc_mot` et `lg_secret`).

## Fin d'un vote oral (`scrutin.py`, Undercover et Loup-Garou)

- Tous les présents ont voté : compte à rebours de 5 s (`DELAI_CLOTURE`), pendant lequel on peut changer d'avis.
- Il ne manque qu'un absent (téléphone en veille, coupure) : la table l'attend 20 s (`DELAI_ABSENT`). S'il a déjà
  manqué son tour, on ne l'attend plus jusqu'à son retour (`oublies`). À Undercover, un orateur absent a aussi 20 s
  (`UC_DELAI_PAROLE_ABSENT`) avant que son tour de parole saute.
- « +1 min » (`uc_prolonger`, `lg_prolonger`, par un vivant) : deux fois par scrutin. Demandé pendant le compte à
  rebours, il l'arrête ; le prochain vote le relance.
- Va-et-vient : un téléphone qui part et revient sans arrêt ne rend du temps à la table que deux fois par attente
  (`RALLONGES`), sinon chaque retour repoussait l'échéance et la partie se figeait. `rallonge` applique la même règle
  au Mime, à Qui de nous ?, au Juste Pinte, à la parole d'Undercover et à la nuit du Loup-Garou.
- État public `scrutin` : `cloture` (`vote`, `absent` ou null), `pause`, `prolongations` (restantes).
- Les pages gardent l'écran allumé pendant la partie (`commun/salon.js` du site, si le téléphone l'accepte).

## Gribouillophone

- Nom affiché « Gribouillophone » ; les identifiants restent `telephone` (registre, page `telephone-jeu.html`,
  fichiers `telephone*.py`) et le préfixe `td_`, pour ne pas casser les liens et les parties en cours.
- 3 à 8 joueurs, page `telephone-jeu.html` (2D, portrait). On écrit, on dessine, on devine ; à la fin chaque
  album est révélé étape par étape. Toutes les valeurs (minuteurs, tailles, gorgées) sont dans
  `telephone_config.json`. Pas de plafond de gorgées. Trois modes (`mode`) :
  - `normal` : phrase, dessin, description, dessin… ;
  - `knockoff` : une seule phrase de la banque pour tous les albums (`source` ignorée), puis uniquement des
    dessins ; dès la 2e étape, le dessin précédent n'est visible que `visionnage` secondes (5 / 8 / 10 s) puis
    on le recopie de mémoire, avec un temps de dessin qui baisse à chaque étape (x `decroissance`, jamais sous
    `minimum`). Jusqu'à N étapes ;
  - `speedrun` : comme Normal avec des minuteurs très courts (dessin 8 / 12 / 15 s) et 4 étapes par défaut ;
    à chaque étape, l'album de chacun est tiré au hasard (jamais un album déjà touché, tous jouent).
- `td_demarrer` : `vitesse` (`flash`, `normal`, `long`), `source` des phrases de départ (`libre`, `banque` :
  l'étape 0 est sautée, `mixte` : le champ est prérempli par la banque, `potes` : comme `banque`, avec les prénoms de la table), `mode`, `etapes` (nombre pair, arrondi au-dessus :
  un album finit toujours sur une phrase. Au plus N-1 à nombre impair de joueurs ; à nombre pair, N-2 si chacun écrit sa phrase, N avec `banque` ou `potes` ; 1 à N en Knock-Off ; défaut : le maximum, 4 au plus en Speedrun). Celui qui lance est l'**hôte** (`hote`) ; s'il part, le premier
  présent le remplace.
- Rotation : N albums ; à l'étape k le joueur i travaille sur l'album (i + k) % N (Speedrun : tirage). Personne
  ne passe deux fois sur un album : on ne dessine ni ne décrit jamais la suite de sa propre phrase. Étape 0 : phrase,
  impaires : dessin, paires : description. L'étape finit quand tous les présents ont envoyé, ou à
  l'échéance (+ `delai_grace`) : ce qui manque est rempli par le brouillon, sinon page vide ou « ... ».
- Messages : `td_contribuer` (`contenu` : texte de 80 caractères au plus, ou dessin ; `auto: true` quand la
  page envoie seule à zéro, coûte 1 gorgée seulement si la page est vide ; `etape` : facultatif, l'étape visée, un envoi arrivé
  pendant l'étape suivante est ignoré), `td_brouillon` (gardé pour une coupure, rien n'est
  diffusé), `td_suggestion` (une autre phrase de la banque, réponse privée `td_suggestion`), `td_reveler`,
  (hôte), `td_suivant`, `td_auto` (`actif`) réservés au meneur (`revelation.meneur` : le joueur dont c'est l'album,
  l'hôte s'il est parti) et à l'hôte ; si rien ne bouge pendant 45 s (`revelation.relais`), `td_etat.relais` passe à vrai
  et n'importe quel joueur peut lancer ou faire avancer, `td_voter` (vote final : `album` + `cible`), `td_reaction` (`emoji` parmi la
  liste de la config, `album` et `cible` = contribution visée, la dernière dévoilée par défaut ; diffusé en `td_reaction`).
- Dessin : liste de traits `{"c": couleur 0..7 (8 = gomme), "e": épaisseur 0..2, "p": points}`. Les points
  sont encodés 2 caractères base64url par coordonnée (x puis y, cadre 400 x 300). Au plus 200 traits et
  2500 points : le dessin tient dans un message de 16 Ko. Aucune image n'est acceptée.
- Phases (`td_etat.phase`) : `etape`, `pret` (l'hôte lance la révélation), `revelation`, `resultat_album`
  (la contribution qui a fait réagir le plus de monde, pas soi-même ; seuls les nombres sont publics), `vote_final` (dessin le plus mal compris, parmi
  un seul par album : `candidats`, celui dont la description suivante ressemble le moins à la phrase d'avant),
  `fin` (`resultats`, `final`).
- Secret : `td_etat` ne contient que l'album en cours de révélation, jusqu'à la contribution dévoilée ;
  chacun reçoit par `td_tache` la SEULE contribution précédente de son album. En Knock-Off, `td_tache` a `copie` et `vision` (secondes de
  visionnage restantes) ; passé ce délai, le serveur ne renvoie plus le modèle (une page rechargée non plus). Tous les albums (`td_galerie`)
  ne partent qu'au vote final.
- Gorgées (x1,25 / x1 / x0,75 selon la vitesse) : celle qui fait le plus réagir d'un album distribue 2, celle de la
  partie distribue 3, le dessin le plus mal compris boit 1, une page vide à la fin du temps boit 1
  (`td_gorgees` à chaque fois). Ce sont les valeurs sans niveau choisi. Avec un niveau (`niveau` dans `td_demarrer`,
  valeurs dans `niveaux_config.json`), ces doses changent selon la taille de la table, et en Moyenne et Hardcore chaque dessin que le suivant n'a pas compris (descriptions qui ne se
  ressemblent pas, `RESSEMBLANCE_COMPRIS`) fait boire son auteur à la fin de l'album (`incompris`, jamais en
  Knock-Off). `td_etat.doses` : ce qu'on boit vraiment.

## Royaumes (conquête, préfixe `sw_`)

Jeu de conquête de régions, 2 à 8 joueurs, page `conquete-3d-jeu.html`. Inspiré des mécaniques de
Small World (race + pouvoir, conquête, déclin, pièces) ; noms, textes et visuels sont originaux.
Toutes les valeurs sont dans `conquete_config.json` (valeurs de départ, à régler en test).

- **Cartes** : une par nombre de joueurs. Régions conquérables (`cartes` dans la config) : 18, 27, 36, 45, 54
  de 2 à 6 joueurs (9 par joueur, la règle de conception de l'extension officielle Realms), puis 60 et 66 à
  7 et 8 (un peu moins, pour rester jouable au doigt). La taille d'une région reste la même (`aire_region`) :
  l'île grandit avec le nombre de joueurs. Chaque carte est une île : régions aux frontières sinueuses
  (Voronoï relâché, frontières déplacées puis lissées, le même tracé partagé par les deux voisines), mer tout
  autour, lacs intérieurs plus nombreux et plus grands sur les grandes cartes (`eaux` : une entrée par
  cellule d'eau ; ni conquérables, ni voisines à travers l'eau). Terrain (plaine, forêt, colline, marais,
  montagne), marque (mine, source magique), `bord` = la région touche la mer. Fabriquées une fois par
  `conquete_cartes.py` (graine fixe) et vérifiées : terres d'un seul tenant, terrains à 1 près, voisines de
  terrains différents si possible, marques jamais voisines, au moins 30 % des régions au bord.
- **Combinaisons** : race (16) + pouvoir (20) tirés au hasard, pions = race + pouvoir, au moins 7.
  File de 6 : la première gratuite, 1 pièce par combinaison sautée (posée dessus, ramassée par qui la
  prend). `bannis` et `bonus_depart` dans la config ; mode `aleatoire` : 12 races et 15 pouvoirs par partie ;
  mode `decouverte` (prioritaire) : 11 races et 9 pouvoirs qui marchent tout seuls, pour une première partie.
- **Tour** : choisir une combinaison si on n'a pas de peuple actif ; puis étendre (conquêtes puis
  redéploiement) ou passer en déclin (fin du tour). Score de fin de tour : 1 pièce par région (actif et
  déclin) + bonus de race et de pouvoir. Partie en N tours par joueur (vitesse) ; égalité : le plus de
  régions, puis le sort. Premier joueur tiré au sort.
- **Pièces de départ** : 5 pour le dernier à jouer (`pieces_depart`), et `avance_par_rang` pièces de plus par joueur
  qui joue après soi (2 à 2 joueurs, 3 à 3, 2 à 4-5, 1 au-delà), parce que jouer tard rapporte plus. Mesuré avec les
  bots : à 4 joueurs, le premier gagnait 15 % des parties et le dernier 37 % ; avec l'avance, 26 % et 27 à 32 %.
- **Conquête** : coût = 2 + pions adverses + 1 en montagne + fortin + Titans − effets, jamais sous 1.
  Premier pas d'un peuple sur une région de bord, ensuite une voisine (Aérien, Marins, Souterrain, dragon :
  exceptions). Défenseur actif : perd 1 pion, récupère les autres en main ; peuple en déclin : perd tout.
  Dé de renfort (faces 0 0 0 1 2 3, tiré par le serveur) pour une dernière conquête (Furie : à tout moment).
- **Déclin** : 1 pion par région, plus de pouvoirs, 1 pièce par région. L'ancien peuple en déclin
  disparaît (sauf pouvoir Immortel).
- **Interprétations de la trame** : Revenants = en déclin, ils gardent les pièces de leur pouvoir ;
  Mages = relance auto d'un dé raté + 1 pièce par source magique (sinon les sources ne servaient à
  personne) ; Nomades = 2 régions gardées sans pion ; Immortel = ce peuple, une fois en déclin, ne
  disparaît jamais ; Souterrain = depuis une de ses montagnes, toutes les montagnes sont voisines ;
  Endurant = déclin après le score d'un tour où il a conquis. Fortins, camps et gardiens disparaissent
  au déclin.
- **Tours et vitesses** : en Soirée, 10 tours par joueur à 2-3 joueurs, 9 à 4, 8 à 5-6, 7 à 7-8
  (`tours_joueurs`, règle de l'extension officielle Realms prolongée à 7-8). Les vitesses multiplient ce nombre
  (`facteur_tours`, arrondi) et règlent le minuteur et les gorgées : Flash ×0,5 / 40 s / gorgées ×1,5,
  Express ×0,75 / 45 s / ×1,25, Soirée ×1 / 60 s / ×1, Marathon ×1,25 / 90 s / ×0,75. L'hôte peut imposer
  `tours` entre 3 et 15 ; hors bornes, on prend le conseillé (`reglage.tours_conseilles` dans `sw_demarree`).
  À 7 joueurs et plus, Flash par défaut.
- **Gorgées** (sans plafond) : région perdue, l'ancien occupant boit 1 (au plus 3 par tour d'attaquant) ;
  déclin, 2 à distribuer ; fin, le dernier boit 3 et le vainqueur distribue 5 ; option vengeance (3 tours
  adverses d'affilée à perdre des régions : 1 à distribuer).
- **Messages** : `sw_demarrer` (`vitesse`, `tours`, `aleatoire`, `decouverte`, `vengeance`, et `remplacer`). Actions du
  joueur dont c'est le tour : `sw_choisir` (`rang`), `sw_declin`, `sw_abandonner` (`region`, avant toute
  conquête), `sw_conquerir` (`region`), `sw_tenter` (`region`, dé de renfort), `sw_dragon` (`region`),
  `sw_fin_conquete`, `sw_redeployer` (`pions` : {région: nombre}, et selon le pouvoir `fortin`, `camp`,
  `gardiens`, `sabotage`, `emissaire`, `declin` pour Endurant). `sw_reaction` (`emoji`) : n'importe qui,
  n'importe quand. Le serveur envoie `sw_demarree` (carte, races, pouvoirs, réglage : au début et à la
  reconnexion) puis `sw_etat` après chaque coup, avec `possibles` (régions conquérables par le joueur
  actif et leur coût, calculées ici : la page ne refait jamais les règles). Événements : `sw_choix`,
  `sw_conquete`, `sw_de`, `sw_declin`, `sw_abandon`, `sw_sabotage`, `sw_score`, `sw_gorgees`,
  `sw_reaction`, `sw_fin`.
- **Minuteur** : à l'échéance (ou 3 s pour un joueur parti), le serveur finit le tour : combinaison
  gratuite si besoin, redéploiement sûr (pions en main vers les régions les plus exposées), score.
- Lien avec l'Enquête : points au temps de jeu et bonus de victoire (voir « Points d'enquête »).

## Le Juste Pinte (estimation, préfixe `jp_`)

- 2 à 12 joueurs, page `justepinte-3d-jeu.html`. Une question à réponse chiffrée par manche (fête, alcool,
  ciné et musique, bouffe, jeux de bar, insolite ; jamais une ville en particulier), chacun tape un nombre
  en secret. Toutes les valeurs sont dans `justepinte_config.json`.
- `jp_demarrer` : `manches` (5, 10 ou 15 ; défaut 10), `categories` (liste parmi `alcool`, `fete`,
  `culture`, `bouffe`, `jeux`, `insolite` ; vide = toutes). Les questions déjà posées ce soir dans le salon
  ne reviennent pas tant qu'il en reste. Au plus 3 questions d'année et 3 de degré d'alcool par partie
  (`limites` dans la config), sauf si les catégories choisies n'ont rien d'autre.
- Actions : `jp_repondre` (`valeur` : nombre, ou texte « 12,5 », modifiable jusqu'à la révélation ; réponse
  privée `jp_reponse`), `jp_suivant` (passer à la manche suivante quand tous les présents l'ont touché),
  `jp_distribuer` (`pour` : 3 index de joueurs présents, soi exclu, un même joueur peut revenir ; événement
  `jp_distribution`, et la révélation dure encore au moins 8 s).
- Phases (`jp_etat.phase`) : `question` (30 s, finit dès que tous les présents ont répondu), `revelation`
  (30 s, `question.reponse`, `question.info`, `resultat.lignes` : valeur, écart, rang, points, gorgées),
  `fin` (`final` : classement, gagnants, derniers). Événements `jp_revelation` et `jp_fin`.
- Classement par écart à la bonne réponse, ex aequo au même rang. Points 3 / 2 / 1, +1 « dans le mille »
  (5 % de la réponse, un an pour une année, ou la tolérance propre à la question).
- Gorgées : le plus loin boit 2, l'avant-dernier 1 dès 5 répondants, un présent sans réponse boit 2 ;
  « dans le mille » ne boit jamais, et le plus proche d'entre eux distribue 3 (à égalité, le premier à avoir
  répondu) à qui il veut (`resultat.distribution` : `joueur`, `nb`, `pour`, `egalite`) ; en fin de partie, le dernier au classement boit 3
  (seules ces gorgées de fin partent dans `signaler` : celles des manches sont déjà bues).
- Secret : `jp_etat` n'a ni la bonne réponse ni les réponses des joueurs avant la révélation.

## Qui de nous ? (vote social, préfixe `qn_`)

- 3 à 12 joueurs, page `quidenous-3d-jeu.html`. Chaque manche tire une carte « Qui de nous… » (« …finit la
  soirée en dansant sur une table ») ; chacun désigne en secret un autre joueur et parie sur le plus désigné.
  Toutes les valeurs sont dans `quidenous_config.json`, les cartes dans `quidenous_cartes.py`.
- `qn_demarrer` : `manches` (5, 10 ou 15 ; défaut 10), `paquet` (`gentil` par défaut, `epice` ou `melange`),
  `anonyme` (par défaut ; `false` = votes à découvert). Les cartes déjà tirées ce soir dans le salon ne
  reviennent pas tant qu'il en reste.
- Cartes écrites : hors partie, chacun envoie `qn_cartes` (`cartes` : 1 ou 2 textes de 5 à 90 caractères, liste
  vide = effacer, champ absent = relire les siennes). Réponse privée `qn_mes_cartes` (`cartes`, `nb` ou `refus`),
  et à tous `qn_nb_cartes` (`nb` seulement, jamais le texte). Elles remplacent autant de cartes tirées (paquet
  `perso`, au hasard s'il y en a trop) et sont effacées après la partie, jamais écrites en base.
- Actions : `qn_voter` (`cible` : index d'un autre joueur présent, `pari` : index de n'importe quel joueur,
  soi compris ; modifiable jusqu'à la révélation ; réponse privée `qn_vote`), `qn_suivant`, `qn_avouer`
  (`avoue`, et `pour` : 2 index si « Jamais » ; événement `qn_aveu`, la révélation dure encore au moins 8 s).
- Phases (`qn_etat.phase`) : `vote` (25 s, finit dès que tous les présents ont voté ; `a_vote` dit qui a
  voté, jamais pour qui), `revelation` (30 s, `resultat` : `compte` par joueur, `designes`, `paris` avec
  `bon`, `sans_vote`, `boit` par joueur, et `votes` (qui pour qui) seulement à découvert), `fin` (`final` :
  classement, gagnants, derniers, `titre` = le plus désigné de la partie). Événements `qn_revelation`, `qn_fin`.
- Carte « a déjà… » (`carte.aveu`) : chaque plus désigné répond (`resultat.aveux`). « J'avoue » : il boit ses 2.
  « Jamais » : il ne les boit pas et en donne 2 à qui il veut. Sans réponse, il boit.
- Le ou les plus désignés (ex aequo) boivent 2. Bon pari +1 point, mauvais pari 1 gorgée, présent sans vote
  1 gorgée. Fin : meilleur devin = plus de points ; le dernier au classement boit 2 (seules ces gorgées de fin
  partent dans `signaler`).

## Le Mime du comptoir (deux équipes, préfixe `mm_`)

- 4 à 20 joueurs, page `mime-3d-jeu.html`, identifiant `mime`. Trois manches avec les MÊMES mots : décrire, un seul
  mot, mimer. Toutes les valeurs sont dans `mime_config.json`, les mots dans `mime_mots.py`.
- `mm_demarrer` : `mots` (20, 30 ou 40 ; défaut 30, 40 à partir de 13 joueurs). Les mots déjà joués ce soir dans le
  salon ne reviennent pas tant qu'il en reste.
- Phases (`mm_etat.phase`) : `equipes` (90 s, au moins 2 joueurs par équipe), `pret` (40 s pour lancer son tour, 15 s
  si le téléphone est déconnecté), `tour` (40 s), `manche` (bilan, 25 s), `fin` (`final`).
- Actions : `mm_camp` (changer d'équipe), `mm_melanger`, `mm_lancer`, `mm_commencer`, `mm_trouve`, `mm_passer`,
  `mm_faute` (ces trois avec le `numero` du mot affiché, pour qu'un double appui ne compte qu'une fois), `mm_retirer`
  (enlever un mot compté par erreur), `mm_suivant`, `mm_abandonner` (avec le `numero` ; permis par `mm_etat.abandon`,
  quand il reste 3 mots au plus : le mot introuvable sort de la partie, sans point ni gorgée, et la manche peut finir).
- Le mot ne part qu'au joueur sur scène (`mm_mot`, privé). L'état public ne donne que les mots trouvés, déjà dits à
  voix haute, et le nombre de mots passés ou ratés.
- Gorgées : à chaque manche, chaque joueur de l'équipe derrière boit l'écart, 3 au plus ; une faute coûte 1 gorgée.
- Un retardataire rejoint l'équipe la moins nombreuse.
- Si les présents laissent passer 4 tours de suite sans les lancer (plus s'ils sont plus de 4), la partie s'arrête. Un tour
  lancé sans mot trouvé, ou manqué par un téléphone en veille, ne compte pas : une équipe entière peut dormir, l'autre joue.

## Le Baratin (fausses réponses, préfixe `ba_`)

- 3 à 12 joueurs, page `baratin-3d-jeu.html`. Une phrase vraie et absurde, avec un trou : chacun invente de quoi le boucher,
  puis cherche la vraie réponse parmi toutes. Chiffres dans `baratin_config.json`.
- `baratin_questions.py` : 176 questions en 7 catégories. Une ligne = catégorie, phrase (« ... » marque le trou), vraie réponse,
  variantes acceptées, 3 mensonges de la maison, le mot de la fin, la page où le fait a été lu (`SOURCES`). Une question
  ajoutée doit avoir sa source ; `tests/baratin_essai.py` vérifie le reste.
- `ba_demarrer` : `manches` (5, 7, 10 ou 15 ; défaut 7), `categories` (vide = toutes). Pas de question reposée le même soir
  dans un salon (`ba_memoire`).
- Phase `ecriture` (75 s, finit quand tous les présents ont écrit) : `ba_ecrire` (`texte`, 60 caractères au plus, `manche`).
  Trois envois au plus, pour qu'on ne cherche pas la vraie réponse par essais. Celui qui l'écrit est prévenu, lui seul
  (`ba_moi.trouve`) : 3 points, il ne vote pas, et doit encore inventer un mensonge. Fautes de frappe, accents et articles
  sont tolérés (`est_vraie`) ; deux mensonges pareils n'en font qu'un, avec deux auteurs (`pareil`).
- Phase `vote` (25 s, et 3 s par réponse) : `ba_etat.reponses` (textes mélangés, même présentation pour tous), `ba_voter`
  (`choix`, modifiable, jamais le sien). La maison complète à 5 réponses.
- Phase `revelation` (25 s, et 3 s par réponse) : `resultat.reponses` (`texte`, `vraie`, `auteurs`, `votes`), `ba_suivant`,
  `ba_distribuer` (`pour`). Chaque page joue la révélation de son côté. Puis `fin` (`final`).
- Points : 2 pour la vraie réponse, 1 par joueur piégé. Gorgées (`doses`) : `gorgees` tous les `coups` pièges (1 pour 1 par
  défaut), 1 sans réponse, 2 à distribuer pour celui qui piège le plus de monde (2 au moins), 2 pour le dernier à la fin.
- Secret : avant la révélation, l'état public n'a ni la vraie réponse, ni les auteurs, ni les votes. Chacun reçoit sa partie
  dans `ba_moi`.
- Grande Soirée : Le tuyau (objet, `ba_objet`) barre deux mensonges pour soi seul pendant le vote ; exploit à 3 joueurs piégés
  d'un coup ; critère bonus « Le baratineur ». Les doses sont estimées avec des bots, qui se font piéger plus que des gens.

## La Bombe (mots contre la montre, préfixe `bo_`)

- 3 à 12 joueurs, page `bombe-3d-jeu.html`, identifiant `bombe`. Une syllabe s'affiche, celui qui tient la bombe écrit un
  mot qui la contient, elle passe au suivant avec une autre syllabe. Tous les chiffres sont dans `bombe_config.json`.
- `bo_demarrer` : `bombes` (10, 15 ou 20 ; défaut 15, 20 en Grande Soirée). Phases (`bo_etat.phase`) : `depart` (6 s),
  `meche`, `explosion` (9 s), `fin` (`final`). Actions : `bo_proposer` (`mot`, et `passe` pour qu'un double envoi ne compte
  qu'une fois) et `bo_frappe` (ce qui se tape, montré aux autres, jamais enregistré).
- **La durée de la mèche est un secret** (14 à 50 s, le plus souvent vers 26) : `delai` vaut `null` pendant `meche` et aucun message ne la
  laisse deviner. `depuis` (temps écoulé) est public. `bombe_essai` et `bombe_navigateur` le vérifient.
- Celui qui reçoit la bombe a toujours 3 à 5 s devant lui. Celui qui se déconnecte avec la bombe la garde 6 s et peut
  exploser ; un absent est sauté. Le retardataire entre tout de suite, avec les points du dernier.
- Points : un mot 1, 9 lettres ou plus 2, et 3 à chaque autre présent quand la bombe explose. Gorgées (`doses`) : `explosion`
  (3) pour celui qui explose, `fin_dernier` (2) ; `toutes: k` = on ne boit qu'une explosion sur k, pour les petites tables.
- Syllabes : 705, en trois niveaux (111 faciles, 260 moyennes, 334 corsées) selon la fréquence des mots qui les
  contiennent, chacune avec des mots d'exemple. Elles se corsent au fil de la partie et ne reviennent pas d'une partie à l'autre.
- Dictionnaire : `bombe_mots.txt.xz`, 421 351 formes (pluriels, conjugaisons), 763 Ko, tiré du dictionnaire français de
  **Grammalecte (licence MPL 2.0)** par le paquet npm `dictionary-fr`. Accents, majuscules et tirets ne comptent pas. Il est
  gardé en un seul bloc de 4,8 Mo en mémoire. `python tests/bombe_dictionnaire.py` le refabrique.

## Les Enchères (préfixe `en_`)

- 3 à 12 joueurs, page `encheres-3d-jeu.html`, identifiant `encheres`. Un thème s'affiche, on annonce combien on peut en
  citer en 30 s, les autres montent ou défient, puis celui qui tient l'enchère cite à voix haute. Règles dans
  `encheres.py`, chiffres dans `encheres_config.json`, thèmes et mises de départ dans `encheres_themes.py` : le thème
  est un pluriel, qui se lit après un nombre. Les 6, 10 ou 15 lots durent environ 75 s chacun.
- `en_demarrer` : `lots` (6, 10 ou 15 ; défaut 10).
- Phases (`en_etat.phase`) : `enchere` (15 s pour ouvrir, puis 12 s après chaque annonce, 6 s au-delà de 40 s
  d'enchères), `pret` (5 s), `chrono` (30 s), `jugement` (12 s), `resultat` (12 s ou tout le monde prêt), `fin` (`final`).
- Actions : `en_encherir` et `en_defier` (avec `n` : un défi vise l'enchère affichée, pas une autre), `en_changer`,
  `en_compter` (le total, pas un « +1 »), `en_abandonner`, `en_voter`, `en_suivant`.
- L'ouvreur est le présent qui n'a rien fait depuis le plus longtemps. S'il se tait, il part d'office à la mise de
  départ et boit 1 : personne ne peut traverser la partie sans jouer.
- Désaccords : un greffier neutre compte, puis ceux qui ne sont pas dans l'affaire votent. Majorité ; à égalité ou sans
  vote, le compte fait foi. Un greffier qui se coupe est remplacé, son compte est gardé.
- Points : tenue +3, ratée -1, défi gagné +2, défi perdu -1. Gorgées : ratée 2, défi perdu 2, tenue sans défi 1 pour
  chacun des autres, dernier de la partie 2.
- Celui qui doit citer s'est coupé : on l'attend 10 s, une fois, puis le lot est annulé.
- Rien n'est secret, sauf les thèmes à venir. Un retardataire a les points du dernier et enchérit aussitôt.
- Grande Soirée : objet Ristourne (2 réponses de moins quand c'est à soi de citer), exploit : tenir un défi à 10 ou plus.

## Le Petit Bac du comptoir (une lettre, cinq catégories, préfixe `pb_`)

- 3 à 12 joueurs, page `petitbac-3d-jeu.html`, identifiant `petitbac`. Valeurs dans `petitbac_config.json`, 159 catégories dans
  `petitbac_categories.py` : chacune a ses lettres à éviter, et une manche en tire cinq de cinq thèmes différents. K, Q, U, W, X,
  Y et Z ne sortent jamais ; H, I, J et O, une fois au plus par partie. Rien ne revient dans la soirée tant qu'il en reste.
- `pb_demarrer` : `manches` (4, 6, 8 ou 10 lettres, défaut 6).
- Phases (`pb_etat.phase`) : `lettre` (5 s, les catégories sans la lettre), `ecriture` (60 s), `controle` (feuilles dévoilées, 22 à
  36 s selon la table), `vote` (20 s, seulement si une réponse est contestée), `resultat` (20 s), `fin` (`final`).
- Actions : `pb_ecrire` (`manche`, `reponses`, au fil de la frappe), `pb_bac` (feuille pleine : les autres n'ont plus que 10 s),
  `pb_contester` (`groupe`, `oui` ; 2 au plus par joueur, 6 pour la table), `pb_voter` (`groupe`, `valable` ; l'auteur ne vote pas,
  celui qui conteste a déjà voté contre, une égalité garde la réponse), `pb_suivant` (`phase`), `pb_distribuer` (`pour`).
- Les feuilles restent au serveur jusqu'au contrôle : la table ne voit que le nombre de cases remplies (`remplis`). `pb_feuille`
  (privé) rend la sienne à une page rechargée.
- Deux réponses sont la même (`petitbac_mots.py`) à un article, un accent, un pluriel, une orthographe qui se prononce pareil ou
  une faute de frappe près (5 lettres au moins, sinon Mule et Moule se confondraient). Elles valent 1 point, une réponse unique 2.
- Gorgées : réponse refusée 1, contestation perdue 1, plus petite feuille 1, premier « Bac ! » avec cinq réponses valables 2 à
  distribuer, dernier de la partie 3.
- Grande Soirée : objet « Lettre de secours » (`petitbac_secours`, secret : une deuxième lettre vaut pour lui sur cette feuille),
  exploit « Carton plein » (cinq réponses uniques), étoile bonus « L'original ».
- Un retardataire part avec les points du dernier et joue dès la lettre en cours.

## Le Pacte (par deux, préfixe `pa_`)

- 3 à 12 joueurs, page `pacte-3d-jeu.html`, identifiant `pacte`. Toutes les valeurs sont dans `pacte_config.json`.
- `pa_demarrer` : `manches` (6, 10 ou 14 ; défaut 10). Les paires tournent, en évitant de refaire les mêmes.
- Phases (`pa_etat.phase`) : `nego` (45 s, 15 de plus à la première), `revelation` (un pacte à la fois, la plus petite
  cagnotte d'abord), `bilan` (20 s), `fin` (`final`) ; `attente` (60 s) s'il reste moins de deux présents.
- Actions : `pa_signer` (`choix` : `partager` ou `trahir`, modifiable tant que tout le monde n'a pas signé), `pa_parier`
  (l'indic : `paire`, `issue` : `partage`, `trahison` ou `double`), `pa_suivant`.
- Cagnotte = 2 + 2 par cœur des deux joueurs. Partage : moitié chacun. Une trahison : tout au traître, l'autre boit 2.
  Double trahison : rien, 3 gorgées chacun. Pas signé : 2 gorgées, et l'autre garde sa moitié.
- Confiance : 1 cœur au départ, 4 au plus. Partager en ajoute un, trahir les perd tous, sauf face à quelqu'un qui n'en
  a plus. Chaque cœur gardé vaut 3 points à la fin. C'est ce qui empêche « trahir à chaque fois » de gagner :
  `pacte_essai.py` compare huit façons de jouer, à relancer si un chiffre change.
- Nombre impair : un joueur est l'**indic**, à tour de rôle. Il parie sur un pacte (5, 6 ou 10 points ; raté, 1 gorgée).
- Toutes les 3 manches, sauf la dernière, une clause double les cagnottes (`clause`).
- Secret : signatures et pari ne partent qu'à leur auteur (`pa_choix`). `a_signe` dit seulement qui a signé.
- Grande Soirée : objet `pacte_avocat` (trahir ne coûte qu'un cœur, partager en rapporte deux), exploit à 20 points raflés.

## La Bourse du comptoir (acheter, vendre, mentir, préfixe `br_`)

- 3 à 12 joueurs, page `bourse-3d-jeu.html`, identifiant `bourse`. Toutes les valeurs sont dans `bourse_config.json`.
- `br_demarrer` : `seances` (8, 12 ou 20 ; défaut 20, environ une demi-heure ; 12 en Grande Soirée).
- Phases (`br_etat.phase`) : `marche` (55 s, 35 de plus à la première séance, 3 s dès que tous ont validé), `cloture` (8 s : les
  prix se dévoilent), `bilan` (20 s), `fin` (`final`) ; `attente` (60 s) s'il reste moins de deux présents.
- Actions : `br_ordres` (`cave` : les six quantités voulues, gardées à chaque appui, aucune diffusion), `br_valider` (`oui`),
  `br_rumeur` (`sens` : `monte`, `baisse` ou `krach`, `boisson`), `br_suivant`.
- Prix : mouvement tiré au sort (1, 3 ou 5) + pression de la table (2 au plus). Cher, il baisse plus souvent ; bradé, il monte.
- Tuyau : toujours vrai, sauf krach. Autant de hausses que de baisses, à tour de rôle entre joueurs.
- Dix bouteilles au plus en cave : c'est ce qui empêche le premier de s'envoler. Sous 50 €, le patron renfloue (1 gorgée).
- Rumeur : jugée sur le prix affiché, pas sur le tirage. Chaque suiveur rapporte 2 € si elle est vraie, 10 € si elle est
  fausse. Sans cet écart, dire vrai était toujours mieux. Fausse : 1 gorgée par suiveur, ou pour l'auteur si personne ne suit.
- Krach : `chaleur` est le risque en pourcent (60 au plus), il suit les achats nets de la table. Prix divisés par deux, 2 gorgées
  à qui garde des bouteilles. Un initié le sait avant (deux dès cinq joueurs).
- Toutes les 3 séances, une `actu` : deux tuyaux, une boisson bradée, prix doublement agités, silence, commissions doublées.
- Secret : tuyaux, argent, cave et ordres ne partent qu'à leur joueur (`br_prive`). Mouvements et krach restent au serveur.
- Équilibre : `bourse_essai.py` compare cinq façons de jouer et la part de mensonges, à relancer si un chiffre change.
- Grande Soirée : objet `bourse_carnet` (un tuyau de plus), exploits : tout vendre juste avant un krach, ou 60 € en une séance.

## Le Casse (braquer ensemble, puis se partager le butin, préfixe `ca_`)

- 3 à 12 joueurs, page `casse-3d-jeu.html`, identifiant `casse`. Chiffres, cibles, rôles et objectifs dans `casse_config.json`.
- `ca_demarrer` : `coups` (3, 4 ou 6 ; défaut 6, environ une demi-heure ; 3 en Grande Soirée, environ un quart d'heure).
- Phases (`ca_etat.phase`) : pour chaque coup, trois fois `salle` puis `obstacles`, ensuite `fouille` et `verdict` si quelqu'un
  s'est servi, `partage` et `mains` jusqu'à ce que la table soit vide ou que la police arrive, `bilan`, puis `fin` (`final`).
  `attente` s'il reste moins de deux présents.
- Actions : `ca_placer` (`obstacle`), `ca_choisir` (`choix` : `bosser` ou `servir`), `ca_montrer` (`cible` : un joueur à la
  fouille, un lot au partage, -1 pour personne ou rien), `ca_suivant`.
- Salle : la force d'un obstacle est secrète, chacun en connaît un morceau et le dit à voix haute. Un rôle compte double sur
  son obstacle, le guetteur repère un obstacle de plus. Obstacle raté : le lot est perdu, la police avance d'un cran.
- Bosser rapporte toujours une brique, même si le coup rate. Se servir en met trois en poche et retire une force à l'équipe : la
  table voit où ça a volé, jamais qui.
- Fouille : deux voix au moins. Coupable : ses poches reviennent sur la table, il boit et regarde le premier tour du partage.
  Innocent : il touche trois briques et ses accusateurs boivent.
- Partage : seul sur un lot, on l'emporte ; à plusieurs, celui qui a le moins ; à égalité, bagarre, et la police avance.
- Police au complet avant le partage : coup raté, seul le salaire est payé, donc le classement reste ouvert.
- Classement : briques, puis fois au boulot, puis moins de gorgées.
- Secret : objectif, forces repérées, choix et poches ne partent qu'à leur joueur (`ca_prive`). Les objectifs se dévoilent au bilan,
  une fois jugés.
- Équilibre : `casse_essai.py` compare les façons de jouer, à relancer si un chiffre change.
- Grande Soirée : objet `casse_plans` (les plans du bâtiment : toutes les forces de la salle), exploits : 16 briques en un coup, ou
  trois objectifs remplis. Étoile bonus « Les doigts de fée ».

## Black-out (construire des centrales, fixer son prix, préfixe `bl_`)

- 3 à 12 joueurs, page `blackout-3d-jeu.html`, identifiant `blackout`. Toutes les valeurs sont dans `blackout_config.json`.
- `bl_demarrer` : `annees` (3, 5 ou 7 ; défaut 7, soit 28 saisons, environ 40 minutes ; 3 en Grande Soirée). Un tour = une saison.
- Phases (`bl_etat.phase`) : `marche` (60 s, 40 de plus à la première saison, 3 s dès que tous ont validé), `cloture` (11 s : la
  vraie météo, puis les centrales appelées une à une), `bilan` (20 s), `fin` (`final`) ; `attente` (60 s) à moins de deux présents.
- Actions : `bl_ordres` (`prix` de 0 à 20, `construire` : rang de l'énergie ou `null`, gardés à chaque appui, aucune diffusion),
  `bl_valider` (`oui`), `bl_suivant`.
- Ordre d'appel : du moins cher au plus cher, jusqu'à couvrir la demande. À égalité, un MW chacun, le plus pauvre d'abord.
- Paiement : solaire et éolien passent en premier et touchent le prix de la dernière centrale appelée. Gaz et nucléaire touchent
  **le prix demandé par leur patron**. Ne pas les payer tous au dernier prix : en simulation, demander 0 € gagnait alors toujours.
- Gaz et nucléaire ne partent jamais sous leur coût. Le prix du gaz bouge de 6 à 12 € d'une saison à l'autre.
- Black-out si les centrales ne couvrent pas la demande : personne n'est payé, tout le monde boit. La demande grandit chaque année.
- Météo annoncée juste 6 fois sur 10, pic de consommation caché environ une fois sur cinq, une loi par an dès la deuxième année.
- Secret : prix, chantier et argent ne partent qu'à leur joueur (`bl_prive`), vraie météo et pic restent au serveur jusqu'à la clôture.
- Absent : ses centrales tournent à son dernier prix, il ne construit plus.
- Équilibre : `blackout_essai.py` compare des énergies et des façons de fixer son prix, à relancer si un chiffre change.
- Grande Soirée : objet `blackout_meteo` (la vraie météo), exploit : 120 M€ en une saison.

## Les Patrons de bar (tenir son bar mieux que la rue, préfixe `lp_`)

- 3 à 12 joueurs, page `patrons-3d-jeu.html`, identifiant `patrons`. Toutes les valeurs sont dans `patrons_config.json`.
- `lp_demarrer` : `semaines` (1, 2 ou 3 ; défaut 3, environ 40 minutes ; 1 en Grande Soirée). Un tour = une soirée, sept par semaine.
- Phases (`lp_etat.phase`) : `journee` (80 s, 25 de plus la première fois, 3 s dès que tous ont validé), `soiree` (12 s : surprise,
  coups bas, salles qui se remplissent), `bilan` (30 s), `fin` (`final`) ; `attente` (60 s) à moins de deux présents.
- La première semaine apprend le jeu : prix et fûts le lundi, équipe le mardi, concerts le mercredi, coups bas le jeudi, travaux le vendredi.
- Actions : `lp_ordres` (toujours l'ordre complet : `prix`, `futs`, `embauche`, `renvoi`, `concert`, `travaux`, `coup` {`id`, `cible`}),
  `lp_valider` (`oui`), `lp_suivant`, `lp_tournee` (`cible`), `lp_accuser` (`cible`).
- Trois publics : les étudiants vont au moins cher, les habitués au mieux noté, les mélomanes aux concerts. Trop cher partout : ils
  restent chez eux. On sert dans la limite des places et des pintes en cave.
- Refuser 5 clients ou plus : une demi-étoile en moins et on boit. Servir tout le monde : une demi-étoile de plus (3 étoiles au plus sans serveur).
- Coups bas anonymes, deux réussis au plus par victime et par soir, les autres remboursés à leur auteur. La victime peut accuser une fois.
- La meilleure recette offre une tournée à qui elle veut. Le dernier de la partie boit.
- Valeur d'un bar : la caisse, la moitié de la cave et des travaux, 20 € par étoile.
- Secret : ordres, caisse et cave ne partent qu'à leur joueur (`lp_prive`). L'auteur d'un coup réussi ne part jamais à la table, et
  la vraie foule reste au serveur jusqu'à l'ouverture. Les valeurs sont publiées chaque dimanche.
- Absent : son bar tourne à son dernier prix et se ravitaille seul.
- Équilibre : `patrons_essai.py` compare 18 façons de jouer, à relancer si un chiffre change.
- Grande Soirée : objet `patrons_voyante` (vraie foule et surprise), exploit : 450 € de recette en un soir. Étoile bonus « Le roi de la rue ».

## La Guerre des comptoirs (duels de cartes, préfixe `gc_`)

- 2 à 12 joueurs, page `comptoirs-3d-jeu.html`, identifiant `comptoirs`. Cartes, bars, paquets et chiffres dans `comptoirs_config.json`.
- `gc_demarrer` : `duels` (1, 2, 3 ou 5 par joueur ; défaut 3 ; 2 en Grande Soirée), `niveau`
  (`tranquille`, `facile`, `moyenne` par défaut, `hardcore`). Tous les duels d'une manche se jouent en même temps.
- Phases (`gc_etat.phase`) : `compo` (choisir 12 cartes sur 26 : 120 s, puis 45 s), `duels` (chaque duel a son chrono : 50 s par tour,
  65 au dernier), `bilan` (25 s), `fin` (`final`) ; `attente` (60 s) à moins de deux présents.
- Un duel : trois bars tirés parmi douze, un dévoilé à chacun des trois premiers tours. Six tours, N pièces au tour N. Quatre places par
  bar et par joueur. Les poses sont secrètes et simultanées ; celles de qui mène se révèlent en premier. Deux bars sur trois gagnent ; à
  égalité, la force totale départage.
- Les gorgées : une table par niveau (`niveaux` de `comptoirs_config.json`), publiée dans `gc_etat.doses` ; la Grande Soirée envoie ses propres doses.
- Un bar pris (`prise`) : à la fin des tours 1 à 5, passer devant dans un bar fait boire l'autre, et ceux qui ont parié sur lui. À égalité, le bar
  reste à son dernier meneur. `gc_etat.duels[].prise` donne le tour, les bars pris par côté et ce que chacun boit. Dose 0 en Grande Soirée.
- La mise : 2 points et les gorgées du niveau, doublée deux fois au plus. L'autre a 15 s pour suivre (`gc_repondre`), le silence vaut oui ; s'il
  abandonne, il perd la mise d'avant. Qui a doublé ne peut plus le refaire avant que l'autre l'ait fait.
- Actions : `gc_paquet` (`cartes`, `pret`), `gc_jouer` (`tour`, `poses` [{`u`, `bar`}] qui remplace tout, `pret`), `gc_doubler`,
  `gc_repondre` (`suivre`), `gc_abandonner`, `gc_parier` (`duel`, `cote`), `gc_suivant`.
- Nombre impair : le joueur sans duel, chacun son tour, parie sur un gagnant jusqu'au tour 3 (bon : 3 points, raté : `pari_rate`).
- Révélation : `gc_film` donne les étapes, avec les places et les totaux après chacune ; `gc_etat` suit. La page montre la suite à la fin du film.
- Secret : main, poses, pioche et paquet ne partent qu'à leur joueur (`gc_prive`). Une carte cachée au Clandestin part sans son nom.
- Absent deux tours, ou présent mais muet trois tours : forfait.
- Équilibre : `comptoirs_essai.py` vérifie qu'aucune carte et aucun paquet conseillé ne gagne trop, à relancer si un chiffre change.
- Grande Soirée : objet `comptoirs_antiseche` (la main d'en face), exploit : un duel gagné à la mise maximale. Étoile bonus « La grosse mise ».

## Le Faussaire (un tableau commun, un trait chacun, préfixe `fa_`)

- 4 à 12 joueurs, page `faussaire-3d-jeu.html`, identifiant `faussaire`. Chiffres dans `faussaire_config.json`, mots (9 thèmes) dans `faussaire_mots.py`.
- `fa_demarrer` : `manches` (3, 4 ou 6 tableaux ; défaut 4 ; 10 en Grande Soirée), `themes` (vide : tous).
- Phases (`fa_etat.phase`) : `annonce` (chacun lit son rôle, 20 s), `dessin` (25 s par trait), `vote` (75 s, `fa_prolonger` ajoute une minute),
  `devine` (30 s, seulement si le Faussaire est pris), `revelation` (40 s), `fin` (`final`).
- Tout le monde connaît le thème. Les artistes connaissent le mot, le Faussaire sait qu'il l'est. À 4 ou 5, trois traits chacun ; dès 6, deux.
- Pris s'il est seul en tête des voix. Il cherche alors le mot parmi huit du même thème. Points : bon vote 1 ; Faussaire pris, 1 à chaque
  artiste ; mot volé, 2 au Faussaire ; pas trouvé, 3 au Faussaire. Il vote aussi.
- Gorgées : pris 3 ; mot volé 1 par artiste ; pas trouvé 1 à qui a accusé un autre, et 2 à distribuer ; rien dessiné ou pas voté 1 ; dernier de la partie 2.
- Un trait : `fa_trait` (`cle`, `p`), même codage que le Gribouillophone, 900 unités d'encre. `fa_direct` relaie le trait pendant qu'il se fait
  (`jeux/direct.py`, sans attendre un téléphone lent) ; le serveur garde le dernier reçu et le pose si le temps s'écoule.
- Secret : le rôle et le mot ne partent que dans `fa_moi`, à leur joueur. Un vote reçu ne dit rien aux autres avant la révélation.
- Le rôle tourne sans être déductible : avoir été Faussaire rend moins probable de le redevenir, jamais impossible.
- Absent deux tableaux de suite : il n'est plus dans l'ordre de passage, jusqu'à son retour.
- Grande Soirée : objet `faussaire_loupe`, exploit : Faussaire sans une seule voix contre lui. Étoile bonus « La main sûre ».
## Le Curseur (deux équipes, préfixe `cu_`)

- 4 à 20 joueurs, page `curseur-3d-jeu.html`, identifiant `curseur`. Règles dans `curseur.py`, chiffres dans `curseur_config.json`,
  paires d'extrêmes dans `curseur_paires.py`. Une paire ne revient pas dans le même salon avant que la liste soit épuisée.
- `cu_demarrer` : `manches` (3, 4 ou 6 ; défaut 4, environ 16 min d'après les bots ; 10 en Grande Soirée). Une manche = un tour par
  équipe, le Malt (0) et le Houblon (1).
- Phases (`cu_etat.phase`) : `equipes` (90 s ; `cu_camp`, `cu_melanger`, `cu_lancer`), `indice` (90 s), `reglage` (75 s), `contre` (30 s),
  `revelation` (30 s ; `cu_suivant`), `fin` (`final`).
- `indice` : le Brasseur voit la zone et deux paires, en choisit une (`cu_choisir`, `carte`), dit son indice à voix haute, puis `cu_donner`.
- `reglage` : ses coéquipiers partagent une aiguille de 0 à 100. `cu_bouger` (`tour`, `pos`) repart à tous dans `cu_aiguille`, un message
  léger, sans renvoyer l'état. `cu_valider` porte le `coup` vu : si l'aiguille a bougé depuis, c'est refusé. Il faut plus de la moitié
  des présents ; tout déplacement efface les validations.
- `contre` : l'équipe d'en face parie (`cu_parier`, `cote` = `gauche`, `centre` ou `droite`), la majorité décide. À égalité de voix, on
  attend le chrono.
- Points : à 3 au plus de la zone 4, à 8 au plus 3, à 13 au plus 2, sinon 0 ; bon pari 1. Gorgées : hors de la zone 2 pour toute
  l'équipe ; en plein dedans 2 en face, sauf pari `centre` ; autre mauvais pari 1 ; équipe battue 2.
- Secret : la zone et les paires au choix ne partent qu'au Brasseur (`cu_moi`), et à tous à la révélation. Quatre tours sans que
  personne ne touche à rien : la partie s'arrête.
- Brasseur absent : 15 s, puis un coéquipier prend sa place avec une autre zone.
- Grande Soirée : objet `curseur_manometre`, exploit : meilleur Brasseur. Étoile bonus « Le transmetteur ».

## Le Coup de feu (coopératif, préfixe `cf_`)

- 2 à 12 joueurs dans la même pièce et la même équipe, page `coupdefeu-3d-jeu.html`, identifiant `coupdefeu`. Règles dans
  `coupdefeu.py`, chiffres dans `coupdefeu_config.json`, boutons et noms de commandes dans `coupdefeu_carte.py`.
- `cf_demarrer` : `difficulte` (`tranquille`, `normal`, `enfer`), qui ne change que la patience des clients. Environ 14 min.
- Phases (`cf_etat.phase`) : `briefing` (45 s le premier, 30 s ensuite), `service` (120 s), `tournee` (15 s, service parfait
  seulement), `bilan` (14 s), `attente` (moins de deux présents : le temps est gelé, 60 s), `fin` (`final`).
- Briefing : `cf_role` (cinq rôles, places limitées selon le nombre de joueurs), `cf_voter` (une amélioration payée par la caisse
  commune, ou `garder`), `cf_pret`. Un imprévu par service dès le deuxième, deux au dernier.
- Service : une commande s'affiche chez un joueur, ses ingrédients sont sur les postes des autres. `cf_appuyer` (`bouton`, `valeur`
  pour un dosage) sert la commande la plus pressée qui en a besoin. Pour rien : 1 point de moins, poste bloqué 3 s.
  `cf_pouvoir` (rôle), `cf_pousser` (fût vide). « Rester appuyé » n'est vérifié que par la page.
- Trop de clients partis (`limite`), ou moins de clients servis qu'il n'y en a en même temps : service raté, une vie en moins sur trois.
- Gorgées : service raté 2 pour tous ; parfait 3 pour qui la table désigne ; sinon 1 pour le plus maladroit ; bar fermé 3 pour tous.
- Secret : le poste et la commande ne partent que dans `cf_prive`. Le Chef de salle reçoit en plus les postes (`carte`). Les bots
  ne parlent pas : ce qu'ils crieraient est dans `cris`, visible de tous.
- Sans un geste pendant 25 s, on ne compte plus (`endormis`) : ses boutons ne sont plus demandés. N'importe quel appui, ou `cf_present`,
  le ramène.
- Points : 1 par ingrédient donné, 1 par ingrédient d'une commande à soi servie, 1 de moins par erreur. Ils font l'employé du mois et le
  classement en Grande Soirée. Objet `coupdefeu_tablier`, étoile bonus « La voix qui porte ».

## Les Épreuves éclair (mini-jeux de La Tournée enchaînés, préfixe `ec_`)

- 2 à 8 joueurs, page `eclair-3d-jeu.html`, identifiant `eclair`. Chiffres dans `eclair_config.json`. Les mini-jeux, la lecture
  des scores et la formation des équipes viennent de `tournee.py` : rien n'est recopié.
- `ec_demarrer` : `epreuves` (5, 10 ou 15 ; défaut 15, environ 11 min). Un mini-jeu ne sort pas deux fois dans une partie, et ceux
  de la partie d'avant sont évités.
- Phases (`ec_etat.phase`) : `presentation` (25 s au plus), `epreuve`, `resultats` (12 s, 18 s en fin de manche), `fin` (`final`).
  On passe à la suite dès que tous les présents ont touché le bouton (`ec_suivant`).
- `ec_score` : `score`, `gorgees` (raté payant du mini-jeu, plafonné) et `graine` de l'épreuve ; un score d'une autre épreuve est
  ignoré. Les scores restent au serveur jusqu'aux résultats. `ec_direct` : où en est chacun (`jeux/direct.py`).
- Points : 10, 8, 6, 5, 4, 3, 2, 1 selon la place, les mêmes à égalité, 0 sans score. La dernière épreuve compte double.
- En équipes : seulement `barman_bavard` et `tir_corde`, à 4, 6 ou 8 présents, une fois par manche au plus, jamais en finale ;
  chaque équipe touche la moyenne de ses places. Le Patron (un contre tous) est exclu : il ne donne pas un classement juste.
- Gorgées : le dernier de l'épreuve en boit 1, le dernier de chaque manche de cinq en boit 2 de plus.
- Un retardataire entre entre deux épreuves, avec les points du dernier des présents.

## Le Poste-frontière (un Douanier contre toute la file, préfixe `po_`)

- 4 à 10 joueurs, page `poste-3d-jeu.html`, identifiant `poste`. Règles dans `poste.py`, chiffres dans `poste_config.json`, identités
  inventées dans `poste_passeports.py`. Chacun est Douanier à son tour, les autres passent au guichet et répondent à voix haute.
- `po_demarrer` : `mode` = `tous` (une fois chacun, défaut), `court` (4 Douaniers tirés au sort), `double`, ou `soiree` (nombre de
  services selon la table, pour un quart d'heure de Grande Soirée). Un service dure environ 3 min à 8.
- File de 3 à 9 personnes (`roles` dans la config) : contrebandiers (3 lignes sur 6 illisibles, ils inventent), complice (connaît les
  contrebandiers, veut être arrêté), indic à partir de 7 joueurs (connaît un contrebandier), et des voyageurs. Autant
  d'arrestations au plus que de contrebandiers.
- Phases (`po_etat.phase`) : `papiers` (25 s, 45 au premier service), `guichet` (20 s par personne), `courrier` (10 s), `verdict` (35 s),
  `vengeance` (15 s, seulement si un contrebandier est arrêté et l'indic libre), `bilan` (25 s), `fin` ; `attente` à moins de 4 présents.
- Actions, toutes avec `service` : `po_pret`, `po_au_suivant` (`joueur`), `po_verifier` (`joueur`, `champ`), `po_denoncer` (`cible` ou
  `null`), `po_cocher` et `po_juger` (`cibles`), `po_accuser` (`cible`), `po_suivant`.
- Le registre (`po_verifier`) donne la vraie valeur à toute la table. Une réponse fausse ne prouve rien : un voyageur a le droit de
  mentir, il gagne 2 points s'il est arrêté.
- Lettre anonyme : chaque personne de la file peut en écrire une. Le Douanier n'en voit que le nombre, au verdict. Contre un
  contrebandier : 1 point (sauf pour le complice) ; contre un innocent : 1 gorgée.
- Points : contrebandier passé 3, complice arrêté 3, voyageur arrêté 2, indic 2 si son contrebandier est pris sans que lui soit arrêté ni
  démasqué. Douanier : 2 à 4 par contrebandier arrêté selon la table, -1 par innocent. `poste_essai.py` affiche l'équilibre des rôles.
- Secrets : `po_etat` ne contient ni rôle, ni ligne de passeport, ni auteur de lettre. Chacun reçoit sa part dans `po_prive`. Écrire une
  lettre ne prévient personne d'autre, sinon la table verrait qui vient d'écrire.
- Douanier absent : on l'attend 10 s, puis un autre prend sa place et il passera plus tard. Un absent est rappelé une fois, en dernier.
- Grande Soirée : objet `poste_papier` (secret : sa lettre compte triple), exploits : service sans erreur, ou deux passages en contrebande.

## La Tournée (party game plateau + mini-jeux, préfixe `tr_`)

- 2 à 8 joueurs, page `tournee-3d-jeu.html`. Trois plateaux dans `tournee_plateaux.json` (fabriqué par
  `tournee_plateaux.py`, ne pas le modifier à la main) : **La Terrasse** (`terrasse`, facile), **Le Pub** (`pub`,
  moyen, défaut), **La Cave** (`cave`, difficile). Construits comme les cartes de Mario Party : 82 à 89 cases,
  une grande boucle découpée en quartiers (la plage, la colline du phare, la butte, le cratère...), deux
  embranchements, un raccourci à péage (Pub, Cave), un gadget (bateau, tram, geyser, trappes), deux boutiques,
  au moins 4 cases objet et 7 ou 8 emplacements possibles pour la capsule (`capsule_possibles`). Chaque case a
  un `type` (`depart`, `pieces`, `piege`, `evenement`, `tournee`, `chance`, `duel`, `trappe`, `objet`,
  `boutique`, `peage`, `transport`), des `suivants` (deux = embranchement), une `zone` (le quartier), des
  coordonnées `x`, `z` (de -2,5 à 2,5) et une hauteur `y` (de 0 au bord de l'eau à environ 1 au sommet) pour le
  site, qui modèle autour un monde 3D en relief (`commun/mondes3d.js` : port ensoleillé, ville de nuit, caves
  volcaniques). Une boutique a un `nom` et un `stock` ; un `transport` (aller simple) et une `trappe`
  (aller-retour) ont un `vers`, le transport un `moyen` (`bateau`, `tram`, `geyser`). `python
  tournee_plateaux.py svg` dessine aussi chaque carte en SVG pour la vérifier. Chaque plateau a ses
  gains (`pieces`), ses gorgées (`boire`), ses événements de case, ses cartes chance et ses événements de plateau.
  La difficulté, c'est surtout les **retournements** : rien à la Terrasse ; vols de pièces, échanges de place,
  duels et coup de pouce au dernier au Pub ; à la Cave en plus, vol de capsule, duels pour une capsule, partage
  de toutes les pièces, trappes et videur. Valeurs communes dans `tournee_config.json`.
- **Le dé** va de 1 à 10 (`de.faces`). **Les objets** (`objets` de `tournee_config.json`, 3 au plus dans la poche,
  `poche_max`, publics comme dans Mario Party) : Double shot et Triple shot (2 ou 3 dés), Café serré (+3), Dé pipé
  (on choisit de 1 à 10), Taxi doré (juste avant la capsule), Chaises musicales (échange de place avec un joueur
  choisi), Main baladeuse (vole 5 à 10 pièces), Vide-poche (vole un objet), Verre renversé (piège posé sur sa
  case : le prochain autre joueur qui s'y arrête donne 10 pièces au poseur), Ange gardien (passif : bloque le
  prochain vol de pièces, d'objet ou de capsule) et Tournée offerte (un joueur choisi boit 2 gorgées). On en gagne
  sur une case `objet` (pris dans `objets_case` du plateau ; poches pleines : +5 pièces) ou en boutique.
  La Terrasse ne vend rien pour voler.
- `tr_demarrer` : `tours` (5, 10 ou 15 ; défaut 10), `plateau` (défaut : celui de la partie précédente du salon,
  sinon `pub`). Le dernier mini-jeu joué dans le salon n'ouvre pas la partie suivante.
- `tr_etat` : `carte` (le plateau complet : `id`, `nom`, `difficulte`, `cases`, `boire`...), `plateau` (liste des
  types, ancien format ; `carte` donne aussi `peage`, `capsule_possibles`, `faces`, `poche_max` et le catalogue
  `objets`), `positions`, `pieces`, `capsules`, `gorgees`, `capsule_case`, `prix_capsule`, `videur` (case du
  videur ou `null`), `bonus`, `evenement_plateau`, `des`, `des_detail` (les dés lancés), `options`, `choix`,
  `trajets` (la route déjà décidée ce tour), `objets` (les poches), `objet_tour`, `utilisations` (objets utilisés
  ce tour), `pieges_poses` (case -> poseur), `boutiques` et `achats` (phase `boutique`)...
- Début de chaque tour (sauf le premier) : à la Cave, le videur avance de 2 à 5 cases ; tous les `tous_les` tours,
  un événement de plateau (`evenement_plateau`, événement `tr_evenement_plateau`) : happy hour (pièces doublées),
  promo sur la capsule, tournée du patron, capsule qui bouge, partage des pièces, soldes en boutique...
- Un tour, quatre phases (`tr_etat.phase`), plus les duels, la boutique et les gorgées à distribuer :
  1. `des` (20 s) : d'abord, si on veut, un objet : `tr_objet` (`objet`, `cible` = indice d'un autre joueur pour
     les objets qui visent quelqu'un, `valeur` de 1 à 10 pour le dé pipé), un seul par tour, avant son dé
     (événement `tr_objet_utilise`). Puis `tr_lancer` (`des` = 1 ou 2, au choix à chaque tour ; absent : 1),
     tout le monde en même temps ; le serveur tire les dés de 10, plus un avec le Double shot, deux avec le
     Triple shot (événement `tr_de` avec `valeur` et `detail`). Le joueur avance jusqu'au premier embranchement de sa route :
     `options[joueur]` liste alors les routes (`chemin` jusqu'au prochain embranchement ou au bout du dé,
     `arrivee`, `libelle`, `type_arrivee`, `peage`) et il choisit par `tr_chemin` (`choix` = indice) ; un
     embranchement plus loin repose la question. Un péage trop cher n'est pas proposé. À l'échéance, dé et
     chemins au hasard.
  2. `deplacement` (2,5 s + `rythme` × (1 s par joueur + 0,18 s par case parcourue + 0,6 s par effet), sans action ;
     `deplacements.rythme` vaut 1 jusqu'à 4 pions, puis 4 / nombre de pions, 0,5 au moins : environ 15 s à 8 au lieu de 27) : on avance dans l'ordre des dés, du plus haut au plus bas.
     Passer par le départ : +5 pièces. Passer ou s'arrêter sur la capsule (20 pièces, 15 dans une partie en 5 tours :
     `capsule.prix_par_tours`) : achetée si on a de quoi (elle part
     sur un de ses emplacements, à 7 à 18 cases du joueur le plus proche si possible). Passer un `peage` :
     `peage` pièces. Passer devant le videur : fouille (−2 pièces) ; s'arrêter sur lui : retour au départ et
     gorgées. Puis un verre renversé posé par un autre (10 pièces pour lui), et la case d'arrivée : `pieces`,
     `piege` (pièces perdues et gorgées), `tournee` (gorgées à distribuer ; à deux, l'autre boit tout
     de suite : `cible`), `evenement`, `chance`, `duel` (contre un joueur au hasard, `adversaire` : il se joue après les
     déplacements), `trappe` (on ressort par
     l'autre), `transport` (on part au `vers`), `objet` (un objet gratuit). `deplacements.lignes` : dé, départ,
     chemin, arrivée, effets ; `deplacements.positions` : les positions finales. Événement `tr_deplacements`.
  2 bis. `duel`, un par un (consignes 4 s + durée du jeu + 4 s de marge) : `duel` = `{joueurs, jeu, faits, resultat}`. Les
     deux duellistes jouent le même jeu très court (`duel.jeux` de `tournee_config.json` : des mini-jeux en version
     `court`, même graine) et envoient `tr_duel` (`score`, une fois) ; les autres voient `faits`, jamais les scores. Puis
     `duel_fin` (4,5 s) : `resultat` = `{scores, gagnant, perdant, pieces ou capsules, boit}`. Le gagnant prend 5 pièces, ou
     une capsule à la Cave ; le perdant boit. Sans score, on perd ; égalité : rien ne se passe. Un duelliste coupé est
     attendu jusqu'à la fin prévue ; parti avant le début, le duel est annulé. Événement `tr_duel_fin`.
  2 ter. `boutique` et gorgées à distribuer, en même temps (la phase s'appelle `distribution`, 12 s, s'il n'y a pas de
     client). `a_distribuer[joueur]` = nombre de gorgées ; `tr_distribuer` (`cibles` = un indice de joueur par gorgée,
     jamais soi), une fois, compté dans `gorgees` ; sans choix à l'échéance, le hasard. Événement `tr_distribution`, puis
     2,5 s pour le lire avant le mini-jeu. `boutique` (15 s, seulement si quelqu'un est passé devant une boutique, a de quoi payer et de la place
     dans ses poches) : `boutiques[joueur]` = `{case, nom, stock: [{id, prix}]}` ; `tr_acheter` (`objet`, ou
     `null` pour ne rien prendre), une fois. Événements `tr_boutique` et `tr_achat`.
  3. `minijeu` (consignes 7 s + durée du mini-jeu + 6 s de marge) : `minijeu` = `{id, nom, regle, duree, sens,
     consignes, graine, equipes, gorgees_max}`, tiré dans `tournee_minijeux.json`, ni le dernier ni un de la moitié du catalogue la plus
     récemment jouée (`minijeux_recents`, gardé d'une partie à l'autre). Dès
     3 joueurs, 35 % des mini-jeux se jouent en équipes (`equipes` = deux listes : 2 contre 2, 1 contre 3, 3 contre
     5...). Les mini-jeux faits pour jouer ensemble (`format` du catalogue, `proba_ensemble` pour qu'ils sortent plus
     souvent) forment leurs propres groupes, envoyés dans `minijeu` avec `format` et `objectif` :
     `duos` (2 à 4 duos, un trio si le nombre est impair ; à 2 ou 3 joueurs, `equipes` est `null` et `ensemble` liste
     tout le monde, contre l'objectif), `equipes` (deux camps, égaux à un joueur près), `un_contre_tous` (la première
     équipe n'a qu'un joueur). Chaque téléphone joue en local avec la même graine, puis envoie `tr_score` (`score`, borné à
     `[0, max]`, une seule fois ; `gorgees` bues pendant le jeu, bornées à `gorgees_max`, jamais de cul sec ;
     réponse privée `tr_score_recu`). `a_joue` dit qui a joué, jamais son score. Événement `tr_minijeu`.
     Pendant le mini-jeu ou le duel, chaque téléphone montre aux autres où il en est avec `tr_direct` (`jeux/direct.py`) :
     envoi `{cle: graine, b: {v | n, m, e}, o: {...}}` (`b` : la bande des joueurs ; `o` : l'objet libre des jeux à plusieurs,
     lisible par `direct.lire(salon, graine)`), réception `{cle, j: {index: {b, o}}}`. Seul le dernier état compte, un
     téléphone lent en saute, et l'état de la partie n'est ni modifié ni renvoyé. Le score envoyé s'y affiche (`f: true`).
     Un joueur coupé pendant le mini-jeu, sans score, est attendu 10 s après sa coupure (`attente_coupure`) quand tous
     les autres ont fini ; revenu, il retrouve le délai normal. Jamais au-delà de la fin prévue.
  4. `resultats` (10 s, ou `tr_suivant` de tous) : `resultat_minijeu.lignes` (score, rang, pièces, gorgées du
     classement `boit`, gorgées du jeu `boit_jeu`, `equipe`) ; selon `sens` (`grand` : le plus haut gagne,
     `petit` : le plus bas). Chacun pour soi : 10 / 6 / 3 pièces, le dernier boit (`boire.minijeu_dernier`) ;
     sans score, on est dernier. En équipes : score d'équipe = moyenne de ceux qui ont joué
     (`bilan_equipes.moyennes`), l'équipe gagnante se partage 16 pièces, l'autre boit ; égalité : 3 pièces
     chacun. Duos : les meilleurs se partagent 16 pièces, ceux du milieu en gagnent 3, les derniers boivent
     (`bilan_equipes.gagnantes`). Tous ensemble : objectif atteint, 5 pièces chacun, sinon chacun boit
     (`resultat_minijeu.ensemble` = `{moyenne, objectif, reussi}`). Un contre tous : l'équipe gagne si son score moyen
     atteint l'objectif, sinon c'est le joueur seul. Événement `tr_resultats`.
- Fin (`final` : classement, gagnants, derniers) : classement aux capsules, puis aux pièces ; le dernier boit
  (`boire.fin_dernier` ; seules ces gorgées partent dans `signaler`). Événement `tr_fin`.
- Les 27 mini-jeux (un module `commun/minijeux/<id>.js` chacun sur le site) :
  - adresse et réflexes : Glisse-Pinte (`glisse_pinte`), Dégaine (`degaine`, le plus bas gagne, 2 faux départs
    = 1 gorgée), Remplis la pinte (`remplis_pinte`), Fléchettes (`flechettes`), Lancer de Cacahuètes
    (`cacahuete`), Pile de Sous-Bocks (`sous_bocks`), Le Rond Parfait (`rond_parfait`) ;
  - rapidité : Tape-Tonneau (`tape_tonneau`), Tire-Bouchon (`tire_bouchon`, temps, le plus bas gagne),
    Chasse-Mouches (`chasse_mouches`), Tranche-Citron (`tranche_citron`, bouteille = 1 gorgée, 2 au plus),
    Attrape-Glaçons (`attrape_glacons`, piment = 1 gorgée, 2 au plus) ;
  - esquive et survie : Sol glissant (`sol_glissant`, 1 point par dixième de seconde tenu, 10 par pièce ramassée), Saute-Tabouret (`saute_tabouret`), Plateau en équilibre
    (`equilibre`, on ne marque que dans la zone verte) ; les deux qui font tomber le plateau ou la pinte = 1 gorgée ;
  - mémoire et observation : Mémo-Cocktail (`memo_cocktail`), Paires de Sous-Bocks (`paires`, temps),
    Bonneteau (`bonneteau`), Le Bon Compte (`bon_compte`, écart, 3 ou plus = 1 gorgée), Le Bon Verre
    (`bon_verre`, temps). Dans ces deux jeux au temps (`paires`, `bon_verre`),
    ne rien faire y est toujours pire que chercher (commande pas servie : +8 s, paire oubliée : +10 s) ;
  - tête et rythme : L'Addition (`addition`, 3 erreurs = 1 gorgée), La Bonne Couleur (`bon_cocktail`), Le Bon
    Tempo (`tempo`, une tape à côté retire 3 points), Chrono-Mousse (`chrono_mousse`, compter 3, 5 et 7 s à l'aveugle, écart).
  - à jouer ensemble : Le Barman bavard (`barman_bavard`, duos : la recette de l'un est sur l'écran de l'autre, on se
    parle), Tir à la corde (`tir_corde`, deux camps : taper, puis tenir), Le Patron (`patron`, un contre tous : siphonner
    le fût sans se faire voir). Ils marchent aussi sans le direct entre téléphones.

  Ajouter un mini-jeu = une entrée dans
  `tournee_minijeux.json` (`equipes: false` s'il ne se joue jamais en équipes, `gorgees_max` s'il fait boire) et un
  module `commun/minijeux/<id>.js` sur le site.

## Loup-Garou (rôles cachés, préfixe `lg_`)

- 4 à 20 joueurs, page `loupgarou-3d-jeu.html`. Pas de meneur : le serveur fait le conteur, chacun joue
  sur son téléphone. Toutes les valeurs (délais, nombre de loups, gorgées, rôles automatiques) sont dans
  `loupgarou_config.json`.
- Les rôles portent leurs noms officiels (`LG_NOMS_ROLES`). Quatre identifiants datent de la première version et
  sont gardés : `cartomancienne` = **Voyante**, `videur` = **Salvateur**, `herboriste` = **Sorcière**,
  `braconnier` = **Chasseur**.
  - Camp des loups (la meute vote une victime chaque nuit, les loups se voient) : **Loup-Garou** (`loup`),
    **Infect Père des Loups** (`infect` : une fois par partie, `infecter: true` dans son `lg_nuit` ; la victime
    rejoint la meute au lieu de mourir, garde sa carte et le sait par `lg_converti`), **Loup Blanc**
    (`loup_blanc` : chasse avec la meute mais gagne seul ; les nuits paires, ou chaque nuit quand il ne reste que
    des loups, `solo` = un loup à dévorer ; dans ce dernier cas `solo` suffit, sans `cible`, et les autres loups
    n'ont rien à faire).
  - Village : **Simple Villageois** (`villageois`), **Voyante** (voit la carte d'un joueur par nuit, `lg_vision`),
    **Salvateur** (protège un joueur des loups, lui compris, jamais le même deux nuits de suite), **Sorcière**
    (potion de vie pour la victime des loups, potion de mort, une fois chacune), **Chasseur** (à sa mort, il abat
    un joueur), **Cupidon** (`cupidon` : nuit 1, `cible` + `cible2` = les amoureux, prévenus par `lg_amoureux` ;
    si l'un meurt, l'autre meurt de chagrin ; un couple loup + village forme son propre camp), **Petite Fille**
    (`petite_fille` : voit en direct les cibles de la meute, sans savoir qui vote ; chaque nuit 20 % de risque
    que les loups la repèrent, `lg_petite_fille`), **Ancien** (`ancien` : résiste à la première attaque des loups ;
    tué par le village, vote, Chasseur ou Sorcière, le village perd ses pouvoirs : `pouvoirs_perdus`),
    **Idiot du Village** (`idiot` : éliminé au vote, il est épargné, dévoilé, `idiot_revele`, et ne vote plus),
    **Corbeau** (`corbeau` : désigne un joueur qui aura 2 voix de plus contre lui au vote du lendemain, annoncé à
    l'aube), **Renard** (`renard` : flaire un joueur et ses deux voisins vivants, `lg_renard` dit s'il y a un loup ;
    sinon il perd son flair), **Enfant Sauvage** (`enfant_sauvage` : nuit 1, choisit un modèle ; si le modèle
    meurt, il devient loup), **Montreur d'Ours** (`montreur` : à l'aube, `grogne` si un voisin vivant est loup),
    **Chevalier à l'Épée Rouillée** (`chevalier` : dévoré, le premier loup vivant à sa gauche, index suivants,
    meurt à l'aube d'après, cause `rouille`), **Bouc Émissaire** (`bouc` : en cas d'égalité, c'est lui qui part),
    **Ange** (`ange` : gagne seul s'il meurt la nuit 1 ou au premier vote), **Chien-Loup** (`chien_loup` : choisit
    son camp avec `lg_pret` + `camp: "loups"|"village"`, village par défaut), **Sœurs** (`soeur`, 2 cartes) et
    **Frères** (`frere`, 3 cartes) qui se connaissent (`famille`).
  - Solitaires (venus des versions en ligne, seulement sur demande, chacun prend une place hors loups) :
    **Vampire** (`vampire` : camp des vampires ; les nuits impaires, `type_nuit: "vampire"`, ils mordent un joueur
    (sur un loup, la morsure échoue en silence pour ne pas trahir la meute), la proie la plus mordue devient vampire en secret à l'aube, garde sa carte mais perd son
    pouvoir, prévenue par `lg_converti` avec `cause: "vampire"` ; les vampires se voient, `vampires`, et voient les
    morsures en direct, `lg_morsure`), **Pyromane** (`pyromane` : chaque nuit il arrose un joueur, `cible`, ou il
    envoie `allumer: true` : tous les arrosés encore en vie brûlent à l'aube, cause `brule` ; `arroses` dans son
    `lg_secret`), **Assassin** (`assassin` : tue un joueur chaque nuit, cause `assassine` ; les loups ne peuvent pas
    le dévorer, sauf si, mordu par un vampire, il reste seul face à eux : sinon la partie ne finirait jamais). Le Salvateur protège aussi de la morsure et de l'Assassin, pas du feu.
  - **Capitaine** (option `capitaine` de `lg_demarrer`, automatique dès 9 joueurs) : élu au premier jour (phase
    `election`, `lg_voter`, on peut voter pour soi), sa voix compte double, il nomme son successeur en mourant
    (phase `succession`, `lg_tir` avec `cible` ; au hasard sinon).
- `lg_demarrer` : `loups` (nombre ; absent = automatique : 1 jusqu'à 7 joueurs, 2 jusqu'à 10, 3 jusqu'à 13, 4
  jusqu'à 16, puis 5 ; jamais plus d'un loup pour deux autres joueurs), `speciaux` (liste ; absent = selon le
  nombre de joueurs : Voyante dès 4, Salvateur 6, Sorcière 7, Chasseur 8, Cupidon 9, Petite Fille 10, Ancien 11,
  Infect 12, Idiot 13, Corbeau 14, Renard 15, Enfant Sauvage 16, Loup Blanc 17, Montreur 18, Chevalier 19,
  Bouc 20 ; Ange, Chien-Loup, Sœurs, Frères, Vampire, Pyromane et Assassin seulement sur demande), `capitaine` (booléen),
  `nuit_calme` (booléen ; absent = automatique à 8 joueurs : personne ne meurt la première nuit, `type_nuit` `calme`
  pour les loups et l'Assassin, potion de mort refusée). Infect et Loup Blanc
  prennent une place de loup (Loup Blanc : 2 loups au moins). Les autres sont Simples Villageois. La composition
  est publique (`composition`), les rôles non.
- Phases (`lg_etat.phase`) : `role` (30 s, `lg_pret`), `nuit` (50 s), `potion` (seulement si la Sorcière est dans la
  partie : 25 s si elle peut agir, sinon 5 à 9 s au hasard pour que la durée ne trahisse rien), `aube` (morts de la
  nuit, `lg_suivant`), `tir` (25 s, le Chasseur mort vise), `succession` (25 s), `election` (90 s, premier jour),
  `debat` (180 s), `verdict` (`lg_suivant`), `fin`.
- La nuit, **tout le monde en vie** envoie `lg_nuit` (`cible`) pour que personne ne se trahisse à la table ;
  `lg_secret.type_nuit` dit quoi faire : `meute` (réponse privée `lg_meute` à chaque loup), `vision`, `protection`,
  `renard`, `corbeau`, `cupidon`, `modele`, `vampire`, `pyromane`, `assassin`, `calme`, ou `suspect` (le « flair », compté en fin de partie). La nuit finit
  quand tous ont agi et que la meute est d'accord, ou à l'échéance : la victime est le choix majoritaire de la
  meute (égalité : le sort ; Cupidon et l'Enfant Sauvage absents : au hasard). `lg_potion` (`soin` : booléen,
  `poison` : index ou null). `lg_tir` (`cible`). `lg_voter` (`cible` : index d'un autre vivant, ou null = blanc ;
  modifiable, réponse privée `lg_vote`), `lg_prolonger` (« +1 min » de débat), `lg_parier` (fantôme, pendant le débat). Le plus désigné est éliminé s'il a plus de voix que les blancs ; égalité :
  personne, sauf le Bouc Émissaire.
- Plus aucun vivant connecté pendant 5 minutes (`DESERTE_MAX`), alors que des fantômes regardent encore : la partie
  s'arrête (`vainqueur` : `personne`), sans perdant ni gorgée.
- `lg_etat` (public) : `vivants`, `roles` (ceux des morts et de l'Idiot dévoilé, tous à la fin), `a_vote`, `attente`,
  `annonce` (aube : `morts` avec rôle, cause et `converti`, `corbeau`, `grogne` ; verdict : `votes` avec `poids`,
  `compte`, `blancs`, `elimine`, `accusateurs`, `idiot`, `bouc`, `corbeau` ; `tir`, `succession`), `tireur`,
  `capitaine`, `capitaine_option`, `idiot_revele`, `pouvoirs_perdus`, `corbeau`, `morts`, `gorgees`, `final`
  (`vainqueur` : `village`, `loups`, `loup_blanc`, `vampires`, `pyromane`, `assassin`, `amoureux`, `ange` ou
  `personne` ; `gagnants`, `perdants`, `roles`, `convertis`, `vampires`, `amoureux`, `flair`, `meilleur_flair`).
  `lg_secret` (privé, après chaque coup) : `role`, `vivant`, `converti`, `type_nuit`, `loups` (pour un loup),
  `meute`, `espion` (Petite Fille), `petite_fille` (loups, si repérée), `action`, `couple` (Cupidon), `vote`,
  `visions`, `flairs` et `renard_actif`, `dernier_protege`, `potions` et `victime` (Sorcière pendant la potion),
  `infection` et `infecter` (Infect), `solo_possible` et `solo` (Loup Blanc), `amoureux`, `famille`, `modele`,
  `chien`, `vampires` et `morsures` (vampires), `arroses` et `allumer` (Pyromane), `tous_roles`, `tous_convertis`
  et `tous_vampires` pour un mort. Événements `lg_nuit`, `lg_aube`, `lg_tir_attente`,
  `lg_tir`, `lg_succession_attente`, `lg_capitaine`, `lg_verdict`, `lg_fin`.
- Victoire : le village quand il est le seul camp en vie ; les loups (ou les vampires) dès qu'ils sont au moins
  aussi nombreux que les autres vivants, s'il ne reste qu'eux et le village (sinon il faut un seul camp en vie) ;
  le Loup Blanc, le Pyromane, l'Assassin ou le couple mixte seul ; l'Ange s'il meurt au premier tour. Gorgées :
  mort la nuit 2 (dévoré, brûlé, assassiné), abattu 2, éliminé au vote 2 (loup démasqué 3), mort de chagrin 2, chaque accusateur d'un innocent éliminé 1, en fin de
  partie 2 pour chaque joueur du camp perdant (seules celles-ci partent dans `signaler`). Ces chiffres sont les
  habituels ; le niveau choisi au lancement les change (`niveaux_config.json`, publiés dans `lg_etat.doses`, pari
  compris), sans qu'aucune dose ne dépende d'un rôle caché. Environ 12, 18, 28 et 60 gorgées par personne et par
  heure (bots, temps de réflexion multipliés par 5 ; à 4 ou 6 les parties très courtes font boire un peu plus).

## Pichenette FC (foot de comptoir à pichenettes, préfixe `pf_`)

- 2 à 8 joueurs, page `pichenette-3d-jeu.html`. Foot de table au tour par tour avec des capsules de bière
  (5 par équipe) et un bouchon en guise de balle, sur une table de bistrot. Pas d'écran principal : chacun
  joue sur son téléphone, son but en bas. Toutes les valeurs (délais, terrain, physique, gorgées,
  formations) sont dans `pichenette_config.json`. Le niveau de gorgées choisi au lancement change celles du but,
  du contre son camp, de la défaite et de l'objet Cul sec (`niveaux_config.json`, publiées dans `pf_etat.doses`) ;
  « moyenne » garde les gorgées habituelles (1, 2, 5 et 2), sauf à 3 joueurs où l'on boit plus, un des trois regardant.
- Équipes tirées au sort à chaque partie : **Les Blondes** (équipe 0, en bas, capsules 0 à 4, attaquent vers
  les y positifs) et **Les Brunes** (équipe 1, en haut, capsules 5 à 9). Nombre impair : le dernier arrivé à la
  table regarde (`spectateurs`) et entre dès qu'un autre joueur arrive ; puis chacun son tour : qui vient de
  regarder joue forcément le match suivant.
- `pf_demarrer` : `buts` (3, 4 ou 5 ; défaut 3), `mode` (`"pur"` par défaut, ou `"objets"`).
- Phases (`pf_etat.phase`) :
  - `formation` (45 s) : `pf_formation` (`attaque`, `defense` : identifiants parmi les 6 formations, `valider` :
    booléen ; n'importe quel joueur de l'équipe, la dernière demande gagne). L'attaque sert après avoir marqué,
    la défense après avoir encaissé et au premier coup d'envoi. Au chrono, les choix en cours valent.
  - `visee` (20 s) : les deux équipes visent en secret et en même temps. `pf_viser` (`tirs` : liste de
    `{palet, dx, dy, force}`, direction dans le repère du terrain, force de 0 à 1 ; `pret` : booléen) remplace
    les visées du joueur. En 1 contre 1, 2 capsules par joueur, sinon 1. Une capsule n'est tirée qu'une fois par
    tour (refus si un coéquipier l'a déjà prise). Une visée posée sans valider part quand même au chrono. La
    phase finit dès que tous les joueurs présents ont validé.
  - `tir` : toutes les capsules partent ensemble, le serveur calcule la physique (pas fixe de 4 ms, frottement,
    chocs entre disques, rebonds sur les bandes, les poteaux et les filets ; les capsules freinent plus que
    le bouchon : `frottement`/`amorti` pour elles, `frottement_balle`/`amorti_balle` pour lui) et diffuse `pf_tir` (`tir.images` :
    une image toutes les 40 ms, `[x0, y0, x1, y1, ...]` en millièmes de terrain, capsules 0 à 9 puis le bouchon ;
    `tirs` dévoilés, `but` : équipe qui marque ou null, `buteur`, `contre_son_camp`, `boit`, `passe`). La phase dure le
    temps du tir plus 2 s (3,5 s après un but), puis nouveau tour. Une capsule arrêtée avec le centre dans une
    cage est ressortie juste devant la ligne de but (première place libre ; dernière image du tir en plus).
    Belle passe (`tir.passe` : `{de, palet, vers, equipe}` ou null) : le bouchon finit sur une capsule de la
    même équipe, pas tirée ce tour, juste après une capsule tirée de cette équipe. Contrôle
    (`physique.controle_passe`, vrai par défaut) : le bouchon s'arrête alors collé à la receveuse, sans la pousser. Puis il pivote autour d'elle (quelques
    images en plus) pour se placer face au but adverse, ou le plus près possible si une capsule ou une bande gêne.
  - `fin` : `final` (`gagnante`, `gagnants`, `perdants`, `derniers`, `score`, `raison`).
- Durée : 8 min de jeu après le premier coup d'envoi (`match` dans la config ; `pf_etat.match` : `reste` en secondes,
  `but_en_or`). Au premier tir joué après le temps, l'équipe qui mène gagne (`raison` `temps`, sinon `buts`). À égalité,
  but en or (`but_en_or`) ; 3 min plus tard, l'équipe qui a le bouchon dans le camp adverse gagne (`terrain`).
- Forfait : une équipe entière partie depuis 60 s perd (`raison` `forfait`, `pf_etat.forfait` : `equipe`, `reste`).
  Toute la table partie : le temps de jeu et le forfait attendent le premier retour.
- Match suivant : chaque équipe reprend les dernières formations d'un de ses joueurs, chrono de 15 s au lieu de 45.
- But : le bouchon passe entièrement la ligne entre les poteaux. Chaque joueur présent de l'équipe qui encaisse
  boit 1 gorgée ; si la dernière capsule à avoir touché le bouchon est de cette équipe et a été tirée ce tour,
  son tireur boit 2 de plus (contre son camp). Replacement : formation d'attaque pour l'équipe qui a marqué,
  de défense pour l'autre, bouchon au centre. Première équipe à `buts_victoire` : chaque joueur de l'équipe
  perdante boit 5 gorgées (seules celles-ci partent dans `signaler`).
- **Mode objets** (`mode: "objets"`, chiffres dans `pichenette_config.json` → `objets`) :
  - Une **pastille** (une tireuse) apparaît au milieu du terrain dès le premier tour. La première capsule
    tirée qui la touche donne un objet tiré au sort (pondéré par `poids`) à son équipe, si sa réserve n'est
    pas pleine. Elle réapparaît `pastille.delai` tours plus tard, à une place libre (tirage déterministe).
  - **Réserve** commune à l'équipe, `reserve_max` objets (2), publique (`pf_etat.reserves`).
  - `pf_objet` pendant la visée (`objet` : identifiant ou null pour annuler ; `cible` selon l'objet :
    capsule adverse, deux de ses capsules `[a, b]`, point `[x, y]` du terrain, joueur adverse). Un seul
    objet par équipe et par tour, la dernière demande d'un coéquipier gagne. **Secret** jusqu'au tir : seule
    l'équipe le voit (`pf_vue.activation`) ; le public sait seulement qu'une équipe en a activé un
    (`pf_etat.objet_active`). Au tir, l'objet est consommé et dévoilé (`tir.objets`), et un ramassage est
    donné dans `tir.ramasse` (`palet`, `equipe`, `objet`, `image`, `joueur`).
  - Effets en cours, publics : `pf_etat.effets` (`type`, `equipe`, `jusqu` = dernier tour, `palet`, `x`/`y`/`r`).
  - Les 11 objets :
    - `mousse` 🍺 **Mousse** : Tes tirs partent 40 % plus fort ce tour-ci.
    - `glacon` 🧊 **Glaçon** : Gèle une capsule adverse : ce tour et le suivant, elle ne bouge plus et ne se tire pas.
    - `tournee` 🍻 **Tournée** : Tu tires une capsule de plus ce tour-ci.
    - `flaque` 🫗 **Bière renversée** : Une flaque collante où tu veux, pendant 2 tirs : tout ce qui passe dessus freine fort.
    - `sous_bock` 🟤 **Sous-bock** : Un petit mur rond où tu veux, pendant 2 tirs.
    - `fantome` 👻 **Capsule fantôme** : Ce tour-ci, tes capsules tirées traversent les autres capsules et ne touchent que le bouchon.
    - `aimant` 🧲 **Décapsuleur aimanté** : Ce tour-ci, le bouchon colle à la première capsule immobile de ton équipe qu'il touche.
    - `xxl` 🧤 **Gardien XXL** : Ta capsule la plus proche de ton but grossit pendant 2 tirs.
    - `echange` 🔄 **Échange** : Après le tir, deux de tes capsules échangent leur place.
    - `tete` 🥴 **Tête qui tourne** : Au tour suivant, l'écran des adversaires tangue pendant qu'ils visent.
    - `cul_sec` 🥃 **Cul sec** : L'adversaire de ton choix boit 2 gorgées.
  - Physique : `simuler(palets, balle, tirs, opts)` reçoit les effets (forces, fantômes, gelés, rayons,
    sous-bocks, flaques, aimant, pastille). Un fantôme arrêté dans une capsule est posé à la place libre la
    plus proche. Les bots du mode test utilisent aussi les objets.
- `pf_catalogue` (au démarrage et à la reprise) : formations, terrain, rayons, `modes`, `objets` (catalogue et chiffres). `pf_etat` (public) : équipes,
  score, positions, `formations_validees`, `formations` (seulement après le coup d'envoi), `a_vise` (nombre de
  capsules visées, jamais où), `prets`, `tir` (sans ses images), `buts`, `gorgees`. `pf_vue` (privé, à chaque joueur
  après chaque coup) : `equipe`, `formation` et `visees` de son équipe seulement.

## Base de données

`DATABASE_URL` (variable d'environnement Render, jamais dans le dépôt) : base Postgres Neon, Francfort.
Une table `donnees (cle, valeur jsonb, maj)` créée au démarrage. Sans la variable, ou base injoignable,
tout tourne en mémoire. `GET /` indique `"stockage": "postgres"` ou `"memoire"`.
Base injoignable **au démarrage** : le serveur la recherche toutes les 10 s (`REESSAI_BASE`) et reprend alors les
soirées sauvegardées, sans rien écraser ; d'ici là, `rcp_creer` est refusé pour ne pas refaire un tirage déjà fait.

## Tests

```
python tests/demarrage_essai.py          # le serveur démarre avec la commande de render.yaml, répond et crée un salon
python tests/signalements_essai.py        # « Ça bugue », « Trop long » : redémarrage, base muette, doublons, secrets, limites
python tests/menteur_essai.py
python tests/album_essai.py                 # album de la soirée : gorgées, trahisons, dessins, redémarrage, base endormie, rien de secret
python tests/telephone_essai.py 300         # rotation, non-fuite des albums, votes, gorgées, absents
python tests/undercover_essai.py             # règles, mot de Mr White (tolérance), égalités, non-fuite des mots
python tests/conquete_essai.py 300          # Royaumes : cartes, règles dirigées, parties au hasard (invariants)
python tests/casino_essai.py
python tests/justepinte_essai.py 300     # Juste Pinte : banque de questions, non-fuite, classement, gorgées
python tests/quidenous_essai.py 300      # Qui de nous ? : cartes (dont celles des joueurs), aveux, non-fuite des votes, désignés, paris, gorgées
python tests/va_et_vient_essai.py        # un téléphone qui part et revient sans arrêt ne fige aucun jeu à parole ou à vote
python tests/eclair_essai.py 300         # Les Épreuves éclair : places et points, équipes égales, finale, coup double, scores secrets, absents
python tests/mime_essai.py 300           # Le Mime du comptoir : mots, équipes, manches, non-fuite du mot, gorgées, absents
python tests/baratin_essai.py 300        # Le Baratin : banque de questions, règles, non-fuite, retardataires, objet sur le vrai serveur
python tests/bombe_essai.py 300          # La Bombe : dictionnaire, syllabes, règles, mèche secrète, gorgées, absents, parties au hasard
python tests/encheres_essai.py 300       # Les Enchères : thèmes, enchères, défi, comptage, vote, gorgées, absents
python tests/poste_essai.py 150           # Le Poste-frontière : rôles, secrets, guichet, lettres, verdict, absents, équilibre
python tests/petitbac_essai.py 300       # Le Petit Bac : réponses identiques, lettres, non-fuite des feuilles, contestations, gorgées, absents
python tests/pacte_essai.py 300          # Le Pacte : règles, indic, clauses, non-fuite des signatures, et trahir toujours ne paie pas
python tests/bourse_essai.py 300         # La Bourse du comptoir : ordres, rumeurs, krach, non-fuite des tuyaux, et l'équilibre (personne ne s'envole, mentir se dose)
python tests/casse_essai.py 300          # Le Casse : salles, fouille, partage, objectifs, non-fuite, et l'équilibre (se servir toujours ne paie pas, se parler paie)
python tests/blackout_essai.py 100       # Black-out : ordre d'appel, paiement, météo, lois, non-fuite des prix, et l'équilibre (aucune énergie ni façon de jouer ne gagne toujours)
python tests/patrons_essai.py 200        # Les Patrons de bar : foule, cave, équipe, coups bas, accusations, non-fuite, et l'équilibre (aucune façon de jouer ne gagne toujours)
python tests/comptoirs_essai.py 300      # La Guerre des comptoirs : cartes, bars, mise, tournoi, paris, non-fuite, et l'équilibre des cartes et des paquets (par duels entre bots)
python tests/faussaire_essai.py 300      # Le Faussaire : mots, traits, vote, dernier mot, points, gorgées, non-fuite du rôle et du mot, retardataires, objet
python tests/curseur_essai.py 300        # Le Curseur : zones, équipes, validation, pari, non-fuite de la zone, gorgées, absents
python tests/coupdefeu_essai.py          # Le Coup de feu : règles à la main, parties au hasard, non-fuite, difficulté de 2 à 12 joueurs
python tests/loupgarou_essai.py 300      # Loup-Garou : composition, règles dirigées, non-fuite des rôles et de la nuit
python tests/pichenette_essai.py 300     # Pichenette FC : formations, physique, objets, non-fuite des visées et des objets, buts, gorgées
python tests/direct_essai.py             # La Tournée : les autres en direct pendant les mini-jeux (téléphone bloqué, messages tordus)
python tests/tournee_essai.py 300        # La Tournée : plateaux, chemins, retournements, équipes, mini-jeux, non-fuite des scores
python tests/picolopoly_essai.py 300       # parties au hasard (coups absurdes, absents, faillites) : invariants du plateau
python tests/picolopoly_rythme.py          # Picopoly : gorgées par personne et par heure (cibles 100 / 40 / 30)
python tests/bots_essai.py [jeu ...]        # bots du mode test : parties complètes contre des bots, accès, libération
python tests/chaos_essai.py [jeux] --g 20   # vrai serveur en temps accéléré, faux téléphones qui font n'importe quoi : ni gel ni erreur
python tests/soiree_chaos_essai.py --g 4   # des soirées entières au hasard : tables, votes, Enquête, Bingo, tirage, téléphones muets, redémarrages
python tests/grande_soiree_chaos_essai.py --g 5   # des Grandes Soirées entières au hasard : mises, vols, objets, programme changé, coupures, redémarrages
python tests/beerbattle_kinito_essai.py    # Kinito, BeerBattle, Buckshot : retours, toute la table coupée, cartes refusées, dernière tournée
python tests/fondations_essai.py            # + TEST_DATABASE_URL=postgresql://... pour la base
python tests/enquete_essai.py
python tests/bingo_essai.py
python tests/profils_essai.py            # profils : une seule connexion, barème, classements, amis, sauvegarde, routes
python tests/vote_essai.py               # vote pour le jeu suivant : tirage des jeux, dépouillement, partie gardée ou arrêtée
python tests/classement_essai.py 12      # Grande Soirée : arrêt propre et classement de chaque jeu (égalités, absents, retardataires, équipes)
python tests/doses_essai.py             # gorgées de chaque jeu selon le niveau de la Grande Soirée
python tests/soiree_equilibre.py       # Grande Soirée : retour du dernier, avantage du meilleur, étoiles (2000 soirées simulées)
python tests/soiree_rythme.py          # Grande Soirée : gorgées par personne et par heure, par jeu et par niveau (bots, 3 min)
python tests/objets_parole_essai.py      # Grande Soirée : objets de Juste Pinte, Qui de nous, Undercover et Mime, règles puis vrai serveur
python tests/objets_essai.py             # Grande Soirée : objets joués pendant un jeu, et exploits
python tests/recipients_essai.py         # tirage des récipients : boucle, secret, révélation, sauvegarde
python tests/non_fuite_essai.py 300         # parties au hasard : rien ne trahit le tueur, à chaque étape
python tests/simulation.py --partage 0.5    # équilibre : victoires du tueur, accusations, gorgées/h
node tests/enquete_navigateur.js            # 4 joueurs : salle d attente, rôles, onglet par-dessus un jeu
node tests/solo_navigateur.js               # un seul joueur et des joueurs fictifs
node tests/mode_test_navigateur.js          # mode test du site (pseudo Admin01) : panneau 🧪, bots et dessin 3D dans chaque jeu
node tests/a_toi_navigateur.js               # Picopoly et Royaumes : signal « À toi ! », durée choisie, pièces de départ
node tests/echanges_navigateur.js            # Picopoly : proposer un échange pendant le tour d un autre
node tests/presents_navigateur.js           # accueil : qui est dans la soirée, annonce des arrivées
node tests/alertes_navigateur.js [captures [jeu ...]]  # par-dessus les jeux : alertes du Bingo, « Changer de jeu », vote ; tirage : « Ne vient plus »
node tests/profils_navigateur.js [captures]  # onglet Profil à 3 téléphones : compte, amis, classements, rejoindre un ami
node tests/salon_navigateur.js              # les 14 jeux 3D : entrée, salle d'attente, coupures, place reprise, lancement (ou : ... kinito casino)
node tests/menteur_annonces_navigateur.js   # Cal 12 (ex-Menteur) : MENTEUR !, VRAI / MENSONGE, tir, visibles de tous
node tests/kinito_buckshot_navigateur.js [captures]  # Kinito : dés et verdict après « Menteur ! », pari ; Buckshot : cinq manches, perdant, Rejouer
node tests/beerbattle_navigateur.js         # BeerBattle : dernière tournée, gros coups et K.O. annoncés en grand
node tests/singe_navigateur.js [jeu ...]     # les six jeux de table, Loup-Garou, Undercover, Mime, La Bombe, Qui de nous ?, Juste Pinte, Casino, Gribouillophone : appuis au hasard, coupures, serveur redémarré
node tests/blocages_navigateur.js            # La Tournée et Royaumes : un duelliste ou le créateur du salon s en va, la table continue
node tests/blocages_tables_navigateur.js     # Cal 12 : Rejouer, arriver après la fin ; Kinito : la caméra sort du gobelet
node tests/retardataires_navigateur.js [jeu ...] # un joueur arrive en pleine partie dans 10 jeux : son écran et celui de la table
node tests/undercover_navigateur.js [captures]  # Undercover : partie complète à 5 navigateurs (un par joueur)
node tests/conquete_navigateur.js [captures]    # Royaumes : partie Flash à 3 navigateurs, en touchant la carte
node tests/justepinte_navigateur.js [captures] # Le Juste Pinte : 5 questions à 3 navigateurs, dans le mille, classement, Rejouer
node tests/quidenous_navigateur.js [captures]  # Qui de nous ? : 5 cartes à 3 navigateurs, vote, pari, à découvert, titre, Rejouer
node tests/eclair_navigateur.js [captures]  # Les Épreuves éclair : 4 puis 5 téléphones, direct, page rechargée, équipes, finale, Rejouer
node tests/mime_navigateur.js [captures]  # Le Mime du comptoir : 4 puis 5 téléphones, mot secret, correction, retardataire, Rejouer
node tests/baratin_navigateur.js [captures] # Le Baratin : 3 puis 4 téléphones, vraie réponse écrite, vote, révélation, Rejouer, objet de Grande Soirée
node tests/bombe_navigateur.js [captures] # La Bombe : 3 puis 4 téléphones, mot en direct, refus, clavier gardé ouvert, explosion, Rejouer
node tests/encheres_navigateur.js [captures]  # Les Enchères : 4 puis 5 téléphones, défi, comptage, vote, retardataire, Rejouer
node tests/poste_navigateur.js [captures]  # Le Poste-frontière : 7 téléphones, secrets à l'écran, registre, lettres, verdict
node tests/petitbac_navigateur.js [captures]  # Le Petit Bac : 3 puis 4 téléphones, clavier ouvert, vote, retardataire, Rejouer, Grande Soirée
node tests/pacte_navigateur.js [captures] # Le Pacte : 4 puis 5 téléphones, signature secrète, trahisons, indic, clause, Rejouer
node tests/bourse_navigateur.js [captures] # La Bourse du comptoir : 4 puis 5 téléphones, tuyaux secrets, ordres, rumeur, krach annoncé, Rejouer
node tests/casse_navigateur.js [captures] # Le Casse : 4 puis 5 téléphones, objectifs secrets, fouille, bagarre au partage, Rejouer
node tests/blackout_navigateur.js [captures] # Black-out : 4 puis 5 téléphones, prix et chantiers secrets, appel des centrales, retardataire, Rejouer
node tests/patrons_navigateur.js [captures] # Les Patrons de bar : 4 puis 5 téléphones, ordres secrets, coup bas anonyme, accusation, tournée, retardataire, Rejouer
node tests/comptoirs_navigateur.js [captures] # La Guerre des comptoirs : 3 puis 4 téléphones, paquet, poses secrètes, double, abandon, pari, retardataire, Rejouer
node tests/faussaire_navigateur.js [captures] # Le Faussaire : 4 puis 5 téléphones, rôle caché, trait en direct, vote, dernier mot, distribution, page rechargée, Rejouer, La loupe
node tests/curseur_navigateur.js [captures] # Le Curseur : 4 puis 5 téléphones, zone secrète, aiguille glissée, pari, chrono, retardataire, Rejouer
node tests/coupdefeu_navigateur.js [captures] # Le Coup de feu : 4 puis 5 téléphones, commandes, rôles, imprévus, rechargement, service raté, Rejouer
node tests/signaler_navigateur.js        # le drapeau dans un jeu, l'Enquête et le Bingo, l'envoi gardé sans réseau, la liste
node tests/tables_pleines_navigateur.js [captures] # Bourse, Black-out, Patrons, Casse à douze sur un petit téléphone : liste et panneau, choix visible au partage
node tests/loupgarou_navigateur.js [captures]  # Loup-Garou : partie complète à 6 navigateurs, chaque rôle, vote changé, Rejouer
node tests/pichenette_navigateur.js [captures] # Pichenette FC : partie 2 contre 2 à 4 navigateurs, formations, visée au doigt, buts, Rejouer
node tests/pichenette_objets_navigateur.js [captures] # Pichenette FC, mode objets : tireuse, Glaçon, Sous-bock, Cul sec, secret jusqu au tir
node tests/tournee_duel_navigateur.js [captures]    # La Tournée : les 5 jeux de duel sur deux téléphones, puis « Distribue »
node tests/casino_navigateur.js [captures]     # Casino : tournoi à 3 navigateurs, blackjack ensemble, vote pour le hall, blinds, Rejouer
node tests/tournee_ensemble_navigateur.js [captures]    # La Tournée : Barman bavard, Tir à la corde et Patron à quatre téléphones
node tests/tournee_navigateur.js [captures]    # La Tournée : 5 tours à 3 navigateurs, dés, plateau, mini-jeux au doigt, classement, Rejouer
# Machine sans accès aux CDN : CDN_LOCAL=<dossier des paquets npm three et qrious décompressés>, pour tous les tests navigateur
python tests/banc_reconnexions.py --jeu tous --duree 20   # les sept jeux, coupures et retours au hasard
python tests/fuzz_serveur.py --duree 8      # messages de travers a chaque jeu : aucune exception serveur
python tests/securite_essai.py              # attaques : taille, debit, codes, places, origines, limites par IP
node tests/navigateur.js                    # les six jeux ; serveur_essai.py + site sur localhost:8765
# Pour les tests de soirée et d enquête (scènes 3D lourdes sans carte graphique) :
#   DELAI_SILENCE=30 ENQ_RAPIDE=1 python tests/serveur_essai.py
node tests/soiree_navigateur.js             # parcours d une soirée (accueil, changement de jeu)
node tests/suivre_navigateur.js             # un téléphone coupé pendant un changement de jeu suit sa table au retour ; bouton retour
node tests/album_navigateur.js [captures]   # album de la soirée : accueil, lien chez un absent, dessins, partage, lendemain, base endormie
node tests/grande_soiree_navigateur.js      # une Grande Soirée entière sur trois téléphones, de l'accueil au vainqueur (serveur avec GS_ARRET_MAX=3 GS_FIN_JEU=2 GS_PODIUM=60 GS_VOLS=60)
node tests/vignettes_accueil.js ../table-de-jeu/icons/jeux [jeu ...]  # pas un test : refait les images des jeux de l accueil (à relancer si un décor change)
node tests/trames_accueil.js ../table-de-jeu/icons/jeux [jeu ...]  # ensuite : en tire les affiches en gros points de l accueil
bash tests/ci_navigateur.sh ../table-de-jeu [test ...]  # lance serveur d essai + site, enchaîne les tests navigateur
```

### Vérifications automatiques (GitHub Actions)

Deux vérifications tournent sur chaque pull request et à chaque arrivée sur `main` :
- **Hors ligne** (`tests.yml`) : les tests `*_essai.py` ci-dessus (sauf `simulation.py`), un par machine, en parallèle.
  Bloquant : une PR ne se fusionne que si tous sont verts.
- **Navigateur** (`navigateur.yml`) : `tests/ci_navigateur.sh <test>`, un test par machine, sur le site publié
  (`table-de-jeu`, `main`). Un échec met cette vérification en rouge et affiche sa cause.
  Bloquant aussi : une PR ne se fusionne que si tous sont verts.

Les tests navigateur passent tous par `tests/outils_navigateur.js` : sans carte graphique, dessiner la 3D de plusieurs
joueurs prenait tout le processeur et les tests échouaient au chrono. La 3D n est donc pas dessinée, sauf pour les captures,
la maison de l Enquête et le mode test, qui vérifie dans chaque jeu que la scène se dessine. Un nouveau test navigateur doit
appeler `equiper(ctx)` et être ajouté à `ci_navigateur.sh` et aux deux `.github/workflows` (serveur et site).

Le site (`table-de-jeu`) a la même vérification navigateur, jouée sur ses PR contre ce dépôt (`main`) :
`tests/ci_navigateur.sh` doit donc rester ici, avec la liste des tests navigateur à jour.
