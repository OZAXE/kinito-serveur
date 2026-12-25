"""
Le Juste Pinte en ligne : actions recues, minuteurs et messages.
Les regles sont dans justepinte.py, a la racine.
"""
import asyncio
import time

import suivi
from justepinte import (
    JP_JOUEURS_MAX, JP_JOUEURS_MIN, jp_action, jp_arreter as jp_stopper, jp_etat_public, jp_expirer, jp_initialiser,
    jp_objet, jp_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    bt_envoyer_prive, diffuser, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


# =============================================================
# LE JUSTE PINTE (estimation, prefixe jp_)
# Les regles sont dans justepinte.py (chiffres : justepinte_config.json,
# questions : justepinte_questions.py). Ici : le reseau et le minuteur qui
# revele la reponse et enchaine les manches. Les questions deja posees
# passent d une partie a la suivante dans le meme salon.
# =============================================================

async def jp_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "justepinte" and etat.get("phase") == "fin"):
        return
    precedent = etat if salon.get("jeu") == "justepinte" else salon.get("jp_memoire")
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < JP_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Juste Pinte demande au moins {JP_JOUEURS_MIN} joueurs."})
        return
    if nb > JP_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Juste Pinte se joue à {JP_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    categories = message.get("categories")
    salon["etat"] = jp_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        manches=message.get("manches"),
        categories=categories if isinstance(categories, list) else None,
        deja=(precedent or {}).get("deja"),
        doses=message.get("doses"))
    salon["jeu"] = "justepinte"
    salon["jp_memoire"] = {"deja": salon["etat"]["deja"]}
    await diffuser(code_salon, {"type": "jp_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await jp_publier(code_salon, [])


async def jp_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "justepinte" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, jp_etat_public(etat, time.time()))
    jp_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = [j["nom"] for j in salon["joueurs"]]
        final = etat.get("final") or {}
        gagnants = [noms[g] for g in final.get("gagnants", []) if g < len(noms)]
        # Les gorgees de la fin seulement (celles des manches ont deja ete bues).
        doses = {noms[d["joueur"]]: d["boit"] for d in final.get("derniers", []) if d["joueur"] < len(noms)}
        await signaler(code_salon, "justepinte", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])), "gorgees": doses})
        await classement.cloturer(code_salon)


async def jp_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, jp_stopper, jp_publier, forcer)


def jp_rangs(etat):
    """Grande Soiree : les points, puis le plus de reponses dans le mille."""
    rangs = {}
    for i, points in enumerate(etat["points"]):
        mille = suivi.lire(etat, "mille", i)
        rangs[i] = {"cle": (-points, -mille),
                    "detail": f"{classement.nombre(points, 'point', 'points')}, {mille} dans le mille",
                    "gorgees": etat["gorgees"][i],
                    "exploit": f"{mille} fois dans le mille" if mille >= 3 else None, "comptes": {"justepinte": mille}}
    return rangs


def jp_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("jp_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = jp_prochaine_echeance(etat) if etat and salon.get("jeu") == "justepinte" else None
    salon["jp_minuteur"] = None if echeance is None else asyncio.create_task(
        jp_minuteur(code_salon, salon, echeance))


async def jp_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "justepinte":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("jp_minuteur") is not moi:
            return
        salon["jp_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = jp_expirer(etat, time.time())
        if etat["version"] != version:
            await jp_publier(code_salon, evenements)
        else:
            jp_programmer(code_salon)


async def jp_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "justepinte" or etat is None:
        return
    version = etat["version"]
    evenements = jp_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await jp_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


async def _fourchette(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir jp_objet."""
    evenements = jp_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, jp_publier)


objets.declarer("justepinte_fourchette", "justepinte", "La fourchette",
                "Pendant une question, deux bornes autour de la bonne réponse, pour toi seul.", _fourchette, secret=True)
