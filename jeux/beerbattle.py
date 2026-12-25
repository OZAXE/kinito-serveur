"""
BeerBattle en ligne : actions recues, minuteurs et messages. Les regles sont ici aussi.
"""
import asyncio
import random

import paris
from doses import gorgees_dues, lire_doses
import suivi
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


# =============================================================
# CONSTANTES DE BEERBATTLE
# =============================================================
BB_TAILLE = 6           # plateau 6x6 jusqu a 5 joueurs...
BB_TAILLE_GRANDE = 8    # ... 8x8 avec deux paquets de 6 a 8 joueurs
BB_JOUEURS_MAX = 8
BB_JOUEURS_PETIT_PLATEAU = 6    # sur le 6x6, retardataires compris
BB_VERRE_MAX = 20       # gorgees pour etre elimine
# « Derniere tournee » : quand chacun a joue BB_TOURS_AVANT_TOURNEE tours, tout
# le monde boit a la fin de chacun de ses tours. Sans elle, une partie a 8
# durait une demi-heure, dont l essentiel a regarder pour le premier elimine.
BB_TOURS_AVANT_TOURNEE = 4
BB_GORGEES_TOURNEE = 2
BB_DOSES = {"coups": 1, "gorgees": 1}      # on boit `gorgees` tous les `coups` crans du verre ; les degats ne changent pas
BB_OBJET_MAIN_MIN = 2   # objet « Nouvelle donne » : une main vide en recoit deux
BB_GROS_COUP = 8        # a partir de la, l attaque est annoncee en grand


def bb_format(nb_joueurs):
    """
    (taille du plateau, nombre de paquets) selon la table. Un paquet de 54
    cartes couvre un plateau 6x6 (36) et 5 mains ; au-dela on passe a un
    plateau 8x8 (64) et deux paquets (108 cartes pour 64 + 8 mains de 4).
    Les regles ne changent pas, seule la taille grandit.
    """
    return (BB_TAILLE, 1) if nb_joueurs <= 5 else (BB_TAILLE_GRANDE, 2)


def bb_taille(etat):
    return len(etat["plateau"])
 
 
def bb_creer_paquet():
    """Cree les 54 cartes (52 + 2 jokers)."""
    couleurs = ['coeur', 'carreau', 'trefle', 'pique']
    rouge = ['coeur', 'carreau']
    paquet = []
    for coul in couleurs:
        for v in range(2, 11):
            if 2 <= v <= 5:
                type_carte, libelle = 'deplacement', f'Dépl. {v}'
            else:
                type_carte, libelle = 'gorgee', f'{v} gorgées'
            paquet.append({'type': type_carte, 'valeur': v, 'rouge': coul in rouge,
                           'libelle': libelle, 'symbole': str(v)})
        paquet.append({'type': 'valet', 'valeur': 0, 'rouge': coul in rouge, 'libelle': 'Valet (arme 2)', 'symbole': 'V'})
        paquet.append({'type': 'dame',  'valeur': 0, 'rouge': coul in rouge, 'libelle': 'Dame (vide verre)', 'symbole': 'D'})
        paquet.append({'type': 'roi',   'valeur': 0, 'rouge': coul in rouge, 'libelle': 'Roi (arme 6)', 'symbole': 'R'})
        paquet.append({'type': 'as',    'valeur': 0, 'rouge': coul in rouge, 'libelle': 'As (mi-verre CC)', 'symbole': 'A'})
    paquet.append({'type': 'joker', 'valeur': 0, 'rouge': True,  'libelle': 'Joker (mi-verre)', 'symbole': 'J'})
    paquet.append({'type': 'joker', 'valeur': 0, 'rouge': False, 'libelle': 'Joker (mi-verre)', 'symbole': 'J'})
    return paquet
 
 
def bb_initialiser(nb_joueurs):
    """Cree l etat initial d une partie BeerBattle."""
    taille, nb_paquets = bb_format(nb_joueurs)
    paquet = []
    for _ in range(nb_paquets):
        paquet += bb_creer_paquet()
    random.shuffle(paquet)
 
    max_cartes = 3 if nb_joueurs == 5 else 4
 
    # Distribution des mains
    mains = []
    index = 0
    for i in range(nb_joueurs):
        main = []
        for _ in range(max_cartes):
            main.append(paquet[index]); index += 1
        mains.append(main)
 
    # Remplissage du plateau (6x6 ou 8x8)
    plateau = []
    for ligne in range(taille):
        rangee = []
        for colonne in range(taille):
            rangee.append(paquet[index]); index += 1
        plateau.append(rangee)
 
    return {
        "phase": "placement",       # placement, jeu, ramassage, fini
        "nb_joueurs": nb_joueurs,
        "max_cartes": max_cartes,
        "plateau": plateau,
        "mains": mains,
        "armes": [[] for _ in range(nb_joueurs)],
        "verres": [0] * nb_joueurs,
        "doses": dict(BB_DOSES),
        "recus": [0] * nb_joueurs,          # crans pris depuis le debut : une Dame vide le verre, pas ce compte
        "bues": [0] * nb_joueurs,           # ce que chacun a vraiment bu
        "elimine": [False] * nb_joueurs,
        "positions": [None] * nb_joueurs,   # rempli au placement
        "joueur_courant": 0,
        "joueur_en_placement": 0,
        "action_faite": False,
        "tours": [0] * nb_joueurs,          # tours finis par chacun
        "derniere_tournee": False,
        "paris": {},                        # paris des elimines (paris.py)
        "message": "",
    }
 
 
def bb_ajouter_joueur(etat, nom):
    """
    Un retardataire : une main neuve et un verre rempli comme la moyenne de
    la table. Au placement il choisit sa case en dernier ; ensuite il arrive
    sur une case libre au hasard et joue apres les autres.
    """
    n = etat["nb_joueurs"]
    etat["nb_joueurs"] += 1
    etat["mains"].append(random.sample(bb_creer_paquet(), etat["max_cartes"]))
    etat["armes"].append([])
    etat["verres"].append(sum(etat["verres"]) // n)
    etat["recus"].append(0)
    etat["bues"].append(0)
    etat["elimine"].append(False)
    etat["positions"].append(None)
    if "tours" in etat:
        etat["tours"].append(min(etat["tours"]))
    if etat["phase"] != "placement":
        t = bb_taille(etat)
        l, c = random.choice([(l, c) for l in range(t) for c in range(t) if not bb_case_occupee(etat, l, c)])
        etat["positions"][n] = {"ligne": l, "colonne": c}
        etat["message"] = f"{nom} arrive avec un verre à {etat['verres'][n]}."


def bb_asseoir(salon):
    """
    Un retardataire s assoit tant que personne n est elimine : apres, il
    jouerait encore quand ceux qui etaient la depuis le debut regardent.
    """
    etat = salon["etat"]
    absents = bb_absents(salon)
    presents = etat["nb_joueurs"] - sum(1 for i in absents if i < etat["nb_joueurs"])
    if etat["phase"] not in ("placement", "jeu") or any(etat["elimine"]) or presents < 2:
        return False
    # Le plateau 6x6 est serre a 7 : il ne prend qu un joueur de plus que prevu.
    places = BB_JOUEURS_PETIT_PLATEAU if bb_taille(etat) == BB_TAILLE else BB_JOUEURS_MAX
    return asseoir_spectateurs(salon, places - (etat["nb_joueurs"] - presents), bb_ajouter_joueur)


def bb_distance(pos1, pos2):
    """Distance de Manhattan entre deux cases (sans diagonale)."""
    return abs(pos1["ligne"] - pos2["ligne"]) + abs(pos1["colonne"] - pos2["colonne"])
 
 
def bb_case_occupee(etat, ligne, colonne):
    """Vrai si un joueur non elimine est sur cette case."""
    for i in range(etat["nb_joueurs"]):
        if etat["elimine"][i]:
            continue
        p = etat["positions"][i]
        if p and p["ligne"] == ligne and p["colonne"] == colonne:
            return True
    return False
 
 
def bb_joueurs_sur_case(etat, ligne, colonne):
    """Liste des index des joueurs non elimines sur une case."""
    liste = []
    for i in range(etat["nb_joueurs"]):
        if etat["elimine"][i]:
            continue
        p = etat["positions"][i]
        if p and p["ligne"] == ligne and p["colonne"] == colonne:
            liste.append(i)
    return liste
 
 
def bb_plateau_vide(etat):
    """Vrai si toutes les cases sont vides."""
    for ligne in etat["plateau"]:
        for case in ligne:
            if case is not None:
                return False
    return True
 
 
def bb_appliquer_gorgees(etat, cible, nombre):
    """Ajoute des gorgees a un joueur, l elimine si 20 atteint."""
    avant = etat["recus"][cible]
    etat["recus"][cible] += min(nombre, BB_VERRE_MAX - etat["verres"][cible])
    etat["bues"][cible] += gorgees_dues(etat["doses"], avant, etat["recus"][cible])
    etat["verres"][cible] += nombre
    if etat["verres"][cible] >= BB_VERRE_MAX:
        etat["verres"][cible] = BB_VERRE_MAX
        etat["elimine"][cible] = True
 
 
def bb_mi_verre(etat, cible):
    """Mi-verre : moitie de ce qu il reste avant 20, arrondi sup."""
    restant = BB_VERRE_MAX - etat["verres"][cible]
    degats = (restant + 1) // 2     # arrondi superieur
    bb_appliquer_gorgees(etat, cible, degats)
    return degats


def bb_gorgees_texte(nombre):
    return f"{nombre} gorgée" + ("s" if nombre > 1 else "")


async def bb_annoncer_coup(code_salon, salon, diffuser, auteur, cible, gorgees, nature):
    """
    Raconte un coup a toute la table, AVANT l etat qui l applique : au coup
    fatal, seule la victoire est envoyee ensuite. La page ne le montre en
    grand que s il est gros ou s il elimine. nature : cc_mains_nues, cc_gorgee,
    arme, as, joker, ou tournee (la derniere tournee, sans auteur).
    """
    await diffuser(code_salon, {
        "type": "bb_coup",
        "auteur": auteur,
        "cible": cible,
        "gorgees": gorgees,
        "nature": nature,
        "gros": gorgees >= BB_GROS_COUP,
        "ko": salon["etat"]["elimine"][cible],
    })
    if auteur is not None and auteur != cible:
        suivi.noter(salon["etat"], "servies", auteur, gorgees)
        suivi.noter(salon["etat"], "sorties", auteur, 1 if salon["etat"]["elimine"][cible] else 0)
    if salon["etat"]["elimine"][cible]:
        suivi.sortir(salon["etat"], [cible])
        resultat = paris.resoudre(salon["etat"]["paris"], [cible])
        if resultat:
            await diffuser(code_salon, {"type": "bb_paris_resultat", **resultat})


async def bb_parier(code_salon, salons, diffuser, joueur, cible):
    """
    Un elimine mise sur le prochain a sortir. Seuls les paris sont diffuses :
    renvoyer tout l etat refermerait le choix en cours chez celui qui joue.
    """
    etat = salons[code_salon]["etat"]
    if etat["phase"] == "jeu" and paris.placer(etat["paris"], joueur["index"], cible, [not x for x in etat["elimine"]]):
        await diffuser(code_salon, {"type": "bb_paris", "paris": etat["paris"]})
 
 
def bb_etat_public(salon):
    """
    Construit l etat visible par TOUS (sans les mains secretes).
    Le plateau est envoye SANS le contenu des cartes (juste vide ou non).
    """
    etat = salon["etat"]
    # Plateau "masque" : on dit juste si une case a une carte ou non
    plateau_masque = []
    for ligne in etat["plateau"]:
        rangee = []
        for case in ligne:
            rangee.append(case is not None)   # True = carte presente, False = vide
        plateau_masque.append(rangee)
 
    return {
        "type": "bb_etat",
        "phase": etat["phase"],
        "joueurs": [j["nom"] for j in salon["joueurs"]],
        "plateau": plateau_masque,
        "positions": etat["positions"],
        "verres": etat["verres"],
        "doses": etat["doses"],
        "bues": etat["bues"],
        "elimine": etat["elimine"],
        "armes": [[a["type"] for a in armes_j] for armes_j in etat["armes"]],
        "joueur_courant": etat["joueur_courant"],
        "joueur_en_placement": etat["joueur_en_placement"],
        "action_faite": etat["action_faite"],
        "max_cartes": etat["max_cartes"],
        "taille": bb_taille(etat),
        "verre_max": BB_VERRE_MAX,
        # Tour de table en cours, celui du joueur en lice le moins avance.
        "tour": 1 + min((t for i, t in enumerate(etat["tours"]) if not etat["elimine"][i]), default=0),
        "tours_avant_tournee": BB_TOURS_AVANT_TOURNEE,
        "derniere_tournee": etat["derniere_tournee"],
        "gorgees_tournee": BB_GORGEES_TOURNEE,
        "paris": etat["paris"],
        "partis": [i in bb_absents(salon) for i in range(etat["nb_joueurs"])],
        "temps_ecoule": etat.get("temps_ecoule", False),     # Grande Soiree : plusieurs joueurs encore debout
        "message": etat.get("message", ""),
    }
 
 
# =============================================================
# ACTIONS DE BEERBATTLE
# Chaque fonction recoit (salon, joueur, message) et modifie l etat.
# Le serveur appelant doit ensuite diffuser le nouvel etat.
# =============================================================
 
async def bb_demarrer(code_salon, salons, diffuser, message=None):
    """
    Demarre (ou relance) une partie BeerBattle.

    C est ici qu un spectateur entre vraiment dans le jeu : quelqu un arrive
    en cours de partie ne peut pas etre insere (les cartes sont distribuees
    au lancement), mais il est dans salon["joueurs"], donc la manche suivante
    le prend en compte comme tout le monde.
    """
    salon = salons[code_salon]

    # Les places laissees vides en cours de partie ne doivent pas etre
    # redistribuees : on herisserait la nouvelle partie d un siege que
    # personne ne joue, et le tour s y bloquerait. Renumeroter est sans
    # danger ICI, et seulement ici : une nouvelle partie commence, il n y a
    # plus aucun index a preserver -- contrairement a un depart en plein jeu.
    # Le compte d abord : un lancement refuse laisse la partie finie intacte.
    nb = sum(1 for j in salon["joueurs"] if not j.get("parti"))
    if nb < 3:
        await diffuser(code_salon, {"type": "erreur", "message": "BeerBattle nécessite au moins 3 joueurs."})
        return
    # Au-dela de 8, meme deux paquets sur un plateau 8x8 ne suffisent plus
    # (bb_format) : on refuse proprement.
    if nb > BB_JOUEURS_MAX:
        await diffuser(code_salon, {
            "type": "erreur",
            "message": f"BeerBattle se joue à {BB_JOUEURS_MAX} au maximum ({nb} connectés).",
        })
        return
    if len(salon["joueurs"]) > nb:
        salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
        for i, j in enumerate(salon["joueurs"]):
            j["index"] = i
        await envoyer_indices(code_salon)
    salon["etat"] = bb_initialiser(nb)
    salon["etat"]["doses"] = lire_doses(BB_DOSES, message)
    salon["jeu"] = "beerbattle"
    await diffuser(code_salon, {"type": "bb_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await diffuser(code_salon, bb_etat_public(salon))
    await bb_envoyer_mains(code_salon, salons)
 
 
async def bb_envoyer_mains(code_salon, salons):
    """Envoie a chaque joueur SA main secrete, individuellement."""
    salon = salons[code_salon]
    etat = salon["etat"]
    import json
    for i, joueur in enumerate(salon["joueurs"]):
        if i < etat["nb_joueurs"]:
            await envoyer(joueur, {
                "type": "bb_ta_main",
                "main": etat["mains"][i],
                "mon_index": i,
            })
 

async def bb_envoyer_carte_case(code_salon, salons):
    """Envoie au joueur courant le contenu de sa case (a lui seul)."""
    salon = salons[code_salon]
    etat = salon["etat"]
    import json
    idx = etat["joueur_courant"]
    pos = etat["positions"][idx]
    carte_sol = etat["plateau"][pos["ligne"]][pos["colonne"]]
    # On retrouve le joueur courant dans la liste des connectes
    for joueur in salon["joueurs"]:
        if joueur["index"] == idx:
            await envoyer(joueur, {
                "type": "bb_carte_case",
                "carte": carte_sol,   # None s il n y a pas de carte
            })
            break

 
async def bb_placer(code_salon, salons, diffuser, joueur, ligne, colonne):
    """Place un joueur sur sa case de depart."""
    salon = salons[code_salon]
    etat = salon["etat"]
    if etat["phase"] != "placement":
        return
    if joueur["index"] != etat["joueur_en_placement"]:
        return
    if bb_case_occupee(etat, ligne, colonne):
        return
 
    if not bb_case_valide(ligne, colonne, bb_taille(etat)):
        return
 
    etat["positions"][joueur["index"]] = {"ligne": ligne, "colonne": colonne}
    etat["joueur_en_placement"] += 1
    bb_avancer_placement(salon)
    await diffuser(code_salon, bb_etat_public(salon))
 
 
async def bb_deplacer(code_salon, salons, diffuser, joueur, ligne, colonne, via_carte, index_carte):
    """Deplace le joueur courant."""
    salon = salons[code_salon]
    etat = salon["etat"]
    if etat["phase"] != "jeu" or joueur["index"] != etat["joueur_courant"]:
        return
    if etat["action_faite"] or not bb_case_valide(ligne, colonne, bb_taille(etat)):
        return
 
    etat["positions"][joueur["index"]] = {"ligne": ligne, "colonne": colonne}
    # Si deplacement via carte, on la retire de la main
    if via_carte and bb_carte_main(etat, joueur["index"], index_carte) is not None:
        etat["mains"][joueur["index"]].pop(index_carte)
    etat["action_faite"] = True
    await diffuser(code_salon, bb_etat_public(salon))
    await bb_envoyer_mains(code_salon, salons)
    await bb_envoyer_carte_case(code_salon, salons)
 

def bb_carte_main(etat, idx, index_carte, types=None):
    """
    La carte index_carte de la main du joueur idx, si l index est valide et
    la carte d un des types demandes (types None : n importe laquelle).
    Sinon None : l action est refusee (avant, un index absent ou hors bornes
    levait une exception, et n importe quelle carte passait pour une Dame).
    """
    main = etat["mains"][idx]
    if isinstance(index_carte, bool) or not isinstance(index_carte, int) \
            or not 0 <= index_carte < len(main):
        return None
    carte = main[index_carte]
    return carte if types is None or carte["type"] in types else None


def bb_arme_a_portee(etat, idx, cible):
    """La premiere arme posee du joueur qui atteint la cible (Roi : 6, Valet : 2)."""
    dist = bb_distance(etat["positions"][idx], etat["positions"][cible])
    for arme in etat["armes"][idx]:
        portee = 6 if arme["type"] == "roi" else 2
        if dist <= portee:
            return arme
    return None


async def bb_as_deplacer_frapper(code_salon, salons, diffuser, joueur, ligne, colonne, cible, index_carte):
    """
    L As : se deplacer d une case vers une cible, puis la frapper en mi-verre.
    ligne/colonne = destination ; cible = joueur a frapper ; index_carte = l As.
    """
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    if etat["phase"] != "jeu" or idx != etat["joueur_courant"] or etat["action_faite"]:
        return
    if not bb_case_valide(ligne, colonne, bb_taille(etat)):
        return
    if not isinstance(cible, int) or not 0 <= cible < etat["nb_joueurs"]:
        return
    if bb_carte_main(etat, idx, index_carte, ("as",)) is None:
        return

    # On verifie que la destination est bien a 1 case (deplacement As)
    moi = etat["positions"][idx]
    dist = abs(ligne - moi["ligne"]) + abs(colonne - moi["colonne"])
    if dist > 1:
        return

    # On se deplace sur la case
    etat["positions"][idx] = {"ligne": ligne, "colonne": colonne}

    # On verifie que la cible est bien sur cette case
    pos_cible = etat["positions"][cible]
    if not pos_cible or pos_cible["ligne"] != ligne or pos_cible["colonne"] != colonne:
        # Pas de cible valide ici : on annule en remettant la position ? Non,
        # le deplacement reste valable, on ne frappe juste pas.
        etat["action_faite"] = True
        await diffuser(code_salon, bb_etat_public(salon))
        await bb_envoyer_mains(code_salon, salons)
        await bb_envoyer_carte_case(code_salon, salons)
        return

    # Mi-verre sur la cible
    degats = bb_mi_verre(etat, cible)
    etat["mains"][idx].pop(index_carte)
    etat["action_faite"] = True
    etat["message"] = (f"{salon['joueurs'][idx]['nom']} fonce à l'As sur {salon['joueurs'][cible]['nom']}"
                       f" (mi-verre, {bb_gorgees_texte(degats)})")
    await bb_annoncer_coup(code_salon, salon, diffuser, idx, cible, degats, "as")

    if await bb_verifier_victoire(code_salon, salons, diffuser):
        return
    await diffuser(code_salon, bb_etat_public(salon))
    await bb_envoyer_mains(code_salon, salons)
    await bb_envoyer_carte_case(code_salon, salons)

 
async def bb_attaquer(code_salon, salons, diffuser, joueur, cible, index_carte, type_attaque):
    """
    Gere une attaque.
    type_attaque : 'cc_gorgee', 'cc_mains_nues', 'arme', 'as', 'joker'
    cible : index du joueur vise
    index_carte : carte gorgee/as/joker utilisee (peut etre None pour mains nues)
    """
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    if etat["phase"] != "jeu" or idx != etat["joueur_courant"] or etat["action_faite"]:
        return
    if not isinstance(cible, int) or not 0 <= cible < etat["nb_joueurs"]:
        return
    if etat["elimine"][cible]:
        return      # deja sorti : le frapper encore faussait les paris
 
    main = etat["mains"][idx]
    nom, victime = salon["joueurs"][idx]["nom"], salon["joueurs"][cible]["nom"]
 
    if type_attaque == "cc_mains_nues":
        degats = 5 if bb_plateau_vide(etat) else 1
        bb_appliquer_gorgees(etat, cible, degats)
        etat["message"] = f"{nom} frappe {victime} à mains nues ({bb_gorgees_texte(degats)})"
 
    elif type_attaque == "cc_gorgee":
        carte = bb_carte_main(etat, idx, index_carte, ("gorgee",))
        if carte is None:
            return
        degats = carte["valeur"]
        bb_appliquer_gorgees(etat, cible, degats)
        main.pop(index_carte)
        etat["message"] = f"{nom} attaque {victime} ({bb_gorgees_texte(degats)})"
 
    elif type_attaque == "arme":
        # index_carte = carte gorgee ; le serveur verifie la portee via l arme la plus adaptee
        carte = bb_carte_main(etat, idx, index_carte, ("gorgee",))
        if carte is None:
            return
        # On determine quelle arme peut atteindre la cible
        arme_utilisee = bb_arme_a_portee(etat, idx, cible)
        if not arme_utilisee:
            return  # pas d arme a portee
        if arme_utilisee["type"] == "roi":
            degats = (carte["valeur"] + 1) // 2   # divise par 2 arrondi sup
        else:
            degats = carte["valeur"]
        bb_appliquer_gorgees(etat, cible, degats)
        main.pop(index_carte)
        etat["message"] = f"{nom} tire sur {victime} ({bb_gorgees_texte(degats)})"
 
    elif type_attaque == "as":
        if bb_carte_main(etat, idx, index_carte, ("as",)) is None:
            return
        degats = bb_mi_verre(etat, cible)
        main.pop(index_carte)
        etat["message"] = f"{nom} frappe {victime} à l'As (mi-verre, {bb_gorgees_texte(degats)})"
 
    elif type_attaque == "joker":
        # Le Joker se tire avec une arme posee, cible a portee (regle et page).
        if bb_carte_main(etat, idx, index_carte, ("joker",)) is None:
            return
        if bb_arme_a_portee(etat, idx, cible) is None:
            return
        degats = bb_mi_verre(etat, cible)
        main.pop(index_carte)
        etat["message"] = f"{nom} tire au Joker sur {victime} (mi-verre, {bb_gorgees_texte(degats)})"

    else:
        return      # type d attaque inconnu : rien ne se passe

    etat["action_faite"] = True
    await bb_annoncer_coup(code_salon, salon, diffuser, idx, cible, degats, type_attaque)
 
    # Verifie la victoire
    if await bb_verifier_victoire(code_salon, salons, diffuser):
        return
    await diffuser(code_salon, bb_etat_public(salon))
    await bb_envoyer_mains(code_salon, salons)
    await bb_envoyer_carte_case(code_salon, salons)
 
 
async def bb_poser_arme(code_salon, salons, diffuser, joueur, index_carte):
    """Pose une arme (Roi ou Valet) devant soi. Consomme le tour."""
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    if etat["phase"] != "jeu" or idx != etat["joueur_courant"] or etat["action_faite"]:
        return
    carte = bb_carte_main(etat, idx, index_carte, ("roi", "valet"))
    if carte is None:
        return
    etat["armes"][idx].append(carte)
    etat["mains"][idx].pop(index_carte)
    etat["action_faite"] = True
    await diffuser(code_salon, bb_etat_public(salon))
    await bb_envoyer_mains(code_salon, salons)
    await bb_envoyer_carte_case(code_salon, salons)
 
 
async def bb_dame(code_salon, salons, diffuser, joueur, cible, index_carte):
    """Joue une Dame : remet le verre d une cible a zero."""
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    if etat["phase"] != "jeu" or idx != etat["joueur_courant"] or etat["action_faite"]:
        return
    if not isinstance(cible, int) or not 0 <= cible < etat["nb_joueurs"]:
        return
    if bb_carte_main(etat, idx, index_carte, ("dame",)) is None:
        return
    etat["verres"][cible] = 0
    etat["mains"][idx].pop(index_carte)
    etat["action_faite"] = True
    etat["message"] = f"{salon['joueurs'][idx]['nom']} remet à zéro le verre de {salon['joueurs'][cible]['nom']}"
    await diffuser(code_salon, bb_etat_public(salon))
    await bb_envoyer_mains(code_salon, salons)
    await bb_envoyer_carte_case(code_salon, salons)
 

async def bb_objet_main(code_salon, joueur, _cible):
    """Objet de Grande Soiree : le joueur courant change toutes ses cartes avant d agir. Son action lui reste."""
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    if etat["phase"] != "jeu" or idx != etat["joueur_courant"] or etat["action_faite"]:
        return "À jouer au début de ton tour, avant ton action."
    # Des cartes neuves, comme pour un retardataire : le paquet est tout entier sur le plateau.
    nombre = max(BB_OBJET_MAIN_MIN, len(etat["mains"][idx]))
    etat["mains"][idx] = random.sample(bb_creer_paquet(), nombre)
    etat["message"] = f"{joueur['nom']} change toutes ses cartes."
    await diffuser(code_salon, bb_etat_public(salon))
    await bb_envoyer_mains(code_salon, salons)
    return None


objets.declarer("beerbattle_main", "beerbattle", "Nouvelle donne",
                "Au début de ton tour, change toutes tes cartes. Tu en as au moins deux.", bb_objet_main)


async def bb_ne_rien_faire(code_salon, salons, diffuser, joueur):
    """Le joueur passe son action."""
    salon = salons[code_salon]
    etat = salon["etat"]
    if etat["phase"] != "jeu" or joueur["index"] != etat["joueur_courant"] or etat["action_faite"]:
        return
    etat["action_faite"] = True
    await diffuser(code_salon, bb_etat_public(salon))
    await bb_envoyer_carte_case(code_salon, salons)
 
 
async def bb_ramasser(code_salon, salons, diffuser, joueur, decision, index_echange):
    """
    Phase de ramassage apres l action.
    decision : 'prendre', 'echanger', 'rien'
    index_echange : carte a echanger si main pleine
    """
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    if etat["phase"] != "jeu" or joueur["index"] != etat["joueur_courant"] or not etat["action_faite"]:
        return
    pos = etat["positions"][idx]
    carte_sol = etat["plateau"][pos["ligne"]][pos["colonne"]]
 
    if decision == "prendre" and carte_sol is not None:
        if len(etat["mains"][idx]) < etat["max_cartes"]:
            etat["mains"][idx].append(carte_sol)
            etat["plateau"][pos["ligne"]][pos["colonne"]] = None
    elif decision == "echanger" and carte_sol is not None:
        if bb_carte_main(etat, idx, index_echange) is None:
            return      # carte a echanger invalide : le tour n est pas fini
        ma_carte = etat["mains"][idx][index_echange]
        etat["plateau"][pos["ligne"]][pos["colonne"]] = ma_carte
        etat["mains"][idx][index_echange] = carte_sol
 
    # Fin du tour : joueur suivant non elimine (et present)
    etat["message"] = await bb_finir_tour(code_salon, salon, diffuser)
    if await bb_verifier_victoire(code_salon, salons, diffuser):
        return
    await diffuser(code_salon, bb_etat_public(salon))
    await bb_envoyer_mains(code_salon, salons)
 
 
async def bb_finir_tour(code_salon, salon, diffuser):
    """
    Le joueur courant a fini son tour (ou l a laisse passer) : il boit si la
    derniere tournee est lancee, puis la main passe. Rend le texte a afficher
    ("" s il n a rien bu). A l appelant de verifier la victoire.
    """
    etat = salon["etat"]
    idx = etat["joueur_courant"]
    absents = bb_absents(salon)
    texte = ""
    # Seul present face a des absents, il va gagner (BB_DELAI_SEUL) : la
    # tournee ne doit pas l eliminer pendant qu il attend.
    if etat["derniere_tournee"] and not etat["elimine"][idx] and bb_seul_present(salon) is None:
        bb_appliquer_gorgees(etat, idx, BB_GORGEES_TOURNEE)
        texte = f"Dernière tournée : {salon['joueurs'][idx]['nom']} prend {bb_gorgees_texte(BB_GORGEES_TOURNEE)}"
        if etat["elimine"][idx]:
            await bb_annoncer_coup(code_salon, salon, diffuser, None, idx, BB_GORGEES_TOURNEE, "tournee")
    etat["tours"][idx] += 1
    # Un absent ne joue pas : il ne doit pas retarder la tournee des autres.
    if all(t >= BB_TOURS_AVANT_TOURNEE for i, t in enumerate(etat["tours"])
           if not etat["elimine"][i] and i not in absents):
        etat["derniere_tournee"] = True
    bb_passer_la_main(salon, absents)
    return texte


def bb_passer_la_main(salon, absents):
    """Au joueur suivant. Quand la main repasse par le debut de la table, un tour de table est fini."""
    etat = salon["etat"]
    avant = etat["joueur_courant"]
    bb_joueur_suivant(etat, absents)
    etat["action_faite"] = False
    if suivi.actif(etat):
        etat["suivi"]["tour_fini"] = etat["joueur_courant"] <= avant
        if etat["suivi"]["tour_fini"]:
            suivi.ronde(etat, absents, [i for i, x in enumerate(etat["elimine"]) if x])


def bb_joueur_suivant(etat, absents=()):
    """
    Passe au joueur suivant non elimine, en sautant les places vides :
    donner la main a un absent figeait la partie jusqu a son retour.
    """
    nb = etat["nb_joueurs"]
    suivant = etat["joueur_courant"]
    for _ in range(nb):
        suivant = (suivant + 1) % nb
        if not etat["elimine"][suivant] and suivant not in absents:
            break
    else:
        # Personne de disponible : on prend le prochain non elimine.
        suivant = (etat["joueur_courant"] + 1) % nb
        for _ in range(nb):
            if not etat["elimine"][suivant]:
                break
            suivant = (suivant + 1) % nb
    etat["joueur_courant"] = suivant


def bb_absents(salon):
    """
    Index des places laissees vides en cours de partie. Sans les spectateurs
    partis : comptes, ils faisaient croire la table deserte, et la main restait
    a un absent.
    """
    nb = salon["etat"]["nb_joueurs"]
    return {j["index"] for j in salon["joueurs"] if j.get("parti") and j["index"] < nb}


def bb_case_valide(ligne, colonne, taille=BB_TAILLE):
    return (isinstance(ligne, int) and isinstance(colonne, int)
            and 0 <= ligne < taille and 0 <= colonne < taille)


def bb_avancer_placement(salon, inactif=None):
    """
    Au placement, un absent ne choisira jamais sa case : on le place d office
    sur une case libre au hasard, pour que la partie puisse commencer. Pareil
    pour le joueur inactif (present, mais qui n a rien fait).
    """
    etat = salon["etat"]
    absents = bb_absents(salon)
    while (etat["joueur_en_placement"] < etat["nb_joueurs"]
           and (etat["joueur_en_placement"] in absents or etat["joueur_en_placement"] == inactif)):
        i = etat["joueur_en_placement"]
        t = bb_taille(etat)
        libres = [(l, c) for l in range(t) for c in range(t)
                  if not bb_case_occupee(etat, l, c)]
        l, c = random.choice(libres)
        etat["positions"][i] = {"ligne": l, "colonne": c}
        etat["joueur_en_placement"] += 1
    if etat["phase"] == "placement" and etat["joueur_en_placement"] >= etat["nb_joueurs"]:
        etat["phase"] = "jeu"
        etat["joueur_courant"] = etat["nb_joueurs"] - 1
        etat["action_faite"] = False
        # Le premier a jouer est le joueur 0, ou le premier present apres lui.
        bb_joueur_suivant(etat, absents)


async def bb_joueur_parti(code_salon, index):
    """
    Un joueur quitte BeerBattle en pleine partie. Sa place reste (il la
    reprend en revenant), mais si la table l attendait -- pour se placer, ou
    pour jouer son tour -- elle passe au suivant au lieu de l attendre.
    """
    salon = salons.get(code_salon)
    if not salon or not salon.get("etat") or salon.get("jeu") != "beerbattle":
        return
    etat = salon["etat"]
    if index >= etat["nb_joueurs"]:
        return      # un spectateur ne tenait aucune place
    absents = bb_absents(salon)
    bb_programmer_seul(code_salon)
    if len(absents) >= etat["nb_joueurs"]:
        return      # plus personne : on attend un retour
    message = bb_debloquer(salon)
    if message is not None:
        etat["message"] = salon["joueurs"][index]["nom"] + " est parti : " + message
    await diffuser(code_salon, bb_etat_public(salon))
    if message is None or await bb_temps_ecoule(code_salon, salon):
        return
    await bb_envoyer_mains(code_salon, salons)
 
 
def bb_debloquer(salon):
    """
    Si la table attend un absent (pour se placer ou jouer), elle passe au
    present suivant. Rend le texte a afficher, ou None si rien ne bloquait.
    Sert au depart d un joueur, mais aussi a chaque retour : quand toute la
    table se coupait en meme temps, le tour restait au dernier parti, et les
    autres revenaient devant une partie qui l attendait pour toujours.
    """
    etat = salon["etat"]
    absents = bb_absents(salon)
    en_lice = [i for i in range(etat["nb_joueurs"]) if not etat["elimine"][i] and i not in absents]
    if not en_lice:
        return None      # personne ne peut jouer : on verra au premier retour
    if etat["phase"] == "placement" and etat["joueur_en_placement"] in absents:
        bb_avancer_placement(salon)
        return "il est placé d'office."
    if etat["phase"] == "jeu" and etat["joueur_courant"] in absents:
        bb_passer_la_main(salon, absents)
        return "son tour passe."
    return None


def bb_attendu(salon):
    """Index du seul joueur qui peut faire avancer la partie, ou None (voir jeux/inactif.py)."""
    etat = salon["etat"]
    if etat["phase"] == "placement":
        index = etat["joueur_en_placement"]
    elif etat["phase"] == "jeu":
        index = etat["joueur_courant"]
    else:
        return None
    return None if index in bb_absents(salon) or etat["elimine"][index] else index


async def bb_passer_inactif(code_salon, index):
    """Le joueur attendu n a rien fait : il est place au hasard, ou son tour passe."""
    salon = salons[code_salon]
    etat = salon["etat"]
    nom = salon["joueurs"][index]["nom"]
    if etat["phase"] == "placement":
        bb_avancer_placement(salon, inactif=index)
        etat["message"] = nom + " n'a pas joué : pion placé au hasard."
    else:
        bu = await bb_finir_tour(code_salon, salon, diffuser)
        etat["message"] = nom + " n'a pas joué : son tour passe." + (f" {bu}." if bu else "")
        if await bb_verifier_victoire(code_salon, salons, diffuser):
            return
    await diffuser(code_salon, bb_etat_public(salon))
    await bb_envoyer_mains(code_salon, salons)


def bb_revenu(code_salon, salon):
    """Un joueur revient : la table n attend plus un absent, et le delai du seul present est revu."""
    message = bb_debloquer(salon)
    if message is not None:
        salon["etat"]["message"] = "La partie reprend : " + message
    bb_programmer_seul(code_salon)


async def bb_verifier_victoire(code_salon, salons, diffuser):
    """Verifie s il ne reste qu un joueur."""
    salon = salons[code_salon]
    etat = salon["etat"]
    survivants = [i for i in range(etat["nb_joueurs"]) if not etat["elimine"][i]]
    if len(survivants) <= 1:
        await bb_declarer_vainqueur(code_salon, salon, survivants[0] if survivants else None)
        return True
    if await bb_temps_ecoule(code_salon, salon):
        return True
    # Une elimination peut laisser un seul present face a des absents, ou plus
    # personne en lice a table : sans ce delai, la partie ne finissait jamais.
    # Deja en route, il n est pas rearme : chaque coup le repousserait.
    if salon.get("bb_seul") is None or salon["bb_seul"].done():
        bb_programmer_seul(code_salon)
    return False


async def bb_temps_ecoule(code_salon, salon, forcer=False):
    """
    Grande Soiree : le temps est ecoule et le tour de table est fini (chacun a
    joue autant). Les verres les moins remplis gagnent. Vrai si la partie s arrete.
    """
    etat = salon["etat"]
    if etat["phase"] == "fini" or not suivi.arret_demande(etat):
        return False
    if not forcer and not (etat["phase"] == "jeu" and etat["suivi"].get("tour_fini") and not etat["action_faite"]):
        return False
    annuler_bb_seul(salon)
    absents = bb_absents(salon)
    en_lice = [i for i, x in enumerate(etat["elimine"]) if not x and i not in absents]
    rangs = bb_rangs(etat)
    mieux = min((rangs[i]["cle"] for i in en_lice), default=None)
    noms = [salon["joueurs"][i]["nom"] for i in en_lice if rangs[i]["cle"] == mieux]
    etat["phase"] = "fini"
    etat["gagnant_nom"] = " et ".join([", ".join(noms[:-1])] * (len(noms) > 1) + noms[-1:]) or "Personne"
    etat["temps_ecoule"] = True
    etat["message"] = "Temps écoulé : le verre le moins rempli gagne."
    await diffuser(code_salon, bb_etat_public(salon))
    await diffuser(code_salon, {"type": "bb_victoire", "gagnant": etat["gagnant_nom"]})
    await signaler(code_salon, "beerbattle", "victoire", gagnants=noms)
    await classement.cloturer(code_salon)
    return True


async def bb_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule : on finit le tour de table en cours."""
    await bb_temps_ecoule(code_salon, salons[code_salon], forcer)


def bb_rangs(etat):
    """
    Grande Soiree : le vainqueur, puis ceux qui sont en lice (le verre le moins
    rempli, puis le plus de gorgees servies), puis les elimines, le dernier sorti devant.
    """
    rangs = {}
    for i in range(etat["nb_joueurs"]):
        k = suivi.ordre_sortie(etat, i)
        servies, sorties = suivi.lire(etat, "servies", i), suivi.lire(etat, "sorties", i)
        if i == etat["suivi"].get("vainqueur"):
            cle, detail = (0,), "Dernier debout"
        elif k is None:
            cle = (1, etat["verres"][i], -servies)
            detail = f"Encore debout, verre à {etat['verres'][i]}, {classement.nombre(servies, 'servie', 'servies')}"
        else:
            cle = (2, -k)
            detail = "Premier éliminé" if k == 0 else f"{classement.ordinal(k + 1)} éliminé"
        rangs[i] = {"cle": cle, "detail": detail, "gorgees": etat["bues"][i],
                    "exploit": f"{sorties} joueurs éliminés" if sorties >= 2 else None, "comptes": {"beerbattle": sorties}}
    return rangs


async def bb_declarer_vainqueur(code_salon, salon, gagnant):
    etat = salon["etat"]
    annuler_bb_seul(salon)
    if gagnant is not None and suivi.actif(etat):
        etat["suivi"]["vainqueur"] = gagnant
    nom = salon["joueurs"][gagnant]["nom"] if gagnant is not None else "Personne"
    etat["phase"] = "fini"
    etat["gagnant_nom"] = nom
    await diffuser(code_salon, {"type": "bb_victoire", "gagnant": nom})
    await signaler(code_salon, "beerbattle", "victoire",
                   gagnants=[nom] if gagnant is not None else [])
    await classement.cloturer(code_salon)


# --- Seul present ---
# La victoire ne compte que les elimines : si tous les autres joueurs encore
# en lice quittent la table, le dernier present jouait seul sans fin. S il le
# reste BB_DELAI_SEUL secondes, il gagne. Pas tout de suite : une simple
# coupure de reseau ferait perdre les autres. Meme delai quand il ne reste a
# table que des elimines ou des spectateurs : la partie se termine sans
# vainqueur, sinon ils ne pouvaient ni jouer ni en relancer une.
BB_DELAI_SEUL = 120


def bb_seul_present(salon):
    """L index du seul joueur en lice present, quand les autres en lice sont absents."""
    etat = salon["etat"]
    absents = bb_absents(salon)
    en_lice = [i for i in range(etat["nb_joueurs"]) if not etat["elimine"][i]]
    presents = [i for i in en_lice if i not in absents]
    return presents[0] if len(presents) == 1 and len(en_lice) >= 2 else None


def bb_sans_joueur(salon):
    """Des gens a table (elimines, spectateurs), mais plus aucun joueur en lice : rien ne peut avancer."""
    absents = bb_absents(salon)
    etat = salon["etat"]
    return (not personne_a_table(salon)
            and all(i in absents for i in range(etat["nb_joueurs"]) if not etat["elimine"][i]))


def annuler_bb_seul(salon):
    t = salon.get("bb_seul")
    if t is not None and not t.done() and t is not asyncio.current_task():
        t.cancel()
    salon["bb_seul"] = None


def bb_programmer_seul(code_salon):
    """(Re)arme le delai si un seul joueur en lice (ou aucun) reste present, sinon l annule."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "beerbattle" or not salon.get("etat"):
        return
    annuler_bb_seul(salon)
    if salon["etat"]["phase"] != "fini" and (bb_seul_present(salon) is not None or bb_sans_joueur(salon)):
        salon["bb_seul"] = asyncio.ensure_future(bb_minuteur_seul(code_salon, salon, salon["etat"]))


async def bb_minuteur_seul(code_salon, salon, etat):
    await asyncio.sleep(BB_DELAI_SEUL)
    if salons.get(code_salon) is not salon:
        return
    async with verrou(salon):
        if salon.get("bb_seul") is not asyncio.current_task():
            return
        salon["bb_seul"] = None
        if salon.get("etat") is not etat or salon.get("jeu") != "beerbattle" or etat["phase"] == "fini":
            return
        gagnant = bb_seul_present(salon)
        if gagnant is None and not bb_sans_joueur(salon):
            return
        etat["message"] = (salon["joueurs"][gagnant]["nom"] + " est le dernier à table : il gagne."
                           if gagnant is not None else "Tous les joueurs en lice sont partis : partie arrêtée.")
        await bb_declarer_vainqueur(code_salon, salon, gagnant)
        await diffuser(code_salon, bb_etat_public(salon))
 
