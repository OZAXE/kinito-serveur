"""
Les Patrons de bar en ligne : actions recues, minuteurs, arrivees et departs, messages.
Les regles sont dans patrons.py, a la racine.
"""
import asyncio
import time

from patrons import (
    LP_JOUEURS_MAX, LP_JOUEURS_MIN, lp_action, lp_ajouter_joueur, lp_arreter as lp_stopper, lp_etat_public,
    lp_expirer, lp_initialiser, lp_joueur_parti, lp_joueur_revenu, lp_objet, lp_ordre, lp_prive, lp_prochaine_echeance, LP_CONFIG,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def lp_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "patrons" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < LP_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": f"Les Patrons de bar demandent au moins {LP_JOUEURS_MIN} joueurs."})
        return
    if nb > LP_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"Les Patrons de bar se jouent à {LP_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = lp_initialiser([j["nom"] for j in salon["joueurs"]], time.time(),
                                   semaines=message.get("semaines"), doses=message.get("doses"))
    salon["jeu"] = "patrons"
    await diffuser(code_salon, {"type": "lp_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await lp_publier(code_salon, [])


async def _envoyer_prive(etat, joueur):
    prive = lp_prive(etat, joueur["index"])
    if prive is not None:
        await envoyer(joueur, prive)


async def lp_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "patrons" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    # Chacun sa caisse et ses ordres, avant l etat : la page dessine les deux ensemble.
    for j in salon["joueurs"]:
        await _envoyer_prive(etat, j)
    await diffuser(code_salon, lp_etat_public(etat, time.time()))
    lp_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des soirees ont deja ete bues).
        await signaler(code_salon, "patrons", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["fortunes"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def lp_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, lp_stopper, lp_publier, forcer)


def lp_rangs(etat):
    """Grande Soiree : voir lp_ordre (les ex aequo sont tres rares)."""
    rangs = {}
    for i, fortune in enumerate(etat["fortunes"]):
        coup = etat["meilleur"][i]
        rangs[i] = {"cle": lp_ordre(etat, i),
                    "detail": f"{fortune} €",
                    "gorgees": etat["gorgees"][i],
                    "exploit": f"A encaissé {coup} € en une soirée" if coup >= LP_CONFIG["exploit"] else None,
                    "comptes": {"patrons": etat["tournees"][i]}}
    return rangs


def lp_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("lp_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = lp_prochaine_echeance(etat) if etat and salon.get("jeu") == "patrons" else None
    salon["lp_minuteur"] = None if echeance is None else asyncio.create_task(
        lp_minuteur(code_salon, salon, echeance))


async def lp_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "patrons":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("lp_minuteur") is not moi:
            return
        salon["lp_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = lp_expirer(etat, time.time())
        if etat["version"] != version:
            await lp_publier(code_salon, evenements)
        else:
            lp_programmer(code_salon)


async def lp_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "patrons" or etat is None:
        return
    version = etat["version"]
    evenements = lp_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await lp_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS, PAGE RECHARGEE
# =============================================================
async def lp_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "lp_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await lp_publier(code_salon, [])
    else:
        await _envoyer_prive(etat, joueur)
        await envoyer(joueur, lp_etat_public(etat, time.time()))


def lp_arrivee(salon, joueur=None):
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, LP_JOUEURS_MAX, lambda etat, nom: lp_ajouter_joueur(etat, nom, time.time()))


def lp_revenu(code_salon, salon, index):
    etat = salon["etat"]
    if index < etat["nb_joueurs"]:
        lp_joueur_revenu(etat, index, time.time())
        lp_programmer(code_salon)


async def lp_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        lp_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if lp_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await lp_publier(code_salon, [])


async def _voyante(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir lp_objet."""
    evenements = lp_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, lp_publier)


objets.declarer("patrons_voyante", "patrons", "La voyante du coin",
                "Qui sortira vraiment ce soir, surprise comprise, rien que pour toi.", _voyante, secret=True)
