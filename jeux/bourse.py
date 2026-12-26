"""
La Bourse du comptoir en ligne : actions recues, minuteurs, arrivees et departs, messages.
Les regles sont dans bourse.py, a la racine.
"""
import asyncio
import time

from bourse import (
    BR_JOUEURS_MAX, BR_JOUEURS_MIN, br_action, br_ajouter_joueur, br_arreter as br_stopper, br_etat_public,
    br_expirer, br_initialiser, br_joueur_parti, br_joueur_revenu, br_objet, br_ordre, br_prive, br_prochaine_echeance, BR_CONFIG,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def br_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "bourse" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < BR_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": f"La Bourse du comptoir demande au moins {BR_JOUEURS_MIN} joueurs."})
        return
    if nb > BR_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"La Bourse du comptoir se joue à {BR_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = br_initialiser([j["nom"] for j in salon["joueurs"]], time.time(),
                                   seances=message.get("seances"), doses=message.get("doses"))
    salon["jeu"] = "bourse"
    await diffuser(code_salon, {"type": "br_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await br_publier(code_salon, [])


async def _envoyer_prive(etat, joueur):
    prive = br_prive(etat, joueur["index"])
    if prive is not None:
        await envoyer(joueur, prive)


async def br_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "bourse" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    # Chacun son tuyau et sa cave, avant l etat : la page dessine les deux ensemble.
    for j in salon["joueurs"]:
        await _envoyer_prive(etat, j)
    await diffuser(code_salon, br_etat_public(etat, time.time()))
    br_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des seances ont deja ete bues).
        await signaler(code_salon, "bourse", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["fortunes"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def br_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, br_stopper, br_publier, forcer)


def br_rangs(etat):
    """Grande Soiree : voir br_ordre (les ex aequo sont tres rares)."""
    rangs = {}
    for i, fortune in enumerate(etat["fortunes"]):
        coup = etat["meilleur"][i]
        exploit = "A tout vendu juste avant un krach" if etat["flairs"][i] else (
            f"A gagné {coup} € en une séance" if coup >= BR_CONFIG["exploit"] else None)
        rangs[i] = {"cle": br_ordre(etat, i),
                    "detail": f"{fortune} €",
                    "gorgees": etat["gorgees"][i],
                    "exploit": exploit,
                    "comptes": {"bourse": etat["bernes"][i]}}
    return rangs


def br_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("br_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = br_prochaine_echeance(etat) if etat and salon.get("jeu") == "bourse" else None
    salon["br_minuteur"] = None if echeance is None else asyncio.create_task(
        br_minuteur(code_salon, salon, echeance))


async def br_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "bourse":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("br_minuteur") is not moi:
            return
        salon["br_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = br_expirer(etat, time.time())
        if etat["version"] != version:
            await br_publier(code_salon, evenements)
        else:
            br_programmer(code_salon)


async def br_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "bourse" or etat is None:
        return
    version = etat["version"]
    evenements = br_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await br_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS, PAGE RECHARGEE
# =============================================================
async def br_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "br_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await br_publier(code_salon, [])
    else:
        await _envoyer_prive(etat, joueur)
        await envoyer(joueur, br_etat_public(etat, time.time()))


def br_arrivee(salon, joueur=None):
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, BR_JOUEURS_MAX, lambda etat, nom: br_ajouter_joueur(etat, nom, time.time()))


def br_revenu(code_salon, salon, index):
    etat = salon["etat"]
    if index < etat["nb_joueurs"]:
        br_joueur_revenu(etat, index, time.time())
        br_programmer(code_salon)


async def br_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        br_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if br_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await br_publier(code_salon, [])


async def _carnet(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir br_objet."""
    evenements = br_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, br_publier)


objets.declarer("bourse_carnet", "bourse", "Le carnet d'adresses",
                "Un tuyau de plus pour cette séance, rien que pour toi.", _carnet, secret=True)
