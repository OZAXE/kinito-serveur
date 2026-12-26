"""
Gribouillophone (telephone) en ligne : actions recues, minuteurs et messages.
Les regles sont dans telephone.py, a la racine.
"""
import asyncio
import time

from telephone import (
    TD_JOUEURS_MAX, TD_JOUEURS_MIN, td_action, td_ajouter_joueur, td_etat_public, td_expirer, td_galerie,
    td_initialiser, td_joueur_parti, td_joueur_revenu, td_prochaine_echeance, td_tache,
)
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, meme_prenom, personne_a_table, salons,
    signaler, verrou,
)


# =============================================================
# TELEPHONE DESSINE (on ecrit, on dessine, on devine)
# Les regles sont dans telephone.py (chiffres : telephone_config.json).
# Ici : le reseau, la tache privee de chacun (la SEULE contribution
# precedente de son album), et le minuteur des etapes et de la revelation.
# Les phrases de la banque deja sorties passent d une partie a la suivante.
# =============================================================

async def td_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "telephone" and etat.get("phase") == "fin"):
        return
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < TD_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Gribouillophone demande au moins {TD_JOUEURS_MIN} joueurs."})
        return
    if nb > TD_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Le Gribouillophone se joue à {TD_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    noms = [j["nom"] for j in salon["joueurs"]]
    par = message.get("_par")
    hote = next((i for i, n in enumerate(noms) if par is not None and meme_prenom(n, par)), 0)
    salon["etat"] = td_initialiser(
        noms, time.time(), hote=hote, vitesse=message.get("vitesse"), source=message.get("source"),
        etapes=message.get("etapes"), mode=message.get("mode"), deja=salon.get("td_deja"), doses=message.get("doses"))
    salon["jeu"] = "telephone"
    salon["td_tache_envoyee"] = None
    salon["td_phase"] = None
    salon["td_deja"] = salon["etat"]["deja"]
    await diffuser(code_salon, {"type": "td_demarree", "joueurs": noms})
    await envoyer_indices(code_salon)
    await td_publier(code_salon, [])


def td_asseoir(salon, _joueur=None):
    """Un retardataire n entre que pendant que chacun ecrit sa phrase ; ensuite il regarde et vote."""
    etat = salon["etat"]
    return etat["phase"] == "etape" and etat["etape"] == 0 and asseoir_spectateurs(
        salon, TD_JOUEURS_MAX - sum(etat["partis"]), lambda e, nom: td_ajouter_joueur(e, nom, time.time()))


async def td_envoyer_evenements(salon, code_salon, evenements):
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


async def td_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous et sa tache a chacun."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "telephone" or not salon.get("etat"):
        return
    etat = salon["etat"]
    phase_avant = salon.get("td_phase")
    await td_envoyer_evenements(salon, code_salon, evenements)
    await diffuser(code_salon, td_etat_public(etat, time.time()))
    # La tache ne change qu avec l etape : inutile de renvoyer un dessin a
    # chaque contribution des autres.
    cle = (etat["phase"], etat["etape"])
    if salon.get("td_tache_envoyee") != cle:
        salon["td_tache_envoyee"] = cle
        for joueur in salon["joueurs"]:
            if not joueur.get("parti"):
                tache = td_tache(etat, joueur["index"], time.time())
                if tache is not None:
                    await envoyer(joueur, tache)
    # Tous les albums, une seule fois, quand toute la revelation est passee.
    if etat["phase"] in ("vote_final", "fin") and phase_avant not in ("vote_final", "fin"):
        galerie = td_galerie(etat)
        if galerie is not None:
            await diffuser(code_salon, galerie)
    salon["td_phase"] = etat["phase"]
    salon["td_deja"] = etat["deja"]
    td_programmer(code_salon)
    if etat["phase"] == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = [j["nom"] for j in salon["joueurs"]]
        auteurs = {etat["albums"][a][k]["auteur"] for a, k in (etat.get("final") or {}).get("meilleurs", [])}
        # « meilleur » et pas « victoire » : personne ne perd, donc pas d animation de defaite.
        await signaler(code_salon, "telephone", "meilleur",
                       gagnants=[noms[i] for i in sorted(auteurs - {None}) if i < len(noms)])


def td_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("td_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = td_prochaine_echeance(etat) if etat and salon.get("jeu") == "telephone" else None
    salon["td_minuteur"] = None if echeance is None else asyncio.create_task(
        td_minuteur(code_salon, salon, echeance))


async def td_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "telephone":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("td_minuteur") is not moi:
            return
        salon["td_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = td_expirer(etat, time.time())
        if etat["version"] != version:
            await td_publier(code_salon, evenements)
        else:
            td_programmer(code_salon)


async def td_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "telephone" or etat is None:
        return
    version = etat["version"]
    evenements = td_action(etat, joueur["index"], message, time.time())
    if etat["version"] != version:
        await td_publier(code_salon, evenements)
    else:
        await td_envoyer_evenements(salon, code_salon, evenements)


def _td_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        td_joueur_revenu(etat, idx, time.time())
        td_programmer(code_salon)


async def _td_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        td_joueur_parti(etat, index, time.time())
        await td_publier(code_salon, [])
