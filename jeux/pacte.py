"""
Le Pacte en ligne : actions recues, minuteurs, arrivees et departs, messages.
Les regles sont dans pacte.py, a la racine.
"""
import asyncio
import time

from pacte import (
    PA_JOUEURS_MAX, PA_JOUEURS_MIN, pa_action, pa_ajouter_joueur, pa_arreter as pa_stopper, pa_choix, pa_etat_public,
    pa_expirer, pa_initialiser, pa_joueur_parti, pa_joueur_revenu, pa_objet, pa_ordre, pa_prochaine_echeance, PA_CONFIG,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def pa_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "pacte" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < PA_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": f"Le Pacte demande au moins {PA_JOUEURS_MIN} joueurs."})
        return
    if nb > PA_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"Le Pacte se joue à {PA_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = pa_initialiser([j["nom"] for j in salon["joueurs"]], time.time(),
                                   manches=message.get("manches"), doses=message.get("doses"))
    salon["jeu"] = "pacte"
    await diffuser(code_salon, {"type": "pa_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await pa_publier(code_salon, [])


async def pa_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "pacte" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, pa_etat_public(etat, time.time()))
    pa_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des manches ont deja ete bues).
        await signaler(code_salon, "pacte", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def pa_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, pa_stopper, pa_publier, forcer)


def pa_rangs(etat):
    """Grande Soiree : voir pa_ordre (les ex aequo sont tres rares)."""
    rangs = {}
    for i, points in enumerate(etat["points"]):
        gros = etat["plus_gros"][i]
        rangs[i] = {"cle": pa_ordre(etat, i),
                    "detail": classement.nombre(points, "point", "points"),
                    "gorgees": etat["gorgees"][i],
                    "exploit": f"A raflé {gros} d'un seul coup" if gros >= PA_CONFIG["exploit"] else None,
                    "comptes": {"pacte": etat["rafles"][i]}}
    return rangs


def pa_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("pa_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = pa_prochaine_echeance(etat) if etat and salon.get("jeu") == "pacte" else None
    salon["pa_minuteur"] = None if echeance is None else asyncio.create_task(
        pa_minuteur(code_salon, salon, echeance))


async def pa_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "pacte":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("pa_minuteur") is not moi:
            return
        salon["pa_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = pa_expirer(etat, time.time())
        if etat["version"] != version:
            await pa_publier(code_salon, evenements)
        else:
            pa_programmer(code_salon)


async def pa_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "pacte" or etat is None:
        return
    version = etat["version"]
    evenements = pa_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await pa_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS, PAGE RECHARGEE
# =============================================================
async def pa_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "pa_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await pa_publier(code_salon, [])
    else:
        await envoyer(joueur, pa_etat_public(etat, time.time()))
    # Sa signature reste secrete : elle ne revient qu a lui.
    choix = pa_choix(etat, joueur["index"])
    if choix is not None:
        await envoyer(joueur, choix)


def pa_arrivee(salon, joueur=None):
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, PA_JOUEURS_MAX, lambda etat, nom: pa_ajouter_joueur(etat, nom, time.time()))


def pa_revenu(code_salon, salon, index):
    etat = salon["etat"]
    if index < etat["nb_joueurs"]:
        pa_joueur_revenu(etat, index, time.time())
        pa_programmer(code_salon)


async def pa_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        pa_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if pa_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await pa_publier(code_salon, [])


async def _avocat(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir pa_objet."""
    evenements = pa_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, pa_publier)


objets.declarer("pacte_avocat", "pacte", "L'avocat",
                "Sur ton pacte en cours : trahir ne te coûte qu'un cœur, partager t'en rapporte deux.", _avocat,
                secret=True)
