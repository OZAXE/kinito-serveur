"""
Moteur de regles de La Bombe (mots contre la montre, prefixe bo_).

Meme principe que quidenous.py : moteur PUR, sans reseau ni horloge
implicite (le temps est passe en parametre). Chaque action prend l etat (un
dict serialisable en JSON) et renvoie la liste des messages a envoyer, au
format {"a": index ou None pour tous, "msg": {...}}. Chiffres :
bombe_config.json, mots et syllabes : bombe_mots.py.

Regles :
  - Une partie = N bombes (10, 15 ou 20). La bombe s allume chez un joueur,
    avec une syllabe. Il ecrit un mot qui la contient (accents, pluriels et
    conjugaisons libres, jamais un mot deja dit), et la bombe passe au suivant
    avec une autre syllabe.
  - Elle explose apres une duree que PERSONNE ne connait : explose_a ne sort
    jamais de l etat du serveur. Celui qui la tient boit ; tous les autres
    presents marquent 3 points. Un mot rapporte 1 point, 2 s il est long.
  - Qui vient de recevoir la bombe a toujours quelques secondes (grace).
  - Celui qui a explose rallume la suivante : le premier servi risque le moins.
  - La bombe n est jamais donnee a un absent. Qui s en va avec elle a quelques
    secondes pour revenir, et peut exploser entre-temps : couper son telephone
    ne sauve pas.
  - Fin : classement aux points, le dernier boit 2.
"""
import json
import os
import random

import suivi
from bombe_mots import EXEMPLES, SAISIE_MAX, SYLLABES, existe, lisible, reduire
from doses import lire_doses

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "bombe_config.json"), encoding="utf-8") as _f:
    BO_CONFIG = json.load(_f)

BO_JOUEURS_MIN = BO_CONFIG["joueurs"]["min"]
BO_JOUEURS_MAX = BO_CONFIG["joueurs"]["max"]
_D = BO_CONFIG["delais"]
_G = BO_CONFIG["gorgees"]
_M = BO_CONFIG["meche"]
_P = BO_CONFIG["points"]
DERNIERS_MOTS = 6       # mots montres a la table
SOMMEIL = 3             # echeance depassee de plus que ca : la table dormait


# =============================================================
# OUTILS
# =============================================================
def _tous(msg):
    return {"a": None, "msg": msg}


def _erreur(i, texte):
    return [{"a": i, "msg": {"type": "erreur", "message": texte}}]


def _presents(etat):
    return [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i]]


def _suivant(etat, i):
    """Le prochain joueur present apres i (i lui-meme s il est seul)."""
    n = etat["nb_joueurs"]
    for k in range(1, n + 1):
        j = (i + k) % n
        if not etat["partis"][j]:
            return j
    return i


def _tirer_syllabe(etat):
    """Une syllabe jamais tiree ce soir si possible, de plus en plus corsee au fil des bombes."""
    d = BO_CONFIG["difficulte"]
    f = min(1, (etat["bombe"] - 1) / max(1, etat["nb_bombes"] - 1))
    paquets = list(SYLLABES)
    paquet = random.choices(paquets, [d["debut"][p] * (1 - f) + d["fin"][p] * f for p in paquets])[0]
    neuves = [s for s in SYLLABES[paquet] if s not in etat["deja"]]
    if not neuves:
        etat["deja"] = [s for s in etat["deja"] if s not in SYLLABES[paquet]]
        neuves = list(SYLLABES[paquet])
    etat["syllabe"] = random.choice(neuves)
    etat["deja"].append(etat["syllabe"])


# =============================================================
# CREATION
# =============================================================
def bo_initialiser(noms, maintenant, bombes=None, deja=None, doses=None):
    n = len(noms)
    if isinstance(bombes, bool) or bombes not in BO_CONFIG["bombes"]["choix"]:
        bombes = BO_CONFIG["bombes"]["defaut"]
    return {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "nb_bombes": int(bombes),
        "bombe": 1,
        "phase": "depart",           # depart, meche, explosion, fin
        "joueur": random.randrange(n),
        "passe": 0,                  # change chaque fois que la bombe change de mains
        "syllabe": None,
        "deja": [s for s in (deja or []) if s in EXEMPLES],
        "dits": [],                  # tous les mots de la partie, sans accents
        "derniers": [],              # [{joueur, mot, syllabe, long}] de la bombe en cours
        "points": [0] * n,
        "mots": [0] * n,
        "explosions": [0] * n,
        "gorgees": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "plus_long": None,           # {joueur, mot, lettres}
        "resultat": None,
        "final": None,
        "allumee_a": None,
        "explose_a": None,           # SECRET
        "limite": None,              # SECRET : le rab de la grace s arrete la
        "quitte_a": None,            # celui qui la tient est parti : elle passera
        "echeance": maintenant + _D["depart"],      # depart et explosion seulement
        "message": "La première bombe s'allume…",
    }


# =============================================================
# ETAT PUBLIC
# =============================================================
def bo_etat_public(etat, maintenant):
    """Rien ici ne permet de deviner quand la bombe explose : pas de delai pendant la meche."""
    phase = etat["phase"]
    delai = None
    if phase in ("depart", "explosion"):
        delai = max(0, round(etat["echeance"] - maintenant, 1))
    return {
        "type": "bo_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": phase,
        "bombe": etat["bombe"],
        "nb_bombes": etat["nb_bombes"],
        "joueur": etat["joueur"] if phase != "fin" else None,
        "passe": etat["passe"],
        "syllabe": etat["syllabe"] if phase == "meche" else None,
        "depuis": max(0, round(maintenant - etat["allumee_a"], 1)) if phase == "meche" else None,
        "derniers": etat["derniers"],
        "points": etat["points"],
        "mots": etat["mots"],
        "explosions": etat["explosions"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "plus_long": etat["plus_long"],
        "resultat": etat["resultat"] if phase in ("explosion", "fin") else None,
        "final": etat["final"],
        "delai": delai,
        "message": etat["message"],
    }


# =============================================================
# DEROULEMENT
# =============================================================
def _allumer(etat, maintenant):
    if etat["partis"][etat["joueur"]]:
        etat["joueur"] = _suivant(etat, etat["joueur"])
    etat["phase"] = "meche"
    etat["echeance"] = None
    etat["resultat"] = None
    etat["derniers"] = []
    etat["allumee_a"] = maintenant
    etat["explose_a"] = maintenant + random.triangular(_M["min"], _M["max"], _M["mode"])
    etat["limite"] = etat["explose_a"] + _M["rab"]
    etat["quitte_a"] = maintenant + _D["absent"] if etat["partis"][etat["joueur"]] else None
    etat["passe"] += 1
    _tirer_syllabe(etat)
    etat["message"] = f"{etat['noms'][etat['joueur']]} a la bombe !"


def _donner(etat, vers, maintenant, sans_limite=False):
    grace = maintenant + random.uniform(*_M["grace"])
    etat["explose_a"] = max(etat["explose_a"], grace if sans_limite else min(grace, etat["limite"]))
    etat["joueur"] = vers
    etat["passe"] += 1
    etat["quitte_a"] = maintenant + _D["absent"] if etat["partis"][vers] else None
    _tirer_syllabe(etat)


def _exploser(etat, ev, maintenant):
    j = etat["joueur"]
    etat["explosions"][j] += 1
    # `toutes` : a une petite table on explose souvent, on ne boit alors qu une fois sur 2 ou 3.
    boit = 0 if etat["explosions"][j] % max(1, etat["doses"]["toutes"]) else etat["doses"]["explosion"]
    etat["gorgees"][j] += boit
    survivants = [i for i in _presents(etat) if i != j]
    for i in survivants:
        etat["points"][i] += _P["survivant"]
    suivi.ronde(etat, [i for i, p in enumerate(etat["partis"]) if p])
    etat["resultat"] = {"joueur": j, "syllabe": etat["syllabe"], "boit": boit, "survivants": survivants,
                        "exemples": EXEMPLES[etat["syllabe"]], "duree": round(maintenant - etat["allumee_a"])}
    etat["phase"] = "explosion"
    etat["explose_a"] = etat["limite"] = etat["quitte_a"] = None
    etat["echeance"] = maintenant + _D["explosion"]
    etat["message"] = f"BOUM ! {etat['noms'][j]} explose."
    ev.append(_tous({"type": "bo_explosion", "resultat": etat["resultat"]}))


def _bombe_suivante(etat, ev, maintenant):
    if etat["bombe"] >= etat["nb_bombes"]:
        _terminer(etat, ev)
        return
    etat["bombe"] += 1
    _allumer(etat, maintenant)


def _terminer(etat, ev):
    n, pts = etat["nb_joueurs"], etat["points"]
    cles = [(-pts[j], etat["explosions"][j]) for j in range(n)]
    classement = sorted(range(n), key=lambda j: (cles[j], j))
    gagnants = [j for j in range(n) if cles[j] == min(cles)]
    derniers = [j for j in range(n) if cles[j] == max(cles) and j not in gagnants]
    for j in derniers:
        etat["gorgees"][j] += etat["doses"]["fin_dernier"]
    etat["final"] = {"classement": classement, "gagnants": gagnants,
                     "derniers": [{"joueur": j, "boit": etat["doses"]["fin_dernier"]} for j in derniers]}
    etat["phase"] = "fin"
    etat["echeance"] = etat["explose_a"] = etat["limite"] = etat["quitte_a"] = None
    etat["message"] = ("Meilleur démineur : " if len(gagnants) == 1 else "Meilleurs démineurs : ") \
        + ", ".join(etat["noms"][j] for j in gagnants) + " !"
    ev.append(_tous({"type": "bo_fin", "final": etat["final"]}))


def bo_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : la bombe en cours est la derniere."""
    ev = []
    if etat["phase"] == "fin":
        return ev
    if forcer:
        _terminer(etat, ev)
    else:
        etat["nb_bombes"] = etat["bombe"]
        if etat["phase"] != "explosion":
            etat["message"] = "Temps écoulé : dernière bombe !"
    etat["version"] += 1
    return ev


# =============================================================
# ACTIONS
# =============================================================
def _refus(etat, i, mot, raison):
    """La table voit les rates : c est la moitie du plaisir. L etat ne change pas."""
    return [_tous({"type": "bo_rate", "joueur": i, "mot": mot, "raison": raison, "passe": etat["passe"]})]


def _proposer(etat, ev, i, message, maintenant):
    # Un mot parti juste avant l explosion ou le changement de mains : trop tard, sans un reproche.
    if etat["phase"] != "meche" or etat["joueur"] != i or message.get("passe") != etat["passe"]:
        return []
    if maintenant >= etat["explose_a"]:      # l heure est passee, le minuteur arrive
        ev.extend(bo_expirer(etat, maintenant))
        return ev
    saisie = message.get("mot")
    if not isinstance(saisie, str) or not saisie.strip():
        return []
    montre, syllabe = lisible(saisie), etat["syllabe"]
    mot = reduire(saisie[:SAISIE_MAX])
    if syllabe.lower() not in mot:
        return _refus(etat, i, montre, f"il n'y a pas {syllabe} dedans")
    if len(mot) <= len(syllabe):
        return _refus(etat, i, montre, "trop court")
    if mot in etat["dits"]:
        return _refus(etat, i, montre, "déjà dit")
    if not existe(mot):
        return _refus(etat, i, montre, "pas dans le dictionnaire")
    long = len(mot) >= BO_CONFIG["lettres_mot_long"]
    points = _P["mot_long"] if long else _P["mot"]
    etat["dits"].append(mot)
    etat["points"][i] += points
    etat["mots"][i] += 1
    if etat["plus_long"] is None or len(mot) > etat["plus_long"]["lettres"]:
        etat["plus_long"] = {"joueur": i, "mot": montre, "lettres": len(mot)}
    dit = {"joueur": i, "mot": montre, "syllabe": syllabe, "long": long}
    etat["derniers"] = (etat["derniers"] + [dit])[-DERNIERS_MOTS:]
    _donner(etat, _suivant(etat, i), maintenant)
    etat["message"] = f"{etat['noms'][etat['joueur']]} a la bombe !"
    ev.append(_tous({"type": "bo_mot", **dit, "points": points, "vers": etat["joueur"]}))
    return ev


def bo_objet(etat, i, cible, maintenant):
    """
    Grande Soiree, objet « Patate chaude » : celui qui tient la bombe la donne a qui il
    veut, sans ecrire de mot. Hors de BO_ACTIONS : seul jeux/objets.py l appelle.
    """
    if etat["phase"] != "meche" or etat["joueur"] != i:
        return _erreur(i, "Garde-la pour quand tu tiens la bombe.")
    if type(cible) is not int or not 0 <= cible < etat["nb_joueurs"] or cible == i or etat["partis"][cible]:
        return _erreur(i, "Choisis un autre joueur.")
    _donner(etat, cible, maintenant, sans_limite=True)
    etat["message"] = f"Patate chaude ! {etat['noms'][i]} refile la bombe à {etat['noms'][cible]}."
    etat["version"] += 1
    return [_tous({"type": "bo_patate", "joueur": i, "vers": cible})]


BO_ACTIONS = {"bo_proposer": _proposer}


def bo_action(etat, i, message, maintenant):
    fn = BO_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"]:
        return []
    ev = []
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] += 1
    return res


def bo_frappe(etat, i, texte):
    """Ce que tape celui qui tient la bombe, pour les autres. None si ce n est pas son tour."""
    if etat["phase"] != "meche" or etat["joueur"] != i or not isinstance(texte, str):
        return None
    return {"type": "bo_frappe", "joueur": i, "passe": etat["passe"], "texte": lisible(texte)}


# =============================================================
# MINUTEUR
# =============================================================
def bo_prochaine_echeance(etat):
    if etat["phase"] == "meche":
        return min(t for t in (etat["explose_a"], etat["quitte_a"]) if t is not None)
    return etat["echeance"]


def bo_expirer(etat, maintenant):
    echeance = bo_prochaine_echeance(etat)
    if echeance is None or maintenant < echeance:
        return []
    ev = []
    if etat["phase"] == "meche":
        dormait = maintenant > etat["explose_a"] + SOMMEIL
        if dormait:
            # Plus personne n etait la : la bombe n explose pas au nez du premier qui revient.
            etat["explose_a"] = maintenant + random.uniform(*_M["reprise"])
            etat["limite"] = etat["explose_a"] + _M["rab"]
        if not dormait and maintenant >= etat["explose_a"]:
            _exploser(etat, ev, maintenant)
        elif etat["quitte_a"] is not None:
            absent = etat["joueur"]
            _donner(etat, _suivant(etat, absent), maintenant)
            etat["message"] = f"{etat['noms'][absent]} n'est plus là : la bombe passe à {etat['noms'][etat['joueur']]}."
    elif etat["phase"] == "depart":
        _allumer(etat, maintenant)
    else:
        _bombe_suivante(etat, ev, maintenant)
    etat["version"] += 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def bo_ajouter_joueur(etat, nom):
    """Un retardataire s assoit en bout de table, avec les points du dernier des presents."""
    points = [etat["points"][j] for j in _presents(etat)] or etat["points"]
    etat["points"].append(min(points, default=0))
    for cle in ("mots", "explosions", "gorgees"):
        etat[cle].append(0)
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["version"] += 1
    etat["message"] = nom + " rejoint la partie."


def bo_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    if etat["phase"] == "meche" and etat["joueur"] == index and etat["quitte_a"] is None:
        etat["quitte_a"] = maintenant + _D["absent"]


def bo_joueur_revenu(etat, index, maintenant):
    """Son retour ne rend pas de temps : la meche continue, et un wifi qui saute n y change rien."""
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    if etat["phase"] == "meche" and etat["joueur"] == index:
        etat["quitte_a"] = None
