"""
La Tournee en ligne : actions recues, minuteurs et messages.
Les regles sont dans tournee.py, a la racine.
"""
import asyncio
import time

from tournee import (
    TR_JOUEURS_MAX, TR_JOUEURS_MIN, tr_action, tr_ajouter_joueur, tr_etat_public, tr_expirer, tr_initialiser,
    tr_prochaine_echeance,
)
from jeux import direct
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


# =============================================================
# LA TOURNEE (party game plateau + mini-jeux, prefixe tr_)
# Les regles sont dans tournee.py (chiffres : tournee_config.json, mini-jeux :
# tournee_minijeux.json). Ici : le reseau et le minuteur qui enchaine des,
# deplacements, mini-jeu et resultats. Les mini-jeux se jouent sur les
# telephones : le serveur ne recoit que les scores, et de quoi montrer aux
# autres ou chacun en est (« tr_direct », voir direct.py).
# =============================================================

async def tr_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "tournee" and etat.get("phase") == "fin"):
        return
    precedent = etat if salon.get("jeu") == "tournee" else salon.get("tr_memoire")
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < TR_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"La Tournée demande au moins {TR_JOUEURS_MIN} joueurs."})
        return
    if nb > TR_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"La Tournée se joue à {TR_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = tr_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        tours=message.get("tours"),
        deja=precedent,
        plateau=message.get("plateau"),
        doses=message.get("doses"))
    salon["jeu"] = "tournee"
    salon["tr_memoire"] = {"dernier_minijeu": salon["etat"]["dernier_minijeu"], "plateau": salon["etat"]["plateau"],
                           "minijeux_recents": salon["etat"].get("minijeux_recents", [])}
    await diffuser(code_salon, {"type": "tr_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await tr_publier(code_salon, [])


def tr_asseoir(salon, _joueur=None):
    """Les retardataires entrent au moment de lancer les des : tout de suite, ou au tour suivant."""
    return salon["etat"]["phase"] == "des" and asseoir_spectateurs(
        salon, TR_JOUEURS_MAX, lambda etat, nom: tr_ajouter_joueur(etat, nom, time.time()))


async def tr_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "tournee" or not salon.get("etat"):
        return
    etat = salon["etat"]
    if tr_asseoir(salon):
        await envoyer_indices(code_salon)
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, tr_etat_public(etat, time.time()))
    tr_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = [j["nom"] for j in salon["joueurs"]]
        final = etat.get("final") or {}
        gagnants = [noms[g] for g in final.get("gagnants", []) if g < len(noms)]
        # Les gorgees de la fin seulement (celles des manches ont deja ete bues).
        doses = {noms[d["joueur"]]: d["boit"] for d in final.get("derniers", []) if d["joueur"] < len(noms)}
        await signaler(code_salon, "tournee", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"capsules": dict(zip(noms, etat["capsules"])), "pieces": dict(zip(noms, etat["pieces"])),
                                "gorgees": doses})


def tr_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("tr_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = tr_prochaine_echeance(etat) if etat and salon.get("jeu") == "tournee" else None
    salon["tr_minuteur"] = None if echeance is None else asyncio.create_task(
        tr_minuteur(code_salon, salon, echeance))


async def tr_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "tournee":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("tr_minuteur") is not moi:
            return
        salon["tr_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = tr_expirer(etat, time.time())
        if etat["version"] != version:
            await tr_publier(code_salon, evenements)
        else:
            tr_programmer(code_salon)


def tr_cle_direct(etat):
    """La manche que les telephones jouent en ce moment (la graine du jeu), ou None."""
    if etat["phase"] == "minijeu":
        return etat["minijeu"]["graine"]
    if etat["phase"] == "duel":
        return etat["duel"]["jeu"]["graine"]
    return None


def tr_a_fini(etat, i):
    """Rien a montrer (ou plus rien) : score deja envoye, absent, ou pas dans ce duel."""
    if etat["phase"] == "duel":
        return i not in etat["duel"]["joueurs"] or str(i) in etat["scores_duel"]
    return str(i) in etat["scores"]


async def tr_rattraper(salon, joueur):
    """Un telephone revient en plein mini-jeu : ou en sont les autres."""
    cle = tr_cle_direct(salon["etat"])
    if cle is not None:
        await direct.rattraper(salon, joueur, "tr_direct", cle)


async def tr_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "tournee" or etat is None:
        return
    i, cle = joueur["index"], tr_cle_direct(etat)
    if message.get("type") == "tr_direct":
        if cle is not None and i < etat["nb_joueurs"] and not tr_a_fini(etat, i):
            direct.recevoir(code_salon, joueur, message, cle)
        return
    fini = tr_a_fini(etat, i)
    version = etat["version"]
    evenements = tr_action(etat, i, message, time.time())
    if cle is not None and not fini and tr_a_fini(etat, i):
        # Le vrai score, tel que le serveur l a retenu, remplace le dernier etat annonce.
        notes = etat["scores_duel"] if message["type"] == "tr_duel" else etat["scores"]
        direct.publier(code_salon, "tr_direct", cle, i, {"v": notes[str(i)], "f": True})
    if etat["version"] != version:
        await tr_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
