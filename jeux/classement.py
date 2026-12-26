"""
La fin et le classement d un jeu pendant une Grande Soiree.

Le moteur de la Grande Soiree appelle ouvrir() juste apres le lancement, puis
arreter() quand le temps est ecoule : la manche en cours se termine, le jeu
s arrete, et la fonction branchee par brancher_fin() recoit le classement. Sans
ouvrir(), rien de tout cela n existe, et le jeu est celui de tous les jours.

Chaque jeu fournit X_arreter(code, forcer) et X_rangs(etat) : pour chaque joueur
assis, une cle (la plus petite devant, cles egales = ex aequo) et le texte du
podium. Ici : ce qui est commun a tous (absents, spectateurs, places).
"""
import importlib

import suivi
from jeux.table import salons

CUL_SEC = 10        # en gorgees, pour savoir qui a beaucoup bu

# jeu -> (module de jeux/, prefixe de ses fonctions, se joue en equipes)
JEUX_CLASSES = {
    "kinito": ("kinito", "kinito", False),
    "buckshot": ("buckshot", "bt", False),
    "beerbattle": ("beerbattle", "bb", False),
    "menteur": ("menteur", "mt", False),
    "justepinte": ("justepinte", "jp", False),
    "quidenous": ("quidenous", "qn", False),
    "undercover": ("undercover", "uc", True),
    "mime": ("mime", "mm", True),
    "baratin": ("baratin", "ba", False),
    "bombe": ("bombe", "bo", False),
    "encheres": ("encheres", "en", False),
    "petitbac": ("petitbac", "pb", False),
    "pacte": ("pacte", "pa", False),
    "eclair": ("eclair", "ec", False),
    "bourse": ("bourse", "br", False),
    "poste": ("poste", "po", False),
    "casse": ("casse", "ca", False),
    "blackout": ("blackout", "bl", False),
    "patrons": ("patrons", "lp", False),
    "comptoirs": ("comptoirs", "gc", False),
    "faussaire": ("faussaire", "fa", False),
    "curseur": ("curseur", "cu", True),
    "coupdefeu": ("coupdefeu", "cf", False),
}

_fin = None


def brancher_fin(fonction):
    """async fonction(code, resultat), appelee une fois par partie, sous le verrou de la table."""
    global _fin
    _fin = fonction


def nombre(n, un, plusieurs):
    """« 1 manche », « 3 manches », « 2,5 manches » (une manche ratee compte comme une moyenne)."""
    n = round(n, 1)
    texte = str(int(n)) if n == int(n) else str(n).replace(".", ",")
    return f"{texte} {plusieurs if n >= 2 else un}"


def ordinal(n):
    return "1er" if n == 1 else f"{n}e"


def _fonction(jeu, nom):
    # Importe a l appel : les jeux importent ce fichier.
    module, prefixe, _ = JEUX_CLASSES[jeu]
    return getattr(importlib.import_module("jeux." + module), prefixe + "_" + nom)


def _etat_suivi(code_salon):
    """L etat de la partie en cours si elle est suivie et pas encore classee, sinon None."""
    etat = (salons.get(code_salon) or {}).get("etat")
    return etat if etat is not None and suivi.actif(etat) and not etat["suivi"]["cloture"] else None


def ouvrir(code_salon):
    """A appeler juste apres le lancement. Faux si ce jeu ne sait pas classer."""
    salon = salons.get(code_salon)
    if not salon or salon.get("etat") is None or salon.get("jeu") not in JEUX_CLASSES:
        return False
    if not suivi.actif(salon["etat"]):
        salon["etat"]["suivi"] = suivi.creer(salon["etat"]["nb_joueurs"])
    return True


async def arreter(code_salon):
    """Le temps est ecoule : la manche en cours est la derniere. Sous le verrou de la table."""
    etat = _etat_suivi(code_salon)
    if etat is not None and not etat["suivi"]["arret"]:
        etat["suivi"]["arret"] = True
        await _fonction(salons[code_salon]["jeu"], "arreter")(code_salon)


async def forcer(code_salon):
    """Arret immediat, au milieu de la manche. Sous le verrou de la table."""
    etat = _etat_suivi(code_salon)
    if etat is not None:
        etat["suivi"]["arret"] = True
        await _fonction(salons[code_salon]["jeu"], "arreter")(code_salon, forcer=True)


async def appliquer(code_salon, stopper, publier, force):
    """Pour les jeux a moteur pur : stopper(etat, forcer) puis publier s il a change quelque chose."""
    etat = salons[code_salon]["etat"]
    version = etat["version"]
    evenements = stopper(etat, force)
    if etat["version"] != version:
        await publier(code_salon, evenements)


async def cloturer(code_salon):
    """Appele par chaque jeu quand sa partie est finie. Le classement part une seule fois."""
    etat = _etat_suivi(code_salon)
    if etat is None:
        return
    etat["suivi"]["cloture"] = etat["suivi"]["arret"] = True
    if _fin is not None:
        await _fin(code_salon, classer(salons[code_salon]))


def classer(salon):
    """
    Le resultat de la partie. Un joueur absent a la fin et pendant plus de la
    moitie du jeu passe derriere tous les autres : sinon, partir en tete
    suffirait a le rester. Qui revient, ou se coupe un instant, garde sa place.
    """
    etat, jeu = salon["etat"], salon["jeu"]
    rangs = _fonction(jeu, "rangs")(etat)
    lignes, spectateurs = [], []
    for j in salon["joueurs"]:
        i = j["index"]
        ligne = {"index": i, "nom": j["nom"], "place": None, "equipe": None, "statut": "spectateur",
                 "detail": "A regardé la partie", "gorgees": 0, "exploit": None, "comptes": {}}
        if i not in rangs:
            if not j.get("parti"):
                spectateurs.append(ligne)
            continue
        r = rangs[i]
        ligne.update(statut="joue", equipe=r.get("equipe"), detail=r["detail"], gorgees=r["gorgees"],
                     exploit=r["exploit"], comptes=r.get("comptes", {}))
        cle = (0, *r["cle"])
        if j.get("parti") and suivi.deserteur(etat, i):
            ligne.update(statut="parti", detail="Parti en cours de jeu", exploit=None)
            cle = (1,)
        lignes.append((cle, ligne))
    return {"jeu": jeu, "en_equipes": JEUX_CLASSES[jeu][2], "classement": _placer(lignes) + spectateurs}


def _placer(lignes):
    """[(cle, ligne)] -> les lignes dans l ordre, avec leur place : 1, 1, 3."""
    lignes = sorted(lignes, key=lambda x: x[0])
    place, precedente = 0, None
    for k, (cle, ligne) in enumerate(lignes):
        if cle != precedente:
            place, precedente = k + 1, cle
        ligne["place"] = place
    return [ligne for _, ligne in lignes]


def cumuler(resultats):
    """
    Plusieurs parties du meme jeu dans un creneau : on additionne les places, puis
    le plus de victoires departage. Une partie manquee compte comme une derniere place.
    """
    if len(resultats) == 1:
        return resultats[0]
    par_nom = {}
    for r in resultats:
        for ligne in r["classement"]:
            par_nom.setdefault(ligne["nom"], []).append(ligne)
    lignes, spectateurs = [], []
    for toutes in par_nom.values():
        jouees = [x for x in toutes if x["place"] is not None]
        comptes = {}
        for x in toutes:
            for critere, n in x.get("comptes", {}).items():
                comptes[critere] = comptes.get(critere, 0) + n
        ligne = dict(toutes[-1], gorgees=sum(x["gorgees"] for x in toutes), comptes=comptes,
                     exploit=", ".join(dict.fromkeys(x["exploit"] for x in toutes if x["exploit"])) or None)
        if not jouees:
            spectateurs.append(ligne)
            continue
        total = sum(x["place"] for x in jouees)
        nom = ligne["nom"]
        for r in resultats:
            assis = [x["nom"] for x in r["classement"] if x["place"] is not None]
            if nom not in assis:
                total += len(assis) + 1
        gagnees = sum(1 for x in jouees if x["place"] == 1)
        parti = all(x["statut"] == "parti" for x in jouees)
        ligne.update(statut="parti" if parti else "joue",
                     detail="Places : " + ", ".join(ordinal(x["place"]) for x in jouees))
        if resultats[0]["en_equipes"]:
            ligne.update(equipe=None, detail=nombre(gagnees, "victoire", "victoires") + f" en {len(resultats)} parties")
        lignes.append(((parti, total, -gagnees), ligne))
    return {**resultats[0], "classement": _placer(lignes) + spectateurs}
