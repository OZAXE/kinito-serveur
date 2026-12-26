"""
Le Poste-frontiere en ligne : actions recues, minuteurs, places a table et messages.
Les regles sont dans poste.py, a la racine.
"""
import asyncio
import time

from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)
from poste import (
    PO_CONFIG, PO_JOUEURS_MAX, PO_JOUEURS_MIN, po_action, po_ajouter_joueur, po_arreter as po_stopper, po_etat_public,
    po_expirer, po_initialiser, po_joueur_parti, po_joueur_revenu, po_objet, po_ordre, po_prive, po_prochaine_echeance,
)


# =============================================================
# LE POSTE-FRONTIERE (un Douanier contre toute la file, prefixe po_)
# Les regles sont dans poste.py (chiffres : poste_config.json, passeports :
# poste_passeports.py). po_etat part a tous et ne contient aucun secret ;
# po_prive part a chacun, avec son role et son passeport.
# =============================================================

async def po_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "poste" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < PO_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Il faut au moins {PO_JOUEURS_MIN} joueurs pour Le Poste-frontière."})
        return
    if nb > PO_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Poste-frontière se joue à {PO_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = po_initialiser([j["nom"] for j in salon["joueurs"]], time.time(),
                                   mode=message.get("mode"), doses=message.get("doses"))
    salon["jeu"] = "poste"
    await diffuser(code_salon, {"type": "po_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await po_publier(code_salon, [])


async def _envoyer_secret(etat, joueur):
    prive = po_prive(etat, joueur["index"])
    if prive is not None:
        await envoyer(joueur, prive)


async def po_publier(code_salon, evenements):
    """Evenements du moteur, puis a chacun son secret, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "poste" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    for joueur in list(salon["joueurs"]):
        await _envoyer_secret(etat, joueur)
    await diffuser(code_salon, po_etat_public(etat, time.time()))
    po_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des services ont deja ete bues).
        await signaler(code_salon, "poste", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def po_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, po_stopper, po_publier, forcer)


def po_rangs(etat):
    """Grande Soiree : les points, puis les contrebandiers arretes et les passages reussis."""
    rangs = {}
    for i, points in enumerate(etat["points"]):
        passages, signe = etat["passages"][i], "-" if points < 0 else ""
        exploit = "Tous les contrebandiers arrêtés, sans une erreur" if etat["parfaits"][i] else \
            f"Passé {passages} fois en contrebande" if passages >= PO_CONFIG["exploit_passages"] else None
        rangs[i] = {"cle": po_ordre(etat, i),
                    "detail": signe + classement.nombre(abs(points), "point", "points"),
                    "gorgees": etat["gorgees"][i],
                    "exploit": exploit,
                    "comptes": {"poste": passages}}
    return rangs


# =============================================================
# PLACES A TABLE ET INSTANTANE (voir le registre JEUX de serveur.py)
# =============================================================
def po_asseoir(salon, joueur=None):
    """Un retardataire s assoit tout de suite, et joue au service suivant."""
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, PO_JOUEURS_MAX, lambda etat, nom: po_ajouter_joueur(etat, nom, time.time()))


async def po_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    if complet:
        await envoyer(joueur, {"type": "po_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await po_publier(code_salon, [])
    else:
        await _envoyer_secret(salon["etat"], joueur)
        await envoyer(joueur, po_etat_public(salon["etat"], time.time()))


def po_revenu(code_salon, salon, index):
    if index < salon["etat"]["nb_joueurs"]:
        po_joueur_revenu(salon["etat"], index, time.time())
        po_programmer(code_salon)


async def po_parti(code_salon, index):
    salon = salons[code_salon]
    if index < salon["etat"]["nb_joueurs"]:
        po_joueur_parti(salon["etat"], index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if po_asseoir(salon):
            await envoyer_indices(code_salon)
        await po_publier(code_salon, [])


def po_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("po_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = po_prochaine_echeance(etat) if etat and salon.get("jeu") == "poste" else None
    salon["po_minuteur"] = None if echeance is None else asyncio.create_task(
        po_minuteur(code_salon, salon, echeance))


async def po_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "poste":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("po_minuteur") is not moi:
            return
        salon["po_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = po_expirer(etat, time.time())
        if etat["version"] != version:
            await po_publier(code_salon, evenements)
        else:
            po_programmer(code_salon)


# Personne d autre ne doit voir qu il s est passe quelque chose : ni la table, ni l heure du message.
DISCRETS = ("po_denoncer", "po_cocher")


async def po_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "poste" or etat is None:
        return
    version, phase = etat["version"], etat["phase"]
    evenements = po_action(etat, joueur["index"], message, time.time())
    if etat["version"] == version:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    elif message.get("type") in DISCRETS and etat["phase"] == phase:
        await _envoyer_secret(etat, joueur)
    else:
        await po_publier(code_salon, evenements)


async def _papier(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir po_objet."""
    etat = salons[code_salon]["etat"]
    refus = po_objet(etat, joueur["index"])
    if refus:
        return refus[0]["msg"]["message"]
    await _envoyer_secret(etat, joueur)
    return None


objets.declarer("poste_papier", "poste", "Papier à en-tête",
                "Pendant que tu fais la queue : ta lettre anonyme de ce service compte pour trois.", _papier, secret=True)
