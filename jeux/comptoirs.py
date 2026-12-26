"""
La Guerre des comptoirs en ligne : actions recues, minuteurs, arrivees et departs, messages.
Les regles sont dans comptoirs.py, a la racine.
"""
import asyncio
import time

from comptoirs import (
    GC_JOUEURS_MAX, GC_JOUEURS_MIN, gc_action, gc_ajouter_joueur, gc_arreter as gc_stopper, gc_etat_public,
    gc_expirer, gc_initialiser, gc_joueur_parti, gc_joueur_revenu, gc_objet, gc_ordre, gc_prive, gc_prochaine_echeance,
    gc_regles, GC_CONFIG,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def gc_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "comptoirs" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < GC_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": f"La Guerre des comptoirs demande au moins {GC_JOUEURS_MIN} joueurs."})
        return
    if nb > GC_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"La Guerre des comptoirs se joue à {GC_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = gc_initialiser([j["nom"] for j in salon["joueurs"]], time.time(),
                                   duels=message.get("duels"), doses=message.get("doses"), niveau=message.get("niveau"))
    salon["jeu"] = "comptoirs"
    await diffuser(code_salon, {"type": "gc_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]], "regles": gc_regles()})
    await envoyer_indices(code_salon)
    await gc_publier(code_salon, [])


async def _envoyer_prive(etat, joueur):
    if joueur["index"] < etat["nb_joueurs"]:
        await envoyer(joueur, gc_prive(etat, joueur["index"]))


async def gc_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "comptoirs" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    # Chacun sa main et ses poses, avant l etat : la page dessine les deux ensemble.
    for j in salon["joueurs"]:
        await _envoyer_prive(etat, j)
    await diffuser(code_salon, gc_etat_public(etat, time.time()))
    gc_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des duels ont deja ete bues).
        await signaler(code_salon, "comptoirs", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def gc_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, gc_stopper, gc_publier, forcer)


def gc_rangs(etat):
    """Grande Soiree : voir gc_ordre (les ex aequo sont rares)."""
    rangs = {}
    for i, points in enumerate(etat["points"]):
        gros = etat["plus_gros"][i]
        rangs[i] = {"cle": gc_ordre(etat, i),
                    "detail": classement.nombre(points, "point", "points") + ", "
                              + classement.nombre(etat["victoires"][i], "duel gagné", "duels gagnés"),
                    "gorgees": etat["gorgees"][i],
                    "exploit": "A gagné un duel à la mise maximale" if gros >= GC_CONFIG["exploit"] else None,
                    "comptes": {"comptoirs": etat["flambes"][i]}}
    return rangs


def gc_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("gc_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = gc_prochaine_echeance(etat) if etat and salon.get("jeu") == "comptoirs" else None
    salon["gc_minuteur"] = None if echeance is None else asyncio.create_task(
        gc_minuteur(code_salon, salon, echeance))


async def gc_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "comptoirs":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("gc_minuteur") is not moi:
            return
        salon["gc_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = gc_expirer(etat, time.time())
        if etat["version"] != version:
            await gc_publier(code_salon, evenements)
        else:
            gc_programmer(code_salon)


async def gc_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "comptoirs" or etat is None:
        return
    version = etat["version"]
    prets = [cote["pret"] for d in etat["duels"] for cote in d["cotes"]]
    evenements = gc_action(etat, joueur["index"], message, time.time())
    if message.get("type") == "gc_jouer" and etat["version"] != version and prets == [cote["pret"] for d in etat["duels"] for cote in d["cotes"]]:
        # Une carte posee puis reprise ne change rien pour la table : inutile d ecrire a tout le monde.
        await _envoyer_prive(etat, joueur)
        gc_programmer(code_salon)
        return
    if etat["version"] != version:
        await gc_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS, PAGE RECHARGEE
# =============================================================
async def gc_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "gc_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]], "regles": gc_regles()})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await gc_publier(code_salon, [])
    else:
        await _envoyer_prive(etat, joueur)
        await envoyer(joueur, gc_etat_public(etat, time.time()))


def gc_arrivee(salon, joueur=None):
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, GC_JOUEURS_MAX, lambda etat, nom: gc_ajouter_joueur(etat, nom, time.time()))


def gc_revenu(code_salon, salon, index):
    etat = salon["etat"]
    if index < etat["nb_joueurs"]:
        gc_joueur_revenu(etat, index, time.time())
        gc_programmer(code_salon)


async def gc_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        gc_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if gc_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await gc_publier(code_salon, [])


async def _antiseche(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir gc_objet."""
    evenements = gc_objet(salons[code_salon]["etat"], joueur["index"])
    return await objets.appliquer(code_salon, evenements, gc_publier)


objets.declarer("comptoirs_antiseche", "comptoirs", "L'antisèche",
                "Pendant ton duel : toute la main de ton adversaire, à cet instant.", _antiseche, secret=True)
