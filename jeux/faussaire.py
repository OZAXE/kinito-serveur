"""
Le Faussaire en ligne : actions recues, trait en direct, minuteur, arrivees et messages.
Les regles sont dans faussaire.py, a la racine.
"""
import asyncio
import time

from faussaire import (
    FA_JOUEURS_MAX, FA_JOUEURS_MIN, cle_du_trait, fa_action, fa_ajouter_joueur, fa_arreter as fa_stopper, fa_direct,
    fa_etat_public, fa_expirer, fa_initialiser, fa_joueur_parti, fa_joueur_revenu, fa_moi, fa_objet, fa_prochaine_echeance,
)
from jeux import classement, direct, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


async def fa_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "faussaire" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if not FA_JOUEURS_MIN <= nb <= FA_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur", "message": f"Le Faussaire se joue de {FA_JOUEURS_MIN} à {FA_JOUEURS_MAX} joueurs."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    themes = message.get("themes")
    salon["etat"] = fa_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        manches=message.get("manches") if isinstance(message.get("manches"), int) else None,
        themes=themes if isinstance(themes, list) else None,
        deja=(salon.get("fa_memoire") or {}).get("deja"),
        doses=message.get("doses"))
    salon["jeu"] = "faussaire"
    # Les mots dessines ce soir, gardes d une partie a l autre.
    salon["fa_memoire"] = {"deja": salon["etat"]["deja"]}
    await diffuser(code_salon, {"type": "fa_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    # Chacun son role, a lui seul.
    await fa_publier(code_salon, [{"a": i, "msg": fa_moi(salon["etat"], i)} for i in range(nb)])


async def fa_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "faussaire" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, fa_etat_public(etat, time.time()))
    fa_programmer(code_salon)
    if etat["phase"] == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des manches ont deja ete bues).
        await signaler(code_salon, "faussaire", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def fa_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, fa_stopper, fa_publier, forcer)


def fa_rangs(etat):
    """Grande Soiree : les points, puis les fois ou l on s en est sorti en Faussaire, puis les Faussaires demasques."""
    rangs = {}
    for i, points in enumerate(etat["points"]):
        echappes, justes = etat["echappes"][i], etat["justes"][i]
        rangs[i] = {"cle": (-points, -echappes, -justes),
                    "detail": f"{classement.nombre(points, 'point', 'points')}, {classement.nombre(justes, 'Faussaire démasqué', 'Faussaires démasqués')}",
                    "gorgees": etat["gorgees"][i],
                    "exploit": "Faussaire sans une seule voix contre lui" if etat["blanchis"][i] else None,
                    "comptes": {"faussaire": echappes + etat["voles"][i]}}
    return rangs


def fa_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("fa_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = fa_prochaine_echeance(etat) if etat and salon.get("jeu") == "faussaire" else None
    salon["fa_minuteur"] = None if echeance is None else asyncio.create_task(fa_minuteur(code_salon, salon, echeance))


async def fa_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "faussaire":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("fa_minuteur") is not moi:
            return
        salon["fa_minuteur"] = None
        if personne_a_table(salon):
            return
        etat = salon["etat"]
        version = etat["version"]
        evenements = fa_expirer(etat, time.time())
        if etat["version"] != version:
            await fa_publier(code_salon, evenements)
        else:
            fa_programmer(code_salon)


async def fa_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "faussaire" or etat is None:
        return
    if message.get("type") == "fa_direct":
        # Le trait en cours, vu par les autres pendant qu il se fait : ni version, ni nouvel envoi de la partie.
        trait = fa_direct(etat, joueur["index"], message)
        if trait is not None:
            direct.publier(code_salon, "fa_direct", cle_du_trait(etat), joueur["index"], objet={"p": trait})
        return
    version = etat["version"]
    evenements = fa_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await fa_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def fa_asseoir(salon, joueur=None):
    """Le retardataire s assoit tout de suite, et joue au tableau suivant."""
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, FA_JOUEURS_MAX, lambda etat, nom: fa_ajouter_joueur(etat, nom, time.time()))


async def fa_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "fa_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Son role et son vote ne reviennent qu a lui (page rechargee).
    moi = fa_moi(etat, joueur["index"])
    if moi is not None:
        await envoyer(joueur, moi)
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await fa_publier(code_salon, [])
    else:
        await envoyer(joueur, fa_etat_public(etat, time.time()))


def fa_revenu(code_salon, salon, idx):
    if idx < salon["etat"]["nb_joueurs"]:
        fa_joueur_revenu(salon["etat"], idx, time.time())
        fa_programmer(code_salon)


async def fa_parti(code_salon, index):
    salon = salons[code_salon]
    if index < salon["etat"]["nb_joueurs"]:
        fa_joueur_parti(salon["etat"], index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if fa_asseoir(salon):
            await envoyer_indices(code_salon)
        await fa_publier(code_salon, [])


async def _loupe(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir fa_objet."""
    evenements = fa_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, fa_publier)


objets.declarer("faussaire_loupe", "faussaire", "La loupe",
                "Artiste : le nom d'un innocent. Faussaire : la première lettre du mot. Pour toi seul.", _loupe, secret=True)
