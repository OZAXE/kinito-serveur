"""
Moteur de regles des Encheres (« je peux en citer 8 en 30 secondes », prefixe en_).

Meme principe que quidenous.py : moteur PUR, sans reseau ni horloge implicite
(le temps est passe en parametre). Chaque action prend l etat (un dict
serialisable en JSON) et renvoie la liste des messages a envoyer, au format
{"a": index ou None pour tous, "msg": {...}}. Chiffres : encheres_config.json,
themes : encheres_themes.py.

Un lot (une manche) :
  - « enchere » : le theme s affiche. L ouvreur annonce combien il peut en citer.
    Ensuite tout le monde peut monter, ou mettre au defi celui qui tient
    l enchere. Sans nouvelle annonce a l echeance : adjuge, sans challenger.
    L ouvreur est celui qui n a rien annonce depuis le plus longtemps. S il se
    tait, il ouvre d office a la mise a prix : un joueur qui n encherit jamais
    est donc servi en premier, et ne bloque personne.
  - « pret » : quelques secondes, puis « chrono » : 30 s pour citer a voix
    haute. Le greffier, un joueur neutre, compte sur son telephone (il peut
    corriger). Le chrono s arrete des que le compte y est.
  - « jugement » : les juges (ni celui qui cite, ni son challenger) disent
    « reussi » ou « rate ». La majorite l emporte ; a egalite, ou si personne ne
    vote, le compte du greffier fait foi. C est ce qui regle les desaccords.
  - « resultat » : points et gorgees, puis le lot suivant.
Une coupure de telephone ne sort personne : on joue a voix haute, donc celui
qui cite continue. S il n est toujours pas la au depart du chrono, lot annule.
Rien n est secret, sauf les themes a venir.
"""
import json
import os
import random

import suivi
from doses import lire_doses
from encheres_themes import EN_THEMES

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "encheres_config.json"), encoding="utf-8") as _f:
    EN_CONFIG = json.load(_f)

EN_JOUEURS_MIN = EN_CONFIG["joueurs"]["min"]
EN_JOUEURS_MAX = EN_CONFIG["joueurs"]["max"]
_D = EN_CONFIG["delais"]
_E = EN_CONFIG["enchere"]
_P = EN_CONFIG["points"]


# =============================================================
# OUTILS
# =============================================================
def _tous(msg):
    return {"a": None, "msg": msg}


def _erreur(i, texte):
    return [{"a": i, "msg": {"type": "erreur", "message": texte}}]


def _presents(etat, sauf=()):
    return [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i] and i not in sauf]


def _entier(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _apres(etat, depart, parmi):
    """Le premier de `parmi` en tournant autour de la table apres `depart`."""
    n = etat["nb_joueurs"]
    return min(parmi, key=lambda j: (j - depart - 1) % n)


def _juges(etat):
    """Ceux qui jugent : ni celui qui cite, ni son challenger (sauf s il ne reste que lui)."""
    neutres = _presents(etat, (etat["enchere"]["joueur"], etat["challenger"]))
    return neutres or _presents(etat, (etat["enchere"]["joueur"],))


# =============================================================
# CREATION
# =============================================================
def en_initialiser(noms, maintenant, lots=None, deja=None, doses=None):
    n = len(noms)
    lots = _entier(lots)
    if lots not in EN_CONFIG["lots"]["choix"]:
        lots = EN_CONFIG["lots"]["defaut"]
    # Des themes pas encore vus ce soir, avec de quoi en changer un par lot.
    deja = [d for d in (deja or []) if isinstance(d, str)]
    neufs = [t for t in EN_THEMES if t[1] not in deja]
    if len(neufs) < 2 * lots:
        deja, neufs = [], EN_THEMES
    tirage = [list(t) for t in random.sample(neufs, 2 * lots)]
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "nb_lots": lots,
        "tirage": tirage[:lots],     # les themes a venir : SECRETS
        "reserve": tirage[lots:],
        "deja": deja,
        "lot": 0,
        "phase": "enchere",
        "ouvreur": random.randrange(n),
        "sautes": [],                # ouvreurs partis pendant ce lot
        "theme_change": False,
        "enchere": None,             # {"joueur", "n", "office"} : celui qui tient l enchere
        "muet": None,                # ouvreur reste muet : il boit, que quelqu un monte ou non
        "annonces": 0,               # nombre d annonces de ce lot
        "debut_enchere": None,
        "challenger": None,
        "attendu": False,            # on a deja laisse du temps a celui qui doit citer
        "objectif": None,
        "ristourne": False,          # objet de Grande Soiree
        "greffier": None,
        "compte": 0,
        "votes": {},                 # str(juge) -> bool
        "suivants": [False] * n,
        "points": [0] * n,
        "gorgees": [0] * n,
        "doses": lire_doses(EN_CONFIG["gorgees"], {"doses": doses}),
        "actifs": [0] * n,           # dernier lot ou chacun a annonce ou defie
        "reussis": [0] * n,
        "rates": [0] * n,
        "defi_max": [0] * n,         # plus gros nombre tenu alors qu on etait mis au defi
        "record": None,              # {"joueur", "n", "theme"}
        "resultat": None,
        "final": None,
        "echeance": None,
        "message": "",
    }
    _ouvrir_lot(etat, maintenant)
    return etat


# =============================================================
# ETAT PUBLIC
# =============================================================
def en_etat_public(etat, maintenant):
    phase = etat["phase"]
    en_cours = phase != "fin"
    theme = etat["tirage"][etat["lot"]] if en_cours else None
    return {
        "type": "en_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": phase,
        "lot": min(etat["lot"] + 1, etat["nb_lots"]),
        "nb_lots": etat["nb_lots"],
        "theme": {"mise": theme[0], "texte": theme[1]} if en_cours else None,
        "ouvreur": etat["ouvreur"],
        "peut_changer": phase == "enchere" and etat["enchere"] is None and not etat["theme_change"] and bool(etat["reserve"]),
        "enchere": etat["enchere"],
        "annonces": etat["annonces"],
        "maximum": _E["maximum"],
        "challenger": etat["challenger"],
        "objectif": etat["objectif"],
        "ristourne": etat["ristourne"],
        "greffier": etat["greffier"],
        "compte": etat["compte"],
        "juges": _juges(etat) if phase in ("chrono", "jugement") else [],
        "votes": etat["votes"],
        "suivants": etat["suivants"],
        "points": etat["points"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "bareme": _P,
        "resultat": etat["resultat"],
        "final": etat["final"],
        "delai": None if etat["echeance"] is None else max(0, round(etat["echeance"] - maintenant, 1)),
        "message": etat["message"],
    }


# =============================================================
# DEROULEMENT
# =============================================================
def _choisir_ouvreur(etat):
    """Le plus discret des presents ; entre discrets, on tourne autour de la table."""
    presents = _presents(etat, etat["sautes"])
    if not presents:
        return False
    moins = min(etat["actifs"][j] for j in presents)
    etat["ouvreur"] = _apres(etat, etat["ouvreur"], [j for j in presents if etat["actifs"][j] == moins])
    return True


def _retenir_theme(etat):
    etat["deja"].append(etat["tirage"][etat["lot"]][1])


def _ouvrir_lot(etat, maintenant):
    etat.update(phase="enchere", sautes=[], theme_change=False, enchere=None, muet=None, annonces=0, challenger=None,
                attendu=False, objectif=None, ristourne=False, greffier=None, compte=0, votes={}, resultat=None,
                suivants=[False] * etat["nb_joueurs"], debut_enchere=maintenant,
                echeance=maintenant + _D["ouverture"])
    _choisir_ouvreur(etat)
    _retenir_theme(etat)
    dernier = etat["lot"] + 1 == etat["nb_lots"]
    etat["message"] = ("Dernier lot ! " if dernier and etat["lot"] else "") + f"{etat['noms'][etat['ouvreur']]} ouvre les enchères."


def _poser(etat, ev, i, n, maintenant, office=False):
    etat["enchere"] = {"joueur": i, "n": n, "office": office}
    etat["annonces"] += 1
    etat["actifs"][i] = etat["lot"] + 1
    if etat["annonces"] == 1:
        etat["debut_enchere"] = maintenant
    nerveux = maintenant - etat["debut_enchere"] >= _E["nerveux_apres"]
    etat["echeance"] = maintenant + _D["nerveux" if nerveux else "enchere"]
    etat["message"] = f"{etat['noms'][i]} peut en citer {n}." if not office else \
        f"{etat['noms'][i]} n'a rien dit : {n} d'office."
    ev.append(_tous({"type": "en_annonce", "joueur": i, "n": n, "office": office}))


def _adjuger(etat, ev, maintenant, challenger=None):
    e = etat["enchere"]
    etat["phase"] = "pret"
    etat["challenger"] = challenger
    etat["objectif"] = e["n"]
    etat["echeance"] = maintenant + _D["pret"]
    nom = etat["noms"][e["joueur"]]
    etat["message"] = f"Adjugé ! {nom} doit en citer {e['n']}." if challenger is None else \
        f"{etat['noms'][challenger]} n'y croit pas : à {nom} de prouver !"
    ev.append(_tous({"type": "en_adjuge", "joueur": e["joueur"], "n": e["n"], "challenger": challenger}))


def _lancer_chrono(etat, ev, maintenant):
    crieur = etat["enchere"]["joueur"]
    if not _juges(etat):
        _conclure(etat, ev, maintenant, "annule")
        return
    if etat["partis"][crieur]:
        if etat["attendu"]:
            _conclure(etat, ev, maintenant, "annule")
        else:
            etat["attendu"] = True
            etat["echeance"] = maintenant + _D["attendre_crieur"]
            etat["message"] = f"On attend le téléphone de {etat['noms'][crieur]}."
        return
    etat["phase"] = "chrono"
    etat["greffier"] = _apres(etat, crieur, _juges(etat))
    etat["echeance"] = maintenant + _D["chrono"]
    etat["message"] = f"{etat['noms'][etat['greffier']]} compte."


def _juger(etat, ev, maintenant):
    if not _juges(etat):
        _conclure(etat, ev, maintenant, "annule")
        return
    etat["phase"] = "jugement"
    etat["votes"] = {}
    etat["echeance"] = maintenant + _D["jugement"]
    etat["message"] = "Alors, réussi ou raté ?"


def _depouiller(etat, ev, maintenant):
    votes = list(etat["votes"].values())
    oui, non = votes.count(True), votes.count(False)
    reussi = oui > non if oui != non else etat["compte"] >= etat["objectif"]
    _conclure(etat, ev, maintenant, "reussi" if reussi else "rate")


def _conclure(etat, ev, maintenant, issue):
    n, e, c = etat["nb_joueurs"], etat["enchere"], etat["challenger"]
    crieur = e["joueur"]
    points, boit, d = [0] * n, [0] * n, etat["doses"]
    if issue == "reussi":
        points[crieur] = _P["reussi"]
        etat["reussis"][crieur] += 1
        if c is None:
            for j in _presents(etat, (crieur,)):
                boit[j] += d["adjuge"]
        else:
            points[c] = _P["defi_perdu"]
            boit[c] += d["defi_perdu"]
            for j in _presents(etat, (crieur, c)):
                boit[j] += d["table"]
            etat["defi_max"][crieur] = max(etat["defi_max"][crieur], etat["objectif"])
        if etat["record"] is None or etat["objectif"] > etat["record"]["n"]:
            etat["record"] = {"joueur": crieur, "n": etat["objectif"], "theme": etat["tirage"][etat["lot"]][1]}
    elif issue == "rate":
        points[crieur] = _P["rate"]
        boit[crieur] += d["rate"]
        etat["rates"][crieur] += 1
        if c is not None:
            points[c] = _P["defi_gagne"]
    if etat["muet"] is not None and issue != "annule":
        boit[etat["muet"]] += d["muet"]
    for j in range(n):
        etat["points"][j] += points[j]
        etat["gorgees"][j] += boit[j]
    oui = list(etat["votes"].values()).count(True)
    etat["resultat"] = {"issue": issue, "joueur": crieur, "challenger": c, "n": etat["objectif"], "compte": etat["compte"],
                        "oui": oui, "non": len(etat["votes"]) - oui, "points": points, "boit": boit,
                        "muet": etat["muet"]}
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    nom = etat["noms"][crieur]
    etat["phase"] = "resultat"
    etat["suivants"] = [False] * n
    etat["echeance"] = maintenant + _D["resultat"]
    etat["message"] = {"reussi": f"{nom} l'a fait !", "rate": f"Raté pour {nom} !", "annule": "Lot annulé."}[issue]
    ev.append(_tous({"type": "en_resultat", "resultat": etat["resultat"]}))


def _lot_suivant(etat, ev, maintenant):
    if etat["lot"] + 1 >= etat["nb_lots"]:
        _terminer(etat, ev)
        return
    etat["lot"] += 1
    _ouvrir_lot(etat, maintenant)


def _terminer(etat, ev):
    n, pts = etat["nb_joueurs"], etat["points"]
    classement = sorted(range(n), key=lambda j: (-pts[j], -etat["reussis"][j], etat["rates"][j], j))
    meilleur, pire = max(pts), min(pts)
    gagnants = [j for j in range(n) if pts[j] == meilleur]
    derniers = [j for j in range(n) if pts[j] == pire and pire != meilleur]
    for j in derniers:
        etat["gorgees"][j] += etat["doses"]["fin_dernier"]
    etat["final"] = {
        "classement": classement,
        "gagnants": gagnants,
        "derniers": [{"joueur": j, "boit": etat["doses"]["fin_dernier"]} for j in derniers],
        "record": etat["record"],
    }
    etat["phase"] = "fin"
    etat["echeance"] = None
    etat["message"] = ("Plus grande gueule : " if len(gagnants) == 1 else "Égalité : ") + \
        ", ".join(etat["noms"][j] for j in gagnants) + " !"
    ev.append(_tous({"type": "en_fin", "final": etat["final"]}))


def en_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : le lot en cours est le dernier."""
    if etat["phase"] == "fin":
        return []
    ev = []
    if forcer:
        _terminer(etat, ev)
    else:
        etat["nb_lots"] = etat["lot"] + 1
        if etat["phase"] == "enchere":
            etat["message"] = "Temps écoulé : dernier lot !"
    etat["version"] += 1
    return ev


# =============================================================
# ACTIONS
# =============================================================
def _encherir(etat, ev, i, message, maintenant):
    if etat["phase"] != "enchere":
        return _erreur(i, "Trop tard, c'est adjugé.")
    n, e = _entier(message.get("n")), etat["enchere"]
    if n is None:
        return []
    if e is None:
        if i != etat["ouvreur"]:
            return _erreur(i, f"C'est à {etat['noms'][etat['ouvreur']]} d'ouvrir.")
        mini = etat["tirage"][etat["lot"]][0]
    else:
        if i == e["joueur"]:
            return _erreur(i, "Tu tiens déjà l'enchère.")
        mini = e["n"] + 1
        if n < mini:
            return _erreur(i, f"Trop tard, on est déjà à {e['n']}.")
    if not mini <= n <= min(_E["maximum"], mini - 1 + _E["saut"]):
        return _erreur(i, "Cette annonce ne passe pas.")
    _poser(etat, ev, i, n, maintenant)
    return ev


def _defier(etat, ev, i, message, maintenant):
    e = etat["enchere"]
    if etat["phase"] != "enchere" or e is None:
        return []
    if i == e["joueur"]:
        return _erreur(i, "Tu ne peux pas te défier toi-même.")
    if message.get("n") != e["n"]:       # l enchere a monte pendant l appui : ce n est plus le meme defi
        return _erreur(i, f"Ça vient de monter à {e['n']}.")
    etat["actifs"][i] = etat["lot"] + 1
    _adjuger(etat, ev, maintenant, i)
    return ev


def _changer_theme(etat, ev, i, message, maintenant):
    """L ouvreur ne connait rien au theme : un autre, une fois par lot, avant la premiere annonce."""
    if etat["phase"] != "enchere" or etat["enchere"] is not None or i != etat["ouvreur"]:
        return []
    if etat["theme_change"] or not etat["reserve"]:
        return _erreur(i, "Un seul changement de thème par lot.")
    etat["tirage"][etat["lot"]] = etat["reserve"].pop()
    etat["theme_change"] = True
    _retenir_theme(etat)
    etat["echeance"] = maintenant + _D["ouverture"]
    etat["message"] = f"{etat['noms'][i]} change de thème."
    return ev


def _compter(etat, ev, i, message, maintenant):
    """Le greffier envoie son total, pas un « +1 » : un message perdu ou double ne fausse rien."""
    if etat["phase"] != "chrono" or i != etat["greffier"]:
        return []
    compte = _entier(message.get("compte"))
    if compte is None:
        return []
    compte = max(0, min(compte, etat["objectif"]))
    if compte == etat["compte"]:
        return []
    etat["compte"] = compte
    if compte >= etat["objectif"]:
        _juger(etat, ev, maintenant)
    return ev


def _abandonner(etat, ev, i, message, maintenant):
    if etat["phase"] not in ("pret", "chrono") or i != etat["enchere"]["joueur"]:
        return []
    _conclure(etat, ev, maintenant, "rate")
    return ev


def _voter(etat, ev, i, message, maintenant):
    reussi = message.get("reussi")
    if etat["phase"] != "jugement" or not isinstance(reussi, bool):
        return []
    if i not in _juges(etat):
        return _erreur(i, "Tu es dans l'affaire : ce sont les autres qui jugent.")
    etat["votes"][str(i)] = reussi
    if not _attendus(etat):
        _depouiller(etat, ev, maintenant)
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] != "resultat" or etat["suivants"][i]:
        return []
    etat["suivants"][i] = True
    if not _attendus(etat):
        _lot_suivant(etat, ev, maintenant)
    return ev


EN_ACTIONS = {
    "en_encherir": _encherir,
    "en_defier": _defier,
    "en_changer": _changer_theme,
    "en_compter": _compter,
    "en_abandonner": _abandonner,
    "en_voter": _voter,
    "en_suivant": _suivant,
}


def en_action(etat, i, message, maintenant):
    fn = EN_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"]:
        return []
    ev = []
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] += 1
    return res


def en_objet(etat, i, maintenant):
    """
    Grande Soiree, objet « Ristourne » : deux reponses de moins a citer. Hors de
    EN_ACTIONS : seul jeux/encheres.py l appelle, pour qui a l objet.
    """
    if etat["phase"] not in ("pret", "chrono") or i != etat["enchere"]["joueur"]:
        return _erreur(i, "Garde-la pour quand c'est à toi de citer.")
    if etat["ristourne"]:
        return _erreur(i, "Une seule ristourne par lot.")
    if etat["objectif"] <= 1:
        return _erreur(i, "Il n'y a plus rien à rabattre.")
    etat["ristourne"] = True
    etat["objectif"] = max(1, etat["objectif"] - EN_CONFIG["ristourne"])
    etat["message"] = f"Ristourne pour {etat['noms'][i]} : plus que {etat['objectif']} à citer !"
    ev = [_tous({"type": "en_ristourne", "joueur": i, "objectif": etat["objectif"]})]
    if etat["phase"] == "chrono" and etat["compte"] >= etat["objectif"]:
        etat["compte"] = etat["objectif"]
        _juger(etat, ev, maintenant)
    etat["version"] += 1
    return ev


# =============================================================
# MINUTEUR
# =============================================================
def _attendus(etat):
    """Ceux dont la reponse ferait avancer la phase avant l echeance."""
    if etat["phase"] == "jugement":
        return [j for j in _juges(etat) if str(j) not in etat["votes"]]
    if etat["phase"] == "resultat":
        return [j for j in _presents(etat) if not etat["suivants"][j]]
    return []


def en_prochaine_echeance(etat):
    return etat["echeance"]


def en_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev, phase = [], etat["phase"]
    if phase == "enchere":
        if etat["enchere"] is None:
            etat["muet"] = etat["ouvreur"]
            _poser(etat, ev, etat["ouvreur"], etat["tirage"][etat["lot"]][0], maintenant, office=True)
        else:
            _adjuger(etat, ev, maintenant)
    elif phase == "pret":
        _lancer_chrono(etat, ev, maintenant)
    elif phase == "chrono":
        _juger(etat, ev, maintenant)
    elif phase == "jugement":
        _depouiller(etat, ev, maintenant)
    elif phase == "resultat":
        _lot_suivant(etat, ev, maintenant)
    etat["version"] += 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def en_ajouter_joueur(etat, nom):
    """
    Un retardataire s assoit : il peut encherir tout de suite, avec les points du
    dernier des presents. Il compte comme actif : ce n est pas a lui d ouvrir d abord.
    """
    points = [etat["points"][j] for j in _presents(etat)] or etat["points"]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["suivants"].append(etat["phase"] == "resultat")     # on ne l attend pas pour la suite
    etat["points"].append(min(points, default=0))
    etat["actifs"].append(etat["lot"] + 1)
    for cle in ("gorgees", "reussis", "rates", "defi_max"):
        etat[cle].append(0)
    if etat["resultat"] is not None:
        etat["resultat"]["points"].append(0)
        etat["resultat"]["boit"].append(0)
    etat["version"] += 1


def en_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"] or etat["partis"][index]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    phase = etat["phase"]
    if phase == "enchere" and etat["enchere"] is None and index == etat["ouvreur"]:
        # Chacun ne cede l ouverture qu une fois par lot : un reseau qui saute ne la retarde pas sans fin.
        etat["sautes"].append(index)
        if _choisir_ouvreur(etat):
            etat["echeance"] = maintenant + _D["ouverture"]
            etat["message"] = f"{etat['noms'][etat['ouvreur']]} ouvre les enchères."
    elif phase == "chrono" and index == etat["greffier"] and _juges(etat):
        etat["greffier"] = _apres(etat, index, _juges(etat))
        etat["message"] = f"{etat['noms'][etat['greffier']]} compte maintenant."
    elif phase in ("jugement", "resultat") and not _attendus(etat):
        etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])


def en_joueur_revenu(etat, index):
    """Aucun temps rendu : tout avance deja sans lui, et un va-et-vient ne doit rien retarder."""
    if 0 <= index < etat["nb_joueurs"]:
        etat["partis"][index] = False
        etat["version"] += 1
