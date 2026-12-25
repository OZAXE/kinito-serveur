"""
Le Baratin en ligne : actions recues, minuteur, arrivees et messages.
Les regles sont dans baratin.py, a la racine.
"""
import asyncio
import time

from baratin import (
    BA_CONFIG, BA_JOUEURS_MAX, BA_JOUEURS_MIN, ba_action, ba_ajouter_joueur, ba_arreter as ba_stopper, ba_etat_public,
    ba_expirer, ba_initialiser, ba_joueur_parti, ba_joueur_revenu, ba_moi, ba_objet, ba_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def ba_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "baratin" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if not BA_JOUEURS_MIN <= nb <= BA_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"Le Baratin se joue de {BA_JOUEURS_MIN} à {BA_JOUEURS_MAX} joueurs."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    categories = message.get("categories")
    salon["etat"] = ba_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        manches=message.get("manches") if isinstance(message.get("manches"), int) else None,
        categories=categories if isinstance(categories, list) else None,
        deja=(salon.get("ba_memoire") or {}).get("deja"),
        doses=message.get("doses"))
    salon["jeu"] = "baratin"
    # Les questions posees ce soir, gardees d une partie a l autre.
    salon["ba_memoire"] = {"deja": salon["etat"]["deja"]}
    await diffuser(code_salon, {"type": "ba_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await ba_publier(code_salon, [])


async def ba_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "baratin" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, ba_etat_public(etat, time.time()))
    ba_programmer(code_salon)
    if etat["phase"] == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des manches ont deja ete bues).
        await signaler(code_salon, "baratin", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def ba_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, ba_stopper, ba_publier, forcer)


def ba_rangs(etat):
    """Grande Soiree : les points, puis le plus de joueurs pieges."""
    rangs = {}
    for i, points in enumerate(etat["points"]):
        pieges, record = etat["pieges"][i], etat["record"][i]
        rangs[i] = {"cle": (-points, -pieges),
                    "detail": f"{classement.nombre(points, 'point', 'points')}, {classement.nombre(pieges, 'joueur piégé', 'joueurs piégés')}",
                    "gorgees": etat["gorgees"][i],
                    "exploit": f"{record} joueurs piégés d'un coup" if record >= BA_CONFIG["exploit"] else None,
                    "comptes": {"baratin": pieges}}
    return rangs


def ba_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("ba_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = ba_prochaine_echeance(etat) if etat and salon.get("jeu") == "baratin" else None
    salon["ba_minuteur"] = None if echeance is None else asyncio.create_task(ba_minuteur(code_salon, salon, echeance))


async def ba_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "baratin":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("ba_minuteur") is not moi:
            return
        salon["ba_minuteur"] = None
        if personne_a_table(salon):
            return
        etat = salon["etat"]
        version = etat["version"]
        evenements = ba_expirer(etat, time.time())
        if etat["version"] != version:
            await ba_publier(code_salon, evenements)
        else:
            ba_programmer(code_salon)


async def ba_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "baratin" or etat is None:
        return
    version = etat["version"]
    evenements = ba_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await ba_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def ba_asseoir(salon, joueur=None):
    """Des questions separees : le retardataire joue des celle en cours."""
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, BA_JOUEURS_MAX, lambda etat, nom: ba_ajouter_joueur(etat, nom, time.time()))


async def ba_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "ba_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Son mensonge et son vote ne reviennent qu a lui (page rechargee).
    moi = ba_moi(etat, joueur["index"])
    if moi is not None:
        await envoyer(joueur, moi)
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await ba_publier(code_salon, [])
    else:
        await envoyer(joueur, ba_etat_public(etat, time.time()))


def ba_revenu(code_salon, salon, idx):
    if idx < salon["etat"]["nb_joueurs"]:
        ba_joueur_revenu(salon["etat"], idx, time.time())
        ba_programmer(code_salon)


async def ba_parti(code_salon, index):
    salon = salons[code_salon]
    if index < salon["etat"]["nb_joueurs"]:
        ba_joueur_parti(salon["etat"], index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if ba_asseoir(salon):
            await envoyer_indices(code_salon)
        await ba_publier(code_salon, [])


async def _tuyau(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir ba_objet."""
    evenements = ba_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, ba_publier)


objets.declarer("baratin_tuyau", "baratin", "Le tuyau",
                "Au moment de chercher la vraie réponse, deux mensonges barrés, pour toi seul.", _tuyau, secret=True)
