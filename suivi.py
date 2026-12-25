"""
Le suivi d une partie de Grande Soiree, moteur pur (l etat est un dict JSON).

Pour classer les joueurs a la fin d un jeu, il manque des chiffres que le jeu
ne garde pas : qui etait la, dans quel ordre les elimines sont sortis, qui a
gagne ses duels. Le jeu les note ici au fil de la partie. etat["suivi"] n existe
que pendant une Grande Soiree (classement.ouvrir) : sans lui, chaque fonction
ne fait rien, et le jeu se comporte comme d habitude.

Les compteurs sont ranges par joueur dans des dicts (index en texte, pour le
JSON) : rien a allonger quand un retardataire s assoit.
"""


def creer(nb_joueurs):
    return {
        "arret": False,         # le temps est ecoule : la manche en cours est la derniere
        "cloture": False,       # le resultat est parti
        "rondes": 0,            # manches finies
        "absents": [],          # a la fin de la derniere manche
        "vues": {str(i): 0 for i in range(nb_joueurs)},      # manches auxquelles chacun a pris part
        "pertes": {str(i): 0 for i in range(nb_joueurs)},    # Kinito, Buckshot (voir ronde)
        "moyennes": 0,          # total des pertes moyennes, pour un retardataire
        "sortis": [],           # groupes d elimines, dans l ordre
        "compteurs": {},        # nom du compteur -> {index: valeur}
    }


def actif(etat):
    return etat.get("suivi") is not None


def arret_demande(etat):
    s = etat.get("suivi")
    return s is not None and s["arret"]


def noter(etat, compteur, i, valeur=1):
    s = etat.get("suivi")
    if s is not None:
        c = s["compteurs"].setdefault(compteur, {})
        c[str(i)] = c.get(str(i), 0) + valeur


def lire(etat, compteur, i):
    s = etat.get("suivi")
    return 0 if s is None else s["compteurs"].get(compteur, {}).get(str(i), 0)


def sortir(etat, joueurs):
    """Ces joueurs sont elimines, ensemble : ex aequo."""
    s = etat.get("suivi")
    if s is not None:
        deja = {j for groupe in s["sortis"] for j in groupe}
        neufs = [j for j in joueurs if j not in deja]
        if neufs:
            s["sortis"].append(neufs)


def ordre_sortie(etat, i):
    """0 pour le premier groupe sorti, 1 pour le suivant... None si i est en lice."""
    for k, groupe in enumerate(etat["suivi"]["sortis"]):
        if i in groupe:
            return k
    return None


def ronde(etat, absents, elimines=(), pertes=None):
    """
    Une manche vient de finir. Une manche est ratee par qui etait absent au
    debut ET a la fin (un telephone en veille un instant ne compte pas) ; un
    elimine qui s en va ne rate rien.

    pertes ({index: valeur}, Kinito et Buckshot) : la ou le meilleur est celui
    qui perd le moins, s absenter ou arriver tard serait un avantage. Une manche
    ratee compte donc comme la moyenne des autres.
    """
    s = etat.get("suivi")
    if s is None:
        return
    n = etat["nb_joueurs"]
    rates = [i for i in range(n) if i in absents and i in s["absents"] and i not in elimines]
    joues = [i for i in range(n) if i not in rates]
    pertes = pertes or {}
    moyenne = sum(pertes.get(i, 0) for i in joues) / len(joues) if joues else 0
    for i in range(n):
        c = str(i)
        if c not in s["vues"]:          # un retardataire : la moyenne des manches d avant
            s["vues"][c] = 0
            s["pertes"][c] = s["moyennes"]
        s["vues"][c] += i in joues
        s["pertes"][c] += pertes.get(i, 0) if i in joues else max(moyenne, pertes.get(i, 0))
    s["moyennes"] += moyenne
    s["rondes"] += 1
    s["absents"] = sorted(absents)


def perdu(etat, i):
    """Le total des pertes de i (arrondi : des moyennes s y ajoutent)."""
    s = etat["suivi"]
    return round(s["pertes"].get(str(i), s["moyennes"]), 6)


def deserteur(etat, i):
    """Vrai s il a pris part a moins de la moitie des manches (le classement ajoute : et absent a la fin)."""
    s = etat["suivi"]
    return s["vues"].get(str(i), 0) * 2 < s["rondes"]
