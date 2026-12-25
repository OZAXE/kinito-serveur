"""
Les Epreuves eclair en ligne : actions recues, minuteur et messages.
Les regles sont dans eclair.py, a la racine.
"""
import asyncio
import time

from eclair import (
    EC_JOUEURS_MAX, EC_JOUEURS_MIN, ec_action, ec_ajouter_joueur, ec_arreter as ec_stopper, ec_etat_public,
    ec_expirer, ec_initialiser, ec_joueur_parti, ec_joueur_revenu, ec_objet, ec_prochaine_echeance, ec_score,
)
from jeux import classement, direct, objets
from jeux.table import (
    asseoir_spectateurs, bt_envoyer_prive, diffuser, envoyer, envoyer_indices, personne_a_table, salons, signaler,
    verrou,
)



def _exploit(etat, remontees):
    """De dernier a premier : a peu de joueurs ca arrive tout seul, il en faut plus pour gagner un objet."""
    if remontees < (3 if etat["nb_joueurs"] <= 4 else 2):
        return None
    return f"{remontees} fois de dernier à premier"


# =============================================================
# LES EPREUVES ECLAIR (mini-jeux de La Tournee, prefixe ec_)
# Les regles sont dans eclair.py (chiffres : eclair_config.json, mini-jeux :
# tournee_minijeux.json). Ici : le reseau et le minuteur qui enchaine epreuve
# et resultats. Comme a La Tournee, les mini-jeux se jouent sur les telephones :
# le serveur ne recoit que les scores, et de quoi montrer aux autres ou chacun
# en est (« ec_direct », voir direct.py).
# =============================================================

async def ec_demarrer(code_salon, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if etat is not None and not (salon.get("jeu") == "eclair" and etat.get("phase") == "fin"):
        return
    precedent = etat if salon.get("jeu") == "eclair" else salon.get("ec_memoire")
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    nb = len(salon["joueurs"])
    if nb < EC_JOUEURS_MIN:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Les Épreuves éclair demandent au moins {EC_JOUEURS_MIN} joueurs."})
        return
    if nb > EC_JOUEURS_MAX:
        await diffuser(code_salon, {"type": "erreur",
                                    "message": f"Les Épreuves éclair se jouent à {EC_JOUEURS_MAX} joueurs maximum."})
        return
    for i, j in enumerate(salon["joueurs"]):
        j["index"] = i
    salon["etat"] = ec_initialiser(
        [j["nom"] for j in salon["joueurs"]], time.time(),
        epreuves=message.get("epreuves"),
        recents=(precedent or {}).get("recents"),
        doses=message.get("doses"))
    salon["jeu"] = "eclair"
    await diffuser(code_salon, {"type": "ec_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer_indices(code_salon)
    await ec_publier(code_salon, [])


def ec_asseoir(salon, _joueur=None):
    """Les retardataires entrent entre deux epreuves, tant qu il en reste une a jouer."""
    etat = salon["etat"]
    if etat["phase"] not in ("presentation", "resultats") or etat["epreuve"] >= etat["nb_epreuves"]:
        return False
    if etat.get("suivi") and etat["suivi"]["arret"]:
        return False
    return asseoir_spectateurs(salon, EC_JOUEURS_MAX, lambda e, nom: ec_ajouter_joueur(e, nom, time.time()))


async def ec_publier(code_salon, evenements):
    """Evenements du moteur, puis l etat a tous."""
    salon = salons.get(code_salon)
    if not salon or salon.get("jeu") != "eclair" or not salon.get("etat"):
        return
    etat = salon["etat"]
    if ec_asseoir(salon):
        await envoyer_indices(code_salon)
    for e in evenements:
        if e["a"] is None:
            await diffuser(code_salon, e["msg"])
        else:
            await bt_envoyer_prive(salon, e["a"], e["msg"])
    await diffuser(code_salon, ec_etat_public(etat, time.time()))
    ec_programmer(code_salon)
    # Les mini-jeux deja vus, pour ne pas les resservir si la table relance plus tard.
    salon["ec_memoire"] = {"recents": etat["recents"]}
    if etat["phase"] == "fin" and not etat.get("fin_signalee"):
        etat["fin_signalee"] = True
        noms = etat["noms"]
        gagnants = [noms[g] for g in etat["final"]["gagnants"]]
        # Les gorgees sont deja bues a chaque epreuve : rien de plus a la fin.
        await signaler(code_salon, "eclair", "victoire", gagnants=gagnants,
                       perdants=[n for n in noms if n not in gagnants] if gagnants else [],
                       details={"points": dict(zip(noms, etat["points"]))})
        await classement.cloturer(code_salon)


async def ec_arreter(code_salon, forcer=False):
    """Grande Soiree, temps ecoule."""
    await classement.appliquer(code_salon, ec_stopper, ec_publier, forcer)


def ec_rangs(etat):
    """Grande Soiree : les points, puis les epreuves gagnees."""
    rangs = {}
    for i in range(etat["nb_joueurs"]):
        gagnees, remontees = etat["victoires"][i], etat["remontees"][i]
        rangs[i] = {"cle": (-etat["points"][i], -gagnees),
                    "detail": classement.nombre(etat["points"][i], "point", "points") + ", "
                    + classement.nombre(gagnees, "épreuve gagnée", "épreuves gagnées"),
                    "gorgees": etat["gorgees"][i],
                    "exploit": _exploit(etat, remontees),
                    "comptes": {"eclair": gagnees}}
    return rangs


def ec_programmer(code_salon):
    salon = salons.get(code_salon)
    if not salon:
        return
    ancien = salon.get("ec_minuteur")
    if ancien is not None and not ancien.done():
        ancien.cancel()
    etat = salon.get("etat")
    echeance = ec_prochaine_echeance(etat) if etat and salon.get("jeu") == "eclair" else None
    salon["ec_minuteur"] = None if echeance is None else asyncio.create_task(
        ec_minuteur(code_salon, salon, echeance))


async def ec_minuteur(code_salon, salon, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if salons.get(code_salon) is not salon or salon.get("jeu") != "eclair":
        return
    moi = asyncio.current_task()
    async with verrou(salon):
        if salon.get("ec_minuteur") is not moi:
            return
        salon["ec_minuteur"] = None
        etat = salon["etat"]
        if personne_a_table(salon):
            return
        version = etat["version"]
        evenements = ec_expirer(etat, time.time())
        if etat["version"] != version:
            await ec_publier(code_salon, evenements)
        else:
            ec_programmer(code_salon)


def _cle_direct(etat):
    """L epreuve que les telephones jouent en ce moment (la graine du mini-jeu), ou None."""
    return etat["minijeu"]["graine"] if etat["phase"] == "epreuve" else None


async def ec_traiter(code_salon, joueur, message):
    salon = salons[code_salon]
    etat = salon.get("etat")
    if salon.get("jeu") != "eclair" or etat is None:
        return
    i, cle = joueur["index"], _cle_direct(etat)
    if message.get("type") == "ec_direct":
        if cle is not None and i < etat["nb_joueurs"] and str(i) not in etat["scores"]:
            direct.recevoir(code_salon, joueur, message, cle)
        return
    fini = str(i) in etat["scores"]
    version = etat["version"]
    evenements = ec_action(etat, i, message, time.time())
    if cle is not None and not fini and str(i) in etat["scores"]:
        # Le vrai score, tel que le serveur l a retenu, remplace le dernier etat annonce.
        direct.publier(code_salon, "ec_direct", cle, i, {"v": etat["scores"][str(i)], "f": True})
    if etat["version"] != version:
        await ec_publier(code_salon, evenements)
    else:
        for e in evenements:
            await bt_envoyer_prive(salon, e["a"], e["msg"])


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS (branches dans le registre JEUX de serveur.py)
# =============================================================
async def ec_instantane(code_salon, joueur, complet, nouveau):
    """
    Tout ce qu il faut a un telephone qui arrive ou revient. Son score de l epreuve
    en cours reste secret : il ne revient qu a lui.
    """
    salon = salons[code_salon]
    etat = salon["etat"]
    if complet:
        await envoyer(joueur, {"type": "ec_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
        await ec_publier(code_salon, [])       # un retour concerne toute la table
    else:
        await envoyer(joueur, ec_etat_public(etat, time.time()))
    note = ec_score(etat, joueur["index"])
    if note is not None:
        await envoyer(joueur, note)
    cle = _cle_direct(etat)
    if cle is not None:
        await direct.rattraper(salon, joueur, "ec_direct", cle)


def ec_revenu(code_salon, salon, idx):
    if idx < salon["etat"]["nb_joueurs"]:
        ec_joueur_revenu(salon["etat"], idx, time.time())
        ec_programmer(code_salon)


async def ec_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        ec_joueur_parti(etat, index, time.time())
        await ec_publier(code_salon, [])


async def _coup_double(code_salon, joueur, cible):
    """Objet de Grande Soiree : voir ec_objet."""
    evenements = ec_objet(salons[code_salon]["etat"], joueur["index"])
    return await objets.appliquer(code_salon, evenements, ec_publier)


objets.declarer("eclair_double", "eclair", "Coup double",
                "Entre deux épreuves : tes points de la prochaine comptent double.", _coup_double)
