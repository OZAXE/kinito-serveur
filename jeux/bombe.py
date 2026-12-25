"""
La Bombe en ligne : actions recues, minuteur, places et messages.
Les regles sont dans bombe.py, a la racine.
"""
import asyncio
import time

from bombe import (
    BO_CONFIG, BO_JOUEURS_MAX, BO_JOUEURS_MIN, bo_action, bo_ajouter_joueur, bo_arreter as bo_stopper, bo_etat_public,
    bo_expirer, bo_frappe, bo_initialiser, bo_joueur_parti, bo_joueur_revenu, bo_objet, bo_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


# =============================================================
# LA BOMBE (mots contre la montre, prefixe bo_)
# L instant de l explosion ne quitte jamais le serveur : l etat public n en dit
# rien, et le minuteur ne previent personne. Les syllabes deja tirees passent
# d une partie a la suivante dans le meme salon.
# =============================================================

async def bo_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "bombe" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < BO_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": f"La Bombe demande au moins {BO_JOUEURS_MIN} joueurs."})
        return
    if nb > BO_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"La Bombe se joue à {BO_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = bo_initialiser([j["nom"] for j in salon["joueurs"]], time.time(), bombes=message.get("bombes"),
                                   deja=salon.get("bo_memoire"), doses=message.get("doses"))
    salon["jeu"] = "bombe"
    await diffuser(code_salon, {"type": "bo_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await bo_publier(code_salon, [])


async def _envoyer(code_salon, evenements):
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salons[code_salon], e["a"], e["msg"])


async def bo_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "bombe" or not salon.get("etat"):
        return
    etat = salon["etat"]
    await _envoyer(code_salon, evenements)
    await diffuser(code_salon, bo_etat_public(etat, time.time()))
    bo_programmer(code_salon)
    salon["bo_memoire"] = etat["deja"]
    if etat["phase"] == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des explosions ont deja ete bues).
        await signaler(code_salon, "bombe", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def bo_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, bo_stopper, bo_publier, forcer)


def bo_rangs(etat):
    """Grande Soiree : les points, puis le moins d explosions."""
    rangs, long = {}, etat["plus_long"]
    for i, points in enumerate(etat["points"]):
        exploit = None
        if etat["mots"][i] >= 3 and not etat["explosions"][i]:
            exploit = "Jamais explosé"
        elif long and long["joueur"] == i and long["lettres"] >= BO_CONFIG["lettres_exploit"]:
            exploit = f"« {long['mot']} », {long['lettres']} lettres"
        rangs[i] = {"cle": (-points, etat["explosions"][i]),
                    "detail": classement.nombre(points, "point", "points") + ", "
                    + classement.nombre(etat["explosions"][i], "explosion", "explosions"),
                    "gorgees": etat["gorgees"][i], "exploit": exploit, "comptes": {"bombe": etat["mots"][i]}}
    return rangs


def bo_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("bo_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = bo_prochaine_echeance(etat) if etat and salon.get("jeu") == "bombe" else None
    salon["bo_minuteur"] = None if echeance is None else asyncio.create_task(
        bo_minuteur(code_salon, salon, echeance))


async def bo_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "bombe":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("bo_minuteur") is not moi:
            return
        salon["bo_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = bo_expirer(etat, time.time())
        if etat["version"] != version:
            await bo_publier(code_salon, evenements)
        else:
            bo_programmer(code_salon)


async def bo_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "bombe" or etat is None:
        return
    if message.get("type") == "bo_frappe":
        frappe = bo_frappe(etat, joueur["index"], message.get("texte"))
        if frappe is not None:
            for j in salon["joueurs"]:
                if j is not joueur:
                    await envoyer(j, frappe)
        return
    version = etat["version"]
    evenements = bo_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await bo_publier(code_salon, evenements)
    else:
        await _envoyer(code_salon, evenements)      # un mot refuse : toute la table le voit


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def bo_arrivee(salon, joueur=None):
    # La bombe tourne : le retardataire la recevra a son tour, des celle en cours.
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(salon, BO_JOUEURS_MAX, bo_ajouter_joueur)


async def bo_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    if complet:
        await envoyer(joueur, {"type": "bo_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await bo_publier(code_salon, [])
    else:
        await envoyer(joueur, bo_etat_public(salon["etat"], time.time()))


def bo_revenu(code_salon, salon, index):
    if index < salon["etat"]["nb_joueurs"]:
        bo_joueur_revenu(salon["etat"], index, time.time())
        bo_programmer(code_salon)


async def bo_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        bo_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if bo_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await bo_publier(code_salon, [])


async def _patate(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir bo_objet."""
    evenements = bo_objet(salons[code_salon]["etat"], joueur["index"], cible, time.time())
    return await objets.appliquer(code_salon, evenements, bo_publier)


objets.declarer("bombe_patate", "bombe", "Patate chaude",
                "Quand tu tiens la bombe, tu la refiles à qui tu veux, sans écrire de mot.", _patate, cible=True)
