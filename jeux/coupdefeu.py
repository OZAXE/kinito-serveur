"""
Le Coup de feu en ligne : actions recues, minuteurs, arrivees et departs, messages.
Les regles sont dans coupdefeu.py, a la racine.
"""
import asyncio
import time

from coupdefeu import (
    CF_CONFIG, CF_JOUEURS_MAX, CF_JOUEURS_MIN, cf_action, cf_ajouter_joueur, cf_arreter as cf_stopper, cf_etat_public,
    cf_expirer, cf_initialiser, cf_joueur_parti, cf_joueur_revenu, cf_objet, cf_ordre, cf_prive, cf_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def cf_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "coupdefeu" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < CF_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": f"Le Coup de feu demande au moins {CF_JOUEURS_MIN} joueurs."})
        return
    if nb > CF_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"Le Coup de feu se joue à {CF_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = cf_initialiser([j["nom"] for j in salon["joueurs"]], time.time(),
                                   difficulte=message.get("difficulte"), doses=message.get("doses"))
    salon["jeu"] = "coupdefeu"
    await diffuser(code_salon, {"type": "cf_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await cf_publier(code_salon, [])


async def _envoyer_prive(etat, joueur):
    prive = cf_prive(etat, joueur["index"], time.time())
    if prive is not None:
        await envoyer(joueur, prive)


def _public(salon):
    """Les bots ne parlent pas : ce qu ils crieraient s ecrit sur tous les telephones."""
    return cf_etat_public(salon["etat"], time.time(), [j["index"] for j in salon["joueurs"] if j.get("bot") and not j.get("parti")])


async def cf_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "coupdefeu" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    # Chacun son poste et sa commande, avant l etat : la page dessine les deux ensemble.
    for j in salon["joueurs"]:
        await _envoyer_prive(etat, j)
    await diffuser(code_salon, _public(salon))
    cf_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        # On gagne ou on perd ensemble. Les gorgees de la fin seulement (celles des services ont deja ete bues).
        await signaler(code_salon, "coupdefeu", "victoire", gagnants=noms if final["gagne"] else [],
                       perdants=[] if final["gagne"] else noms,
                       details={"points": dict(zip(noms, etat["points"])),
                                "gorgees": {noms[i]: n for i, n in enumerate(final["boit"]) if n}})
        await classement.cloturer(code_salon)


async def cf_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, cf_stopper, cf_publier, forcer)


def cf_rangs(etat):
    """
    Grande Soiree : le bar gagne ou perd ensemble, mais les paris portent sur une place.
    On classe donc au service rendu (cf_ordre), et chaque point aide aussi la table.
    """
    rangs = {}
    for i, points in enumerate(etat["points"]):
        exploit = f"{points} points au comptoir sans une seule erreur" if (
            points >= CF_CONFIG["exploit"] and not etat["casses"][i]) else None
        rangs[i] = {"cle": cf_ordre(etat, i),
                    "detail": f"{points} point{'s' if points > 1 else ''}, le bar a {'tenu' if etat['final']['gagne'] else 'fermé'}",
                    "gorgees": etat["gorgees"][i],
                    "exploit": exploit,
                    "comptes": {"coupdefeu": etat["servies"][i]}}
    return rangs


def cf_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("cf_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = cf_prochaine_echeance(etat) if etat and salon.get("jeu") == "coupdefeu" else None
    salon["cf_minuteur"] = None if echeance is None else asyncio.create_task(
        cf_minuteur(code_salon, salon, echeance))


async def cf_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "coupdefeu":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("cf_minuteur") is not moi:
            return
        salon["cf_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = cf_expirer(etat, time.time())
        if etat["version"] != version:
            await cf_publier(code_salon, evenements)
        else:
            cf_programmer(code_salon)


async def cf_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "coupdefeu" or etat is None:
        return
    version = etat["version"]
    evenements = cf_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await cf_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS, PAGE RECHARGEE
# =============================================================
async def cf_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "cf_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await cf_publier(code_salon, [])
    else:
        await _envoyer_prive(etat, joueur)
        await envoyer(joueur, _public(salon))


def cf_arrivee(salon, joueur=None):
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, CF_JOUEURS_MAX, lambda etat, nom: cf_ajouter_joueur(etat, nom, time.time()))


def cf_revenu(code_salon, salon, index):
    etat = salon["etat"]
    if index < etat["nb_joueurs"]:
        cf_joueur_revenu(etat, index, time.time())
        cf_programmer(code_salon)


async def cf_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        evenements = cf_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if cf_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await cf_publier(code_salon, evenements)


async def _tablier(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir cf_objet."""
    evenements = cf_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, cf_publier)


objets.declarer("coupdefeu_tablier", "coupdefeu", "Le tablier du chef",
                "Pendant 30 secondes de service, tes points comptent double.", _tablier)
