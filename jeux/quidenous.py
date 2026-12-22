"""
Qui de nous ? en ligne : actions recues, minuteurs et messages.
Les regles sont dans quidenous.py, a la racine.
"""
import asyncio
import time

from quidenous import (
    QN_JOUEURS_MAX, QN_JOUEURS_MIN, qn_action, qn_etat_public, qn_expirer, qn_initialiser,
    qn_prochaine_echeance,
)
from jeux.table import (
    bt_envoyer_prive, diffuser, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


# =============================================================
# QUI DE NOUS ? (vote social, prefixe qn_)
# Les regles sont dans quidenous.py (chiffres : quidenous_config.json,
# cartes : quidenous_cartes.py). Ici : le reseau et le minuteur qui revele
# les votes et enchaine les manches. Les cartes deja tirees passent d une
# partie a la suivante dans le meme salon.
# =============================================================

async def qn_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "quidenous" and etat.get("phase") == "fin"):
        return
    precedent = etat if salon.get("jeu") == "quidenous" else salon.get("qn_memoire")
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < QN_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Qui de nous ? demande au moins {QN_JOUEURS_MIN} joueurs."})
        return
    if nb > QN_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Qui de nous ? se joue à {QN_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = qn_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        manches=message.get("manches"),
        paquet=message.get("paquet"),
        anonyme=message.get("anonyme") is not False,
        deja=(precedent or {}).get("deja"))
    salon["jeu"] = "quidenous"
    salon["qn_memoire"] = {"deja": salon["etat"]["deja"]}
    await diffuser(code_salon, {"type": "qn_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await qn_publier(code_salon, [])


async def qn_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "quidenous" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, qn_etat_public(etat, time.time()))
    qn_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = [j["nom"] for j in salon["joueurs"]]
        final = etat.get("final") or {}
        gagnants = [noms[g] for g in final.get("gagnants", []) if g < len(noms)]
        # Les gorgees de la fin seulement (celles des manches ont deja ete bues).
        doses = {noms[d["joueur"]]: d["boit"] for d in final.get("derniers", []) if d["joueur"] < len(noms)}
        await signaler(code_salon, "quidenous", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])), "gorgees": doses,
                                "titre": [noms[t] for t in final.get("titre", []) if t < len(noms)]})


def qn_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("qn_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = qn_prochaine_echeance(etat) if etat and salon.get("jeu") == "quidenous" else None
    salon["qn_minuteur"] = None if echeance is None else asyncio.create_task(
        qn_minuteur(code_salon, salon, echeance))


async def qn_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "quidenous":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("qn_minuteur") is not moi:
            return
        salon["qn_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = qn_expirer(etat, time.time())
        if etat["version"] != version:
            await qn_publier(code_salon, evenements)
        else:
            qn_programmer(code_salon)


async def qn_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "quidenous" or etat is None:
        return
    version = etat["version"]
    evenements = qn_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await qn_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
