"""
Buckshot en ligne : actions recues, minuteurs et messages. Les regles sont ici aussi.
"""
import random

from doses import gorgees_dues, lire_doses
import suivi
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, salons, signaler,
)


# =============================================================
# ACTIONS DE BUCKSHOT (version soiree)
# Roulette russe adaptee : deux paquets (cartouches reelles / a blanc)
# et des objets. Le serveur est l arbitre : la composition de la pile
# reste secrete, seuls le contenu des regards (Loupe / Telephone) sont
# envoyes en prive au joueur concerne.
# Chaque fonction recoit (code_salon, salons, diffuser, ...).
# =============================================================

# Les 6 objets possibles (memes que la version locale).
BT_OBJETS = [
    {"id": "loupe",     "nom": "Loupe",     "icone": "\U0001F50D"},
    {"id": "telephone", "nom": "Téléphone", "icone": "\U0001F4F1"},
    {"id": "inverseur", "nom": "Inverseur", "icone": "\U0001F504"},
    {"id": "biere",     "nom": "Bière",     "icone": "\U0001F37A"},
    {"id": "menottes",  "nom": "Menottes",  "icone": "\U0001F512"},
    {"id": "scie",      "nom": "Scie",      "icone": "\U0001FA9A"},
]


BT_JOUEURS_MAX = 8
BT_MANCHES = 5          # la derniere double les gorgees ; ensuite, le plus gros buveur perd
BT_DOSES = {"coups": 1, "gorgees": 1}      # on boit `gorgees` tous les `coups` encaisses ; le classement compte les coups
BT_PART_REELLES = 3     # au moins une cartouche reelle sur trois : sans ca, une manche pouvait ne faire boire personne


def bt_bornes_cartouches(etat):
    """
    Nombre de cartouches que le chargeur peut mettre : au moins une par
    joueur, au plus deux. Jusqu a 4 joueurs on garde 4 a 8 ; a 8 joueurs,
    8 a 16, pour que tout le monde tire au moins une fois par manche.
    """
    n = etat["nb_joueurs"]
    return max(4, n), max(8, 2 * n)


def bt_reelles_min(total):
    """Le moins de reelles qu un chargeur peut mettre (arrondi au-dessus)."""
    return -(-total // BT_PART_REELLES)


def bt_derniere(etat):
    """Vrai pendant la derniere manche : chaque gorgee compte double."""
    return etat["manche"] >= BT_MANCHES


def bt_initialiser(nb_joueurs):
    """Initialise l etat d une partie de Buckshot."""
    return {
        "nb_joueurs": nb_joueurs,
        "phase": "composition",     # composition | objets | fin
        "manche": 1,                # de 1 a BT_MANCHES
        "perdants": [],             # index, a la fin de la partie
        "gorgees": [0] * nb_joueurs,
        "doses": dict(BT_DOSES),
        "objets": [None] * nb_joueurs,   # {"id","nom","icone","utilise"} par manche
        "menottes": [False] * nb_joueurs,
        "courant": 0,               # joueur actif
        "chargeur": 0,              # joueur qui compose (verre le plus vide)
        "pile": [],                 # 'reel'/'blanc', index 0 = dessus (SECRET)
        "scie_active": False,
        "compteur_reel": 0,         # pour departager les egalites de verre vide
        "dernier_reel": [0] * nb_joueurs,
        # Composition annoncee a voix haute par le chargeur : publique. Seul
        # l ORDRE de la pile est secret.
        "annonce_reel": 0,
        "annonce_total": 0,
        "message": "",
    }


def bt_absents(salon):
    """
    Index des places laissees vides en cours de partie (joueur parti). Sans les
    spectateurs partis : comptes, ils faisaient croire la table deserte, et la
    main restait a un absent.
    """
    nb = salon["etat"]["nb_joueurs"]
    return {j["index"] for j in salon["joueurs"] if j.get("parti") and j["index"] < nb}


def bt_ajouter_joueur(etat, nom):
    etat["nb_joueurs"] += 1
    etat["gorgees"].append(0)
    etat["objets"].append(None)
    etat["menottes"].append(False)
    etat["dernier_reel"].append(0)
    etat["message"] = nom + " rejoint la partie."


def bt_asseoir(salon):
    """Ceux qui regardent s assoient s il reste des places. A l appelant d envoyer les index."""
    return asseoir_spectateurs(salon, BT_JOUEURS_MAX, bt_ajouter_joueur)


def bt_le_plus_vide(etat, absents=()):
    """
    Index du joueur au verre le plus vide (egalite : dernier a avoir bu du reel).
    Un absent ne peut pas charger : la manche l attendrait pour toujours.
    """
    idx, mini, dernier = 0, None, -1
    for i in range(etat["nb_joueurs"]):
        if i in absents:
            continue
        g = etat["gorgees"][i]
        if mini is None or g < mini or (g == mini and etat["dernier_reel"][i] > dernier):
            mini, idx, dernier = g, i, etat["dernier_reel"][i]
    return idx


def bt_etat_public(salon):
    """Etat visible par tous. Ne contient JAMAIS le contenu de la pile."""
    etat = salon["etat"]
    absents = bt_absents(salon)
    return {
        "type": "bt_etat",
        "joueurs": [j["nom"] for j in salon["joueurs"]],
        "phase": etat["phase"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "objets": etat["objets"],        # objets face visible : publics
        "menottes": etat["menottes"],
        "courant": etat["courant"],
        "chargeur": etat["chargeur"],
        "pile_reste": len(etat["pile"]),
        "scie_active": etat["scie_active"],
        "annonce_reel": etat.get("annonce_reel", 0),
        "annonce_total": etat.get("annonce_total", 0),
        "cartouches_min": bt_bornes_cartouches(etat)[0],
        "cartouches_max": bt_bornes_cartouches(etat)[1],
        "part_reelles": BT_PART_REELLES,
        "manche": etat["manche"],
        "manches": BT_MANCHES,
        "double": bt_derniere(etat),
        "perdants": etat["perdants"],
        "partis": [i in absents for i in range(etat["nb_joueurs"])],
        "message": etat.get("message", ""),
    }


async def bt_envoyer_index(code_salon, salons):
    """Envoie a chaque joueur son propre index (pour savoir qui il est)."""
    salon = salons[code_salon]
    for joueur in salon["joueurs"]:
        await envoyer(joueur, {"type": "bt_mon_index", "index": joueur["index"]})


async def bt_demarrer(code_salon, salons, diffuser, message=None):
    """Demarre une partie Buckshot (le createur du salon lance)."""
    salon = salons[code_salon]
    # Compter avant de toucher aux places : un lancement refuse laisse la partie finie intacte.
    nb = sum(1 for j in salon["joueurs"] if not j.get("parti"))
    if nb < 2:
        await diffuser(code_salon, {"type": "erreur", "message": "Buckshot demande au moins 2 joueurs."})
        return
    if nb > BT_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": "Buckshot se joue à 8 joueurs maximum."})
        return
    # Rejouer : les places vides de la partie finie ne sont pas redistribuees.
    if len(salon["joueurs"]) > nb:
        salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
        for i, j in enumerate(salon["joueurs"]):
            j["index"] = i
        await envoyer_indices(code_salon)
    salon["etat"] = bt_initialiser(nb)
    salon["etat"]["doses"] = lire_doses(BT_DOSES, message)
    salon["jeu"] = "buckshot"
    salon["etat"]["chargeur"] = bt_le_plus_vide(salon["etat"])
    await diffuser(code_salon, {"type": "bt_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await bt_envoyer_index(code_salon, salons)
    await diffuser(code_salon, bt_etat_public(salon))


async def bt_composer(code_salon, salons, diffuser, joueur, total, reel):
    """Le chargeur compose la pile puis on distribue les objets."""
    salon = salons[code_salon]
    etat = salon["etat"]
    if etat["phase"] != "composition":
        return
    if joueur["index"] != etat["chargeur"]:
        return
    # Bornes de securite
    try:
        total = int(total)
        reel = int(reel)
    except (TypeError, ValueError):
        return
    mini, maxi = bt_bornes_cartouches(etat)
    total = max(mini, min(maxi, total))
    reel = max(bt_reelles_min(total), min(total, reel))

    # Construction et melange de la pile
    pile = ["reel"] * reel + ["blanc"] * (total - reel)
    random.shuffle(pile)
    etat["pile"] = pile

    # Distribution des objets : un par joueur, tire des 6 disponibles
    paquet = BT_OBJETS[:]
    random.shuffle(paquet)
    for i in range(etat["nb_joueurs"]):
        o = paquet[i % len(paquet)]
        etat["objets"][i] = {"id": o["id"], "nom": o["nom"], "icone": o["icone"], "utilise": False}

    etat["menottes"] = [False] * etat["nb_joueurs"]
    etat["scie_active"] = False
    etat["annonce_reel"] = reel
    etat["annonce_total"] = total
    etat["courant"] = etat["chargeur"]     # le chargeur ouvre la manche
    etat["phase"] = "objets"
    etat["message"] = "Nouvelle manche : " + str(reel) + " réelle(s) sur " + str(total) + "."
    await diffuser(code_salon, bt_etat_public(salon))


def bt_prochain(etat, absents=()):
    """
    Fait passer la main au joueur suivant, en sautant les menottes et les
    places vides : donner la main a un absent figerait la table.
    """
    n = etat["nb_joueurs"]
    # Deux tours de table : au premier, tous les presents peuvent sauter (tous
    # menottes) ; la main ne doit alors pas s arreter sur une place vide.
    for _ in range(2 * n + 1):
        etat["courant"] = (etat["courant"] + 1) % n
        if etat["courant"] in absents:
            continue
        if etat["menottes"][etat["courant"]]:
            etat["menottes"][etat["courant"]] = False
            etat["message"] = "Menotte : le joueur saute son tour."
            continue
        return


async def bt_jouer_objet(code_salon, salons, diffuser, joueur, cible):
    """Un joueur joue son objet pendant la fenetre d objets (avant le tir)."""
    salon = salons[code_salon]
    etat = salon["etat"]
    if etat["phase"] != "objets":
        return
    idx = joueur["index"]
    # Un spectateur (arrive a table pleine) n a pas de place dans l etat :
    # sans ce garde-fou, objets[idx] levait une IndexError dans la boucle de
    # la WebSocket, et coupait sa connexion.
    if idx >= etat["nb_joueurs"]:
        return
    o = etat["objets"][idx]
    if not o or o["utilise"]:
        return
    oid = o["id"]

    if oid == "loupe":
        o["utilise"] = True
        etat["message"] = joueur["nom"] + " utilise la Loupe."
        if etat["pile"]:
            await bt_envoyer_prive(salon, idx, {
                "type": "bt_regard", "position": 0, "nature": etat["pile"][0],
            })
        await diffuser(code_salon, bt_etat_public(salon))

    elif oid == "telephone":
        o["utilise"] = True
        etat["message"] = joueur["nom"] + " utilise le Téléphone."
        if etat["pile"]:
            pos = 0
            if len(etat["pile"]) > 1:
                pos = random.randint(1, len(etat["pile"]) - 1)
            await bt_envoyer_prive(salon, idx, {
                "type": "bt_regard", "position": pos, "nature": etat["pile"][pos],
            })
        await diffuser(code_salon, bt_etat_public(salon))

    elif oid == "inverseur":
        o["utilise"] = True
        if etat["pile"]:
            etat["pile"][0] = "blanc" if etat["pile"][0] == "reel" else "reel"
        etat["message"] = joueur["nom"] + " inverse la carte du dessus."
        await diffuser(code_salon, bt_etat_public(salon))

    elif oid == "biere":
        o["utilise"] = True
        if etat["pile"]:
            etat["pile"].pop(0)
        etat["message"] = joueur["nom"] + " défausse la carte du dessus."
        if not etat["pile"]:
            await bt_manche_fin(code_salon, salons, diffuser)
            return
        await diffuser(code_salon, bt_etat_public(salon))

    elif oid == "scie":
        o["utilise"] = True
        etat["scie_active"] = True
        etat["message"] = joueur["nom"] + " arme la Scie : prochaine réelle doublée."
        await diffuser(code_salon, bt_etat_public(salon))

    elif oid == "menottes":
        if cible is None:
            return
        try:
            cible = int(cible)
        except (TypeError, ValueError):
            return
        if cible < 0 or cible >= etat["nb_joueurs"]:
            return
        o["utilise"] = True
        etat["menottes"][cible] = True
        etat["message"] = joueur["nom"] + " menotte " + salon["joueurs"][cible]["nom"] + "."
        await diffuser(code_salon, bt_etat_public(salon))


async def bt_tirer(code_salon, salons, diffuser, joueur, cible):
    """Le joueur actif se sert lui-meme ou sert un adversaire, puis tire."""
    salon = salons[code_salon]
    etat = salon["etat"]
    if etat["phase"] != "objets":
        return
    if joueur["index"] != etat["courant"]:
        return
    try:
        cible = int(cible)
    except (TypeError, ValueError):
        return
    if cible < 0 or cible >= etat["nb_joueurs"]:
        return
    if not etat["pile"]:
        await bt_manche_fin(code_salon, salons, diffuser)
        return

    nature = etat["pile"].pop(0)
    soi = (cible == etat["courant"])
    gorgees = a_boire = 0
    if nature == "reel":
        gorgees = 1
        if etat["scie_active"]:
            gorgees = 2
            etat["scie_active"] = False
        if bt_derniere(etat):
            gorgees *= 2
        avant = etat["gorgees"][cible]
        etat["gorgees"][cible] += gorgees
        a_boire = gorgees_dues(etat["doses"], avant, avant + gorgees)
        if not soi:
            suivi.noter(etat, "servies", etat["courant"], gorgees)
        etat["compteur_reel"] += 1
        etat["dernier_reel"][cible] = etat["compteur_reel"]

    elif soi:
        suivi.noter(etat, "audaces", cible)

    # On envoie l evenement de tir pour l animation cote client
    await diffuser(code_salon, {
        "type": "bt_tir",
        "tireur": etat["courant"],
        "cible": cible,
        "nature": nature,
        "gorgees": gorgees,
        "a_boire": a_boire,
        "soi": soi,
    })

    # Resolution du tour : se viser soi + blanc = on rejoue
    rejoue = (soi and nature == "blanc")
    if not etat["pile"]:
        await bt_manche_fin(code_salon, salons, diffuser)
        return
    if not rejoue:
        bt_prochain(etat, bt_absents(salon))
    await diffuser(code_salon, bt_etat_public(salon))


async def bt_objet_oeil(code_salon, joueur, _cible):
    """Objet de Grande Soiree : le tireur regarde la prochaine cartouche, sans que la table le sache."""
    salon = salons[code_salon]
    etat = salon["etat"]
    if etat["phase"] != "objets" or joueur["index"] != etat["courant"] or not etat["pile"]:
        return "Attends que ce soit à toi de tirer."
    await bt_envoyer_prive(salon, joueur["index"], {"type": "bt_regard", "position": 0, "nature": etat["pile"][0]})
    return None


objets.declarer("buckshot_oeil", "buckshot", "Œil de lynx",
                "À ton tour de tirer, regarde la prochaine cartouche. Personne ne le saura.",
                bt_objet_oeil, secret=True)


async def bt_manche_fin(code_salon, salons, diffuser):
    """Fin de manche : bilan des gorgees, le plus vide rechargera. Apres la derniere, la partie est finie."""
    salon = salons[code_salon]
    etat = salon["etat"]
    etat["chargeur"] = bt_le_plus_vide(etat, bt_absents(salon))
    finie = bt_derniere(etat) or suivi.arret_demande(etat)
    if finie:
        bt_finir(salon)
    else:
        etat["phase"] = "composition"
        etat["manche"] += 1
        etat["message"] = "Dernière manche : gorgées doublées !" if bt_derniere(etat) else "Manche terminée."
    await diffuser(code_salon, {
        "type": "bt_manche_fin",
        "joueurs": [j["nom"] for j in salon["joueurs"]],
        "gorgees": etat["gorgees"],
        "chargeur": etat["chargeur"],
        "fini": finie,
    })
    await diffuser(code_salon, bt_etat_public(salon))
    # Les gorgees de Buckshot se cumulent : les couches recoivent celles de
    # CETTE manche, pour les presents.
    avant = etat.get("gorgees_signalees") or []
    manche = {}
    for j in salon["joueurs"]:
        i = j["index"]
        if not j.get("parti") and i < etat["nb_joueurs"]:
            manche[j["nom"]] = etat["gorgees"][i] - (avant[i] if i < len(avant) else 0)
    etat["gorgees_signalees"] = list(etat["gorgees"])
    suivi.ronde(etat, bt_absents(salon), pertes={
        i: g - (avant[i] if i < len(avant) else 0) for i, g in enumerate(etat["gorgees"])})
    await signaler(code_salon, "buckshot", "manche", details={"gorgees": manche})
    if finie:
        await classement.cloturer(code_salon)
    # Une place s est liberee pendant la manche : celui qui regardait s assoit.
    if not finie and bt_asseoir(salon):
        await envoyer_indices(code_salon)
        await diffuser(code_salon, bt_etat_public(salon))


def bt_finir(salon):
    """La partie est finie : le plus gros buveur des presents perd."""
    etat = salon["etat"]
    etat["phase"] = "fin"
    absents = bt_absents(salon)
    presents = [i for i in range(etat["nb_joueurs"]) if i not in absents]
    pire = max((etat["gorgees"][i] for i in presents), default=0)
    etat["perdants"] = [i for i in presents if pire and etat["gorgees"][i] == pire]
    etat["message"] = "Partie terminée."


async def bt_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule : la manche en cours est la derniere, sauf si on allait seulement charger la suivante."""
    salon = salons[code_salon]
    etat = salon["etat"]
    if forcer or (etat["phase"] == "composition" and etat["suivi"]["rondes"]):
        bt_finir(salon)
        await diffuser(code_salon, bt_etat_public(salon))
        await classement.cloturer(code_salon)


def bt_rangs(etat):
    """Grande Soiree : le verre le moins rempli, puis celui qui a le plus servi les autres."""
    rangs = {}
    # Une soiree calme ne fait pas boire a chaque coup : le podium parle alors de coups.
    mots = ("gorgée prise", "gorgées prises") if etat["doses"] == BT_DOSES else ("coup encaissé", "coups encaissés")
    for i in range(etat["nb_joueurs"]):
        servies, audaces = suivi.lire(etat, "servies", i), suivi.lire(etat, "audaces", i)
        # Arret force : les gorgees de la manche inachevee ne sont pas encore dans le suivi.
        avant = etat.get("gorgees_signalees") or []
        prises = suivi.perdu(etat, i) + etat["gorgees"][i] - (avant[i] if i < len(avant) else 0)
        rangs[i] = {
            "cle": (prises, -servies),
            "detail": f"{classement.nombre(etat['gorgees'][i], *mots)}, "
                      f"{classement.nombre(servies, 'servie', 'servies')}",
            "gorgees": gorgees_dues(etat["doses"], 0, etat["gorgees"][i]),
            "exploit": f"S'est visé {audaces} fois sans rien prendre" if audaces >= 4 else None,
            "comptes": {"buckshot": audaces},
        }
    return rangs


async def bt_joueur_parti(code_salon, index):
    """
    Un joueur quitte en pleine partie. Si la table l attendait -- pour tirer,
    ou pour charger le paquet -- la main passe au present suivant. Sans ca
    la partie restait figee jusqu a son retour, et pour toujours s il ne
    revenait pas. Sa place reste dans l etat : il la reprend avec son jeton.
    """
    salon = salons.get(code_salon)
    if not salon or not salon.get("etat") or salon.get("jeu") != "buckshot":
        return
    etat = salon["etat"]
    if index >= etat["nb_joueurs"]:
        return      # un spectateur ne tenait aucune place
    if len(bt_absents(salon)) >= etat["nb_joueurs"]:
        # Il ne reste au plus que des spectateurs : ils reprennent la partie.
        if etat["phase"] == "fin" or not bt_asseoir(salon):
            return      # plus personne : le salon va etre libere
        await envoyer_indices(code_salon)

    message = bt_debloquer(salon)
    if message is None:
        return
    etat["message"] = salon["joueurs"][index]["nom"] + " est parti : " + message
    await diffuser(code_salon, bt_etat_public(salon))


def bt_debloquer(salon):
    """
    Si la table attend un absent (pour charger ou pour tirer), la main passe a
    un present. Rend le texte a afficher, ou None si personne n est bloque.
    Sert au depart d un joueur, mais aussi a chaque retour : quand toute la
    table se coupait en meme temps, la main restait au dernier parti, et les
    autres revenaient devant une partie qui l attendait pour toujours.
    """
    etat = salon["etat"]
    absents = bt_absents(salon)
    if len(absents) >= etat["nb_joueurs"]:
        return None      # plus personne : on verra au premier retour
    if etat["phase"] == "composition" and etat["chargeur"] in absents:
        etat["chargeur"] = bt_le_plus_vide(etat, absents)
        return salon["joueurs"][etat["chargeur"]]["nom"] + " charge à sa place."
    if etat["phase"] == "objets" and etat["courant"] in absents:
        bt_prochain(etat, absents)
        return "la main passe."
    return None


def bt_revenu(salon):
    """Un joueur revient ou s assoit : la table n attend plus un absent."""
    message = bt_debloquer(salon)
    if message is not None:
        salon["etat"]["message"] = "La partie reprend : " + message


def bt_attendu(salon):
    """Index du seul joueur qui peut faire avancer la partie, ou None (voir jeux/inactif.py)."""
    etat = salon["etat"]
    if etat["phase"] == "fin":
        return None
    index = etat["chargeur"] if etat["phase"] == "composition" else etat["courant"]
    return None if index in bt_absents(salon) else index


async def bt_passer_inactif(code_salon, index):
    """Le joueur attendu n a rien fait : un autre charge a sa place, ou la main passe."""
    salon = salons[code_salon]
    etat = salon["etat"]
    absents = bt_absents(salon)
    nom = salon["joueurs"][index]["nom"]
    if etat["phase"] == "composition":
        # Le present suivant, et non le verre le plus vide : entre deux joueurs
        # inactifs, le chargement ne reviendrait jamais au troisieme.
        n = etat["nb_joueurs"]
        etat["chargeur"] = next(((index + k) % n for k in range(1, n) if (index + k) % n not in absents), index)
        etat["message"] = nom + " n'a pas joué : " + salon["joueurs"][etat["chargeur"]]["nom"] + " charge à sa place."
    else:
        bt_prochain(etat, absents)
        etat["message"] = nom + " n'a pas joué : la main passe."
    await diffuser(code_salon, bt_etat_public(salon))
