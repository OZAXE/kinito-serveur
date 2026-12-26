"""
Le Curseur en ligne : actions recues, minuteur, arrivees et messages.
Les regles sont dans curseur.py, a la racine.
"""
import asyncio
import time

from curseur import (
    CU_EQUIPES, CU_JOUEURS_MAX, CU_JOUEURS_MIN, cu_action, cu_ajouter_joueur, cu_arreter as cu_stopper, cu_etat_public,
    cu_expirer, cu_initialiser, cu_joueur_parti, cu_joueur_revenu, cu_moi, cu_objet, cu_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def cu_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "curseur" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if not CU_JOUEURS_MIN <= nb <= CU_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"Le Curseur se joue de {CU_JOUEURS_MIN} à {CU_JOUEURS_MAX} joueurs."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = cu_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        manches=message.get("manches") if isinstance(message.get("manches"), int) else None,
        deja=(salon.get("cu_memoire") or {}).get("deja"),
        doses=message.get("doses"))
    salon["jeu"] = "curseur"
    # Les paires vues ce soir, gardees d une partie a l autre.
    salon["cu_memoire"] = {"deja": salon["etat"]["deja"]}
    await diffuser(code_salon, {"type": "cu_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await cu_publier(code_salon, [])


async def cu_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "curseur" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    # La zone, au Brasseur et a lui seul, avant l etat : sa page l a des que le tour change.
    moi = None if etat["joueur"] is None else cu_moi(etat, etat["joueur"])
    if moi is not None:
        await bt_envoyer_prive(salon, etat["joueur"], moi)
    await diffuser(code_salon, cu_etat_public(etat, time.time()))
    cu_programmer(code_salon)
    if etat["phase"] == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des tours ont deja ete bues).
        await signaler(code_salon, "curseur", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants] if gagnants else [],
                       details={"equipe": CU_EQUIPES[final["gagnante"]] if gagnants else None, "points": final["scores"],
                                "gorgees": {noms[i]: final["gorgees"] for i in final["boivent"]}})
        await classement.cloturer(code_salon)


async def cu_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, cu_stopper, cu_publier, forcer)


def cu_rangs(etat):
    """Grande Soiree : toute l equipe gagnante devant, a egalite."""
    final = etat["final"]
    rangs = {}
    for i, equipe in enumerate(etat["equipes"]):
        apport = etat["apports"][i]
        rangs[i] = {"cle": (0 if final["gagnante"] in (None, equipe) else 1,),
                    "equipe": CU_EQUIPES[equipe],
                    "detail": f"{CU_EQUIPES[equipe]}, {final['scores'][equipe]} à {final['scores'][1 - equipe]}",
                    "gorgees": etat["gorgees"][i],
                    "exploit": f"Meilleur Brasseur, {apport} points" if final["meilleurs"] == [i] and apport > 1 else None,
                    "comptes": {"curseur": apport}}
    return rangs


def cu_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("cu_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = cu_prochaine_echeance(etat) if etat and salon.get("jeu") == "curseur" else None
    salon["cu_minuteur"] = None if echeance is None else asyncio.create_task(cu_minuteur(code_salon, salon, echeance))


async def cu_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "curseur":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("cu_minuteur") is not moi:
            return
        salon["cu_minuteur"] = None
        if personne_a_table(salon):
            return
        etat = salon["etat"]
        version = etat["version"]
        evenements = cu_expirer(etat, time.time())
        if etat["version"] != version:
            await cu_publier(code_salon, evenements)
        else:
            cu_programmer(code_salon)


async def cu_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "curseur" or etat is None:
        return
    version = etat["version"]
    evenements = cu_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await cu_publier(code_salon, evenements)
    else:
        # L aiguille qui glisse : un message leger a tous, sans l etat entier.
        for e in evenements:
            if e["a"] is None:
                await diffuser(code_salon, e["msg"])
            else:
                await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def cu_asseoir(salon, joueur=None):
    """Le retardataire aide son equipe des le tour en cours."""
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, CU_JOUEURS_MAX, cu_ajouter_joueur)


async def cu_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "cu_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # La zone ne revient qu au Brasseur (page rechargee).
    moi = cu_moi(etat, joueur["index"])
    if moi is not None:
        await envoyer(joueur, moi)
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await cu_publier(code_salon, [])
    else:
        await envoyer(joueur, cu_etat_public(etat, time.time()))


def cu_revenu(code_salon, salon, idx):
    if idx < salon["etat"]["nb_joueurs"]:
        cu_joueur_revenu(salon["etat"], idx, time.time())
        cu_programmer(code_salon)


async def cu_parti(code_salon, index):
    salon = salons[code_salon]
    if index < salon["etat"]["nb_joueurs"]:
        cu_joueur_parti(salon["etat"], index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if cu_asseoir(salon):
            await envoyer_indices(code_salon)
        await cu_publier(code_salon, [])


async def _manometre(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir cu_objet."""
    evenements = cu_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    if evenements[0]["msg"]["type"] == "erreur":
        return evenements[0]["msg"]["message"]
    await envoyer(joueur, evenements[0]["msg"])
    return None


objets.declarer("curseur_manometre", "curseur", "Le manomètre",
                "Quand ton équipe règle l'aiguille, apprends de quel côté est la zone, pour toi seul.", _manometre, secret=True)
