"""
Loup-Garou en ligne : actions recues, minuteurs et messages.
Les regles sont dans loupgarou.py, a la racine.
"""
import asyncio
import time

from loupgarou import (
    LG_JOUEURS_MAX, LG_JOUEURS_MIN, lg_action, lg_ajouter_joueur, lg_etat_public, lg_expirer,
    lg_initialiser, lg_prochaine_echeance, lg_vue,
)
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table,
    salons, signaler, verrou,
)


# =============================================================
# LOUP-GAROU (roles caches, prefixe lg_)
# Les regles sont dans loupgarou.py (chiffres : loupgarou_config.json).
# Ici : le reseau, la vue secrete de chacun (son role, la meute pour les
# loups, les visions de la Cartomancienne...) envoyee apres chaque coup, et
# le minuteur qui fait le conteur (nuit, aube, debat, verdict).
# =============================================================

async def lg_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "loupgarou" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < LG_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Loup-Garou demande au moins {LG_JOUEURS_MIN} joueurs."})
        return
    if nb > LG_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Loup-Garou se joue à {LG_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    # Gardes pour redistribuer si un retardataire arrive a temps (lg_asseoir).
    salon["lg_reglages"] = {
        "loups": message.get("loups"),
        "speciaux": message.get("speciaux"),
        "capitaine": message.get("capitaine") if isinstance(message.get("capitaine"), bool) else None,
        "nuit_calme": message.get("nuit_calme") if isinstance(message.get("nuit_calme"), bool) else None,
        "doses": message.get("doses")}
    salon["etat"] = lg_initialiser([j["nom"] for j in salon["joueurs"]], time.time(), **salon["lg_reglages"])
    salon["jeu"] = "loupgarou"
    await diffuser(code_salon, {"type": "lg_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await lg_publier(code_salon, [])


def lg_asseoir(salon, _joueur=None):
    """Un retardataire entre tant que la premiere nuit n est pas tombee (roles redistribues)."""
    return salon["etat"]["phase"] == "role" and asseoir_spectateurs(
        salon, LG_JOUEURS_MAX,
        lambda etat, nom: lg_ajouter_joueur(etat, nom, time.time(), salon.get("lg_reglages")))


async def lg_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous et sa vue secrete a chacun."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "loupgarou" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, lg_etat_public(etat, time.time()))
    for joueur in salon["joueurs"]:
        if not joueur.get("parti"):
            vue = lg_vue(etat, joueur["index"])
            if vue is not None:
                await envoyer(joueur, vue)
    lg_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = [j["nom"] for j in salon["joueurs"]]
        final = etat.get("final") or {}
        gagnants = [noms[g] for g in final.get("gagnants", []) if g < len(noms)]
        # Les gorgees de la fin seulement (celles de la partie ont deja ete bues).
        doses = {noms[d["joueur"]]: d["boit"] for d in final.get("perdants", []) if d["joueur"] < len(noms)}
        await signaler(code_salon, "loupgarou", "victoire", gagnants=gagnants,
                       perdants=[noms[d["joueur"]] for d in final.get("perdants", []) if d["joueur"] < len(noms)],
                       details={"vainqueur": final.get("vainqueur"), "gorgees": doses})


def lg_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("lg_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = lg_prochaine_echeance(etat) if etat and salon.get("jeu") == "loupgarou" else None
    salon["lg_minuteur"] = None if echeance is None else asyncio.create_task(
        lg_minuteur(code_salon, salon, echeance))


async def lg_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "loupgarou":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("lg_minuteur") is not moi:
            return
        salon["lg_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = lg_expirer(etat, time.time())
        if etat["version"] != version:
            await lg_publier(code_salon, evenements)
        else:
            lg_programmer(code_salon)


async def lg_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "loupgarou" or etat is None:
        return
    version = etat["version"]
    evenements = lg_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await lg_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
