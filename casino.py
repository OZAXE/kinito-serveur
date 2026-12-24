"""
Moteur de regles du Casino (roulette, blackjack, poker Texas Hold'em).

Meme principe que menteur.py : moteur PUR, sans reseau ni horloge implicite
(le temps est passe en parametre). Chaque action prend l etat (un dict
serialisable en JSON) et renvoie la liste des messages a envoyer, au format
{"a": index ou None pour tous, "msg": {...}}. serveur.py diffuse cs_etat et
la main privee de chacun (poker) apres chaque action acceptee, et arme le
minuteur sur cs_prochaine_echeance.

Le casino :
  - Tout le salon est a la meme table. Depuis le hall, n importe qui choisit
    la roulette, le blackjack ou le poker. Le retour au hall se vote : il faut
    plus de la moitie des presents. On vote quand on veut, et on ne bouge
    qu entre deux coups.
  - Chacun part avec CS_JETONS_DEPART jetons, gardes d un jeu a l autre.
  - A la fin de chaque coup, le bilan de chacun se paie en gorgees :
        perte : rien sous le seuil (50 jetons au moins), puis 1 gorgee par
                tranche entamee ;
        gain  : 1 gorgee a distribuer par tranche pleine.
    Les tranches et le plafond dependent du reglage choisi au lancement
    (CS_INTENSITES : doux, normal ou corse).
  - Fauche (moins que la plus petite mise) : cul sec, et la banque recharge
    CS_RECHARGE jetons. Le classement compte les recharges.

Roulette europeenne (0 a 36) : chacun mise pendant CS_DELAI_MISES secondes
(ou jusqu a ce que tous les presents soient prets), puis la bille tombe.
Blackjack : mise, deux cartes, tirer / rester / doubler. Chacun joue sa main
en meme temps que les autres, a son propre chrono ; quand tout le monde a fini,
le croupier tire jusqu a 17. Blackjack naturel paye 3 pour 2.
Poker : Texas Hold'em sans limite, blinds CS_PETITE_BLIND / CS_GROSSE_BLIND,
pots secondaires pour les tapis.

Tournoi (mode "tournoi" au lancement) : CS_TOURNOI_DUREE secondes a partir de la
premiere table choisie, blinds du poker qui montent (CS_TOURNOI_BLINDS), puis le
coup en cours se finit et la partie s arrete (phase "fin"). Gagne le meilleur
bilan (jetons moins ce que la banque a prete), parmi ceux qui ont joue au moins
la moitie des coups : sans ca, ne jamais miser serait la meilleure tactique.
"""
import itertools
import math
import random

# =============================================================
# CONSTANTES
# =============================================================
CS_JOUEURS_MIN = 1
CS_JOUEURS_MAX = 8
CS_JEUX = ("roulette", "blackjack", "poker")
CS_POKER_CONSEIL = 5         # au-dela, on attend surtout les autres (conseil, pas une limite)

CS_JETONS_DEPART = 1000
CS_RECHARGE = 1000
CS_MISE_MIN = 10
# Bareme des gorgees, choisi au lancement :
#   seuil : une perte plus petite ne se boit pas (jamais sous 50 jetons) ;
#   par_gorgee : jetons perdus par gorgee, par_distrib : jetons gagnes par
#   gorgee a distribuer, max : plafond des deux.
# Mesure a la roulette, le jeu le plus rapide, par heure et par joueur : environ
# 17 bues en doux, 55 en normal, 75 en corse (115 avec l ancien bareme).
CS_INTENSITES = {
    "doux": {"seuil": 100, "par_gorgee": 200, "par_distrib": 400, "max": 3},
    "normal": {"seuil": 50, "par_gorgee": 100, "par_distrib": 200, "max": 6},
    "corse": {"seuil": 50, "par_gorgee": 50, "par_distrib": 100, "max": 10},
}
CS_INTENSITE_DEFAUT = "normal"

CS_DELAI_MISES = 30          # roulette et blackjack : temps pour miser
CS_DELAI_TOUR = 30           # blackjack : tirer / rester
CS_DELAI_POKER = 20          # poker : parler
CS_DELAI_ABSENT = 3          # quand on attend un joueur parti
CS_DELAI_ROULETTE = 13.0     # zoom sur la roue (5 s + 1,6 s de lecture), puis le bilan
CS_DELAI_BJ_FIN = 4.5        # lecture du resultat du blackjack...
CS_DELAI_PAR_CARTE = 0.8     # ... plus chaque carte tiree par le croupier
CS_DELAI_POKER_FIN = 7.0     # abattage
CS_DELAI_POKER_CARTE = 0.9   # chaque carte du tableau distribuee d un coup (tapis)

CS_PETITE_BLIND = 10
CS_GROSSE_BLIND = 20

CS_MODES = ("libre", "tournoi")
CS_TOURNOI_MIN = 2           # seul, un tournoi n a pas de sens
CS_TOURNOI_DUREE = 1200
CS_TOURNOI_PALIER = 240      # les blinds montent toutes les 4 min
CS_TOURNOI_BLINDS = ((10, 20), (20, 40), (30, 60), (50, 100), (100, 200))

# Roulette europeenne
CS_ROUGES = (1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36)
CS_ORDRE_ROUE = (0, 32, 15, 19, 4, 21, 2, 25, 17, 34, 6, 27, 13, 36, 11, 30, 8,
                 23, 10, 5, 24, 16, 33, 1, 20, 14, 31, 9, 22, 18, 29, 7, 28, 12,
                 35, 3, 26)
CS_PARIS_SIMPLES = {
    # pari : (gain pour 1, test sur le numero)
    "rouge": (1, lambda n: n in CS_ROUGES),
    "noir": (1, lambda n: n != 0 and n not in CS_ROUGES),
    "pair": (1, lambda n: n != 0 and n % 2 == 0),
    "impair": (1, lambda n: n % 2 == 1),
    "manque": (1, lambda n: 1 <= n <= 18),
    "passe": (1, lambda n: 19 <= n <= 36),
    "d1": (2, lambda n: 1 <= n <= 12),
    "d2": (2, lambda n: 13 <= n <= 24),
    "d3": (2, lambda n: 25 <= n <= 36),
    "c1": (2, lambda n: n != 0 and n % 3 == 1),
    "c2": (2, lambda n: n != 0 and n % 3 == 2),
    "c3": (2, lambda n: n != 0 and n % 3 == 0),
}
CS_MISES_MAX_PAR_JOUEUR = 20   # nombre de paris differents sur un meme tour

RANGS = "23456789TJQKA"
COULEURS = "SHDC"   # pique, coeur, carreau, trefle
NOMS_MAINS = ["Carte haute", "Paire", "Double paire", "Brelan", "Quinte",
              "Couleur", "Full", "Carré", "Quinte flush"]


# =============================================================
# OUTILS
# =============================================================
def _tous(msg):
    return {"a": None, "msg": msg}


def _prive(i, msg):
    return {"a": i, "msg": msg}


def _erreur(i, texte):
    return [_prive(i, {"type": "erreur", "message": texte})]


def _entier(v):
    if isinstance(v, bool):
        return None
    try:
        if isinstance(v, float) and not math.isfinite(v):
            return None
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _paquet():
    p = [r + c for r in RANGS for c in COULEURS]
    random.shuffle(p)
    return p


def _presents(etat):
    return [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i]]


# =============================================================
# INITIALISATION ET HALL
# =============================================================
def cs_initialiser(noms, maintenant, intensite=None, mode=None):
    if not isinstance(intensite, str) or intensite not in CS_INTENSITES:
        intensite = CS_INTENSITE_DEFAUT
    n = len(noms)
    tournoi = None
    if mode == "tournoi" and n >= CS_TOURNOI_MIN:
        tournoi = {"debut": None, "fin": None,   # le chrono part a la premiere table
                   "coups": 0, "joues": [0] * n, "gagnants": None}
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "intensite": intensite,
        "tournoi": tournoi,
        # Vote pour rentrer au hall : numero du coup pendant lequel on a vote.
        "votes_hall": [None] * n,
        "partis": [False] * n,
        "pause": None,          # plus personne a table depuis cette heure : le tournoi attend
        "jetons": [CS_JETONS_DEPART] * n,
        "gorgees": [0] * n,
        "distribuees": [0] * n,
        "recharges": [0] * n,
        "jeu": None,
        "phase": "hall",
        "manche": 0,
        "echeance": None,
        "message": "Tournoi : choisissez une table, le chrono part aussitôt." if tournoi
                   else "Bienvenue au casino : choisissez une table.",
        "bilan": None,          # dernier bilan en gorgees, public
        "num_bilan": 0,
        "historique": [],       # derniers numeros de la roulette
        "bouton": random.randrange(n),
        "t": None,              # la table en cours (voir chaque jeu)
    }
    return etat


def cs_ajouter_joueur(etat, nom, maintenant):
    """Un arrivant s assoit avec ses jetons : il joue au prochain coup."""
    _reprendre(etat, maintenant)
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["jetons"].append(CS_JETONS_DEPART)
    etat["gorgees"].append(0)
    etat["distribuees"].append(0)
    etat["recharges"].append(0)
    etat["votes_hall"].append(None)
    if etat["tournoi"] is not None:
        etat["tournoi"]["joues"].append(0)
    t = etat["t"]
    if t is not None:
        if etat["jeu"] == "roulette":
            t["mises"].append([])
            t["prets"].append(False)
        elif etat["jeu"] == "blackjack":
            t["mises"].append(0)
            t["prets"].append(False)
            t["mains"].append([])
            t["courantes"].append(None)
            t["limites"].append(None)
        elif etat["jeu"] == "poker":
            # Il regarde ce coup-ci : hors du coup, considere comme couche.
            for cle, vide in (("dans_coup", False), ("couches", True), ("tapis", False),
                              ("mise_tour", 0), ("engage", 0), ("a_parle", False)):
                t[cle].append(vide)
            t["cartes"].append([])
            if t.get("gagnes") is not None:
                t["gagnes"].append(0)
    etat["version"] += 1


def _aller_au_hall(etat, message):
    etat["jeu"] = None
    etat["phase"] = "hall"
    etat["t"] = None
    etat["votes_hall"] = [None] * etat["nb_joueurs"]
    # En tournoi, le chrono court aussi au hall.
    etat["echeance"] = etat["tournoi"]["fin"] if etat["tournoi"] else None
    etat["message"] = message


def _choisir(etat, ev, i, message, maintenant):
    if etat["phase"] != "hall":
        return _erreur(i, "Une partie est en cours.")
    jeu = message.get("jeu")
    if jeu not in CS_JEUX:
        return _erreur(i, "Table inconnue.")
    if jeu == "poker" and len(_presents(etat)) < 2:
        return _erreur(i, "Le poker se joue à 2 au moins.")
    if etat["tournoi"] is not None and etat["tournoi"]["fin"] is None:
        etat["tournoi"]["debut"] = maintenant
        etat["tournoi"]["fin"] = maintenant + CS_TOURNOI_DUREE
    etat["jeu"] = jeu
    ev.append(_tous({"type": "cs_table", "jeu": jeu, "par": i}))
    _nouveau_coup(etat, ev, maintenant)
    return ev


def cs_votes_hall(etat):
    """(ceux qui veulent rentrer au hall, nombre de voix qu il faut)."""
    presents = _presents(etat)
    return [j for j in presents if etat["votes_hall"][j] is not None], len(presents) // 2 + 1


def _vote_acquis(etat):
    votants, requis = cs_votes_hall(etat)
    return len(votants) >= requis


def _rentrer_si_vote(etat):
    """Majorite atteinte entre deux coups : mises rendues, tout le monde au hall."""
    if etat["phase"] not in ("mises", "resultat") or not _vote_acquis(etat):
        return False
    if etat["phase"] == "mises":
        _rendre_mises(etat)
    _aller_au_hall(etat, "Vote : tout le monde retourne au hall.")
    return True


def _hall(etat, ev, i, message, maintenant):
    """Voter (ou retirer sa voix) pour le retour au hall."""
    if etat["phase"] == "hall":
        return _erreur(i, "Vous êtes déjà au hall.")
    if etat["phase"] == "fin":
        return _erreur(i, "Le tournoi est fini.")
    contre = etat["votes_hall"][i] is not None
    etat["votes_hall"][i] = None if contre else etat["manche"]
    if _rentrer_si_vote(etat):
        return ev
    if etat["phase"] == "mises":
        votants, requis = cs_votes_hall(etat)
        etat["message"] = etat["noms"][i] + (" ne veut plus rentrer" if contre else " veut rentrer") \
            + " au hall (" + str(len(votants)) + "/" + str(requis) + ")."
    return ev


def _rendre_mises(etat):
    t = etat["t"]
    if etat["jeu"] == "roulette":
        for j, mises in enumerate(t["mises"]):
            etat["jetons"][j] += sum(m["montant"] for m in mises)
            t["mises"][j] = []
    elif etat["jeu"] == "blackjack":
        for j, m in enumerate(t["mises"]):
            etat["jetons"][j] += m
            t["mises"][j] = 0


def _nouveau_coup(etat, ev, maintenant):
    if _temps_ecoule(etat, maintenant):
        _finir_tournoi(etat)
        return
    if _vote_acquis(etat):      # vote pendant le coup, applique a la fin
        _aller_au_hall(etat, "Vote : tout le monde retourne au hall.")
        return
    # Une voix vaut jusqu a la fin du coup suivant, pas toute la soiree.
    etat["votes_hall"] = [v if v is not None and v >= etat["manche"] else None for v in etat["votes_hall"]]
    etat["manche"] += 1
    jeu = etat["jeu"]
    if jeu == "roulette":
        _rl_nouveau(etat, maintenant)
    elif jeu == "blackjack":
        _bj_nouveau(etat, maintenant)
    elif jeu == "poker":
        _pk_nouveau(etat, ev, maintenant)


# =============================================================
# TOURNOI
# =============================================================
def _temps_ecoule(etat, maintenant):
    tn = etat["tournoi"]
    return tn is not None and tn["fin"] is not None and maintenant >= tn["fin"]


def cs_blinds(etat, maintenant):
    """(petite, grosse) : fixes en partie libre, elles montent en tournoi."""
    tn = etat["tournoi"]
    if tn is None or tn["debut"] is None:
        return CS_PETITE_BLIND, CS_GROSSE_BLIND
    palier = int((maintenant - tn["debut"]) // CS_TOURNOI_PALIER)
    return CS_TOURNOI_BLINDS[max(0, min(palier, len(CS_TOURNOI_BLINDS) - 1))]


def cs_net(etat, j):
    """Ce que j a vraiment gagne : ses jetons, moins ceux que la banque lui a donnes."""
    return etat["jetons"][j] - CS_JETONS_DEPART - etat["recharges"][j] * CS_RECHARGE


def _finir_tournoi(etat):
    tn = etat["tournoi"]
    # Un joueur coupe au dernier coup reste en course : seule compte sa part de coups joues.
    en_course = [j for j in range(etat["nb_joueurs"]) if tn["joues"][j] and tn["joues"][j] * 2 >= tn["coups"]]
    mieux = max((cs_net(etat, j) for j in en_course), default=None)
    tn["gagnants"] = [j for j in en_course if cs_net(etat, j) == mieux]
    etat["jeu"] = None
    etat["t"] = None
    etat["phase"] = "fin"
    etat["echeance"] = None
    etat["votes_hall"] = [None] * etat["nb_joueurs"]
    noms = [etat["noms"][j] for j in tn["gagnants"]]
    etat["message"] = (" et ".join(noms) + (" gagnent" if len(noms) > 1 else " gagne") + " le tournoi !") if noms \
        else "Tournoi fini, sans vainqueur."


def _tournoi_public(etat, maintenant):
    tn = etat["tournoi"]
    if tn is None:
        return None
    petite, grosse = cs_blinds(etat, maintenant)
    reste = CS_TOURNOI_DUREE if tn["fin"] is None else max(0, round(tn["fin"] - maintenant))
    if etat["phase"] == "fin":
        reste = 0
    hausse = None      # dans combien de secondes les blinds montent, et a combien
    if tn["debut"] is not None and grosse < CS_TOURNOI_BLINDS[-1][1]:
        k = CS_TOURNOI_BLINDS.index((petite, grosse)) + 1
        hausse = {"dans": max(0, round(tn["debut"] + k * CS_TOURNOI_PALIER - maintenant)),
                  "petite": CS_TOURNOI_BLINDS[k][0], "grosse": CS_TOURNOI_BLINDS[k][1]}
    return {"duree": CS_TOURNOI_DUREE, "reste": reste, "petite": petite, "grosse": grosse, "hausse": hausse,
            "coups": tn["coups"], "joues": tn["joues"], "gagnants": tn["gagnants"]}


# =============================================================
# BILAN EN GORGEES
# =============================================================
def _gorgees_perte(etat, perte):
    r = CS_INTENSITES[etat["intensite"]]
    if perte < r["seuil"]:
        return 0
    return min(r["max"], -(-perte // r["par_gorgee"]))


def _gorgees_gain(etat, gain):
    if gain <= 0:
        return 0
    r = CS_INTENSITES[etat["intensite"]]
    return min(r["max"], gain // r["par_distrib"])


def _solder(etat, deltas, details):
    """
    Fin d un coup. deltas : {joueur: gain net (negatif = perte)} pour ceux qui
    ont joue. details : {joueur: texte} pour le bilan. Applique gorgees,
    distributions et recharges, et publie le bilan.
    """
    lignes = []
    if etat["tournoi"] is not None and deltas:
        etat["tournoi"]["coups"] += 1
        for j in deltas:
            etat["tournoi"]["joues"][j] += 1
    for j in sorted(deltas):
        d = deltas[j]
        g = _gorgees_perte(etat, -d)
        dist = _gorgees_gain(etat, d)
        etat["gorgees"][j] += g
        etat["distribuees"][j] += dist
        cul_sec = False
        if etat["jetons"][j] < CS_MISE_MIN:
            cul_sec = True
            etat["jetons"][j] += CS_RECHARGE
            etat["recharges"][j] += 1
        lignes.append({"joueur": j, "delta": d, "gorgees": g, "distribue": dist,
                       "cul_sec": cul_sec, "detail": details.get(j, "")})
    etat["num_bilan"] += 1
    etat["bilan"] = {"num": etat["num_bilan"], "jeu": etat["jeu"],
                     "manche": etat["manche"], "lignes": lignes}


# =============================================================
# ROULETTE
# =============================================================
def cs_pari_valide(pari):
    if not isinstance(pari, str):
        return False
    if pari in CS_PARIS_SIMPLES:
        return True
    if pari.startswith("n"):
        n = _entier(pari[1:])
        return n is not None and 0 <= n <= 36 and pari == "n" + str(n)
    return False


def cs_gain_pari(pari, numero):
    """Gain net pour 1 jeton mise (0 = perdu, la mise part)."""
    if pari in CS_PARIS_SIMPLES:
        mult, test = CS_PARIS_SIMPLES[pari]
        return mult if test(numero) else None
    # « n17 » : plein sur le 17 (attention, « noir » commence aussi par n).
    return 35 if int(pari[1:]) == numero else None


def _rl_nouveau(etat, maintenant):
    n = etat["nb_joueurs"]
    etat["t"] = {
        "mises": [[] for _ in range(n)],
        "prets": [False] * n,
        "numero": None,
    }
    etat["phase"] = "mises"
    etat["echeance"] = maintenant + CS_DELAI_MISES
    etat["message"] = "Roulette : faites vos jeux !"


def _rl_miser(etat, ev, i, message, maintenant):
    t = etat["t"]
    if etat["jeu"] != "roulette" or etat["phase"] != "mises":
        return _erreur(i, "Les jeux sont faits.")
    pari = message.get("pari")
    montant = etat["jetons"][i] if message.get("tapis") else _entier(message.get("montant"))
    if not cs_pari_valide(pari):
        return _erreur(i, "Pari inconnu.")
    if montant is None or montant < CS_MISE_MIN:
        return _erreur(i, "Mise minimum : " + str(CS_MISE_MIN) + " jetons.")
    if montant > etat["jetons"][i]:
        return _erreur(i, "Tu n'as pas assez de jetons.")
    mises = t["mises"][i]
    for m in mises:
        if m["pari"] == pari:
            m["montant"] += montant
            break
    else:
        if len(mises) >= CS_MISES_MAX_PAR_JOUEUR:
            return _erreur(i, "Trop de paris différents.")
        mises.append({"pari": pari, "montant": montant})
    etat["jetons"][i] -= montant
    t["prets"][i] = False
    return ev


def _rl_annuler(etat, ev, i, message, maintenant):
    t = etat["t"]
    if etat["jeu"] != "roulette" or etat["phase"] != "mises":
        return _erreur(i, "Les jeux sont faits.")
    if not t["mises"][i]:
        return _erreur(i, "Tu n'as rien misé.")
    etat["jetons"][i] += sum(m["montant"] for m in t["mises"][i])
    t["mises"][i] = []
    t["prets"][i] = False
    return ev


def _rl_tourner(etat, ev, maintenant):
    t = etat["t"]
    numero = random.choice(CS_ORDRE_ROUE)
    t["numero"] = numero
    etat["historique"] = ([numero] + etat["historique"])[:12]
    deltas, details = {}, {}
    for j, mises in enumerate(t["mises"]):
        if not mises:
            continue
        total = sum(m["montant"] for m in mises)
        retour = 0
        for m in mises:
            g = cs_gain_pari(m["pari"], numero)
            m["gagne"] = g is not None
            if g is not None:
                retour += m["montant"] * (g + 1)
        etat["jetons"][j] += retour
        deltas[j] = retour - total
        details[j] = "misé " + str(total) + ", récupéré " + str(retour)
    couleur = "vert" if numero == 0 else ("rouge" if numero in CS_ROUGES else "noir")
    etat["message"] = "Le " + str(numero) + " " + couleur + " !"
    _solder(etat, deltas, details)
    etat["phase"] = "resultat"
    etat["echeance"] = maintenant + CS_DELAI_ROULETTE
    ev.append(_tous({"type": "cs_roulette", "numero": numero, "manche": etat["manche"]}))


# =============================================================
# PRETS (roulette et blackjack)
# =============================================================
def _pret(etat, ev, i, message, maintenant):
    t = etat["t"]
    if etat["jeu"] not in ("roulette", "blackjack") or etat["phase"] != "mises":
        return _erreur(i, "Ce n'est pas le moment.")
    t["prets"][i] = not t["prets"][i]
    _peut_lancer(etat, ev, maintenant)
    return ev


def _a_mise(etat, j):
    t = etat["t"]
    if etat["jeu"] == "roulette":
        return bool(t["mises"][j])
    return t["mises"][j] > 0


def _peut_lancer(etat, ev, maintenant):
    """Tous les presents sont prets : on lance, ou on repart si personne n a mise."""
    t = etat["t"]
    presents = _presents(etat)
    if not presents or not all(t["prets"][j] for j in presents):
        return False
    if not any(_a_mise(etat, j) for j in range(etat["nb_joueurs"])):
        # Tout le monde passe (seul a table, par exemple) : rien a lancer, on
        # ouvre le coup suivant tout de suite au lieu de laisser la table figee.
        _nouveau_coup(etat, ev, maintenant)
        if etat["phase"] == "mises":
            etat["message"] = "Personne n'a misé : nouveau coup, misez !"
        return True
    _lancer(etat, ev, maintenant)
    return True


def _lancer(etat, ev, maintenant):
    if etat["jeu"] == "roulette":
        _rl_tourner(etat, ev, maintenant)
    else:
        _bj_distribuer(etat, ev, maintenant)


# =============================================================
# BLACKJACK
# =============================================================
def cs_valeur_bj(cartes):
    """(total, souple) d une main de blackjack."""
    total, as_ = 0, 0
    for c in cartes:
        r = c[0]
        if r == "A":
            total += 11
            as_ += 1
        elif r in "TJQK":
            total += 10
        else:
            total += int(r)
    while total > 21 and as_:
        total -= 10
        as_ -= 1
    return total, as_ > 0


def _bj_naturel(cartes):
    return len(cartes) == 2 and cs_valeur_bj(cartes)[0] == 21


CS_BJ_MAINS_MAX = 4          # split : 4 mains au plus par joueur


def _bj_valeur_carte(c):
    return 10 if c[0] in "TJQK" else (11 if c[0] == "A" else int(c[0]))


def _bj_nouveau(etat, maintenant):
    n = etat["nb_joueurs"]
    etat["t"] = {
        "mises": [0] * n,          # mise posee pendant la phase des mises
        "prets": [False] * n,
        # Pendant le coup, chaque joueur a une ou plusieurs mains (split) :
        # {"cartes", "mise", "statut", "double", "split", "resultat"}
        # statut : "joue", "reste", "saute", "blackjack".
        "mains": [[] for _ in range(n)],
        "croupier": [],
        "cache": True,             # la 2e carte du croupier est cachee
        # Tout le monde joue en meme temps : pour chacun, la main qu il joue
        # (None : il a fini) et l heure limite de sa prochaine decision.
        "courantes": [None] * n,
        "limites": [None] * n,
        "retours": {},             # voir _rendre_du_temps
        "paquet": [],
        "tires_croupier": 0,
    }
    etat["phase"] = "mises"
    etat["echeance"] = maintenant + CS_DELAI_MISES
    etat["message"] = "Blackjack : misez !"


def _bj_miser(etat, ev, i, message, maintenant):
    t = etat["t"]
    if etat["jeu"] != "blackjack" or etat["phase"] != "mises":
        return _erreur(i, "Les mises sont closes.")
    if message.get("tapis"):
        montant = etat["jetons"][i]
    else:
        montant = _entier(message.get("montant"))
    if montant is None or montant < CS_MISE_MIN:
        return _erreur(i, "Mise minimum : " + str(CS_MISE_MIN) + " jetons.")
    if montant > etat["jetons"][i]:
        return _erreur(i, "Tu n'as pas assez de jetons.")
    t["mises"][i] += montant
    etat["jetons"][i] -= montant
    t["prets"][i] = False
    return ev


def _bj_annuler(etat, ev, i, message, maintenant):
    t = etat["t"]
    if etat["jeu"] != "blackjack" or etat["phase"] != "mises":
        return _erreur(i, "Les mises sont closes.")
    if not t["mises"][i]:
        return _erreur(i, "Tu n'as rien misé.")
    etat["jetons"][i] += t["mises"][i]
    t["mises"][i] = 0
    t["prets"][i] = False
    return ev


def _bj_main(cartes, mise, split=False):
    return {"cartes": cartes, "mise": mise, "statut": "joue", "double": False,
            "split": split, "resultat": None}


def _bj_distribuer(etat, ev, maintenant):
    t = etat["t"]
    t["paquet"] = _paquet() + _paquet()
    joueurs = [j for j in range(etat["nb_joueurs"]) if t["mises"][j] > 0]
    for j in joueurs:
        t["mains"][j] = [_bj_main([], t["mises"][j])]
    for _ in range(2):
        for j in joueurs:
            t["mains"][j][0]["cartes"].append(t["paquet"].pop())
        t["croupier"].append(t["paquet"].pop())
    for j in joueurs:
        if _bj_naturel(t["mains"][j][0]["cartes"]):
            t["mains"][j][0]["statut"] = "blackjack"
    etat["phase"] = "jeu"
    ev.append(_tous({"type": "cs_bj_donne", "manche": etat["manche"]}))
    for j in joueurs:
        _bj_prochaine_main(etat, j, 0, maintenant)
    _bj_suite(etat, ev, maintenant)


def cs_bj_attendus(etat):
    """Ceux qui jouent encore leur main."""
    return [j for j, h in enumerate(etat["t"]["courantes"]) if h is not None]


def _bj_limite(etat, j, maintenant):
    etat["t"]["limites"][j] = maintenant + (CS_DELAI_ABSENT if etat["partis"][j] else CS_DELAI_TOUR)


def _bj_prochaine_main(etat, j, depuis, maintenant):
    """La main que j joue a partir de la numero depuis, ou None s il a fini."""
    t = etat["t"]
    for h in range(depuis, len(t["mains"][j])):
        if t["mains"][j][h]["statut"] == "joue":
            t["courantes"][j] = h
            t["retours"].pop(str(j), None)
            _bj_limite(etat, j, maintenant)
            return
    t["courantes"][j] = t["limites"][j] = None


def _bj_suite(etat, ev, maintenant):
    """Quelqu un joue encore : on l attend. Sinon le croupier abat."""
    t = etat["t"]
    attendus = cs_bj_attendus(etat)
    if not attendus:
        _bj_croupier(etat, ev, maintenant)
        return
    etat["echeance"] = min(t["limites"][j] for j in attendus)
    engages = [j for j in range(etat["nb_joueurs"]) if t["mains"][j]]
    if len(attendus) == len(engages) and len(engages) > 1:
        etat["message"] = "Tout le monde joue en même temps contre le croupier."
    else:
        etat["message"] = "On attend " + ", ".join(etat["noms"][j] for j in attendus) + "."


def _bj_croupier(etat, ev, maintenant):
    t = etat["t"]
    t["cache"] = False
    mains = [m for j in range(etat["nb_joueurs"]) for m in t["mains"][j]]
    # Le croupier ne tire que s il reste une main a battre.
    if any(m["statut"] == "reste" for m in mains):
        while cs_valeur_bj(t["croupier"])[0] < 17:
            t["croupier"].append(t["paquet"].pop())
    tirees = len(t["croupier"]) - 2
    t["tires_croupier"] = tirees
    total_c = cs_valeur_bj(t["croupier"])[0]
    bj_c = _bj_naturel(t["croupier"])
    deltas, details = {}, {}
    for j in range(etat["nb_joueurs"]):
        if not t["mains"][j]:
            continue
        retour_total, mise_totale, textes = 0, 0, []
        for m in t["mains"][j]:
            mise = m["mise"]
            total = cs_valeur_bj(m["cartes"])[0]
            if m["statut"] == "saute":
                retour, res = 0, "sauté"
            elif m["statut"] == "blackjack":
                retour, res = (mise, "égalité") if bj_c else (mise + (mise * 3) // 2, "blackjack")
            elif bj_c:
                retour, res = 0, "perdu"
            elif total_c > 21 or total > total_c:
                retour, res = 2 * mise, "gagné"
            elif total == total_c:
                retour, res = mise, "égalité"
            else:
                retour, res = 0, "perdu"
            m["resultat"] = res
            retour_total += retour
            mise_totale += mise
            textes.append(res + " (" + str(total) + ")")
        etat["jetons"][j] += retour_total
        deltas[j] = retour_total - mise_totale
        details[j] = ", ".join(textes) + " contre " + str(total_c)
    if bj_c:
        etat["message"] = "Blackjack du croupier !"
    elif total_c > 21:
        etat["message"] = "Le croupier saute avec " + str(total_c) + " !"
    else:
        etat["message"] = "Le croupier fait " + str(total_c) + "."
    _solder(etat, deltas, details)
    etat["phase"] = "resultat"
    etat["echeance"] = maintenant + CS_DELAI_BJ_FIN + CS_DELAI_PAR_CARTE * tirees
    ev.append(_tous({"type": "cs_bj_croupier", "manche": etat["manche"], "tirees": tirees}))


def _bj_main_courante(etat, i):
    """La main que i doit jouer, ou un texte d erreur."""
    t = etat["t"]
    if etat["jeu"] != "blackjack" or etat["phase"] != "jeu" or t["courantes"][i] is None:
        return None, "Ce n'est pas à toi de jouer."
    return t["mains"][i][t["courantes"][i]], None


def _bj_fin_main(etat, ev, i, maintenant):
    """La main que joue i est finie (ou continue) selon son total."""
    t = etat["t"]
    m = t["mains"][i][t["courantes"][i]]
    total = cs_valeur_bj(m["cartes"])[0]
    if total > 21:
        m["statut"] = "saute"
    elif total == 21 or m["double"]:
        m["statut"] = "reste"
    _bj_prochaine_main(etat, i, t["courantes"][i], maintenant)
    _bj_suite(etat, ev, maintenant)


def _bj_tirer(etat, ev, i, message, maintenant):
    m, err = _bj_main_courante(etat, i)
    if err:
        return _erreur(i, err)
    m["cartes"].append(etat["t"]["paquet"].pop())
    ev.append(_tous({"type": "cs_bj_carte", "joueur": i}))
    _bj_fin_main(etat, ev, i, maintenant)
    return ev


def _bj_rester(etat, ev, i, message, maintenant):
    m, err = _bj_main_courante(etat, i)
    if err:
        return _erreur(i, err)
    m["statut"] = "reste"
    _bj_prochaine_main(etat, i, etat["t"]["courantes"][i], maintenant)
    _bj_suite(etat, ev, maintenant)
    return ev


def _bj_doubler(etat, ev, i, message, maintenant):
    m, err = _bj_main_courante(etat, i)
    if err:
        return _erreur(i, err)
    if len(m["cartes"]) != 2:
        return _erreur(i, "On ne double que sur deux cartes.")
    if etat["jetons"][i] < m["mise"]:
        return _erreur(i, "Pas assez de jetons pour doubler.")
    etat["jetons"][i] -= m["mise"]
    m["mise"] *= 2
    m["double"] = True
    m["cartes"].append(etat["t"]["paquet"].pop())
    ev.append(_tous({"type": "cs_bj_carte", "joueur": i}))
    _bj_fin_main(etat, ev, i, maintenant)
    return ev


def cs_peut_splitter(main, jetons, nb_mains):
    c = main["cartes"]
    return (len(c) == 2 and _bj_valeur_carte(c[0]) == _bj_valeur_carte(c[1])
            and jetons >= main["mise"] and nb_mains < CS_BJ_MAINS_MAX)


def _bj_splitter(etat, ev, i, message, maintenant):
    """Deux cartes de meme valeur : deux mains, une mise de plus."""
    m, err = _bj_main_courante(etat, i)
    if err:
        return _erreur(i, err)
    t = etat["t"]
    if not cs_peut_splitter(m, etat["jetons"][i], len(t["mains"][i])):
        if len(m["cartes"]) != 2 or _bj_valeur_carte(m["cartes"][0]) != _bj_valeur_carte(m["cartes"][1]):
            return _erreur(i, "On ne sépare que deux cartes de même valeur.")
        if etat["jetons"][i] < m["mise"]:
            return _erreur(i, "Pas assez de jetons pour séparer.")
        return _erreur(i, "Quatre mains au plus.")
    etat["jetons"][i] -= m["mise"]
    h = t["courantes"][i]
    as_ = m["cartes"][0][0] == "A"
    seconde = _bj_main([m["cartes"].pop()], m["mise"], split=True)
    m["split"] = True
    m["cartes"].append(t["paquet"].pop())
    seconde["cartes"].append(t["paquet"].pop())
    t["mains"][i].insert(h + 1, seconde)
    ev.append(_tous({"type": "cs_bj_split", "joueur": i}))
    if as_:
        # Des As separes : une seule carte chacun, on reste.
        m["statut"] = seconde["statut"] = "reste"
        _bj_prochaine_main(etat, i, h + 2, maintenant)
        _bj_suite(etat, ev, maintenant)
    else:
        if cs_valeur_bj(seconde["cartes"])[0] == 21:
            seconde["statut"] = "reste"
        _bj_fin_main(etat, ev, i, maintenant)
    return ev


# =============================================================
# POKER : evaluation des mains
# =============================================================
def _valeur_5(cartes):
    """Tuple comparable pour 5 cartes (plus grand = meilleur)."""
    rangs = sorted((RANGS.index(c[0]) for c in cartes), reverse=True)
    couleur = len(set(c[1] for c in cartes)) == 1
    uniques = sorted(set(rangs), reverse=True)
    quinte = None
    if len(uniques) == 5:
        if uniques[0] - uniques[4] == 4:
            quinte = uniques[0]
        elif uniques == [12, 3, 2, 1, 0]:   # A-2-3-4-5
            quinte = 3
    comptes = sorted(((rangs.count(r), r) for r in uniques), reverse=True)
    forme = [c for c, _ in comptes]
    ordre = [r for _, r in comptes]
    if quinte is not None and couleur:
        return (8, quinte)
    if forme == [4, 1]:
        return (7, *ordre)
    if forme == [3, 2]:
        return (6, *ordre)
    if couleur:
        return (5, *rangs)
    if quinte is not None:
        return (4, quinte)
    if forme == [3, 1, 1]:
        return (3, *ordre)
    if forme == [2, 2, 1]:
        return (2, *ordre)
    if forme == [2, 1, 1, 1]:
        return (1, *ordre)
    return (0, *rangs)


def cs_meilleure_main(cartes):
    """(valeur, 5 cartes) de la meilleure main parmi 5 a 7 cartes."""
    meilleure = None
    for combi in itertools.combinations(cartes, 5):
        v = _valeur_5(combi)
        if meilleure is None or v > meilleure[0]:
            meilleure = (v, list(combi))
    return meilleure


def cs_nom_main(valeur):
    return NOMS_MAINS[valeur[0]]


# =============================================================
# POKER : deroulement
# =============================================================
def _pk_suivant(etat, i, condition):
    n = etat["nb_joueurs"]
    for k in range(1, n + 1):
        j = (i + k) % n
        if condition(j):
            return j
    return None


def _pk_nouveau(etat, ev, maintenant):
    n = etat["nb_joueurs"]
    dans = [not etat["partis"][j] and etat["jetons"][j] > 0 for j in range(n)]
    if sum(dans) < 2:
        _aller_au_hall(etat, "Pas assez de joueurs pour le poker : retour au hall.")
        return
    petite_blind, grosse_blind = cs_blinds(etat, maintenant)
    t = {
        "blinds": [petite_blind, grosse_blind],
        "dans_coup": dans,
        "cartes": [[] for _ in range(n)],    # SECRETES
        "tableau": [],
        "paquet": _paquet(),
        "couches": [not d for d in dans],
        "tapis": [False] * n,
        "mise_tour": [0] * n,                # mise de ce tour d enchere
        "engage": [0] * n,                   # total mis dans le coup
        "a_parle": [False] * n,
        "mise_max": 0,
        "relance_min": grosse_blind,
        "tour": "preflop",
        "courant": None,
        "retours": {},                       # voir _rendre_du_temps
        "montrees": None,                    # a l abattage
        "gagnes": None,
        "pots": None,
        "derniere_action": None,
    }
    etat["t"] = t
    bouton = _pk_suivant(etat, etat["bouton"], lambda j: dans[j])
    etat["bouton"] = bouton
    actifs = [j for j in range(n) if dans[j]]
    if len(actifs) == 2:
        petite = bouton                      # tete a tete : le bouton paie la petite
    else:
        petite = _pk_suivant(etat, bouton, lambda j: dans[j])
    grosse = _pk_suivant(etat, petite, lambda j: dans[j])
    t["petite"], t["grosse"] = petite, grosse
    for _ in range(2):
        for j in actifs:
            t["cartes"][j].append(t["paquet"].pop())
    _pk_payer(etat, petite, petite_blind)
    _pk_payer(etat, grosse, grosse_blind)
    t["mise_max"] = max(t["mise_tour"])
    etat["phase"] = "jeu"
    etat["message"] = "Nouvelle donne : blinds " + str(petite_blind) + "/" + str(grosse_blind) + "."
    ev.append(_tous({"type": "cs_pk_donne", "manche": etat["manche"]}))
    _pk_donner_parole(etat, ev, grosse, maintenant)


def _pk_payer(etat, j, montant):
    t = etat["t"]
    paye = min(montant, etat["jetons"][j])
    etat["jetons"][j] -= paye
    t["mise_tour"][j] += paye
    t["engage"][j] += paye
    if etat["jetons"][j] == 0:
        t["tapis"][j] = True
    return paye


def _pk_peut_agir(etat, j):
    t = etat["t"]
    return t["dans_coup"][j] and not t["couches"][j] and not t["tapis"][j]


def _pk_en_lice(etat):
    t = etat["t"]
    return [j for j in range(etat["nb_joueurs"]) if t["dans_coup"][j] and not t["couches"][j]]


def _pk_doit_parler(etat, j):
    t = etat["t"]
    return _pk_peut_agir(etat, j) and (not t["a_parle"][j] or t["mise_tour"][j] < t["mise_max"])


def _pk_donner_parole(etat, ev, depuis, maintenant):
    """Donne la parole au prochain (apres depuis) qui doit encore parler."""
    t = etat["t"]
    en_lice = _pk_en_lice(etat)
    if len(en_lice) == 1:
        _pk_abattage(etat, ev, maintenant, sans_combat=True)
        return
    j = _pk_suivant(etat, depuis, lambda k: _pk_doit_parler(etat, k))
    if j is None:
        _pk_tour_suivant(etat, ev, maintenant)
        return
    t["courant"] = j
    t["retours"] = {}
    _armer(etat, j, maintenant)


def _pk_tour_suivant(etat, ev, maintenant):
    t = etat["t"]
    t["mise_tour"] = [0] * etat["nb_joueurs"]
    t["a_parle"] = [False] * etat["nb_joueurs"]
    t["mise_max"] = 0
    t["relance_min"] = t["blinds"][1]
    t["courant"] = None
    ordre = ["preflop", "flop", "turn", "river"]
    peuvent = [j for j in range(etat["nb_joueurs"]) if _pk_peut_agir(etat, j)]
    while True:
        k = ordre.index(t["tour"]) if t["tour"] in ordre else 3
        if k == 3:
            _pk_abattage(etat, ev, maintenant, sans_combat=False)
            return
        t["tour"] = ordre[k + 1]
        nb = 3 if t["tour"] == "flop" else 1
        t["paquet"].pop()   # carte brulee
        for _ in range(nb):
            t["tableau"].append(t["paquet"].pop())
        noms = {"flop": "Le flop", "turn": "Le tournant", "river": "La rivière"}
        etat["message"] = noms[t["tour"]] + "."
        ev.append(_tous({"type": "cs_pk_tableau", "tour": t["tour"], "tableau": list(t["tableau"])}))
        # Plus personne (ou un seul) ne peut parler : on deroule le tableau.
        if len(peuvent) >= 2:
            break
    _pk_donner_parole(etat, ev, etat["bouton"], maintenant)


def cs_pots(engage, eligibles):
    """
    Decoupe les mises en pot principal et pots secondaires.
    engage : total mis par chacun ; eligibles : ceux qui n ont pas couche.
    Renvoie [{"montant": m, "eligibles": [...]}, ...].
    """
    niveaux = sorted(set(engage[j] for j in eligibles if engage[j] > 0))
    pots, bas = [], 0
    for niv in niveaux:
        montant = sum(min(e, niv) - min(e, bas) for e in engage)
        elig = [j for j in eligibles if engage[j] >= niv]
        if montant > 0:
            if pots and pots[-1]["eligibles"] == elig:
                pots[-1]["montant"] += montant
            else:
                pots.append({"montant": montant, "eligibles": elig})
        bas = niv
    # Ce qui depasse le plus gros niveau des eligibles (mises des couches)
    reste = sum(engage) - sum(p["montant"] for p in pots)
    if reste > 0:
        if pots:
            pots[-1]["montant"] += reste
        else:
            pots.append({"montant": reste, "eligibles": list(eligibles)})
    return pots


def _pk_abattage(etat, ev, maintenant, sans_combat):
    t = etat["t"]
    n = etat["nb_joueurs"]
    en_lice = _pk_en_lice(etat)
    t["courant"] = None
    gains = [0] * n
    valeurs = {}
    if sans_combat:
        gains[en_lice[0]] = sum(t["engage"])
        t["montrees"] = {}
        t["pots"] = [{"montant": sum(t["engage"]), "eligibles": en_lice, "gagnants": en_lice}]
        etat["message"] = etat["noms"][en_lice[0]] + " remporte le pot sans abattage."
        tirees = 0
    else:
        # On complete le tableau si tout le monde est a tapis avant la riviere.
        tirees = 0
        while len(t["tableau"]) < 5:
            t["tableau"].append(t["paquet"].pop())
            tirees += 1
        for j in en_lice:
            valeurs[j] = cs_meilleure_main(t["cartes"][j] + t["tableau"])
        pots = cs_pots(t["engage"], en_lice)
        for p in pots:
            meilleur = max(valeurs[j][0] for j in p["eligibles"])
            gagnants = [j for j in p["eligibles"] if valeurs[j][0] == meilleur]
            part, reste = divmod(p["montant"], len(gagnants))
            for k, j in enumerate(_pk_ordre_apres_bouton(etat, gagnants)):
                gains[j] += part + (1 if k < reste else 0)
            p["gagnants"] = gagnants
        t["pots"] = pots
        t["montrees"] = {str(j): {"cartes": t["cartes"][j],
                                  "main": cs_nom_main(valeurs[j][0]),
                                  "meilleures": valeurs[j][1]} for j in en_lice}
        g0 = pots[0]["gagnants"]
        etat["message"] = " et ".join(etat["noms"][j] for j in g0) + " gagne" \
            + ("nt" if len(g0) > 1 else "") + " avec : " + cs_nom_main(valeurs[g0[0]][0]) + "."
    deltas, details = {}, {}
    for j in range(n):
        if not t["dans_coup"][j]:
            continue
        etat["jetons"][j] += gains[j]
        deltas[j] = gains[j] - t["engage"][j]
        if str(j) in (t["montrees"] or {}):
            details[j] = t["montrees"][str(j)]["main"]
        elif t["couches"][j]:
            details[j] = "couché"
        else:
            details[j] = "pot sans abattage"
    t["gagnes"] = gains
    _solder(etat, deltas, details)
    etat["phase"] = "resultat"
    etat["echeance"] = maintenant + CS_DELAI_POKER_FIN + CS_DELAI_POKER_CARTE * tirees
    ev.append(_tous({"type": "cs_pk_abattage", "manche": etat["manche"],
                     "tableau": list(t["tableau"]), "montrees": t["montrees"],
                     "sans_combat": sans_combat}))


def _pk_ordre_apres_bouton(etat, joueurs):
    n = etat["nb_joueurs"]
    b = etat["bouton"]
    return sorted(joueurs, key=lambda j: (j - b - 1) % n)


def _pk_verifier(etat, i):
    t = etat["t"]
    if etat["jeu"] != "poker" or etat["phase"] != "jeu" or t["courant"] != i:
        return "Ce n'est pas à toi de parler."
    return None


def _pk_apres_action(etat, ev, i, texte, maintenant):
    t = etat["t"]
    t["a_parle"][i] = True
    t["derniere_action"] = {"joueur": i, "texte": texte}
    etat["message"] = etat["noms"][i] + " " + texte + "."
    ev.append(_tous({"type": "cs_pk_action", "joueur": i, "texte": texte}))
    _pk_donner_parole(etat, ev, i, maintenant)


def _pk_coucher(etat, ev, i, message, maintenant):
    err = _pk_verifier(etat, i)
    if err:
        return _erreur(i, err)
    etat["t"]["couches"][i] = True
    _pk_apres_action(etat, ev, i, "se couche", maintenant)
    return ev


def _pk_suivre(etat, ev, i, message, maintenant):
    """Parole (rien a payer) ou suivre (payer la difference)."""
    err = _pk_verifier(etat, i)
    if err:
        return _erreur(i, err)
    t = etat["t"]
    du = t["mise_max"] - t["mise_tour"][i]
    if du <= 0:
        _pk_apres_action(etat, ev, i, "check", maintenant)
        return ev
    paye = _pk_payer(etat, i, du)
    texte = "suit (" + str(paye) + ")" if not t["tapis"][i] else "fait tapis (" + str(paye) + ")"
    _pk_apres_action(etat, ev, i, texte, maintenant)
    return ev


def _pk_relancer(etat, ev, i, message, maintenant):
    """Relancer A un total de mise_tour (montant = total vise pour ce tour)."""
    err = _pk_verifier(etat, i)
    if err:
        return _erreur(i, err)
    t = etat["t"]
    total = _entier(message.get("montant"))
    max_possible = t["mise_tour"][i] + etat["jetons"][i]
    if message.get("tapis"):
        total = max_possible
    if total is None:
        return _erreur(i, "Montant invalide.")
    if total > max_possible:
        return _erreur(i, "Tu n'as pas autant de jetons.")
    minimum = t["mise_max"] + t["relance_min"]
    tapis = total == max_possible
    if total <= t["mise_max"]:
        if tapis:   # tapis qui ne couvre meme pas la mise : c est un suivre
            return _pk_suivre(etat, ev, i, message, maintenant)
        return _erreur(i, "Relance trop petite.")
    if total < minimum and not tapis:
        return _erreur(i, "Relance minimum : " + str(minimum) + ".")
    personne_avant = t["mise_max"] == 0
    ajout = total - t["mise_tour"][i]
    _pk_payer(etat, i, ajout)
    relance = total - t["mise_max"]
    if relance >= t["relance_min"]:
        t["relance_min"] = relance
        # Une vraie relance rouvre la parole a tout le monde.
        for j in range(etat["nb_joueurs"]):
            if j != i:
                t["a_parle"][j] = False
    else:
        # Tapis trop court pour une relance complete : ceux qui avaient deja
        # parle doivent seulement completer (ils peuvent suivre ou se coucher).
        for j in range(etat["nb_joueurs"]):
            if j != i and t["mise_tour"][j] < total:
                t["a_parle"][j] = False
    t["mise_max"] = total
    if t["tapis"][i]:
        texte = "fait tapis (" + str(total) + ")"
    else:
        texte = ("mise " if personne_avant else "relance à ") + str(total)
    _pk_apres_action(etat, ev, i, texte, maintenant)
    return ev


def cs_main_poker(etat, i):
    """Message prive : les deux cartes de i (ou rien hors poker)."""
    if etat["jeu"] != "poker" or etat["t"] is None or i >= etat["nb_joueurs"]:
        return None
    return {"type": "cs_main", "index": i, "manche": etat["manche"], "cartes": etat["t"]["cartes"][i]}


# =============================================================
# ETAT PUBLIC
# =============================================================
def cs_etat_public(etat, maintenant, pour=None):
    """
    L etat que voit le joueur pour (ou n importe qui). Rien de secret n en
    depend : au blackjack, ou tout le monde joue a la fois, chacun recoit
    seulement SON chrono, et sa main dans courant / main_courante.
    """
    limite = etat["echeance"]
    bj_joueur = None
    if etat["phase"] == "jeu" and etat["jeu"] == "blackjack":
        limites = {j: etat["t"]["limites"][j] for j in cs_bj_attendus(etat)}
        bj_joueur = pour if pour in limites else min(limites)
        limite = limites[pour] if pour in limites else max(limites.values())
    delai = None if limite is None else max(0, round(limite - maintenant))
    petite, grosse = etat["t"]["blinds"] if etat["jeu"] == "poker" and etat["t"] else cs_blinds(etat, maintenant)
    votants, requis = cs_votes_hall(etat)
    bareme = CS_INTENSITES[etat["intensite"]]
    pub = {
        "type": "cs_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "jetons": etat["jetons"],
        "gorgees": etat["gorgees"],
        "distribuees": etat["distribuees"],
        "recharges": etat["recharges"],
        "jeu": etat["jeu"],
        "phase": etat["phase"],
        "manche": etat["manche"],
        "delai": delai,
        "message": etat["message"],
        "bilan": etat["bilan"],
        "historique": etat["historique"],
        "intensite": etat["intensite"],
        "tournoi": _tournoi_public(etat, maintenant),
        "votes_hall": votants,
        "votes_requis": requis,
        "regles": {"depart": CS_JETONS_DEPART, "mise_min": CS_MISE_MIN, "par_gorgee": bareme["par_gorgee"],
                   "par_distrib": bareme["par_distrib"], "recharge": CS_RECHARGE,
                   "max": bareme["max"], "sans_gorgee": bareme["seuil"],
                   "poker_conseil": CS_POKER_CONSEIL,
                   "petite": petite, "grosse": grosse},
        "table": None,
    }
    t = etat["t"]
    if t is None:
        return pub
    if etat["jeu"] == "roulette":
        pub["table"] = {"mises": t["mises"], "prets": t["prets"], "numero": t["numero"]}
    elif etat["jeu"] == "blackjack":
        croupier = list(t["croupier"])
        if t["cache"] and len(croupier) >= 2:
            croupier[1] = "??"
        mains = [[dict(m, valeur=cs_valeur_bj(m["cartes"])[0],
                       peut_splitter=cs_peut_splitter(m, etat["jetons"][j], len(t["mains"][j])))
                  for m in t["mains"][j]] for j in range(etat["nb_joueurs"])]
        pub["table"] = {
            "mises": t["mises"], "prets": t["prets"], "mains": mains, "croupier": croupier,
            "a_jouer": cs_bj_attendus(etat), "mains_courantes": t["courantes"],
            "courant": bj_joueur, "main_courante": None if bj_joueur is None else t["courantes"][bj_joueur],
            "valeur_croupier": cs_valeur_bj([c for c in croupier if c != "??"])[0] if croupier else 0,
            "tires_croupier": t["tires_croupier"],
        }
    elif etat["jeu"] == "poker":
        pub["table"] = {
            "dans_coup": t["dans_coup"], "nb_cartes": [len(c) for c in t["cartes"]],
            "tableau": t["tableau"], "couches": t["couches"], "tapis": t["tapis"],
            "mise_tour": t["mise_tour"], "engage": t["engage"], "pot": sum(t["engage"]),
            "mise_max": t["mise_max"], "relance_min": t["relance_min"], "tour": t["tour"],
            "courant": t["courant"], "bouton": etat["bouton"], "petite": t["petite"],
            "grosse": t["grosse"], "montrees": t["montrees"], "gagnes": t["gagnes"],
            "pots": t["pots"], "derniere_action": t["derniere_action"],
        }
    return pub


# =============================================================
# AIGUILLAGE DES ACTIONS
# =============================================================
CS_ACTIONS = {
    "cs_choisir": _choisir,
    "cs_hall": _hall,
    "cs_pret": _pret,
    "cs_rl_miser": _rl_miser,
    "cs_rl_annuler": _rl_annuler,
    "cs_bj_miser": _bj_miser,
    "cs_bj_annuler": _bj_annuler,
    "cs_bj_tirer": _bj_tirer,
    "cs_bj_rester": _bj_rester,
    "cs_bj_doubler": _bj_doubler,
    "cs_bj_splitter": _bj_splitter,
    "cs_pk_coucher": _pk_coucher,
    "cs_pk_suivre": _pk_suivre,
    "cs_pk_relancer": _pk_relancer,
}


def cs_action(etat, i, message, maintenant):
    fn = CS_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"]:
        return []
    ev = []
    avant = etat["version"]
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] = avant + 1
    return res


# =============================================================
# MINUTEUR : choix par defaut d un joueur absent ou trop lent
# =============================================================
def cs_attendus(etat):
    """Les joueurs que la table attend (un seul au poker)."""
    t = etat["t"]
    if t is None or etat["phase"] != "jeu":
        return []
    if etat["jeu"] == "blackjack":
        return cs_bj_attendus(etat)
    return [] if t["courant"] is None else [t["courant"]]


def _armer(etat, i, maintenant):
    """Rearme le chrono de i, attendu par la table (court s il est parti)."""
    if etat["jeu"] == "blackjack":
        _bj_limite(etat, i, maintenant)
        etat["echeance"] = min(etat["t"]["limites"][j] for j in cs_bj_attendus(etat))
    else:
        etat["echeance"] = maintenant + (CS_DELAI_ABSENT if etat["partis"][i] else CS_DELAI_POKER)


def _rendre_du_temps(etat, i, maintenant):
    """
    i revient alors que la table l attend : il retrouve un chrono entier, une
    seule fois par decision. Un telephone qui se reconnecte en boucle (wifi
    faible) le relancait a chaque retour, et la table n avancait plus.
    """
    t = etat["t"]
    _armer(etat, i, maintenant)
    bj = etat["jeu"] == "blackjack"
    fin = t["retours"].setdefault(str(i), t["limites"][i] if bj else etat["echeance"])
    if bj:
        t["limites"][i] = min(t["limites"][i], fin)
        etat["echeance"] = min(t["limites"][j] for j in cs_bj_attendus(etat))
    else:
        etat["echeance"] = min(etat["echeance"], fin)


def cs_prochaine_echeance(etat):
    return etat["echeance"]


def cs_expirer(etat, maintenant):
    """L echeance est passee : on avance a la place de qui on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev = []
    avant = etat["version"]
    phase, jeu = etat["phase"], etat["jeu"]
    if phase == "mises":
        if any(_a_mise(etat, j) for j in range(etat["nb_joueurs"])):
            _lancer(etat, ev, maintenant)
        elif _temps_ecoule(etat, maintenant):
            _finir_tournoi(etat)
        else:
            # Personne n a mise : on attend encore (sans rien jouer), et ceux
            # qui avaient passe retrouvent le choix.
            etat["t"]["prets"] = [False] * etat["nb_joueurs"]
            etat["echeance"] = maintenant + CS_DELAI_MISES
            etat["message"] = "Personne n'a misé. Faites vos jeux, ou retournez au hall."
    elif phase == "resultat":
        _nouveau_coup(etat, ev, maintenant)
    elif phase == "jeu" and jeu == "blackjack":
        # Reste d office, pour tous ceux dont le temps est passe.
        for i in [j for j in cs_bj_attendus(etat) if etat["t"]["limites"][j] <= maintenant]:
            _bj_rester(etat, ev, i, {}, maintenant)
    elif phase == "jeu" and jeu == "poker":
        t = etat["t"]
        i = t["courant"]
        if t["mise_tour"][i] >= t["mise_max"]:
            _pk_suivre(etat, ev, i, {}, maintenant)
        else:
            _pk_coucher(etat, ev, i, {}, maintenant)
    elif phase == "hall" and _temps_ecoule(etat, maintenant):
        _finir_tournoi(etat)
    else:
        etat["echeance"] = None
        return ev
    etat["version"] = avant + 1
    return ev


# =============================================================
# DEPARTS ET RETOURS
# =============================================================
def cs_joueur_parti(etat, index, maintenant):
    """Renvoie les evenements (le depart peut lancer la roue ou la donne)."""
    ev = []
    if index >= etat["nb_joueurs"]:
        return ev
    etat["partis"][index] = True
    etat["version"] += 1
    if etat["pause"] is None and not _presents(etat):
        etat["pause"] = maintenant
    if index in cs_attendus(etat):
        _armer(etat, index, maintenant)
    elif _rentrer_si_vote(etat):
        pass      # il manquait sa voix : sans lui, la majorite y est
    elif etat["phase"] == "mises":
        # Celui qui part ne bloque plus le « tous prets ».
        _peut_lancer(etat, ev, maintenant)
    return ev


def _reprendre(etat, maintenant):
    """
    Toute la table etait partie : le chrono du tournoi reprend ou il en etait.
    Sinon, apres une coupure generale, le premier revenu gagnait seul.
    """
    if etat["pause"] is None:
        return
    duree = maintenant - etat["pause"]
    etat["pause"] = None
    tn = etat["tournoi"]
    if tn is None or tn["fin"] is None or etat["phase"] == "fin":
        return
    tn["debut"] += duree
    tn["fin"] += duree
    if etat["phase"] == "hall":
        etat["echeance"] = tn["fin"]


def cs_joueur_revenu(etat, index, maintenant):
    if index >= etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    _reprendre(etat, maintenant)
    if index in cs_attendus(etat):
        _rendre_du_temps(etat, index, maintenant)
