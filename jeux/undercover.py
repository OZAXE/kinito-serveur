"""
Undercover en ligne : actions recues, minuteurs et messages.
Les regles sont dans undercover.py, a la racine.
"""
import asyncio
import time

from undercover import (
    UC_JOUEURS_MAX, UC_JOUEURS_MIN, uc_action, uc_ajouter_joueur, uc_arreter as uc_stopper, uc_etat_public,
    uc_expirer, uc_initialiser, uc_mot, uc_objet, uc_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table,
    salons, signaler, verrou,
)


# =============================================================
# UNDERCOVER (deduction sociale, indices a l oral)
# Les regles sont dans undercover.py. Ici : le reseau, le mot secret de
# chacun, et le minuteur qui fait avancer la parole, le vote et les
# revelations. Les points et les paires deja jouees passent d une partie a
# la suivante dans le meme salon.
# =============================================================

async def uc_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "undercover" and etat.get("phase") == "fin"):
        return
    precedent = etat if salon.get("jeu") == "undercover" else salon.get("uc_memoire")
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < UC_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur", "message": "Undercover demande au moins 3 joueurs."})
        return
    if nb > UC_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"Undercover se joue à {UC_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = uc_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        message.get("famille"), message.get("undercover"), message.get("white"),
        points=(precedent or {}).get("points"), deja=(precedent or {}).get("deja"), doses=message.get("doses"))
    salon["jeu"] = "undercover"
    salon["uc_memoire"] = {"points": salon["etat"]["points"], "deja": salon["etat"]["deja"]}
    await diffuser(code_salon, {"type": "uc_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await uc_publier(code_salon, [])


def uc_asseoir(salon, _joueur=None, avant_tour=False):
    """Les retardataires entrent pendant la lecture des mots, ou juste avant un nouveau tour."""
    phase = salon["etat"]["phase"]
    return (phase == "lecture" or (avant_tour and phase == "revelation")) and asseoir_spectateurs(
        salon, UC_JOUEURS_MAX, lambda etat, nom: uc_ajouter_joueur(etat, nom, time.time()))


async def uc_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous et son mot a chacun."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "undercover" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, uc_etat_public(etat, time.time()))
    for joueur in salon["joueurs"]:
        if not joueur.get("parti"):
            mot = uc_mot(etat, joueur["index"])
            if mot is not None:
                await envoyer(joueur, mot)
    uc_programmer(code_salon)
    salon["uc_memoire"] = {"points": etat["points"], "deja": etat["deja"]}
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = [j["nom"] for j in salon["joueurs"]]
        res = etat.get("resultat") or {}
        gagnants = [noms[g] for g in res.get("gagnants", []) if g < len(noms)]
        doses = {noms[b["joueur"]]: b["gorgees"] for b in res.get("gorgees", []) if b["joueur"] < len(noms)}
        await signaler(code_salon, "undercover", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"vainqueur": res.get("vainqueur"), "gorgees": doses})
        await classement.cloturer(code_salon)


async def uc_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, uc_stopper, uc_publier, forcer)


def uc_rangs(etat):
    """Grande Soiree : le camp gagnant devant, a egalite. Mr White qui trouve le mot gagne seul."""
    resultat = etat["resultat"] or {"gagnants": [], "vainqueur": None}
    rangs = {}
    for i, role in enumerate(etat["roles"]):
        gagne = i in resultat["gagnants"]
        devin = gagne and resultat["vainqueur"] == "white"
        rangs[i] = {"cle": (0 if gagne else 1,),
                    "equipe": "Civils" if role == "civil" else "Infiltrés",
                    "detail": "A trouvé le mot" if devin else ("Civil" if role == "civil" else "Infiltré")
                              + (", camp gagnant" if gagne else ", camp perdant"),
                    "gorgees": etat["gorgees"][i],
                    "exploit": "Mr White a trouvé le mot" if devin else
                               "Infiltré jamais démasqué" if gagne and role != "civil" and etat["vivants"][i] else None}
    return rangs


def uc_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("uc_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = uc_prochaine_echeance(etat) if etat and salon.get("jeu") == "undercover" else None
    salon["uc_minuteur"] = None if echeance is None else asyncio.create_task(
        uc_minuteur(code_salon, salon, echeance))


async def uc_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "undercover":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("uc_minuteur") is not moi:
            return
        salon["uc_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        if uc_asseoir(salon, avant_tour=True):
            await envoyer_indices(code_salon)
        version = etat["version"]
        evenements = uc_expirer(etat, time.time())
        if etat["version"] != version:
            await uc_publier(code_salon, evenements)
        else:
            uc_programmer(code_salon)


async def uc_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "undercover" or etat is None:
        return
    version = etat["version"]
    evenements = uc_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await uc_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


async def _encore(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir uc_objet."""
    evenements = uc_objet(salons[code_salon]["etat"], joueur["index"], cible, time.time())
    return await objets.appliquer(code_salon, evenements, uc_publier)


objets.declarer("undercover_encore", "undercover", "Encore un mot",
                "Pendant les indices, un joueur doit en redonner un avant le vote.", _encore, cible=True)
