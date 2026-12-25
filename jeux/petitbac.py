"""
Le Petit Bac du comptoir en ligne : actions recues, minuteur et messages.
Les regles sont dans petitbac.py, a la racine (chiffres : petitbac_config.json,
categories et lettres : petitbac_categories.py).
"""
import asyncio
import time

import suivi
from petitbac import (
    PB_JOUEURS_MAX, PB_JOUEURS_MIN, pb_action, pb_ajouter_joueur, pb_arreter as pb_stopper, pb_etat_public, pb_expirer,
    pb_initialiser, pb_joueur_parti, pb_joueur_revenu, pb_objet, pb_prive, pb_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def pb_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "petitbac" and etat.get("phase") == "fin"):
        return
    precedent = etat if salon.get("jeu") == "petitbac" else salon.get("pb_memoire")
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < PB_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Petit Bac du comptoir demande au moins {PB_JOUEURS_MIN} joueurs."})
        return
    if nb > PB_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Petit Bac du comptoir se joue à {PB_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    etat = salon["etat"] = pb_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        manches=message.get("manches"),
        deja=(precedent or {}).get("deja"),
        lettres=(precedent or {}).get("lettres"),
        doses=message.get("doses"))
    salon["jeu"] = "petitbac"
    # Les categories de la soiree et les dernieres lettres : la partie suivante en change.
    salon["pb_memoire"] = {"deja": etat["deja"], "lettres": etat["lettres"]}
    await diffuser(code_salon, {"type": "pb_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await pb_publier(code_salon, [])


async def pb_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "petitbac" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, pb_etat_public(etat, time.time()))
    pb_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = [j["nom"] for j in salon["joueurs"]]
        final = etat["final"]
        gagnants = [noms[g] for g in final["gagnants"] if g < len(noms)]
        # Les gorgees de la fin seulement (celles des manches ont deja ete bues).
        doses = {noms[d["joueur"]]: d["boit"] for d in final["derniers"] if d["joueur"] < len(noms)}
        await signaler(code_salon, "petitbac", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])), "gorgees": doses})
        await classement.cloturer(code_salon)


async def pb_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, pb_stopper, pb_publier, forcer)


def pb_rangs(etat):
    """Grande Soiree : les points, puis le plus de reponses que personne d autre n avait."""
    rangs = {}
    for i, points in enumerate(etat["points"]):
        uniques = etat["uniques"][i]
        rangs[i] = {"cle": (-points, -uniques),
                    "detail": f"{classement.nombre(points, 'point', 'points')}, "
                              f"{classement.nombre(uniques, 'réponse unique', 'réponses uniques')}",
                    "gorgees": etat["gorgees"][i],
                    "exploit": "Carton plein, que des réponses uniques" if suivi.lire(etat, "carton", i) else None,
                    "comptes": {"petitbac": uniques}}
    return rangs


def pb_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("pb_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = pb_prochaine_echeance(etat) if etat and salon.get("jeu") == "petitbac" else None
    salon["pb_minuteur"] = None if echeance is None else asyncio.create_task(
        pb_minuteur(code_salon, salon, echeance))


async def pb_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "petitbac":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("pb_minuteur") is not moi:
            return
        salon["pb_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = pb_expirer(etat, time.time())
        if etat["version"] != version:
            await pb_publier(code_salon, evenements)
        else:
            pb_programmer(code_salon)


async def pb_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "petitbac" or etat is None:
        return
    version = etat["version"]
    evenements = pb_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await pb_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
async def pb_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "pb_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await pb_publier(code_salon, [])
    else:
        await envoyer(joueur, pb_etat_public(etat, time.time()))
    # Sa feuille et ses votes sont secrets : ils ne reviennent qu a lui (page rechargee).
    feuille = pb_prive(etat, joueur["index"])
    if feuille is not None:
        await envoyer(joueur, feuille)


def pb_arrivee(salon, joueur=None):
    # Des lettres separees : le retardataire joue des celle en cours.
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, PB_JOUEURS_MAX, lambda etat, nom: pb_ajouter_joueur(etat, nom, time.time()))


def pb_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        pb_joueur_revenu(etat, idx, time.time())
        pb_programmer(code_salon)


async def pb_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        pb_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if pb_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await pb_publier(code_salon, [])


async def _secours(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir pb_objet."""
    evenements = pb_objet(salons[code_salon]["etat"], joueur["index"])
    return await objets.appliquer(code_salon, evenements, pb_publier)


objets.declarer("petitbac_secours", "petitbac", "Lettre de secours",
                "Pendant que tu écris, une deuxième lettre vaut aussi pour toi sur cette feuille.", _secours, secret=True)
