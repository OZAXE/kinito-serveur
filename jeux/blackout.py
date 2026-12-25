"""
Black-out en ligne : actions recues, minuteurs, arrivees et departs, messages.
Les regles sont dans blackout.py, a la racine.
"""
import asyncio
import time

from blackout import (
    BL_JOUEURS_MAX, BL_JOUEURS_MIN, bl_action, bl_ajouter_joueur, bl_arreter as bl_stopper, bl_etat_public,
    bl_expirer, bl_initialiser, bl_joueur_parti, bl_joueur_revenu, bl_objet, bl_ordre, bl_prive, bl_prochaine_echeance, BL_CONFIG,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def bl_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "blackout" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < BL_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": f"Black-out demande au moins {BL_JOUEURS_MIN} joueurs."})
        return
    if nb > BL_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"Black-out se joue à {BL_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = bl_initialiser([j["nom"] for j in salon["joueurs"]], time.time(),
                                   annees=message.get("annees"), doses=message.get("doses"))
    salon["jeu"] = "blackout"
    await diffuser(code_salon, {"type": "bl_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await bl_publier(code_salon, [])


async def _envoyer_prive(etat, joueur):
    prive = bl_prive(etat, joueur["index"])
    if prive is not None:
        await envoyer(joueur, prive)


async def bl_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "blackout" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    # Chacun son argent et ses ordres, avant l etat : la page dessine les deux ensemble.
    for j in salon["joueurs"]:
        await _envoyer_prive(etat, j)
    await diffuser(code_salon, bl_etat_public(etat, time.time()))
    bl_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des saisons ont deja ete bues).
        await signaler(code_salon, "blackout", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["fortunes"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def bl_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, bl_stopper, bl_publier, forcer)


def bl_rangs(etat):
    """Grande Soiree : voir bl_ordre (les ex aequo sont tres rares)."""
    rangs = {}
    for i, fortune in enumerate(etat["fortunes"]):
        coup = etat["meilleur"][i]
        rangs[i] = {"cle": bl_ordre(etat, i),
                    "detail": f"{fortune} M€",
                    "gorgees": etat["gorgees"][i],
                    "exploit": f"A gagné {coup} M€ en une saison" if coup >= BL_CONFIG["exploit"] else None,
                    "comptes": {"blackout": etat["fixes"][i]}}
    return rangs


def bl_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("bl_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = bl_prochaine_echeance(etat) if etat and salon.get("jeu") == "blackout" else None
    salon["bl_minuteur"] = None if echeance is None else asyncio.create_task(
        bl_minuteur(code_salon, salon, echeance))


async def bl_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "blackout":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("bl_minuteur") is not moi:
            return
        salon["bl_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = bl_expirer(etat, time.time())
        if etat["version"] != version:
            await bl_publier(code_salon, evenements)
        else:
            bl_programmer(code_salon)


async def bl_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "blackout" or etat is None:
        return
    version = etat["version"]
    evenements = bl_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await bl_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS, PAGE RECHARGEE
# =============================================================
async def bl_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "bl_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await bl_publier(code_salon, [])
    else:
        await _envoyer_prive(etat, joueur)
        await envoyer(joueur, bl_etat_public(etat, time.time()))


def bl_arrivee(salon, joueur=None):
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, BL_JOUEURS_MAX, lambda etat, nom: bl_ajouter_joueur(etat, nom, time.time()))


def bl_revenu(code_salon, salon, index):
    etat = salon["etat"]
    if index < etat["nb_joueurs"]:
        bl_joueur_revenu(etat, index, time.time())
        bl_programmer(code_salon)


async def bl_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        bl_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if bl_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await bl_publier(code_salon, [])


async def _grenouille(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir bl_objet."""
    evenements = bl_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, bl_publier)


objets.declarer("blackout_meteo", "blackout", "La grenouille météo",
                "La vraie météo de la saison, rien que pour toi.", _grenouille, secret=True)
