"""
Picopoly en ligne : actions recues, minuteurs et messages.
Les regles sont dans picolopoly.py, a la racine.
"""
import asyncio
import time

from picolopoly import (
    PP_CASES, PP_JOUEURS_MAX, PP_JOUEURS_MIN, pp_action, pp_ajouter_joueur, pp_armer, pp_attendu, pp_etat_public,
    pp_expirer, pp_initialiser, pp_prochaine_echeance,
)
from jeux.table import asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer_indices, salons, signaler, verrou


# =============================================================
# PICOPOLY (Monopoly a boire)
# Les regles sont dans picolopoly.py. Ici : le reseau, et le minuteur qui
# joue le choix par defaut d un joueur qui ne repond pas (absent, ou parti)
# et arrete la partie au bout du temps choisi. Sans lui, un seul joueur qui
# s absente figerait toute la table.
# =============================================================

async def pp_demarrer(code_salon, difficulte=None, duree=None):
    salon = salons[code_salon]
    if salon.get("jeu") == "picolopoly" and salon.get("etat") and salon["etat"]["phase"] != "fin":
        return      # deja en cours : un double clic ne relance pas tout
    # Comme bb_demarrer : on repart des seuls presents, renumerotes. Sur la
    # relance d une partie finie, une place vide recevrait des tours.
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < PP_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": "Picopoly demande au moins 2 joueurs."})
        return
    if nb > PP_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": "Picopoly se joue à 8 joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = pp_initialiser([j["nom"] for j in salon["joueurs"]], time.time(), difficulte, duree)
    salon["jeu"] = "picolopoly"
    await diffuser(code_salon, {
        "type": "pp_demarree",
        "joueurs": [j["nom"] for j in salon["joueurs"]],
        "plateau": PP_CASES,
    })
    await envoyer_indices(code_salon)
    await pp_publier(code_salon, [])


async def pp_publier(code_salon, evenements):
    """Envoie les evenements du moteur, puis l etat, puis rearme le minuteur."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "picolopoly" or not salon.get("etat"):
        return
    fin = None
    for e in evenements:
        if e["msg"].get("type") == "pp_fin":
            fin = e["msg"]
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, pp_etat_public(salon["etat"], time.time()))
    pp_programmer(code_salon)
    if fin is not None:
        noms = salon["etat"]["noms"]
        nom = lambda i: noms[i] if i is not None and i < len(noms) else None
        await signaler(code_salon, "picolopoly", "victoire",
                       gagnants=[n for n in [nom(fin.get("gagnant"))] if n],
                       details={"raison": fin.get("raison"),
                                "classement": [nom(c["joueur"]) for c in fin.get("classement", [])]})


def pp_programmer(code_salon):
    """Un seul minuteur par salon, cale sur la prochaine echeance."""
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("pp_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    echeance = pp_prochaine_echeance(salon["etat"])
    salon["pp_minuteur"] = None if echeance is None else asyncio.create_task(
        pp_minuteur(code_salon, salon, echeance))


async def pp_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    # Le salon a pu etre libere, ou recree sous le meme code.
    if salons.get(code_salon) is not salon or salon.get("jeu") != "picolopoly":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        # Une action arrivee pendant qu on attendait le verrou a rearme un
        # autre minuteur : celui-ci n a plus rien a faire.
        if salon.get("pp_minuteur") is not moi:
            return
        # On se retire AVANT d envoyer quoi que ce soit : une action qui arrive
        # pendant la diffusion rearme le minuteur, et ne doit pas nous annuler
        # au milieu d un envoi.
        salon["pp_minuteur"] = None
        etat = salon["etat"]
        # Plus personne a table : on ne joue pas une heure de partie a la place
        # de tout le monde. Le retour du premier joueur relance le minuteur.
        if all(etat["partis"]):
            return
        version = etat["version"]
        evenements = pp_expirer(etat, time.time())
        if etat["version"] != version:
            await pp_publier(code_salon, evenements)
        else:
            pp_programmer(code_salon)


async def pp_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "picolopoly" or etat is None:
        return
    version = etat["version"]
    evenements = pp_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await pp_publier(code_salon, evenements)
    else:
        # Refus : seule l erreur privee part, l etat n a pas bouge.
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


async def pp_joueur_parti(code_salon, index):
    """
    La place reste (il la reprend avec son jeton) ; ses tours sont sautes, et
    si la table l attendait, son choix par defaut part apres quelques
    secondes au lieu du delai normal.
    """
    salon = salons.get(code_salon)
    if not salon or not salon.get("etat") or salon.get("jeu") != "picolopoly":
        return
    etat = salon["etat"]
    if index >= etat["nb_joueurs"]:
        return      # un spectateur ne tenait aucune place
    etat["partis"][index] = True
    etat["version"] += 1
    pp_rearmer_si_attendu(etat, index)
    # Toute la table est partie et il ne reste que des spectateurs : ils prennent la
    # suite. Sinon le minuteur s arretait et ils regardaient une partie figee.
    if all(etat["partis"]) and etat["phase"] != "fin" and asseoir_spectateurs(
            salon, PP_JOUEURS_MAX, pp_ajouter_joueur):
        await envoyer_indices(code_salon)
    await pp_publier(code_salon, [])


def pp_rearmer_si_attendu(etat, index):
    """
    Recalcule le delai seulement si c est CE joueur que la table attend :
    delai court s il vient de partir, normal s il revient. Avant, chaque
    arrivee ou depart de n importe qui remettait a zero le delai du joueur
    attendu : avec un telephone qui se reconnecte souvent, le choix par
    defaut d un absent ne partait jamais et la partie restait figee.
    """
    att = pp_attendu(etat)
    if att is not None and att[0] == index:
        pp_armer(etat)
