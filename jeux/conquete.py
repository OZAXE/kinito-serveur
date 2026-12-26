"""
Royaumes (conquete) en ligne : actions recues, minuteurs et messages.
Les regles sont dans conquete.py, a la racine.
"""
import asyncio
import time

from conquete import (
    SW_JOUEURS_MAX, SW_JOUEURS_MIN, sw_action, sw_ajouter_joueur, sw_catalogue, sw_etat_public, sw_expirer,
    sw_initialiser, sw_places, sw_prochaine_echeance,
)
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


# =============================================================
# ROYAUMES (conquete, prefixe sw_)
# Les regles sont dans conquete.py (chiffres : conquete_config.json, cartes :
# conquete_cartes.json). Ici : le reseau et le minuteur du tour, qui finit
# le tour d un joueur trop lent ou parti (redeploiement sur).
# =============================================================

async def sw_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "conquete" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < SW_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": f"Royaumes demande au moins {SW_JOUEURS_MIN} joueurs."})
        return
    if nb > SW_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"Royaumes se joue à {SW_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    options = {k: message.get(k) for k in ("vitesse", "tours", "aleatoire", "decouverte", "vengeance", "doses")}
    salon["etat"] = sw_initialiser([j["nom"] for j in salon["joueurs"]], time.time(), options)
    salon["jeu"] = "conquete"
    await diffuser(code_salon, sw_catalogue(salon["etat"]))
    await envoyer_indices(code_salon)
    await sw_publier(code_salon, [])


def sw_asseoir(salon, _joueur=None):
    """
    Un retardataire joue des ce tour de table, si la carte a encore de la place
    et s il lui reste au moins deux tours a jouer.
    """
    etat = salon["etat"]
    return etat["phase"] == "jeu" and etat["manche"] < etat["tours_max"] and asseoir_spectateurs(
        salon, sw_places(etat) - sum(etat["partis"]), sw_ajouter_joueur)


async def sw_diffuser_evenements(salon, code_salon, evenements):
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


async def sw_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "conquete" or not salon.get("etat"):
        return
    etat = salon["etat"]
    await sw_diffuser_evenements(salon, code_salon, evenements)
    await diffuser(code_salon, sw_etat_public(etat, time.time()))
    sw_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = etat["joueurs"]
        res = etat.get("resultat") or {}
        gagnant = res.get("gagnant")
        gagnants = [noms[gagnant]] if gagnant is not None else []
        # A boire maintenant : la fin de partie seulement (les gorgees des
        # conquetes ont deja ete annoncees au fil des tours).
        doses = {noms[x["joueur"]]: x["boit"] for x in res.get("gorgees", []) if x.get("boit")}
        await signaler(code_salon, "conquete", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"gorgees": doses})


def sw_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("sw_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = sw_prochaine_echeance(etat) if etat and salon.get("jeu") == "conquete" else None
    salon["sw_minuteur"] = None if echeance is None else asyncio.create_task(
        sw_minuteur(code_salon, salon, echeance))


async def sw_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "conquete":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("sw_minuteur") is not moi:
            return
        salon["sw_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = sw_expirer(etat, time.time())
        if etat["version"] != version:
            await sw_publier(code_salon, evenements)
        else:
            sw_programmer(code_salon)


async def sw_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "conquete" or etat is None:
        return
    version = etat["version"]
    evenements = sw_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await sw_publier(code_salon, evenements)
    else:
        # refus (prive) ou reaction (pour tous) : l etat n a pas change
        await sw_diffuser_evenements(salon, code_salon, evenements)
