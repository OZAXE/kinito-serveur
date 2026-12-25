"""
Kinito en ligne : actions recues, minuteurs et messages. Les regles sont ici aussi.
"""
import math
import random

from doses import lire_doses
import suivi
from jeux import classement, objets
from jeux.table import diffuser, envoyer, salons, signaler


def construire_etat_public(code_salon):
    """
    Construit l etat visible par tous les joueurs :
    - noms, ordre de jeu, sens de rotation
    - annonce actuelle et precedente
    - si c est la premiere annonce
    NE contient pas le vrai score des des (secret).
    """
    salon = salons[code_salon]
    etat = salon["etat"]
    return {
        "type": "etat",
        "joueurs": [j["nom"] for j in salon["joueurs"]],
        "joueur_courant": etat["joueur_courant"],
        "sens": etat["sens"],
        "annonce_precedente": etat["annonce_precedente"],
        "premiere_annonce": etat["premiere_annonce"],
        "phase": etat["phase"],
        "message": etat.get("message", ""),
        "partis": etat.get("partis", []),
        "difficulte": etat.get("difficulte", DIFFICULTE_DEFAUT),
        "doses": etat["doses"],
    }
# =============================================================
# LOGIQUE DU KINITO
# Toutes les regles du jeu sont ici, cote serveur.
# Le serveur est l arbitre unique : on ne peut pas tricher.
# =============================================================

KN_JOUEURS_MAX = 14     # au dela, les prenoms se recouvrent autour de la table sur un telephone

TABLEAU_GORGEES = {
    32: [3, 6],
    41: [4, 8], 42: [4, 8], 43: [4, 8],
    52: [5, 10], 53: [5, 10], 54: [5, 10],
    61: [6, 12], 62: [6, 12], 63: [6, 12], 64: [6, 12], 65: [6, 12],
    11: [7, 14], 22: [8, 16], 33: [9, 18], 44: [10, 20],
    55: [11, 22], 66: [12, 24],
    21: [9, 18],
}

ECHELLE = [
    31,
    32, 41, 42, 43, 52, 53, 54, 61, 62, 63, 64, 65,
    11, 22, 33, 44, 55, 66,
    21,
]

SCORE_CHANGE_SENS = 31
SCORE_ANNULE = 51

# 31 et 51 se resolvent des le lancer : on ne peut pas les annoncer.
# 31 reste dans ECHELLE car il sert de plancher au classement.
SCORES_ANNONCABLES = [s for s in ECHELLE if s != SCORE_CHANGE_SENS]

# Difficulte : multiplicateur applique aux gorgees en fin de manche.
# Par defaut 1.0, pour que les clients qui n envoient pas de difficulte
# (la version 2D) gardent exactement le comportement d avant.
DIFFICULTES = {"facile": 0.5, "normal": 0.75, "difficile": 1.0}
DIFFICULTE_DEFAUT = "difficile"
# pourcent : part du tableau que l on boit (0 = celle de la difficulte) ; cul_sec : ce que coute
# le 21 (0 = un vrai cul sec) ; cinquante_et_un : pour toute la table ; pari : 0 = on parie sans boire.
KN_DOSES = {"pourcent": 0, "cul_sec": 0, "cinquante_et_un": 1, "pari": 1}

# Apres un « Menteur ! », la page montre les des avant l ecran de resultat (ms).
DELAI_REVELATION = 5500


def appliquer_difficulte(etat, gorgees):
    """Ajuste le nombre de gorgees selon la difficulte du salon."""
    if gorgees is None:
        return etat["doses"]["cul_sec"] or None      # None = cul sec
    if gorgees <= 0:
        return gorgees          # pas de penalite
    mult = etat.get("multiplicateur", 1.0)
    return max(1, math.floor(gorgees * mult + 0.5))


def rang(score):
    """Rang d un score dans l echelle (plus grand = plus fort)."""
    try:
        return ECHELLE.index(score)
    except ValueError:
        return -1


def lancer_des():
    """Lance deux des a 6 faces et retourne le score Kinito."""
    d1 = random.randint(1, 6)
    d2 = random.randint(1, 6)
    grand = max(d1, d2)
    petit = min(d1, d2)
    return grand * 10 + petit


def initialiser_etat_kinito(nb_joueurs):
    """Cree l etat initial d une partie Kinito."""
    return {
        "phase": "lancer",          # phases : lancer, reaction, resultat
        "joueur_courant": 0,
        "sens": 1,                  # +1 ou -1
        "score_reel": 0,            # secret, seul le lanceur le voit
        "score_annonce": 0,         # public
        "annonce_precedente": 0,
        "premiere_annonce": True,
        "message": "",
        "revelation": False,        # faut-il montrer le vrai score ?
        "doses": dict(KN_DOSES),
        "paris": {},                # index -> "ment" ou "vrai" : secret jusqu a la revelation
        "partis": [False] * nb_joueurs,   # places laissees vides en cours de partie
    }


def joueur_suivant(etat, index):
    """Retourne l index du joueur suivant, en sautant ceux qui sont partis."""
    nb = etat["nb_joueurs"]
    partis = etat.get("partis") or [False] * nb
    suivant = index
    for _ in range(nb):
        suivant = (suivant + etat["sens"] + nb) % nb
        if not partis[suivant]:
            return suivant
    # Plus personne : on rend le voisin direct pour ne pas boucler.
    return (index + etat["sens"] + nb) % nb


def kinito_reacteur(etat):
    """
    Celui qui doit repondre a l annonce, fixe au moment de l annonce : une
    arrivee ou un retour pendant qu il reflechit glissait une place entre
    l annonceur et lui, et son « Menteur ! » etait ignore sans un mot.
    """
    if etat["phase"] == "reaction" and etat.get("reacteur") is not None:
        return etat["reacteur"]
    return joueur_suivant(etat, etat["joueur_courant"])


def penalite(score, menteur):
    """Retourne le nombre de gorgees pour un score donne."""
    if score == 21:
        return None  # cas special : cul sec
    entree = TABLEAU_GORGEES.get(score)
    if not entree:
        return 0
    return entree[1] if menteur else entree[0]


def calculer_gorgees_menteur(score_reel, score_annonce):
    """Regle du maximum : on prend la penalite la plus salee."""
    if score_reel == 21 or score_annonce == 21:
        return None  # cul sec
    p_reel = TABLEAU_GORGEES.get(score_reel, [0, 0])[1]
    p_annonce = TABLEAU_GORGEES.get(score_annonce, [0, 0])[1]
    return max(p_reel, p_annonce)


# =============================================================
# ACTIONS DU KINITO
# =============================================================

async def demarrer_kinito(code_salon, message):
    """Demarre une partie Kinito avec les joueurs presents."""
    salon = salons[code_salon]
    nb = len(salon["joueurs"])

    if nb < 2:
        await diffuser(code_salon, {"type": "erreur", "message": "Il faut au moins 2 joueurs."})
        return

    etat = initialiser_etat_kinito(nb)
    etat["nb_joueurs"] = nb

    difficulte = (message or {}).get("difficulte", DIFFICULTE_DEFAUT)
    if not isinstance(difficulte, str) or difficulte not in DIFFICULTES:
        difficulte = DIFFICULTE_DEFAUT
    etat["difficulte"] = difficulte
    etat["doses"] = lire_doses(KN_DOSES, message)
    etat["multiplicateur"] = etat["doses"]["pourcent"] / 100 or DIFFICULTES[difficulte]
    salon["etat"] = etat
    salon["jeu"] = "kinito"

    await diffuser(code_salon, {
        "type": "partie_demarree",
        "jeu": "kinito",
        "joueurs": [j["nom"] for j in salon["joueurs"]],
    })
    await diffuser(code_salon, construire_etat_public(code_salon))


async def kinito_lancer(code_salon, joueur):
    """Le joueur courant lance les des."""
    salon = salons[code_salon]
    etat = salon["etat"]

    # Securite : seul le joueur courant peut lancer, et une seule fois. Un
    # double appui (ou un message rejoue apres une coupure) relancait les des
    # en pleine annonce.
    if etat["phase"] != "lancer" or joueur["index"] != etat["joueur_courant"]:
        return

    score = lancer_des()
    etat["score_reel"] = score

    # Cas speciaux : 31 et 51 s appliquent immediatement
    if score == SCORE_ANNULE:
        etat["score_annonce"] = score
        etat["premiere_annonce"] = True
        etat["annonce_precedente"] = 0
        etat["joueur_courant"] = joueur_suivant(etat, etat["joueur_courant"])
        dose = etat["doses"]["cinquante_et_un"]
        etat["message"] = ("51 : " + (f"tout le monde boit {dose} gorgée{'s' if dose > 1 else ''}, " if dose else "")
                           + "on repart de zéro !")
        etat["phase"] = "lancer"
        await diffuser(code_salon, {
            "type": "effet_special",
            "effet": "51",
            "message": etat["message"],
            # "lanceur" : le tour a deja avance, un client ne peut plus deviner
            # qui vient de lancer. "etat" evite de rediffuser un etat separe,
            # qui ecraserait aussitot ce message chez les clients existants.
            "lanceur": joueur["index"],
            "etat": construire_etat_public(code_salon),
        })
        return

    if score == SCORE_CHANGE_SENS:
        etat["score_annonce"] = score
        etat["sens"] = -etat["sens"]
        # Le 31 relance les annonces : il ne se pose pas comme score a battre.
        # (31 est le plus faible de l ECHELLE et n a pas d entree dans
        # TABLEAU_GORGEES : le garder comme reference rendait gratuits
        # l abandon et les accusations qui en decoulent.)
        etat["annonce_precedente"] = 0
        etat["premiere_annonce"] = True
        sens_texte = "horaire" if etat["sens"] == 1 else "anti-horaire"
        etat["message"] = f"31 : changement de sens ({sens_texte}) !"
        etat["joueur_courant"] = joueur_suivant(etat, etat["joueur_courant"])
        etat["phase"] = "lancer"
        await diffuser(code_salon, {
            "type": "effet_special",
            "effet": "31",
            "message": etat["message"],
            "sens": etat["sens"],
            "lanceur": joueur["index"],
            "etat": construire_etat_public(code_salon),
        })
        return

    # Score normal : on envoie le score UNIQUEMENT au joueur qui a lance
    etat["phase"] = "annonce"
    await kinito_montrer_score(joueur, etat)


async def kinito_montrer_score(joueur, etat):
    """Les des du lanceur, a lui seul."""
    await envoyer(joueur, {
        "type": "ton_score",
        "score": etat["score_reel"],
        "scores_possibles": SCORES_ANNONCABLES,
        "premiere_annonce": etat["premiere_annonce"],
    })


async def kinito_objet_relance(code_salon, joueur, _cible):
    """
    Objet de Grande Soiree : le lanceur rejoue ses des avant d annoncer, sans que
    la table le sache. Ni 31 ni 51, qui se jouent devant tout le monde.
    """
    etat = salons[code_salon]["etat"]
    if etat["phase"] != "annonce" or joueur["index"] != etat["joueur_courant"]:
        return "Lance d'abord tes dés : l'objet sert juste avant d'annoncer."
    interdits = (SCORE_ANNULE, SCORE_CHANGE_SENS, etat["score_reel"])
    score = lancer_des()
    while score in interdits:
        score = lancer_des()
    etat["score_reel"] = score
    await kinito_montrer_score(joueur, etat)
    return None


objets.declarer("kinito_relance", "kinito", "Dés pipés",
                "Après ton lancer, rejoue tes dés une fois. Personne ne le saura.",
                kinito_objet_relance, secret=True)


async def kinito_annoncer(code_salon, joueur, score_annonce):
    """Le joueur courant annonce un score (vrai ou bluff)."""
    salon = salons[code_salon]
    etat = salon["etat"]

    if etat["phase"] != "annonce" or joueur["index"] != etat["joueur_courant"]:
        return

    if score_annonce not in SCORES_ANNONCABLES:
        await envoyer(joueur, {
            "type": "erreur",
            "message": "Ce score ne peut pas être annoncé.",
        })
        return

    etat["score_annonce"] = score_annonce
    etat["paris"] = {}
    # Le joueur suivant va reagir
    index_reacteur = joueur_suivant(etat, etat["joueur_courant"])
    etat["reacteur"] = index_reacteur
    etat["phase"] = "reaction"

    nom_annonceur = salon["joueurs"][etat["joueur_courant"]]["nom"]
    nom_reacteur = salon["joueurs"][index_reacteur]["nom"]

    # On informe tout le monde de l annonce
    await diffuser(code_salon, {
        "type": "annonce",
        "annonceur": nom_annonceur,
        "index_annonceur": etat["joueur_courant"],
        "reacteur": nom_reacteur,
        "index_reacteur": index_reacteur,
        # Le score annonce est fourni pour que les clients qui le souhaitent
        # puissent l afficher brievement a tous (version 3D, ou les joueurs
        # peuvent etre a distance et ne pas s entendre). Le client 2D ne lit
        # pas ce champ : il garde sa regle d attention, l annonce y reste
        # purement verbale.
        "score_annonce": score_annonce,
    })

    # On envoie separement au reacteur pour qu il sache que c est son tour.
    # (Avant : si sa connexion etait morte, l exception coupait celle de
    # l ANNONCEUR, qui se retrouvait "parti" au milieu de son tour.)
    await envoyer(salon["joueurs"][index_reacteur], {
        "type": "a_toi_de_reagir",
        "annonceur": nom_annonceur,
        "premiere_annonce": etat["premiere_annonce"],
    })


async def kinito_parier(code_salon, joueur, choix):
    """
    Ceux qui ne jouent pas parient pendant l annonce : il ment, ou il dit vrai.
    Une fois par annonce, en secret (un pari public soufflerait la reponse).
    Resolu seulement si quelqu un crie « Menteur ! » : sinon les des restent caches.
    """
    etat = salons[code_salon]["etat"]
    i = joueur["index"]
    if etat["phase"] != "reaction" or choix not in ("ment", "vrai") or i >= etat["nb_joueurs"]:
        return
    if i in (etat["joueur_courant"], kinito_reacteur(etat)) or i in etat["paris"]:
        return
    etat["paris"][i] = choix
    await envoyer(joueur, {"type": "pari_pose", "choix": choix})


async def kinito_reaction(code_salon, joueur, choix, score_cite=None):
    """
    Le joueur reacteur fait son choix :
    - prends : on continue
    - menteur : on verifie
    - moins : le joueur doit avoir cite le bon score precedent
    """
    salon = salons[code_salon]
    etat = salon["etat"]
    index_reacteur = kinito_reacteur(etat)

    # Hors de la phase de reaction (panneau reste ouvert apres une coupure,
    # manche relancee entre-temps), une reaction faisait avancer le tour
    # n importe comment.
    if etat["phase"] != "reaction" or joueur["index"] != index_reacteur:
        return

    score_reel = etat["score_reel"]
    score_annonce = etat["score_annonce"]
    annonce_prec = etat["annonce_precedente"]
    nom_annonceur = salon["joueurs"][etat["joueur_courant"]]["nom"]
    nom_reacteur = salon["joueurs"][index_reacteur]["nom"]

    if choix == "prends":
        # Le jeu continue : l annonce devient la reference
        etat["annonce_precedente"] = score_annonce
        etat["premiere_annonce"] = False
        etat["joueur_courant"] = index_reacteur
        etat["phase"] = "lancer"
        await diffuser(code_salon, {
            "type": "joueur_prend",
            "nom": nom_reacteur,
        })
        await diffuser(code_salon, construire_etat_public(code_salon))

    elif choix == "menteur":
        il_mentait = score_reel != score_annonce
        if il_mentait:
            suivi.noter(etat, "demasques", index_reacteur)
            gorgees = calculer_gorgees_menteur(score_reel, score_annonce)
            await fin_manche(code_salon, etat["joueur_courant"], True,
                             f"{nom_annonceur} a été démasqué !", gorgees, score_reel, score_annonce)
        else:
            gorgees = penalite(score_annonce, False)
            await fin_manche(code_salon, index_reacteur, False,
                             f"{nom_reacteur} a accusé à tort", gorgees, score_reel, score_annonce)

    elif choix == "moins":
        # Le reacteur doit avoir cite le bon score precedent
        if etat["premiere_annonce"]:
            gorgees = penalite(score_annonce, False)
            await fin_manche(code_salon, index_reacteur, False,
                             f"{nom_reacteur} a accusé alors qu'il n'y avait pas d'annonce", gorgees, None, score_annonce)
            return

        if score_cite != annonce_prec:
            gorgees = penalite(score_annonce, False)
            await fin_manche(code_salon, index_reacteur, False,
                             f"{nom_reacteur} n'a pas cité le bon score précédent", gorgees, None, score_annonce)
        else:
            annonce_trop_basse = rang(score_annonce) < rang(annonce_prec)
            if annonce_trop_basse:
                gorgees = penalite(annonce_prec, True)
                await fin_manche(code_salon, etat["joueur_courant"], True,
                                 f"{nom_annonceur} a annoncé moins que le précédent", gorgees, None, annonce_prec)
            else:
                gorgees = penalite(score_annonce, False)
                await fin_manche(code_salon, index_reacteur, False,
                                 f"{nom_reacteur} a accusé à tort", gorgees, None, score_annonce)


async def kinito_abandonner(code_salon, joueur):
    """Le joueur courant assume avoir fait moins que le score a battre."""
    salon = salons[code_salon]
    etat = salon["etat"]

    # Seul le joueur courant peut abandonner, et seulement s il y a
    # une annonce a battre (pas a la premiere annonce de la manche).
    if etat["phase"] not in ("lancer", "annonce") or joueur["index"] != etat["joueur_courant"]:
        return
    if etat["premiere_annonce"]:
        return

    nom = salon["joueurs"][etat["joueur_courant"]]["nom"]
    # Il boit la colonne simple du score qu il devait battre.
    gorgees = penalite(etat["annonce_precedente"], False)
    await fin_manche(code_salon, etat["joueur_courant"], False,
                     f"{nom} assume avoir fait moins", gorgees, None, etat["annonce_precedente"])

async def fin_manche(code_salon, index_perdant, menteur, message, gorgees, score_reel, score_base):
    """Envoie le resultat d une manche perdue a tous les joueurs."""
    salon = salons[code_salon]
    etat = salon["etat"]
    nom_perdant = salon["joueurs"][index_perdant]["nom"]
    gorgees = appliquer_difficulte(etat, gorgees)
    annonceur = etat["joueur_courant"]
    accusateur = kinito_reacteur(etat)
    if etat["phase"] == "reaction":       # un duel ; sinon, le lanceur a abandonne
        suivi.noter(etat, "duels", accusateur if index_perdant == annonceur else annonceur)

    # Les paris ne se jugent que si les des sont montres. Bon : on donne une
    # gorgee a qui on veut ; mauvais : on la boit.
    paris = []
    if score_reel is not None:
        verite = "vrai" if score_reel == etat["score_annonce"] else "ment"
        paris = [{"index": i, "nom": salon["joueurs"][i]["nom"], "choix": c, "gagne": c == verite}
                 for i, c in etat["paris"].items() if not etat["partis"][i]]
    etat["paris"] = {}
    for p in paris:
        suivi.noter(etat, "paris", p["index"], 1 if p["gagne"] else -1)
        if not p["gagne"]:
            suivi.noter(etat, "bues", p["index"], etat["doses"]["pari"])
    suivi.noter(etat, "bues", index_perdant, classement.CUL_SEC if gorgees is None else gorgees)
    suivi.ronde(etat, [i for i, p in enumerate(etat["partis"]) if p], pertes={index_perdant: 1})

    # Le prochain tour repart du joueur apres le perdant
    etat["joueur_courant"] = joueur_suivant(etat, index_perdant)
    etat["phase"] = "resultat"

    resultat = {
        "type": "fin_manche",
        "perdant": nom_perdant,
        "index_perdant": index_perdant,   # evite aux clients de retrouver le joueur par son nom
        "menteur": menteur,
        "message": message,
        "gorgees": gorgees,         # None = cul sec (cas du 21)
        "score_reel": score_reel,   # None si on ne revele pas
        "score_base": score_base,
        "index_annonceur": annonceur,
        "index_accusateur": accusateur,
        "paris": paris,
        "dose_pari": etat["doses"]["pari"],
    }
    # Garde pour un joueur qui revient pendant l ecran de resultat.
    etat["dernier_resultat"] = resultat
    await diffuser(code_salon, resultat)
    await signaler(code_salon, "kinito", "manche", perdants=[nom_perdant],
                   details={"gorgees": gorgees, "menteur": menteur, "paris": paris,
                            "delai": DELAI_REVELATION if score_reel is not None else None})
    if suivi.arret_demande(etat):
        await classement.cloturer(code_salon)


async def kinito_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule : la manche en cours est la derniere (kinito_nouvelle_manche refuse ensuite)."""
    if forcer or salons[code_salon]["etat"]["phase"] in ("resultat", "attente"):
        await classement.cloturer(code_salon)


def kinito_rangs(etat):
    """Grande Soiree : le moins de manches perdues, puis le plus de duels gagnes, puis les meilleurs paris."""
    rangs = {}
    for i in range(etat["nb_joueurs"]):
        pertes, duels = suivi.perdu(etat, i), suivi.lire(etat, "duels", i)
        demasques = suivi.lire(etat, "demasques", i)
        rangs[i] = {
            "cle": (pertes, -duels, -suivi.lire(etat, "paris", i)),
            "detail": f"{classement.nombre(pertes, 'manche perdue', 'manches perdues')}, "
                      f"{classement.nombre(duels, 'duel gagné', 'duels gagnés')}",
            "gorgees": suivi.lire(etat, "bues", i),
            "exploit": f"{demasques} menteurs démasqués" if demasques >= 3 else None,
            "comptes": {"kinito": demasques},
        }
    return rangs


def kinito_reprendre(etat):
    """
    Si la partie s etait mise en attente faute de joueurs, elle repart des
    qu il y a de nouveau deux presents (retour ou nouveau venu).
    """
    if etat.get("phase") != "attente" or suivi.arret_demande(etat):
        return
    presents = [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i]]
    if len(presents) < 2:
        return
    if etat["partis"][etat["joueur_courant"]]:
        etat["joueur_courant"] = presents[0]
    etat["premiere_annonce"] = True
    etat["annonce_precedente"] = 0
    etat["score_reel"] = 0
    etat["score_annonce"] = 0
    etat["phase"] = "lancer"
    etat["message"] = "La partie reprend."


async def kinito_joueur_parti(code_salon, index):
    """
    Un joueur quitte en pleine partie : on saute sa place.
    Si le jeu l attendait (a lui de lancer, d annoncer ou de reagir), la
    manche en cours ne peut plus se resoudre : elle repart du joueur present
    suivant.
    """
    salon = salons.get(code_salon)
    if not salon or not salon.get("etat") or salon.get("jeu") != "kinito":
        return
    etat = salon["etat"]
    if index >= len(etat.get("partis", [])):
        return

    # On regarde QUI le jeu attendait avant de marquer la place vide.
    # Au resultat, personne n est attendu : l ecran reste, le tour glisse.
    attendu = etat["phase"] != "resultat" and etat["joueur_courant"] == index
    if etat["phase"] == "reaction" and kinito_reacteur(etat) == index:
        attendu = True

    etat["partis"][index] = True

    presents = [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i]]
    if len(presents) < 2:
        etat["phase"] = "attente"
        etat["message"] = "Il ne reste plus assez de joueurs."
        await diffuser(code_salon, construire_etat_public(code_salon))
        if suivi.arret_demande(etat):
            await classement.cloturer(code_salon)
        return

    if attendu:
        kinito_repartir_apres(etat, index)
        etat["message"] = "Un joueur est parti : la manche repart."
    elif etat["joueur_courant"] == index:
        etat["joueur_courant"] = joueur_suivant(etat, index)

    await diffuser(code_salon, construire_etat_public(code_salon))


def kinito_repartir_apres(etat, index):
    """La manche en cours est abandonnee : une nouvelle repart du present qui suit index."""
    etat["joueur_courant"] = joueur_suivant(etat, index)
    etat["premiere_annonce"] = True
    etat["annonce_precedente"] = 0
    etat["score_reel"] = 0
    etat["score_annonce"] = 0
    etat["phase"] = "lancer"


def kinito_attendu(salon):
    """
    Index du seul joueur qui peut faire avancer la partie, ou None (voir
    jeux/inactif.py). Au resultat, tout le monde a le bouton Nouvelle manche.
    """
    etat = salon["etat"]
    if etat["phase"] in ("lancer", "annonce"):
        index = etat["joueur_courant"]
    elif etat["phase"] == "reaction":
        index = kinito_reacteur(etat)
    else:
        return None
    return None if etat["partis"][index] else index


async def kinito_passer_inactif(code_salon, index):
    """Le joueur attendu n a rien fait : son tour passe, la manche repart du suivant."""
    salon = salons[code_salon]
    kinito_repartir_apres(salon["etat"], index)
    salon["etat"]["message"] = salon["joueurs"][index]["nom"] + " n'a pas joué : la manche repart."
    await diffuser(code_salon, construire_etat_public(code_salon))


async def kinito_nouvelle_manche(code_salon, joueur):
    """Remet les compteurs a zero et relance un tour."""
    salon = salons[code_salon]
    etat = salon["etat"]

    # Tout le monde a le bouton "Nouvelle manche" : seul le premier appui
    # compte. Un appui tardif (panneau reste ouvert, joueur revenu) remettait
    # a zero la manche suivante en plein milieu d une annonce.
    if etat["phase"] != "resultat" or suivi.arret_demande(etat):
        return

    etat["premiere_annonce"] = True
    etat["annonce_precedente"] = 0
    etat["score_reel"] = 0
    etat["score_annonce"] = 0
    etat["phase"] = "lancer"
    etat["message"] = ""
    etat["dernier_resultat"] = None

    await diffuser(code_salon, construire_etat_public(code_salon))
