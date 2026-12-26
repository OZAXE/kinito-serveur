"""
Le Casse en ligne : actions recues, minuteurs, arrivees et departs, messages.
Les regles sont dans casse.py, a la racine.
"""
import asyncio
import time

from casse import (
    CA_JOUEURS_MAX, CA_JOUEURS_MIN, ca_action, ca_ajouter_joueur, ca_arreter as ca_stopper, ca_etat_public,
    ca_expirer, ca_initialiser, ca_joueur_parti, ca_joueur_revenu, ca_objet, ca_ordre, ca_prive, ca_prochaine_echeance, CA_CONFIG,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def ca_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "casse" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < CA_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": f"Le Casse demande au moins {CA_JOUEURS_MIN} joueurs."})
        return
    if nb > CA_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"Le Casse se joue à {CA_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = ca_initialiser([j["nom"] for j in salon["joueurs"]], time.time(),
                                   coups=message.get("coups"), doses=message.get("doses"))
    salon["jeu"] = "casse"
    await diffuser(code_salon, {"type": "ca_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await ca_publier(code_salon, [])


async def _envoyer_prive(etat, joueur):
    prive = ca_prive(etat, joueur["index"])
    if prive is not None:
        await envoyer(joueur, prive)


async def ca_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "casse" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    # Chacun son objectif et ses reperages, avant l etat : la page dessine les deux ensemble.
    for j in salon["joueurs"]:
        await _envoyer_prive(etat, j)
    await diffuser(code_salon, ca_etat_public(etat, time.time()))
    ca_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des coups ont deja ete bues).
        await signaler(code_salon, "casse", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def ca_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, ca_stopper, ca_publier, forcer)


def ca_rangs(etat):
    """Grande Soiree : voir ca_ordre (les ex aequo sont tres rares)."""
    rangs = {}
    for i, briques in enumerate(etat["points"]):
        coup = etat["meilleur"][i]
        exploit = f"A empoché {coup} briques en un seul coup" if coup >= CA_CONFIG["exploit"] else (
            f"{etat['reussis'][i]} objectifs secrets remplis" if etat["reussis"][i] >= CA_CONFIG["exploit_objectifs"] else None)
        rangs[i] = {"cle": ca_ordre(etat, i),
                    "detail": f"{briques} brique{'s' if briques > 1 else ''}",
                    "gorgees": etat["gorgees"][i],
                    "exploit": exploit,
                    "comptes": {"casse": etat["discrets"][i]}}
    return rangs


def ca_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("ca_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = ca_prochaine_echeance(etat) if etat and salon.get("jeu") == "casse" else None
    salon["ca_minuteur"] = None if echeance is None else asyncio.create_task(
        ca_minuteur(code_salon, salon, echeance))


async def ca_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "casse":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("ca_minuteur") is not moi:
            return
        salon["ca_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = ca_expirer(etat, time.time())
        if etat["version"] != version:
            await ca_publier(code_salon, evenements)
        else:
            ca_programmer(code_salon)


async def ca_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "casse" or etat is None:
        return
    version = etat["version"]
    evenements = ca_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await ca_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS, PAGE RECHARGEE
# =============================================================
async def ca_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "ca_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await ca_publier(code_salon, [])
    else:
        await _envoyer_prive(etat, joueur)
        await envoyer(joueur, ca_etat_public(etat, time.time()))


def ca_arrivee(salon, joueur=None):
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, CA_JOUEURS_MAX, lambda etat, nom: ca_ajouter_joueur(etat, nom, time.time()))


def ca_revenu(code_salon, salon, index):
    etat = salon["etat"]
    if index < etat["nb_joueurs"]:
        ca_joueur_revenu(etat, index, time.time())
        ca_programmer(code_salon)


async def ca_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        ca_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if ca_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await ca_publier(code_salon, [])


async def _plans(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir ca_objet."""
    evenements = ca_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, ca_publier)


objets.declarer("casse_plans", "casse", "Les plans du bâtiment",
                "Tu vois la force demandée par tous les obstacles de cette salle.", _plans, secret=True)
