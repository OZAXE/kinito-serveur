"""
Pichenette FC en ligne : actions recues, minuteurs et messages.
Les regles sont dans pichenette.py, a la racine.
"""
import asyncio
import time

from pichenette import (
    PF_JOUEURS_MAX, PF_JOUEURS_MIN, choisir_spectateur, pf_action, pf_ajouter_joueur, pf_catalogue,
    pf_etat_public, pf_expirer,
    pf_faire_entrer, pf_initialiser, pf_prochaine_echeance, pf_vue,
)
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler,
    verrou,
)


# =============================================================
# PICHENETTE FC (foot de comptoir a pichenettes, prefixe pf_)
# Les regles et la physique sont dans pichenette.py (chiffres :
# pichenette_config.json). Ici : le reseau, la vue secrete de chaque equipe
# (sa formation, ses visees) envoyee apres chaque coup, et le minuteur qui
# tire au bout du chrono et enchaine les tours.
# =============================================================

async def pf_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "pichenette" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < PF_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Pichenette FC demande au moins {PF_JOUEURS_MIN} joueurs."})
        return
    if nb > PF_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Pichenette FC se joue à {PF_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    # Nombre impair : le dernier arrive regarde, puis chacun son tour. Qui sort d un match
    # sans jouer (tire pour regarder, ou arrive en cours de partie) joue le suivant.
    noms = [j["nom"] for j in salon["joueurs"]]
    regards = salon.setdefault("pf_regards", {})
    exempts = set()
    memoire = salon.setdefault("pf_formations", {})
    if etat is not None:
        for i, e in enumerate(etat["equipe_de"]):
            if e is not None:
                memoire[etat["noms"][i]] = {x: etat["formations"][e][x] for x in ("attaque", "defense")}
        exempts = {etat["noms"][i] for i in etat["spectateurs"]} | {n for n in noms if n not in etat["noms"]}
    salon["etat"] = pf_initialiser(noms, time.time(), buts=message.get("buts"), mode=message.get("mode"),
        spectateur=choisir_spectateur(noms, regards, exempts),
        habitudes={i: memoire[n] for i, n in enumerate(noms) if n in memoire},
        doses=message.get("doses"))
    for i in salon["etat"]["spectateurs"]:
        regards[noms[i]] = regards.get(noms[i], 0) + 1
    salon["jeu"] = "pichenette"
    await diffuser(code_salon, {"type": "pf_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await diffuser(code_salon, pf_catalogue())
    await envoyer_indices(code_salon)
    await pf_publier(code_salon, [])


def pf_asseoir(salon, _joueur=None):
    """Le retardataire attend au bord ; pendant les formations il peut entrer aussitot (sinon au tir suivant)."""
    etat = salon["etat"]
    if etat["phase"] == "fin":
        return False
    absents = sum(etat["partis"])
    assis = asseoir_spectateurs(salon, PF_JOUEURS_MAX - absents, pf_ajouter_joueur)
    if assis and etat["phase"] == "formation":
        pf_faire_entrer(etat, time.time())
    return assis


async def pf_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous et sa vue d equipe a chacun."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "pichenette" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, pf_etat_public(etat, time.time()))
    for joueur in salon["joueurs"]:
        if not joueur.get("parti"):
            vue = pf_vue(etat, joueur["index"])
            if vue is not None:
                await envoyer(joueur, vue)
    pf_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = [j["nom"] for j in salon["joueurs"]]
        final = etat.get("final") or {}
        gagnants = [noms[g] for g in final.get("gagnants", []) if g < len(noms)]
        perdants = [noms[p] for p in final.get("perdants", []) if p < len(noms)]
        # Les gorgees de la fin seulement (celles des buts ont deja ete bues).
        doses = {noms[d["joueur"]]: d["boit"] for d in final.get("derniers", []) if d["joueur"] < len(noms)}
        await signaler(code_salon, "pichenette", "victoire", gagnants=gagnants, perdants=perdants,
                       details={"score": final.get("score"), "gorgees": doses})


def pf_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("pf_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = pf_prochaine_echeance(etat) if etat and salon.get("jeu") == "pichenette" else None
    salon["pf_minuteur"] = None if echeance is None else asyncio.create_task(
        pf_minuteur(code_salon, salon, echeance))


async def pf_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "pichenette":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("pf_minuteur") is not moi:
            return
        salon["pf_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = pf_expirer(etat, time.time())
        if etat["version"] != version:
            await pf_publier(code_salon, evenements)
        else:
            pf_programmer(code_salon)


async def pf_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "pichenette" or etat is None:
        return
    version = etat["version"]
    evenements = pf_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await pf_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
