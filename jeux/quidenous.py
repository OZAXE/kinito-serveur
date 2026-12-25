"""
Qui de nous ? en ligne : actions recues, minuteurs et messages.
Les regles sont dans quidenous.py, a la racine.
"""
import asyncio
import time

import suivi
from quidenous import (
    QN_CONFIG, QN_JOUEURS_MAX, QN_JOUEURS_MIN, qn_action, qn_arreter as qn_stopper, qn_carte_perso, qn_etat_public, qn_expirer, qn_initialiser,
    qn_objet, qn_prochaine_echeance,
)
from jeux import classement, objets
from jeux.table import (
    bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler, verrou,
)


# =============================================================
# QUI DE NOUS ? (vote social, prefixe qn_)
# Les regles sont dans quidenous.py (chiffres : quidenous_config.json,
# cartes : quidenous_cartes.py). Ici : le reseau et le minuteur qui revele
# les votes et enchaine les manches. Les cartes deja tirees passent d une
# partie a la suivante dans le meme salon.
# =============================================================

async def qn_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "quidenous" and etat.get("phase") == "fin"):
        return
    precedent = etat if salon.get("jeu") == "quidenous" else salon.get("qn_memoire")
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < QN_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Qui de nous ? demande au moins {QN_JOUEURS_MIN} joueurs."})
        return
    if nb > QN_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Qui de nous ? se joue à {QN_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = qn_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        manches=message.get("manches"),
        paquet=message.get("paquet"),
        anonyme=message.get("anonyme") is not False,
        deja=(precedent or {}).get("deja"),
        perso=[t for textes in salon.pop("qn_cartes", {}).values() for t in textes],
        doses=message.get("doses"))
    salon["jeu"] = "quidenous"
    salon["qn_memoire"] = {"deja": salon["etat"]["deja"]}
    await diffuser(code_salon, {"type": "qn_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await qn_publier(code_salon, [])


async def qn_ecrire_cartes(code_salon, joueur, message):
    """
    Les cartes qu un joueur ecrit avant la partie (salle d attente ou ecran de
    fin), gardees dans le salon jusqu au lancement. Leur texte ne revient qu a
    lui ; la table n en connait que le nombre. Sans « cartes », il relit les siennes.
    """
    salon = salons[code_salon]
    gardees = salon.setdefault("qn_cartes", {})
    nom = joueur["nom"]
    if "cartes" in message:
        recues = message["cartes"] if isinstance(message["cartes"], list) else []
        recues = [t for t in recues[:QN_CONFIG["cartes_perso"]["par_joueur"]] if isinstance(t, str) and t.strip()]
        textes = [qn_carte_perso(t) for t in recues]
        if None in textes:
            c = QN_CONFIG["cartes_perso"]
            await envoyer(joueur, {"type": "qn_mes_cartes", "cartes": gardees.get(nom, []), "refus":
                                   f"Une carte fait entre {c['longueur_min']} et {c['longueur_max']} caractères."})
            return
        if textes and (nom in gardees or len(gardees) < 2 * QN_JOUEURS_MAX):
            gardees[nom] = textes
        else:
            gardees.pop(nom, None)
        await diffuser(code_salon, {"type": "qn_nb_cartes", "nb": sum(len(t) for t in gardees.values())})
    await envoyer(joueur, {"type": "qn_mes_cartes", "cartes": gardees.get(nom, []),
                           "nb": sum(len(t) for t in gardees.values())})


async def qn_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "quidenous" or not salon.get("etat"):
        return
    etat = salon["etat"]
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, qn_etat_public(etat, time.time()))
    qn_programmer(code_salon)
    if etat.get("phase") == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = [j["nom"] for j in salon["joueurs"]]
        final = etat.get("final") or {}
        gagnants = [noms[g] for g in final.get("gagnants", []) if g < len(noms)]
        # Les gorgees de la fin seulement (celles des manches ont deja ete bues).
        doses = {noms[d["joueur"]]: d["boit"] for d in final.get("derniers", []) if d["joueur"] < len(noms)}
        await signaler(code_salon, "quidenous", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants],
                       details={"points": dict(zip(noms, etat["points"])), "gorgees": doses,
                                "titre": [noms[t] for t in final.get("titre", []) if t < len(noms)]})
        await classement.cloturer(code_salon)


async def qn_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, qn_stopper, qn_publier, forcer)


def qn_rangs(etat):
    """
    Grande Soiree : les points, puis les paris que les autres ont rates (deviner
    juste quand presque tout le monde se trompe). Jamais les votes : ils sont secrets.
    """
    rangs = {}
    for i, points in enumerate(etat["points"]):
        seul = suivi.lire(etat, "seul", i)
        rangs[i] = {"cle": (-points, -suivi.lire(etat, "rarete", i)),
                    "detail": classement.nombre(points, "bon pari", "bons paris"),
                    "gorgees": etat["gorgees"][i],
                    "exploit": "Seul à avoir deviné" if seul else None, "comptes": {"quidenous": points}}
    return rangs


def qn_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("qn_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = qn_prochaine_echeance(etat) if etat and salon.get("jeu") == "quidenous" else None
    salon["qn_minuteur"] = None if echeance is None else asyncio.create_task(
        qn_minuteur(code_salon, salon, echeance))


async def qn_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "quidenous":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("qn_minuteur") is not moi:
            return
        salon["qn_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = qn_expirer(etat, time.time())
        if etat["version"] != version:
            await qn_publier(code_salon, evenements)
        else:
            qn_programmer(code_salon)


async def qn_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "quidenous" or etat is None:
        return
    version = etat["version"]
    evenements = qn_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await qn_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


async def _secours(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir qn_objet."""
    evenements = qn_objet(salons[code_salon]["etat"], joueur["index"], cible, time.time())
    return await objets.appliquer(code_salon, evenements, qn_publier)


objets.declarer("quidenous_secours", "quidenous", "Roue de secours",
                "Pendant un vote, un second pari sur la même carte : un seul bon suffit.", _secours,
                cible=True, soi=True, secret=True)
