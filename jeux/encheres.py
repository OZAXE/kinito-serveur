"""
Les Encheres en ligne : actions recues, minuteurs, places a table et messages.
Les regles sont dans encheres.py, a la racine.
"""
import asyncio
import time

from encheres import (
    EN_CONFIG, EN_JOUEURS_MAX, EN_JOUEURS_MIN, en_action, en_ajouter_joueur, en_arreter as en_stopper, en_etat_public,
    en_expirer, en_initialiser, en_joueur_parti, en_joueur_revenu, en_objet, en_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


# =============================================================
# LES ENCHERES (annoncer, monter, defier, prefixe en_)
# Les regles sont dans encheres.py (chiffres : encheres_config.json,
# themes : encheres_themes.py). Les themes deja vus passent d une partie a la
# suivante dans le meme salon.
# =============================================================

async def en_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "encheres" and etat.get("phase") == "fin"):
        return
    precedent = etat if salon.get("jeu") == "encheres" else salon.get("en_memoire")
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < EN_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Il faut au moins {EN_JOUEURS_MIN} joueurs pour Les Enchères."})
        return
    if nb > EN_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Les Enchères se jouent à {EN_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = en_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        lots=message.get("lots"),
        deja=(precedent or {}).get("deja"),
        doses=message.get("doses"))
    salon["jeu"] = "encheres"
    salon["en_memoire"] = {"deja": salon["etat"]["deja"]}
    await diffuser(code_salon, {"type": "en_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await en_publier(code_salon, [])


async def en_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "encheres" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, en_etat_public(etat, time.time()))
    en_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms, final = etat["noms"], etat["final"]
        gagnants = [noms[g] for g in final["gagnants"]]
        # Les gorgees de la fin seulement (celles des lots ont deja ete bues).
        await signaler(code_salon, "encheres", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])),
                                "gorgees": {noms[d["joueur"]]: d["boit"] for d in final["derniers"]}})
        await classement.cloturer(code_salon)


async def en_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, en_stopper, en_publier, forcer)


def en_rangs(etat):
    """Grande Soiree : les points, puis les encheres reussies, puis le moins de rates."""
    rangs = {}
    for i, points in enumerate(etat["points"]):
        reussis, defi = etat["reussis"][i], etat["defi_max"][i]
        signe = "-" if points < 0 else ""
        rangs[i] = {"cle": (-points, -reussis, etat["rates"][i]),
                    "detail": f"{signe}{classement.nombre(abs(points), 'point', 'points')}, "
                              + classement.nombre(reussis, "enchère réussie", "enchères réussies"),
                    "gorgees": etat["gorgees"][i],
                    "exploit": f"Mis au défi, {defi} réponses en 30 secondes" if defi >= EN_CONFIG["exploit_defi"] else None,
                    "comptes": {"encheres": reussis}}
    return rangs


# =============================================================
# PLACES A TABLE ET INSTANTANE (voir le registre JEUX de serveur.py)
# =============================================================
def en_asseoir(salon, joueur=None):
    """Des lots separes : un retardataire encherit des le lot en cours."""
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(salon, EN_JOUEURS_MAX, en_ajouter_joueur)


async def en_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    if complet:
        await envoyer(joueur, {"type": "en_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await en_publier(code_salon, [])
    else:
        await envoyer(joueur, en_etat_public(salon["etat"], time.time()))


def en_revenu(code_salon, salon, index):
    if index < salon["etat"]["nb_joueurs"]:
        en_joueur_revenu(salon["etat"], index)
        en_programmer(code_salon)


async def en_parti(code_salon, index):
    salon = salons[code_salon]
    if index < salon["etat"]["nb_joueurs"]:
        en_joueur_parti(salon["etat"], index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if en_asseoir(salon):
            await envoyer_indices(code_salon)
        await en_publier(code_salon, [])


def en_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("en_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = en_prochaine_echeance(etat) if etat and salon.get("jeu") == "encheres" else None
    salon["en_minuteur"] = None if echeance is None else asyncio.create_task(
        en_minuteur(code_salon, salon, echeance))


async def en_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "encheres":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("en_minuteur") is not moi:
            return
        salon["en_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = en_expirer(etat, time.time())
        if etat["version"] != version:
            await en_publier(code_salon, evenements)
        else:
            en_programmer(code_salon)


async def en_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "encheres" or etat is None:
        return
    version = etat["version"]
    evenements = en_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await en_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


async def _ristourne(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir en_objet."""
    evenements = en_objet(salons[code_salon]["etat"], joueur["index"], time.time())
    return await objets.appliquer(code_salon, evenements, en_publier)


objets.declarer("encheres_ristourne", "encheres", "Ristourne",
                "Quand c'est à toi de citer, deux réponses de moins à trouver.", _ristourne)
