"""
Casino en ligne : actions recues, minuteurs et messages.
Les regles sont dans casino.py, a la racine.
"""
import asyncio
import time

from casino import (
    CS_JOUEURS_MAX, CS_JOUEURS_MIN, cs_action, cs_etat_public, cs_expirer, cs_initialiser,
    cs_main_poker, cs_prochaine_echeance,
)
from jeux.table import (
    bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


# =============================================================
# CASINO (roulette, blackjack, poker)
# Les regles sont dans casino.py. Ici : le reseau, les cartes privees du
# poker, et le minuteur qui lance la roue, joue a la place d un joueur absent
# ou trop lent, et enchaine les coups.
# =============================================================

async def cs_demarrer(code_salon, intensite=None, mode=None):
    salon = salons[code_salon]
    # Sauf en tournoi, le casino n a pas de fin : on l ouvre depuis la salle
    # d attente, ou a la place d un jeu fini. Un double clic ne rouvre rien.
    etat = salon.get("etat")
    if etat is not None:
        jeu = salon.get("jeu")
        fini = (jeu in ("menteur", "undercover", "telephone", "conquete", "justepinte", "quidenous", "tournee", "loupgarou", "pichenette", "casino", "mime", "baratin", "bombe", "petitbac", "pacte", "eclair", "bourse", "poste", "casse", "blackout", "patrons", "comptoirs", "faussaire", "curseur", "coupdefeu") and etat.get("phase") == "fin") or \
               (jeu == "beerbattle" and etat.get("phase") == "fini")
        if not fini:
            return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < CS_JOUEURS_MIN:
        return
    if nb > CS_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": "Le casino accueille 8 joueurs au plus."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = cs_initialiser([j["nom"] for j in salon["joueurs"]], time.time(), intensite, mode)
    salon["jeu"] = "casino"
    await diffuser(code_salon, {"type": "cs_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await cs_publier(code_salon, [])


async def cs_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous et ses cartes a chacun."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "casino" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    # Au blackjack, chacun a son propre chrono : l etat part joueur par joueur.
    maintenant = time.time()
    for joueur in list(salon["joueurs"]):
        if not joueur.get("parti"):
            await envoyer(joueur, cs_etat_public(etat, maintenant, joueur["index"]))
    for joueur in salon["joueurs"]:
        if not joueur.get("parti"):
            main = cs_main_poker(etat, joueur["index"])
            if main is not None:
                await envoyer(joueur, main)
    cs_programmer(code_salon)
    tournoi = etat["tournoi"]
    bilan = etat["bilan"]
    if tournoi is not None:
        # Un tournoi compte comme une partie, a la fin : pas coup par coup.
        if etat["phase"] == "fin" and not etat.get("fin_signalee"):
            etat["fin_signalee"] = True
            await signaler(code_salon, "casino", "victoire", gagnants=[etat["noms"][j] for j in tournoi["gagnants"]],
                           details={"tournoi": True})
    elif bilan is not None and bilan["num"] != etat.get("bilan_signale"):
        etat["bilan_signale"] = bilan["num"]
        await signaler(code_salon, "casino", "coup", details={
            "jetons": {etat["noms"][x["joueur"]]: x["delta"] for x in bilan["lignes"]}})


def cs_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("cs_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = cs_prochaine_echeance(etat) if etat and salon.get("jeu") == "casino" else None
    salon["cs_minuteur"] = None if echeance is None else asyncio.create_task(
        cs_minuteur(code_salon, salon, echeance))


async def cs_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "casino":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("cs_minuteur") is not moi:
            return
        salon["cs_minuteur"] = None
        etat = salon["etat"]
        # Plus personne a table : la roue ne tourne pas dans le vide.
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = cs_expirer(etat, time.time())
        if etat["version"] != version:
            await cs_publier(code_salon, evenements)
        else:
            cs_programmer(code_salon)


async def cs_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "casino" or etat is None:
        return
    version = etat["version"]
    evenements = cs_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await cs_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
