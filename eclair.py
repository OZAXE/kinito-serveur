"""
Moteur de regles des Epreuves eclair (prefixe ec_) : les mini-jeux de La
Tournee enchaines, sans plateau, et un classement au total des points.

Meme principe que mime.py : moteur PUR, sans reseau ni horloge implicite (le
temps est passe en parametre). Chaque action prend l etat (un dict serialisable
en JSON) et renvoie la liste des messages a envoyer, au format
{"a": index ou None pour tous, "msg": {...}}. Chiffres : eclair_config.json.
Le catalogue des mini-jeux, la lecture d un score et la formation des equipes
sont ceux de La Tournee (tournee.py) : rien n est recopie ici.

Regles :
  - Phase « presentation » : le temps que chaque telephone charge la page. On
    part quand tout le monde est pret, ou a l echeance.
  - Phase « epreuve » : un mini-jeu tire au hasard, jamais deux fois dans la
    partie. Tout le monde joue en meme temps, avec la meme graine, et envoie
    son score.
  - Phase « resultats » : 10, 8, 6, 5... points selon la place (ex aequo : les
    memes points). Le dernier boit. Toutes les cinq epreuves, le dernier de la
    manche boit aussi.
  - La derniere epreuve compte double.
  - Fin : le plus de points gagne, puis le plus d epreuves gagnees.
  - En equipes : seulement les mini-jeux ou toutes les equipes sont egales
    (barman bavard, tir a la corde), avec un nombre pair de joueurs. Les autres
    ne donneraient pas un classement juste.
"""
import json
import os
import random

import suivi
from doses import lire_doses
from tournee import (
    TR_MINIJEUX, _fin_attente_coupes, _former_groupes, _lire_score, _minijeu, _moyenne,
)

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "eclair_config.json"), encoding="utf-8") as _f:
    EC_CONFIG = json.load(_f)

EC_JOUEURS_MIN = EC_CONFIG["joueurs"]["min"]
EC_JOUEURS_MAX = EC_CONFIG["joueurs"]["max"]
PAR_MANCHE = EC_CONFIG["epreuves"]["par_manche"]
_D = EC_CONFIG["delais"]
_G = EC_CONFIG["gorgees"]
_POINTS = EC_CONFIG["points"]
_SEULS = [m for m in TR_MINIJEUX if not m.get("format")]
_ENSEMBLE = [m for m in TR_MINIJEUX if m["id"] in EC_CONFIG["ensemble"]["jeux"]]
_MEMOIRE = len(_SEULS) // 2       # mini-jeux recents qu on evite, d une partie a l autre


# =============================================================
# OUTILS
# =============================================================
def _prive(i, msg):
    return {"a": i, "msg": msg}


def _erreur(i, texte):
    return [_prive(i, {"type": "erreur", "message": texte})]


def _presents(etat):
    return [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i]]


def _attendus(etat):
    if etat["phase"] == "epreuve":
        return [j for j in _presents(etat) if str(j) not in etat["scores"]]
    if etat["phase"] in ("presentation", "resultats"):
        return [j for j in _presents(etat) if not etat["suivants"][j]]
    return []


def _fin_de_manche(etat):
    return etat["epreuve"] % PAR_MANCHE == 0


def _finale(etat):
    return etat["epreuve"] == etat["nb_epreuves"]


def _gorgees(n):
    return f"{n} gorgée{'s' if n > 1 else ''}"


# =============================================================
# CREATION
# =============================================================
def ec_initialiser(noms, maintenant, epreuves=None, recents=None, doses=None):
    n = len(noms)
    c = EC_CONFIG["epreuves"]
    if isinstance(epreuves, bool) or epreuves not in c["choix"]:
        epreuves = c["defaut"]
    return {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "phase": "presentation",
        "nb_epreuves": int(epreuves),
        "epreuve": 0,               # celle en cours, ou la derniere jouee
        "points": [0] * n,
        "points_manche": [0] * n,
        "victoires": [0] * n,
        "gorgees": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "joues": [],                # mini-jeux de cette partie
        "recents": [r for r in (recents or []) if isinstance(r, str)][-_MEMOIRE:],
        "ensemble_manche": False,   # la manche a deja eu son mini-jeu en equipes
        "minijeu": None,            # meme forme que dans La Tournee
        "scores": {},               # str(joueur) -> score : SECRET jusqu aux resultats
        "gorgees_jeu": {},
        "coupures": {},
        "fin_minijeu": None,
        "resultat": None,
        "doubles": [],              # objet « Coup double » : joueurs dont la prochaine epreuve compte double
        "derniers": [],             # derniers de l epreuve d avant
        "remontees": [0] * n,       # fois ou chacun est passe de dernier a premier
        "suivants": [False] * n,
        "final": None,
        "echeance": maintenant + _D["presentation"],
        "message": f"{int(epreuves)} épreuves, le même défi pour tous. Prêts ?",
    }


def ec_ajouter_joueur(etat, nom, maintenant):
    """
    Un retardataire s assoit entre deux epreuves (voir ec_asseoir), avec les points du
    dernier des presents : ni avantage, ni partie perdue d avance.
    """
    presents = _presents(etat) or range(etat["nb_joueurs"])
    points = min(etat["points"][j] for j in presents)
    manche = min(etat["points_manche"][j] for j in presents)
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["points"].append(points)
    etat["points_manche"].append(manche)
    etat["partis"].append(False)
    etat["suivants"].append(False)
    for cle in ("victoires", "gorgees", "remontees"):
        etat[cle].append(0)
    etat["message"] = f"{nom} rejoint la partie."
    etat["echeance"] = max(etat["echeance"], maintenant + _D["resultats"])
    etat["version"] += 1


# =============================================================
# ETAT PUBLIC
# =============================================================
def ec_etat_public(etat, maintenant):
    delai = None
    if etat["echeance"] is not None:
        delai = max(0, round(etat["echeance"] - maintenant, 1))
    phase = etat["phase"]
    return {
        "type": "ec_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": phase,
        "epreuve": etat["epreuve"],
        "nb_epreuves": etat["nb_epreuves"],
        "par_manche": PAR_MANCHE,
        "finale": EC_CONFIG["finale"],
        "points": etat["points"],
        "points_manche": etat["points_manche"],
        "victoires": etat["victoires"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "minijeu": etat["minijeu"] if phase == "epreuve" else None,
        "a_joue": [str(i) in etat["scores"] for i in range(etat["nb_joueurs"])],
        "resultat": etat["resultat"] if phase in ("resultats", "fin") else None,
        "doubles": etat["doubles"],
        "suivants": etat["suivants"],
        "derniere": suivi.arret_demande(etat),
        "final": etat["final"],
        "delai": delai,
        "message": etat["message"],
    }


def ec_score(etat, i):
    """Le score deja envoye par le joueur i (pour une page rechargee)."""
    if etat["phase"] != "epreuve" or str(i) not in etat["scores"]:
        return None
    return {"type": "ec_score_recu", "index": i, "score": etat["scores"][str(i)]}


# =============================================================
# DEROULEMENT
# =============================================================
def _tirer(etat, rng):
    """Le mini-jeu suivant : jamais deux fois dans la partie, et si possible pas un de la partie d avant."""
    n = len(_presents(etat))
    if (n >= 4 and n % 2 == 0 and not etat["ensemble_manche"] and not _finale(etat)
            and rng.random() < EC_CONFIG["ensemble"]["proba"]):
        neufs = [m for m in _ENSEMBLE if m["id"] not in etat["joues"]]
        if neufs:
            etat["ensemble_manche"] = True
            return rng.choice(neufs)
    neufs = [m for m in _SEULS if m["id"] not in etat["joues"]]
    return rng.choice([m for m in neufs if m["id"] not in etat["recents"]] or neufs)


def _lancer_epreuve(etat, maintenant, rng=random):
    if etat["epreuve"] % PAR_MANCHE == 0:
        etat["points_manche"] = [0] * etat["nb_joueurs"]
        etat["ensemble_manche"] = False
    etat["epreuve"] += 1
    m = _tirer(etat, rng)
    etat["joues"].append(m["id"])
    etat["recents"] = (etat["recents"] + [m["id"]])[-_MEMOIRE:]
    equipes = _former_groupes(etat, m, rng)[0] if m.get("format") else None
    etat["minijeu"] = {"id": m["id"], "nom": m["nom"], "regle": m["regle"], "duree": m["duree"], "sens": m["sens"],
                       "consignes": _D["consignes"], "marge": _D["marge"], "graine": rng.randrange(1, 2 ** 31),
                       "equipes": equipes, "format": m.get("format"), "gorgees_max": m.get("gorgees_max", 0),
                       "finale": _finale(etat)}
    etat["scores"], etat["gorgees_jeu"], etat["coupures"] = {}, {}, {}
    etat["phase"] = "epreuve"
    etat["echeance"] = etat["fin_minijeu"] = maintenant + _D["consignes"] + m["duree"] + _D["marge"]
    etat["message"] = ("Finale : " if _finale(etat) else f"Épreuve {etat['epreuve']} : ") + m["nom"] + " !"


def _groupes(etat, joueurs):
    """
    Les places de l epreuve, meilleur d abord : [{"joueurs", "score", "equipe", "a_joue"}].
    Seul, ou par equipe (la moyenne de ceux qui ont joue). Sans score : tous derniers, ensemble.
    """
    mj = etat["minijeu"]
    signe = -1 if mj["sens"] == "grand" else 1
    if mj["equipes"]:
        lots = [{"joueurs": [j for j in eq if j in joueurs], "score": _moyenne(etat, eq), "equipe": k}
                for k, eq in enumerate(mj["equipes"])]
    else:
        lots = [{"joueurs": [j], "score": etat["scores"].get(str(j)), "equipe": None} for j in joueurs]
    lots = [x for x in lots if x["joueurs"]]
    return sorted(lots, key=lambda x: (x["score"] is None, 0 if x["score"] is None else signe * x["score"]))


def _noter_places(etat, lots):
    """Une ligne par joueur : son rang et ses points de base."""
    lignes, place = [], 0
    while lots:
        egaux = [x for x in lots if x["score"] == lots[0]["score"]]
        lots = lots[len(egaux):]
        nb = sum(len(x["joueurs"]) for x in egaux)
        if egaux[0]["equipe"] is None:
            points = _POINTS[min(place, len(_POINTS) - 1)]      # un parti qui a marque compte en plus des assis
        else:
            points = int(sum(_POINTS[place:place + nb]) / nb + 0.5)
        for x in egaux:
            for j in x["joueurs"]:
                score = etat["scores"].get(str(j))
                lignes.append({"joueur": j, "score": score, "rang": place + 1, "equipe": x["equipe"],
                               "points": 0 if score is None else points, "double": False, "boit": 0, "boit_manche": 0})
        place += nb
    return lignes


def _classer_epreuve(etat, maintenant):
    joueurs = [j for j in range(etat["nb_joueurs"]) if str(j) in etat["scores"] or not etat["partis"][j]]
    mj, doses = etat["minijeu"], etat["doses"]
    lots = _groupes(etat, joueurs)
    lignes = _noter_places(etat, lots)
    pire = max((l["rang"] for l in lignes), default=1)
    gagnants = [l["joueur"] for l in lignes if l["rang"] == 1 and l["score"] is not None]
    derniers = [l["joueur"] for l in lignes if l["rang"] == pire and pire > 1]
    for l in lignes:
        j = l["joueur"]
        if mj["finale"]:
            l["points"] *= EC_CONFIG["finale"]
        elif j in etat["doubles"]:
            l["double"] = True
            l["points"] *= 2
        if j in derniers:
            l["boit"] = doses["dernier"]
        l["boit_jeu"] = etat["gorgees_jeu"].get(str(j), 0)
        etat["points"][j] += l["points"]
        etat["points_manche"][j] += l["points"]
        if j in gagnants:
            etat["victoires"][j] += 1
            if j in etat["derniers"]:
                etat["remontees"][j] += 1
    etat["doubles"], etat["derniers"] = [], derniers
    manche = _bilan_manche(etat, joueurs, lignes) if _fin_de_manche(etat) else None
    for l in lignes:
        etat["gorgees"][l["joueur"]] += l["boit"] + l["boit_manche"] + l["boit_jeu"]
    etat["resultat"] = {"epreuve": etat["epreuve"], "minijeu": mj["id"], "nom": mj["nom"], "sens": mj["sens"],
                        "format": mj["format"], "equipes": mj["equipes"], "finale": mj["finale"], "lignes": lignes,
                        "moyennes": [_moyenne(etat, eq) for eq in mj["equipes"]] if mj["equipes"] else None,
                        "gagnants": gagnants, "manche": manche}
    suivi.ronde(etat, [i for i, p in enumerate(etat["partis"]) if p and str(i) not in etat["scores"]])
    etat["phase"] = "resultats"
    etat["suivants"] = [False] * etat["nb_joueurs"]
    noms = [etat["noms"][j] for j in gagnants]
    etat["message"] = (f"{', '.join(noms)} {'gagnent' if len(noms) > 1 else 'gagne'} {mj['nom']} !" if noms
                       else "Personne n'a joué !")
    etat["echeance"] = maintenant + (_D["manche" if manche else "resultats"] if _presents(etat) else _D["absent"])


def _bilan_manche(etat, joueurs, lignes):
    """Toutes les cinq epreuves : le dernier de la manche boit (pas les points d avant, pour rester dans la course)."""
    notes = {j: etat["points_manche"][j] for j in joueurs}
    if not notes:
        return None
    haut, bas = max(notes.values()), min(notes.values())
    derniers = [j for j, p in notes.items() if p == bas and bas != haut]
    for l in lignes:
        if l["joueur"] in derniers:
            l["boit_manche"] = etat["doses"]["manche"]
    return {"numero": etat["epreuve"] // PAR_MANCHE, "points": list(etat["points_manche"]),
            "gagnants": [j for j, p in notes.items() if p == haut], "derniers": derniers,
            "boit": etat["doses"]["manche"] if derniers else 0}


def _suite(etat, maintenant):
    """Tout le monde a vu les resultats : l epreuve suivante, ou la fin."""
    if etat["epreuve"] >= etat["nb_epreuves"] or (suivi.arret_demande(etat) and etat["epreuve"] > 0):
        _terminer(etat)
    else:
        _lancer_epreuve(etat, maintenant)


def _cle_finale(etat, j):
    return -etat["points"][j], -etat["victoires"][j]


def _terminer(etat):
    classement = sorted(range(etat["nb_joueurs"]), key=lambda j: (*_cle_finale(etat, j), j))
    meilleur = _cle_finale(etat, classement[0])
    etat["final"] = {"classement": classement,
                     "gagnants": [j for j in classement if _cle_finale(etat, j) == meilleur] if etat["points"][classement[0]] else []}
    etat["phase"] = "fin"
    etat["echeance"] = None
    noms = [etat["noms"][j] for j in etat["final"]["gagnants"]]
    etat["message"] = f"Victoire de {' et '.join(noms)} !" if noms else "Partie terminée."


def ec_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : l epreuve en cours est la derniere, et on garde le temps d en voir le resultat."""
    if etat["phase"] == "fin":
        return []
    if forcer or etat["phase"] == "presentation":
        _terminer(etat)
    else:
        etat["message"] = "Temps écoulé : c'était la dernière épreuve !" if etat["phase"] == "resultats" \
            else "Temps écoulé : dernière épreuve !"
    etat["version"] += 1
    return []


# =============================================================
# ACTIONS
# =============================================================
def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] not in ("presentation", "resultats") or etat["suivants"][i]:
        return []
    etat["suivants"][i] = True
    if not _attendus(etat):
        _suite(etat, maintenant)
    return ev


def _envoyer_score(etat, ev, i, message, maintenant):
    if etat["phase"] != "epreuve":
        return _erreur(i, "L'épreuve est terminée.")
    if str(i) in etat["scores"]:
        return []
    # Un score parti pendant une coupure peut arriver une epreuve trop tard.
    if message.get("graine") is not None and message["graine"] != etat["minijeu"]["graine"]:
        return []
    m = _minijeu(etat["minijeu"]["id"])
    v = _lire_score(message, m["max"])
    if v is None:
        return _erreur(i, "Score invalide.")
    etat["scores"][str(i)] = v
    g = message.get("gorgees")
    if isinstance(g, int) and not isinstance(g, bool) and g > 0:
        etat["gorgees_jeu"][str(i)] = min(g, m.get("gorgees_max", 0))
    ev.append(_prive(i, ec_score(etat, i)))
    if not _attendus(etat):
        fin = _fin_attente_coupes(etat)
        if fin > maintenant:
            etat["echeance"] = fin
        else:
            _classer_epreuve(etat, maintenant)
    return ev


EC_ACTIONS = {"ec_suivant": _suivant, "ec_score": _envoyer_score}


def ec_action(etat, i, message, maintenant):
    fn = EC_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"] or etat["partis"][i]:
        return []
    ev = []
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] += 1
    return res


def ec_objet(etat, i):
    """
    Grande Soiree, objet « Coup double » : ses points de la prochaine epreuve comptent
    double. Hors de EC_ACTIONS : seul jeux/objets.py l appelle, pour qui a l objet.
    """
    if etat["phase"] not in ("presentation", "resultats"):
        return _erreur(i, "Joue-le entre deux épreuves.")
    if suivi.arret_demande(etat) or etat["epreuve"] >= etat["nb_epreuves"]:
        return _erreur(i, "Il n'y a plus d'épreuve à jouer.")
    if etat["epreuve"] == etat["nb_epreuves"] - 1:
        return _erreur(i, "La finale compte déjà double pour tout le monde.")
    if i in etat["doubles"]:
        return _erreur(i, "Ta prochaine épreuve compte déjà double.")
    etat["doubles"].append(i)
    etat["message"] = f"{etat['noms'][i]} joue un coup double sur la prochaine épreuve !"
    etat["version"] += 1
    return [{"a": None, "msg": {"type": "ec_double", "joueur": i}}]


# =============================================================
# MINUTEUR, DEPARTS ET RETOURS
# =============================================================
def ec_prochaine_echeance(etat):
    return etat["echeance"]


def ec_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    if etat["phase"] == "epreuve":
        _classer_epreuve(etat, maintenant)
    else:
        _suite(etat, maintenant)
    etat["version"] += 1
    return []


def ec_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    if etat["phase"] == "fin":
        return
    if etat["phase"] == "epreuve":
        etat["coupures"][str(index)] = maintenant
    if not _attendus(etat):
        # Souvent une simple coupure : son score a encore le temps d arriver.
        attente = _fin_attente_coupes(etat) if etat["phase"] == "epreuve" else 0
        etat["echeance"] = min(etat["echeance"], max(maintenant + _D["absent"], attente))


def ec_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    if etat["phase"] == "epreuve":
        etat["coupures"].pop(str(index), None)
        if str(index) not in etat["scores"]:
            etat["echeance"] = etat["fin_minijeu"]      # il est revenu : il a tout son temps pour finir
