"""
Le Mime du comptoir en ligne : actions recues, minuteurs et messages.
Les regles sont dans mime.py, a la racine.
"""
import asyncio
import time

from mime import (
    MM_EQUIPES, MM_JOUEURS_MAX, MM_JOUEURS_MIN, mm_action, mm_arreter as mm_stopper, mm_etat_public, mm_expirer,
    mm_initialiser, mm_objet, mm_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    bt_envoyer_prive, diffuser, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


# =============================================================
# LE MIME DU COMPTOIR (deux equipes, prefixe mm_)
# Les regles sont dans mime.py (chiffres : mime_config.json,
# mots : mime_mots.py). Ici : le reseau et le minuteur des tours. Les mots
# deja joues passent d une partie a la suivante dans le meme salon.
# =============================================================

async def mm_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "mime" and etat.get("phase") == "fin"):
        return
    precedent = etat if salon.get("jeu") == "mime" else salon.get("mm_memoire")
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < MM_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Mime du comptoir demande au moins {MM_JOUEURS_MIN} joueurs."})
        return
    if nb > MM_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Mime du comptoir se joue à {MM_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = mm_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        mots=message.get("mots"),
        deja=(precedent or {}).get("deja"),
        doses=message.get("doses"))
    salon["jeu"] = "mime"
    salon["mm_memoire"] = {"deja": salon["etat"]["deja"]}
    await diffuser(code_salon, {"type": "mm_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await mm_publier(code_salon, [])


async def mm_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "mime" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, mm_etat_public(etat, time.time()))
    mm_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = etat["noms"]
        final = etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees sont deja bues a chaque manche : rien de plus a la fin.
        await signaler(code_salon, "mime", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants] if gagnants else [],
                       details={"equipe": MM_EQUIPES[final["gagnante"]] if gagnants else None,
                                "points": final["totaux"]})
        await classement.cloturer(code_salon)


async def mm_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, mm_stopper, mm_publier, forcer)


def mm_rangs(etat):
    """Grande Soiree : toute l equipe gagnante devant, a egalite."""
    final = etat["final"]
    rangs = {}
    for i, equipe in enumerate(etat["equipes"]):
        mieux = i in final["meilleurs"] and len(final["meilleurs"]) == 1
        rangs[i] = {"cle": (0 if final["gagnante"] in (None, equipe) else 1,),
                    "equipe": MM_EQUIPES[equipe],
                    "detail": f"{MM_EQUIPES[equipe]}, {final['totaux'][equipe]} à {final['totaux'][1 - equipe]}",
                    "gorgees": etat["gorgees"][i],
                    "exploit": f"Meilleur mime, {etat['trouves'][i]} mots" if mieux else None,
                    "comptes": {"mime": etat["trouves"][i]}}
    return rangs


def mm_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("mm_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = mm_prochaine_echeance(etat) if etat and salon.get("jeu") == "mime" else None
    salon["mm_minuteur"] = None if echeance is None else asyncio.create_task(
        mm_minuteur(code_salon, salon, echeance))


async def mm_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "mime":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("mm_minuteur") is not moi:
            return
        salon["mm_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = mm_expirer(etat, time.time())
        if etat["version"] != version:
            await mm_publier(code_salon, evenements)
        else:
            mm_programmer(code_salon)


async def mm_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "mime" or etat is None:
        return
    version = etat["version"]
    evenements = mm_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await mm_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


async def _rallonge(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir mm_objet."""
    evenements = mm_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, mm_publier)


objets.declarer("mime_rallonge", "mime", "Rallonge",
                "Pendant un tour de ton équipe, 10 secondes de plus au chrono.", _rallonge)
