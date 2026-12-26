"""
Moteur de regles du Faussaire (un tableau a plusieurs, un trait chacun, prefixe fa_).

Meme principe que baratin.py : moteur PUR, sans reseau ni horloge implicite.
Chaque action prend l etat (un dict JSON) et renvoie les messages a envoyer,
{"a": index ou None pour tous, "msg": {...}}. Chiffres : faussaire_config.json,
mots : faussaire_mots.py.

Regles :
  - Une manche = un tableau. Tous connaissent le theme ; les artistes connaissent
    aussi le mot, le Faussaire non (il sait qu il est le Faussaire).
  - « annonce » : chacun decouvre son role sur son telephone.
  - « dessin » : a tour de role, UN trait chacun, sans lever le doigt, sur le meme
    tableau. Deux ou trois tours selon le nombre de joueurs.
  - « vote » : on debat a voix haute, chacun designe en secret (scrutin.py). Le
    Faussaire vote aussi. Il est pris s il a le plus de voix, seul en tete.
  - « devine » : pris, il choisit le mot parmi huit du meme theme. S il le
    trouve, il a vole le tableau.
  - « revelation » : le mot, les votes, les points, les gorgees. Un Faussaire que
    personne n a coince distribue des gorgees.
  - Fin : le dernier au classement boit.

Les artistes ont donc interet a rester vagues (un dessin trop clair donne le mot
au Faussaire) mais pas trop (la table les prendrait pour lui).

Secret jusqu a la revelation : le mot, le Faussaire (jusqu a la fin du vote),
les votes. L etat public ne dit que le theme, l ordre et les traits.
"""
import json
import math
import os
import random
import re

import scrutin
import suivi
from distribution import dire_distribution, lire_distribution
from doses import lire_doses
from faussaire_mots import FA_MOTS, FA_THEMES

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "faussaire_config.json"), encoding="utf-8") as _f:
    FA_CONFIG = json.load(_f)

FA_JOUEURS_MIN = FA_CONFIG["joueurs"]["min"]
FA_JOUEURS_MAX = FA_CONFIG["joueurs"]["max"]
_D = FA_CONFIG["delais"]
_P = FA_CONFIG["points"]
_T = FA_CONFIG["dessin"]

_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
_VAL = {c: i for i, c in enumerate(_B64)}
_RE_POINTS = re.compile(r"[A-Za-z0-9_-]+")


# =============================================================
# OUTILS
# =============================================================
def _tous(msg):
    return {"a": None, "msg": msg}


def _prive(i, msg):
    return {"a": i, "msg": msg}


def _erreur(i, texte):
    return [_prive(i, {"type": "erreur", "message": texte})]


def _presents(etat):
    return [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i]]


def _joueurs(etat):
    """Ceux qui jouent ce tableau et sont la."""
    return [i for i in etat["ordre"] if not etat["partis"][i]]


def encoder(points):
    """[(x, y), ...] -> 'AbCd...' : deux caracteres par coordonnee, comme au Gribouillophone."""
    return "".join(_B64[v >> 6] + _B64[v & 63] for point in points for v in point)


def decoder(p):
    vals = [_VAL[p[k]] * 64 + _VAL[p[k + 1]] for k in range(0, len(p), 2)]
    return list(zip(vals[0::2], vals[1::2]))


def lire_trait(p):
    """
    Un trait recu d un telephone : (points encodes, longueur), ou None s il ne
    tient pas debout. Plus long que l encre permise, il est coupe.
    """
    if not isinstance(p, str) or not p or len(p) % 4 or len(p) > 4 * _T["points_max"] or not _RE_POINTS.fullmatch(p):
        return None
    points = decoder(p)
    if any(x > _T["largeur"] or y > _T["hauteur"] for x, y in points):
        return None
    longueur = 0.0
    for k in range(1, len(points)):
        pas = math.dist(points[k - 1], points[k])
        if longueur + pas > _T["encre"]:
            return encoder(points[:k]), longueur
        longueur += pas
    return p, longueur


def nb_tours(n):
    """Traits par joueur : moins on est, plus on en fait."""
    tailles = sorted(int(k) for k in FA_CONFIG["tours"] if k.isdigit())
    return FA_CONFIG["tours"][str(max([t for t in tailles if t <= n], default=tailles[0]))]


# =============================================================
# CREATION
# =============================================================
def _cle(theme, mot):
    return theme + "/" + mot


def _tirer(themes, manches, deja):
    """Des mots pas encore dessines ce soir, en changeant de theme autant que possible."""
    piles = {t: [m for m in FA_MOTS[t] if _cle(t, m) not in deja] for t in themes}
    if sum(map(len, piles.values())) < manches:
        deja = [d for d in deja if d.split("/")[0] not in themes]
        piles = {t: list(FA_MOTS[t]) for t in themes}
    tirage, file = [], []
    while len(tirage) < manches:
        if not file:
            file = random.sample(themes, len(themes))
        t = file.pop()
        if piles[t]:
            tirage.append([t, piles[t].pop(random.randrange(len(piles[t])))])
    return tirage, deja + [_cle(t, m) for t, m in tirage]


def fa_initialiser(noms, maintenant, manches=None, themes=None, deja=None, doses=None):
    n = len(noms)
    if isinstance(manches, bool) or manches not in FA_CONFIG["manches"]["choix"]:
        manches = FA_CONFIG["manches"]["defaut"]
    themes = [t for t in FA_THEMES if t in [x for x in (themes or []) if isinstance(x, str)]] or list(FA_THEMES)
    tirage, deja = _tirer(themes, manches, [d for d in (deja or []) if isinstance(d, str)])
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "themes": themes,
        "nb_manches": manches,
        "tirage": tirage,            # SECRET
        "deja": deja,
        "chef_d_oeuvre": None,       # le tableau garde pour l album de la soiree
        "manche": 0,
        "phase": "annonce",
        "points": [0] * n,
        "gorgees": [0] * n,
        "fois": [0] * n,             # tableaux joues en Faussaire : SECRET tant que le tableau n est pas fini
        "echappes": [0] * n,         # Faussaire jamais trouve
        "voles": [0] * n,            # Faussaire pris, mais qui a trouve le mot
        "justes": [0] * n,           # Faussaires demasques par son vote
        "blanchis": [0] * n,         # echappe sans une seule voix contre lui
        "absents": [],               # deja absents au debut du tableau d avant
        "oublies": [],
        "scrutin": None,
        "suivants": [False] * n,
        "doses": lire_doses(FA_CONFIG["gorgees"], {"doses": doses}),
        "final": None,
        "echeance": None,
        "message": "",
    }
    _ouvrir_manche(etat, maintenant)
    return etat


def _ouvrir_manche(etat, maintenant):
    n = etat["nb_joueurs"]
    # Un telephone en veille garde sa place ; absent deux tableaux de suite, on ne l attend plus.
    partis = [i for i in range(n) if etat["partis"][i]]
    ordre = [i for i in range(n) if i not in partis or i not in etat["absents"]]
    etat["absents"] = partis
    random.shuffle(ordre)
    # Le hasard evite de redonner le role au meme, sans jamais l interdire : on ne peut pas deduire.
    candidats = [i for i in ordre if i not in partis] or ordre
    faussaire = random.choices(candidats, [3.0 ** -etat["fois"][i] for i in candidats])[0]
    # Ouvrir le tableau sans connaitre le mot est tres dur : cela arrive, mais rarement.
    if ordre[0] == faussaire and random.random() < 0.75:
        random.shuffle(ordre)
    etat.update(
        phase="annonce",
        ordre=ordre,
        faussaire=faussaire,         # SECRET jusqu a la fin du vote
        nb_tours=nb_tours(len(ordre)),
        passage=0,                   # numero du trait en cours, de 0 a len(ordre) * nb_tours - 1
        traits=[],                   # [{"j": joueur, "p": points}]
        brouillon=None,              # le trait en train de se faire : {"j", "p"}
        rates=[],                    # n ont rien dessine a leur tour
        votes={},                    # str(joueur) -> joueur : SECRET
        indices={},                  # str(joueur) -> ce que sa loupe lui a appris : SECRET
        accuse=None,
        voix=None,
        propositions=[],
        resultat=None,
        scrutin=None,
        suivants=[False] * n,
        message="Regardez votre téléphone, chacun pour soi.",
    )
    etat["fois"][faussaire] += 1
    etat["echeance"] = maintenant + _D["annonce"]


# =============================================================
# ETAT PUBLIC ET PARTIE PRIVEE
# =============================================================
def _mot(etat):
    return etat["tirage"][min(etat["manche"], len(etat["tirage"]) - 1)]


def cle_du_trait(etat):
    """Le trait en cours, unique dans la partie : un message en retard d un tour ne compte pas."""
    return etat["manche"] * 100 + etat["passage"]


def _main(etat):
    """A qui de dessiner ?"""
    return etat["ordre"][etat["passage"] % len(etat["ordre"])] if etat["phase"] == "dessin" else None


def _fait(etat, i):
    """Ce que la phase attend de i est-il fait ?"""
    phase = etat["phase"]
    if phase == "revelation":
        return etat["suivants"][i]
    if i not in etat["ordre"]:
        return True
    if phase == "annonce":
        return etat["suivants"][i]
    if phase == "dessin":
        return _main(etat) != i
    if phase == "vote":
        return str(i) in etat["votes"]
    return phase != "devine" or i != etat["faussaire"]


def fa_etat_public(etat, maintenant):
    phase = etat["phase"]
    demasque = phase in ("devine", "revelation")
    return {
        "type": "fa_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": phase,
        "manche": min(etat["manche"] + 1, etat["nb_manches"]),
        "nb_manches": etat["nb_manches"],
        "themes": etat["themes"],
        "theme": None if phase == "fin" else FA_THEMES[_mot(etat)[0]],
        "ordre": etat["ordre"],
        "nb_tours": etat["nb_tours"],
        "tour": etat["passage"] // len(etat["ordre"]) + 1 if phase == "dessin" else None,
        "cle": cle_du_trait(etat),
        "main": _main(etat),
        "traits": etat["traits"],
        "brouillon": etat["brouillon"] if phase == "dessin" else None,
        "encre": _T["encre"],
        "fait": [_fait(etat, i) for i in range(etat["nb_joueurs"])],
        "scrutin": scrutin.public(etat) if phase == "vote" else None,
        "faussaire": etat["faussaire"] if demasque else None,
        "votes": etat["votes"] if demasque else None,
        "propositions": etat["propositions"] if demasque else [],
        "points": etat["points"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "resultat": etat["resultat"] if phase == "revelation" else None,
        "final": etat["final"],
        "delai": None if etat["echeance"] is None else max(0, round(etat["echeance"] - maintenant)),
        "message": etat["message"],
    }


def fa_moi(etat, i):
    """Ce que i seul sait du tableau : son role, le mot s il est artiste, son vote, ce que lui a dit sa loupe."""
    if etat["phase"] == "fin" or not 0 <= i < etat["nb_joueurs"]:
        return None
    role = "spectateur" if i not in etat["ordre"] else "faussaire" if i == etat["faussaire"] else "artiste"
    return {
        "type": "fa_moi", "index": i, "manche": etat["manche"] + 1, "role": role,
        "mot": _mot(etat)[1] if role == "artiste" else None,
        "vote": etat["votes"].get(str(i)),
        "indice": etat["indices"].get(str(i)),
    }


def _dire_moi(etat):
    return [_prive(i, fa_moi(etat, i)) for i in _presents(etat)]


# =============================================================
# DEROULEMENT
# =============================================================
def _ouvrir_dessin(etat, ev, maintenant):
    etat["phase"] = "dessin"
    etat["passage"] = 0
    _donner_la_main(etat, ev, maintenant)


def _donner_la_main(etat, ev, maintenant):
    """Au joueur du passage en cours de dessiner ; tous les traits faits, on vote."""
    n = len(etat["ordre"])
    etat["brouillon"] = None
    if etat["passage"] >= n * etat["nb_tours"]:
        _ouvrir_vote(etat, ev, maintenant)
        return
    i = _main(etat)
    dernier = etat["passage"] // n == etat["nb_tours"] - 1
    etat["message"] = f"{etat['noms'][i]} dessine." + (" Dernier tour !" if dernier and etat["passage"] % n == 0 else "")
    etat["echeance"] = maintenant + _D["trait_absent" if etat["partis"][i] else "trait"]


def _ouvrir_vote(etat, ev, maintenant):
    etat["phase"] = "vote"
    etat["message"] = "Qui est le Faussaire ? Débattez, puis votez."
    scrutin.ouvrir(etat, maintenant, _D["vote"])
    _armer_vote(etat, maintenant)


def _armer_vote(etat, maintenant, vote=False):
    manquent = [i for i in etat["ordre"] if str(i) not in etat["votes"]]
    scrutin.armer(etat, maintenant, [i for i in manquent if not etat["partis"][i]],
                  [i for i in manquent if etat["partis"][i]], vote=vote)


def _depouiller(etat, ev, maintenant):
    scrutin.oublier(etat, [i for i in etat["ordre"] if etat["partis"][i] and str(i) not in etat["votes"]])
    voix = [0] * etat["nb_joueurs"]
    for j in etat["votes"].values():
        voix[j] += 1
    tete = [j for j in range(len(voix)) if voix[j] == max(voix) > 0]
    etat["voix"] = voix
    etat["accuse"] = tete[0] if len(tete) == 1 else None
    f = etat["faussaire"]
    if etat["accuse"] != f:
        _reveler(etat, ev, maintenant, "echappe")
        return
    theme, mot = _mot(etat)
    autres = random.sample([m for m in FA_MOTS[theme] if m != mot], FA_CONFIG["propositions"] - 1)
    etat["propositions"] = random.sample(autres + [mot], len(autres) + 1)
    etat["phase"] = "devine"
    etat["message"] = f"{etat['noms'][f]} est démasqué ! Il lui reste une chance : trouver le mot."
    etat["echeance"] = maintenant + _D["absent" if etat["partis"][f] else "devine"]


def _reveler(etat, ev, maintenant, issue, choix=None):
    """issue : « echappe » (pas trouve), « vole » (pris, mais il a le mot) ou « pris »."""
    n, f, doses, noms = etat["nb_joueurs"], etat["faussaire"], etat["doses"], etat["noms"]
    points, boit = [0] * n, [0] * n
    artistes = [i for i in etat["ordre"] if i != f]
    justes = [i for i in artistes if etat["votes"].get(str(i)) == f]
    for i in justes:
        points[i] += _P["juste"]
        etat["justes"][i] += 1
    if issue == "pris":
        for i in artistes:
            points[i] += _P["pris"]
        boit[f] += doses["pris"]
    elif issue == "vole":
        points[f] += _P["vole"]
        etat["voles"][f] += 1
        for i in artistes:
            boit[i] += doses["vole"]
    else:
        points[f] += _P["echappe"]
        etat["echappes"][f] += 1
        etat["blanchis"][f] += etat["voix"][f] == 0
        for i in artistes:
            if i not in justes and str(i) in etat["votes"]:
                boit[i] += doses["berne"]
    for i in etat["rates"]:
        boit[i] += doses["sans_trait"]
    sans_vote = [i for i in _joueurs(etat) if str(i) not in etat["votes"]]
    for i in sans_vote:
        boit[i] += doses["sans_vote"]
    for i in range(n):
        etat["points"][i] += points[i]
        etat["gorgees"][i] += boit[i]
    don = doses["distribue"] if issue == "echappe" and not etat["partis"][f] else 0
    theme, mot = _mot(etat)
    # Le plus beau tableau est celui ou le Faussaire s est le mieux fondu ; a egalite, le dernier.
    note = (issue == "echappe") + (issue == "echappe" and etat["voix"][f] == 0)
    if etat["traits"] and (etat["chef_d_oeuvre"] is None or note >= etat["chef_d_oeuvre"]["note"]):
        etat["chef_d_oeuvre"] = {"note": note, "traits": etat["traits"], "mot": mot, "faussaire": f, "issue": issue}
    etat["resultat"] = {
        "manche": etat["manche"] + 1, "issue": issue, "mot": mot, "choix": choix, "faussaire": f,
        "accuse": etat["accuse"], "voix": etat["voix"], "justes": justes, "points": points, "boit": boit,
        "sans_trait": sorted(set(etat["rates"])), "sans_vote": sans_vote,
        "distribution": {"joueur": f, "nb": don, "pour": None} if don else None,
    }
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    etat["phase"] = "revelation"
    etat["suivants"] = [False] * n
    etat["message"] = {"pris": f"{noms[f]} était le Faussaire, et n'a pas trouvé le mot !",
                       "vole": f"{noms[f]} a trouvé le mot et vole le tableau !",
                       "echappe": f"{noms[f]} était le Faussaire, et vous a tous eus !"
                       if etat["voix"][f] == 0 else f"{noms[f]} était le Faussaire, et s'en sort !"}[issue]
    ev.append(_tous({"type": "fa_revelation", "resultat": etat["resultat"]}))
    etat["echeance"] = maintenant + (_D["revelation"] if _presents(etat) else _D["absent"])


def _manche_suivante(etat, ev, maintenant):
    etat["manche"] += 1
    if etat["manche"] >= etat["nb_manches"]:
        _terminer(etat, ev)
        return
    _ouvrir_manche(etat, maintenant)
    ev.extend(_dire_moi(etat))


def fa_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : le tableau en cours est le dernier."""
    ev = []
    if etat["phase"] != "fin":
        if forcer:
            _terminer(etat, ev)
        else:
            etat["nb_manches"] = etat["manche"] + 1
    etat["version"] += 1
    return ev


def _terminer(etat, ev):
    n, pts = etat["nb_joueurs"], etat["points"]
    meilleur, pire = max(pts), min(pts)
    gagnants = [j for j in range(n) if pts[j] == meilleur]
    derniers = [j for j in range(n) if pts[j] == pire and pire != meilleur]
    dose = etat["doses"]["fin_dernier"]
    for j in derniers:
        etat["gorgees"][j] += dose
    etat["final"] = {
        "classement": sorted(range(n), key=lambda j: (-pts[j], -etat["echappes"][j], -etat["justes"][j], j)),
        "gagnants": gagnants,
        "derniers": [{"joueur": j, "boit": dose} for j in derniers],
        "echappes": etat["echappes"],
        "justes": etat["justes"],
        "faussaires": [j for j in range(n) if etat["echappes"][j] == max(etat["echappes"]) > 0],
        "limiers": [j for j in range(n) if etat["justes"][j] == max(etat["justes"]) > 0],
    }
    etat["phase"] = "fin"
    etat["echeance"] = None
    etat["message"] = "Victoire de " + ", ".join(etat["noms"][j] for j in gagnants) + " !"
    ev.append(_tous({"type": "fa_fin", "final": etat["final"]}))


# =============================================================
# ACTIONS
# =============================================================
def _suivant(etat, ev, i, message, maintenant):
    """« J ai vu mon role » a l annonce, « tableau suivant » a la revelation."""
    if etat["phase"] not in ("annonce", "revelation") or etat["suivants"][i] or message.get("phase", etat["phase"]) != etat["phase"]:
        return []
    if etat["phase"] == "annonce" and i not in etat["ordre"]:
        return []
    etat["suivants"][i] = True
    if all(_fait(etat, j) for j in _presents(etat)):
        (_ouvrir_dessin if etat["phase"] == "annonce" else _manche_suivante)(etat, ev, maintenant)
    return ev


def _tracer(etat, ev, i, message, maintenant):
    if _main(etat) != i or message.get("cle", cle_du_trait(etat)) != cle_du_trait(etat):
        return _erreur(i, "Ce n'est pas à toi de dessiner.")
    trait = lire_trait(message.get("p"))
    if trait is None or trait[1] < _T["trait_min"]:
        return _erreur(i, "Trop court : fais un vrai trait, sans lever le doigt.")
    etat["traits"].append({"j": i, "p": trait[0]})
    etat["passage"] += 1
    _donner_la_main(etat, ev, maintenant)
    return ev


def _voter(etat, ev, i, message, maintenant):
    j = message.get("cible")
    if etat["phase"] != "vote" or message.get("manche", etat["manche"] + 1) != etat["manche"] + 1:
        return _erreur(i, "Trop tard pour voter.")
    if i not in etat["ordre"]:
        return _erreur(i, "Tu joues à partir du prochain tableau.")
    if isinstance(j, bool) or not isinstance(j, int) or j not in etat["ordre"]:
        return _erreur(i, "Choisis un des joueurs.")
    if j == i:
        return _erreur(i, "Tu ne peux pas voter pour toi.")
    if etat["votes"].get(str(i)) == j:
        return []
    etat["votes"][str(i)] = j
    ev.append(_prive(i, fa_moi(etat, i)))
    _armer_vote(etat, maintenant, vote=True)
    return ev


def _prolonger(etat, ev, i, message, maintenant):
    if etat["phase"] != "vote" or i not in etat["ordre"]:
        return []
    if not scrutin.prolonger(etat, maintenant):
        return _erreur(i, "Le débat ne peut plus être rallongé.")
    etat["message"] = f"{etat['noms'][i]} demande une minute de plus."
    return ev


def _deviner(etat, ev, i, message, maintenant):
    k = message.get("choix")
    if etat["phase"] != "devine" or i != etat["faussaire"]:
        return []
    if isinstance(k, bool) or not isinstance(k, int) or not 0 <= k < len(etat["propositions"]):
        return _erreur(i, "Choisis un des mots.")
    mot = etat["propositions"][k]
    _reveler(etat, ev, maintenant, "vole" if mot == _mot(etat)[1] else "pris", choix=mot)
    return ev


def _distribuer(etat, ev, i, message, maintenant):
    """Le Faussaire que personne n a coince donne ses gorgees a qui il veut."""
    if etat["phase"] != "revelation":
        return _erreur(i, "Trop tard pour distribuer.")
    d = etat["resultat"]["distribution"]
    if d is None or d["joueur"] != i or d["pour"] is not None:
        return []
    pour = lire_distribution(message.get("pour"), i, d["nb"], etat["partis"])
    if pour is None:
        return _erreur(i, f"Choisis à qui tu donnes {'ta gorgée' if d['nb'] == 1 else 'tes ' + str(d['nb']) + ' gorgées'}.")
    d["pour"] = pour
    for j in pour:
        etat["gorgees"][j] += 1
    etat["message"] = f"{etat['noms'][i]} distribue : {dire_distribution(pour, etat['noms'])}."
    ev.append(_tous({"type": "fa_distribution", "joueur": i, "pour": pour}))
    etat["echeance"] = max(etat["echeance"] or 0, maintenant + _D["apres_distribution"])
    return ev


FA_ACTIONS = {"fa_suivant": _suivant, "fa_trait": _tracer, "fa_voter": _voter, "fa_prolonger": _prolonger,
              "fa_deviner": _deviner, "fa_distribuer": _distribuer}


def fa_action(etat, i, message, maintenant):
    fn = FA_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"]:
        return []
    ev = []
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] += 1
    return res


def fa_direct(etat, i, message):
    """
    Le trait en train de se faire, pour que toute la table le voie avancer. Rend
    les points a montrer aux autres ("" : il recommence), ou None. Garde : si le chrono tombe, c est lui qui compte.
    """
    if _main(etat) != i or message.get("cle") != cle_du_trait(etat):
        return None
    if message.get("p") == "":           # il recommence son trait
        etat["brouillon"] = None
        return ""
    trait = lire_trait(message.get("p"))
    if trait is None:
        return None
    etat["brouillon"] = {"j": i, "p": trait[0]}
    return trait[0]


def fa_objet(etat, i, maintenant):
    """
    Grande Soiree, objet « La loupe » : un artiste apprend le nom d un innocent, le
    Faussaire la premiere lettre du mot. Hors de FA_ACTIONS : seul jeux/objets.py l appelle.
    """
    if etat["phase"] not in ("dessin", "vote") or i not in etat["ordre"]:
        return _erreur(i, "Garde-la pour un tableau en cours.")
    if i == etat["faussaire"]:
        etat["indices"][str(i)] = {"lettre": _mot(etat)[1][0]}
    else:
        innocents = [j for j in etat["ordre"] if j not in (i, etat["faussaire"])]
        if not innocents:
            return _erreur(i, "Il n'y a personne à examiner.")
        etat["indices"][str(i)] = {"innocent": random.choice(innocents)}
    etat["version"] += 1
    return [_prive(i, fa_moi(etat, i))]


# =============================================================
# MINUTEUR
# =============================================================
def fa_prochaine_echeance(etat):
    return etat["echeance"]


def _passer_son_tour(etat, ev, maintenant):
    """Le chrono est tombe : le trait commence compte ; sinon il n a rien dessine, et boit s il etait la."""
    i, b = _main(etat), etat["brouillon"]
    trait = lire_trait(b["p"]) if b and b["j"] == i else None
    if trait and trait[1] >= _T["trait_min"]:
        etat["traits"].append({"j": i, "p": trait[0]})
    elif not etat["partis"][i]:
        etat["rates"].append(i)
    etat["passage"] += 1
    _donner_la_main(etat, ev, maintenant)


def fa_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev = []
    if etat["phase"] == "devine":
        _reveler(etat, ev, maintenant, "pris")
    else:
        {"annonce": _ouvrir_dessin, "dessin": _passer_son_tour, "vote": _depouiller,
         "revelation": _manche_suivante}[etat["phase"]](etat, ev, maintenant)
    etat["version"] += 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def fa_ajouter_joueur(etat, nom, maintenant):
    """Un retardataire regarde le tableau en cours et joue le suivant, avec les points du dernier des presents."""
    points = [etat["points"][j] for j in _presents(etat)] or etat["points"]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["suivants"].append(etat["phase"] == "revelation")
    etat["points"].append(min(points, default=0))
    for tableau in ("gorgees", "fois", "echappes", "voles", "justes", "blanchis"):
        etat[tableau].append(0)
    if etat["voix"] is not None:
        etat["voix"].append(0)
    if etat["resultat"]:
        etat["resultat"]["points"].append(0)
        etat["resultat"]["boit"].append(0)
    etat["version"] += 1
    etat["message"] = nom + " rejoint la partie."


def fa_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    phase = etat["phase"]
    if phase == "vote":
        _armer_vote(etat, maintenant)
    elif phase == "dessin":
        if _main(etat) == index:
            etat["echeance"] = min(etat["echeance"], maintenant + _D["trait_absent"])
    elif phase != "fin" and all(_fait(etat, j) for j in _presents(etat)):
        etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])


def fa_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    if index in etat["oublies"]:
        etat["oublies"].remove(index)
    phase = etat["phase"]
    if phase == "vote":
        if index in etat["ordre"] and str(index) not in etat["votes"]:
            scrutin.revenir(etat, index, maintenant)
        _armer_vote(etat, maintenant)
    elif phase in ("annonce", "dessin", "devine") and not _fait(etat, index) \
            and scrutin.rallonge(etat, index, [phase, etat["manche"], etat["passage"]]):
        etat["echeance"] = max(etat["echeance"], maintenant + _D["retour"])
