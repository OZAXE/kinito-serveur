"""
Cal 12 (menteur) en ligne : actions recues, minuteurs et messages.
Les regles sont dans menteur.py, a la racine.
"""
import asyncio
import time

import suivi
from menteur import (
    MT_JOUEURS_MAX, MT_JOUEURS_MIN, mt_action, mt_ajouter_joueur, mt_arreter as mt_stopper, mt_cle, mt_etat_public,
    mt_expirer, mt_initialiser, mt_main, mt_prochain_tir, mt_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table,
    salons, signaler, verrou,
)


# =============================================================
# MENTEUR (bluff aux cartes + roulette des shots)
# Les regles sont dans menteur.py. Ici : le reseau, les mains privees, et le
# minuteur qui joue a la place d un joueur absent ou trop lent, et enchaine
# les manches apres chaque retournement.
# =============================================================

async def mt_demarrer(code_salon, mode=None, doses=None):
    salon = salons[code_salon]
    etat = salon.get("etat")
    # Lancement depuis la salle d attente, ou relance d une partie finie
    # (meme depuis un autre jeu du salon fini) : un double clic ne relance pas.
    if etat is not None and not (salon.get("jeu") == "menteur" and etat.get("phase") == "fin"):
        return
    # Compter avant de toucher aux places : un lancement refuse laisse la partie finie intacte.
    nb = sum(1 for j in salon["joueurs"] if not j.get("parti"))
    if nb < MT_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": "Cal 12 demande au moins 2 joueurs."})
        return
    if nb > MT_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": "Cal 12 se joue à 8 joueurs maximum."})
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = mt_initialiser([j["nom"] for j in salon["joueurs"]], time.time(), mode, doses)
    salon["jeu"] = "menteur"
    await diffuser(code_salon, {"type": "mt_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await mt_publier(code_salon, [])


def mt_asseoir(salon):
    """Entre deux manches, juste avant la donne : les retardataires entrent en jeu."""
    etat = salon["etat"]
    if etat["phase"] != "revelation":
        return False
    # Grande Soiree : arrive apres une elimination, il serait classe devant sans avoir joue.
    if suivi.actif(etat) and not all(etat["vivants"]):
        return False
    # Un absent encore en vie recoit des cartes : sa place compte aussi.
    absents = sum(1 for v, p in zip(etat["vivants"], etat["partis"]) if v and p)
    return asseoir_spectateurs(salon, MT_JOUEURS_MAX - absents, mt_ajouter_joueur)


async def mt_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous et sa main a chacun."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "menteur" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, mt_etat_public(etat, time.time()))
    for joueur in salon["joueurs"]:
        if not joueur.get("parti"):
            main = mt_main(etat, joueur["index"])
            if main is not None:
                await envoyer(joueur, main)
    mt_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        g = etat.get("gagnant")
        noms = [j["nom"] for j in salon["joueurs"]]
        await signaler(code_salon, "menteur", "victoire",
                       gagnants=[noms[g]] if g is not None and g < len(noms) else [])
        await classement.cloturer(code_salon)


async def mt_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, mt_stopper, mt_publier, forcer)


def mt_rangs(etat):
    """Grande Soiree : voir mt_cle."""
    rangs = {}
    for i in range(etat["nb_joueurs"]):
        cle, duels = mt_cle(etat, i), suivi.lire(etat, "duels", i)
        if cle[0] == 0:
            detail = (f"En vie, {classement.nombre(etat['tirs'][i], 'tir', 'tirs')}, "
                      f"{classement.nombre(duels, 'duel gagné', 'duels gagnés')}")
        else:
            detail = "Premier à tomber" if cle[1] == 0 else f"{classement.ordinal(1 - cle[1])} à tomber"
        rangs[i] = {"cle": cle, "detail": detail,
                    "gorgees": etat["gorgees"][i] + (0 if etat["vivants"][i] or etat["doses"]["balle"] else classement.CUL_SEC),
                    "exploit": f"{duels} duels gagnés" if duels >= 3 else None, "comptes": {"menteur": duels}}
    return rangs


async def mt_objet_oreille(code_salon, joueur, _cible):
    """Objet de Grande Soiree : savoir si son prochain tir est la balle, sans que la table le sache."""
    etat = salons[code_salon]["etat"]
    i = joueur["index"]
    if etat["phase"] != "jeu" or not etat["vivants"][i]:
        return "À jouer pendant une manche, tant que tu es en vie."
    if mt_prochain_tir(etat, i):
        await objets.dire(joueur, "Ton prochain tir est la balle. Prudence.")
    else:
        await objets.dire(joueur, "Ton prochain tir est à vide. Tu peux oser.")
    return None


objets.declarer("menteur_oreille", "menteur", "Oreille fine",
                "Écoute ton barillet : tu sais si ton prochain tir est la balle. Personne ne le saura.",
                mt_objet_oreille, secret=True)


def mt_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("mt_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = mt_prochaine_echeance(etat) if etat and salon.get("jeu") == "menteur" else None
    salon["mt_minuteur"] = None if echeance is None else asyncio.create_task(
        mt_minuteur(code_salon, salon, echeance))


async def mt_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "menteur":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("mt_minuteur") is not moi:
            return
        salon["mt_minuteur"] = None
        etat = salon["etat"]
        # Plus personne a table : on ne joue pas toute la partie a leur place.
        if personne_a_table(salon):
            return
        if mt_asseoir(salon):
            await envoyer_indices(code_salon)
        version = etat["version"]
        evenements = mt_expirer(etat, time.time())
        if etat["version"] != version:
            await mt_publier(code_salon, evenements)
        else:
            mt_programmer(code_salon)


async def mt_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "menteur" or etat is None:
        return
    version = etat["version"]
    evenements = mt_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await mt_publier(code_salon, evenements)
    else:
        for e in evenements:
            if e["a"] is None:
                await diffuser(code_salon, e["msg"])
            else:
                await bt_envoyer_prive(salon, e["a"], e["msg"])
