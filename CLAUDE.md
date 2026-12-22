# Consignes : serveur des jeux de soirée (kinito-serveur)
Serveur multijoueur des jeux de soirée SHIELD, qu'Enzo crée pour jouer avec ses potes, chacun sur son téléphone.
Il tient les salons, applique les règles des jeux et parle aux pages du dépôt `table-de-jeu`.

## Commandes (Python 3.13, les mêmes sous Windows)
- Installer : `python -m pip install -r requirements.txt`
- Lancer pour jouer en local : `python tests/serveur_essai.py` (port 8000), puis dans `../table-de-jeu` :
  `python -m http.server 8765`, et ouvrir http://localhost:8765 (les pages y visent le serveur local toutes seules).
- Le serveur démarre : `python tests/demarrage_essai.py`. Salons et lancement : `python tests/fondations_essai.py`.
- Un jeu : `python tests/<jeu>_essai.py` et `python tests/bots_essai.py <jeu>`. Liste complète : README, « Tests ».
- Navigateur : `bash tests/ci_navigateur.sh ../table-de-jeu <test>` (Node et Playwright ; Git Bash sous Windows).
- Publier : pousser une branche, ouvrir une PR vers `main`, la fusionner (fusion classique) sans redemander dès que
  « Hors ligne » et « Navigateur » sont verts. Render déploie `main`. Un rouge se corrige, il ne se contourne pas.

## Pièges et choix invisibles dans le code
- Fusionner ce dépôt AVANT le site : l'ancien site parle un moment au nouveau serveur. Ajouter un champ, ne pas le renommer.
- Une mise en ligne coupe les parties en cours (salons en mémoire). Enquête, Bingo et tirage survivent (base Neon).
- Dépôt public : jamais de `DATABASE_URL`, de code de soirée réel ni d'info sur les joueurs. La base ne sert que sur Render.
- Un salon ne remplace une partie pas finie que si le message porte `"remplacer": true` : ne pas contourner `lancer_jeu`.
- Tout secret (rôle, mot, vote, visée) reste au serveur jusqu'à sa révélation : les tests de non-fuite le vérifient.
- `jeux/*.py` n'importe jamais `serveur.py` (import circulaire) : passer par `jeux/table.py`.
- Render gratuit s'endort : le site le réveille et cron-job.org le garde éveillé. Enzo ne veut pas de plan payant.
- Test navigateur : appeler `equiper(ctx)`, sinon la 3D sans carte graphique échoue au chrono. L'inscrire dans
  `ci_navigateur.sh` et dans les workflows des deux dépôts. Si un texte change, accepter d'abord l'ancien ET le nouveau.

## Règles de travail d'Enzo (et leur raison)
- Français, tutoiement, pas de tirets longs. (Il doit lire vite, sur son téléphone.)
- Avant une grosse fonctionnalité, vérifier le besoin et proposer plus simple si ça existe. (14 jeux à entretenir déjà.)
- En cas de doute, poser la question et avancer sur le reste. (Il répond parfois des heures après.)
- S'en tenir à la demande, signaler le reste sans y toucher. (Plusieurs chantiers avancent en même temps.)
- Avant de dire « fini » : lancer, tester, donner le résultat, ou dire que ce n'est pas testé. (Fusionner, c'est publier.)
- Tester une fois ce qui a changé, puis laisser la CI tout rejouer. (Relancer un test vert n'apprend rien.)
- Demander avant de supprimer des données ou d'ajouter une dépendance. (Pas de retour arrière ; tout s'installe sur Render.)
- Finir par un court résumé : quoi, pourquoi, reste à vérifier. Comportement changé = README à jour. (C'est la référence.)
