"""
Moteur de regles des Patrons de bar (tenir son bar dans une rue de bars, prefixe lp_).

Meme principe que blackout.py : moteur PUR, sans reseau ni horloge implicite (le
temps est passe en parametre). Chaque action prend l etat (un dict serialisable
en JSON) et renvoie la liste des messages a envoyer, au format
{"a": index ou None pour tous, "msg": {...}}. jeux/patrons.py diffuse lp_etat
quand la version change. Chiffres : patrons_config.json.

Regles :
  - Chacun tient un bar de la rue. Un tour = une soiree, sept par semaine.
    Le bar qui vaut le plus a la fin gagne (caisse, cave, travaux, reputation).
  - Phase « journee » : tout le monde decide en meme temps, en secret. Le prix de
    la pinte et les futs, puis, un par soir la premiere semaine pour apprendre en
    jouant : l equipe, les concerts, les coups bas, les travaux.
  - Phase « soiree » : les coups bas tombent, puis trois publics se repartissent
    entre les bars, chacun avec son critere : les etudiants vont au moins cher, les
    habitues au mieux note, les melomanes aux concerts. Trop cher partout, ils
    restent chez eux. On sert dans la limite des places et des pintes en cave.
  - Refuser du monde coute une demi-etoile et une gorgee.
  - Un coup bas est anonyme, sauf si le videur attrape son auteur. Au bilan, la
    victime peut accuser quelqu un : juste, le coupable paie et boit ; faux,
    c est elle qui boit. La meilleure recette offre sa tournee a qui elle veut.
  - Les caisses sont secretes. La rue ne connait que le classement, et les
    fortunes sont publiees chaque dimanche.
"""
import json
import math
import os
import random

import suivi
from doses import lire_doses
from scrutin import rallonge

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "patrons_config.json"), encoding="utf-8") as _f:
    LP_CONFIG = json.load(_f)

LP_JOUEURS_MIN = LP_CONFIG["joueurs"]["min"]
LP_JOUEURS_MAX = LP_CONFIG["joueurs"]["max"]
_D = LP_CONFIG["delais"]
_G = LP_CONFIG["gorgees"]
_F = LP_CONFIG["fut"]
_P = LP_CONFIG["publics"]
_J = LP_CONFIG["jours"]
_X = LP_CONFIG["etoiles"]
_EMPLOYES = {e["id"]: e for e in LP_CONFIG["employes"]}
_TRAVAUX = {t["id"]: t for t in LP_CONFIG["travaux"]}
_COUPS = {c["id"]: c for c in LP_CONFIG["coups"]}
_CONCERTS = LP_CONFIG["concerts"]
_ANONYMES = ("puantes", "vol", "avis")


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


def _entier(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _connu(v, table):
    return isinstance(v, str) and v in table


def _nouvelle(etat, cle, defaut):
    return (etat["nouvelle"] or {}).get(cle, defaut)


def _ouverts(etat):
    """Ce qu on a le droit de decider ce soir : la premiere semaine, une nouveaute par soir."""
    jours = _J if etat["soir"] >= 7 else _J[:etat["soir"] + 1]
    return [j["ouvre"] for j in jours if j["ouvre"]]


def _prix_fut(etat, i, brasserie=None):
    prix = _F["prix"] + _nouvelle(etat, "fut", 0)
    if brasserie or (brasserie is None and "brasserie" in etat["travaux"][i]):
        prix *= LP_CONFIG["brasserie"]
    return int(prix)


def _prix_concerts(etat):
    return [c["prix"] * _nouvelle(etat, "concert", 1) for c in _CONCERTS]


def _places(etat, i):
    return (LP_CONFIG["places"] + LP_CONFIG["barman"] * etat["equipes"][i]["barman"]
            + LP_CONFIG["terrasse"]["places"] * ("terrasse" in etat["travaux"][i]))


def _salaires(etat, i):
    return sum(q * _EMPLOYES[e]["salaire"] for e, q in etat["equipes"][i].items())


def _valeur(etat, i):
    """Ce que vaut le bar : la caisse, la cave, les travaux a moitie prix, et sa reputation."""
    return (etat["argent"][i] + int(etat["caves"][i] * _F["prix"] / _F["pintes"] * LP_CONFIG["revente"])
            + int(sum(_TRAVAUX[t]["prix"] for t in etat["travaux"][i]) * LP_CONFIG["revente"])
            + etat["etoiles"][i] * _X["valeur"])


def _budget(etat, i):
    """Le fournisseur fait credit : on peut toujours remplir un peu sa cave."""
    return max(etat["argent"][i], LP_CONFIG["ardoise"])


def _cout(etat, i, o):
    return (o["futs"] * _prix_fut(etat, i) + (LP_CONFIG["embauche"] if o["embauche"] else 0)
            + _prix_concerts(etat)[o["concert"]] + (_TRAVAUX[o["travaux"]]["prix"] if o["travaux"] else 0)
            + (_COUPS[o["coup"]["id"]]["prix"] if o["coup"] else 0))


def _defaut(etat, i):
    """Les ordres tout prets : le prix d hier, et de quoi servir toutes ses places."""
    manque = max(0, math.ceil((_places(etat, i) - etat["caves"][i]) / _F["pintes"]))
    return {"prix": etat["prix"][i], "futs": min(manque, _F["max"], _budget(etat, i) // _prix_fut(etat, i)),
            "embauche": None, "renvoi": None, "concert": 0, "travaux": None, "coup": None}


def _public(etat, soir):
    """Combien de monde sort ce soir-la, par public, sans les surprises."""
    facteurs = _nouvelle(etat, "publics", [1, 1, 1])
    return [round(p["tete"] * etat["nb_joueurs"] * j * f) for p, j, f in zip(_P, _J[soir % 7]["publics"], facteurs)]


def _attraits(etoiles, travaux, concert):
    """Ce qui attire chaque public dans un bar, le prix mis a part."""
    return [LP_CONFIG["enseigne"] if "enseigne" in travaux else 1.0,
            etoiles / _X["depart"] * (LP_CONFIG["terrasse"]["attrait"] if "terrasse" in travaux else 1),
            _CONCERTS[concert]["attrait"] * (LP_CONFIG["scene"] if "scene" in travaux else 1)]


def _repartir(foule, bars):
    """
    Qui va ou. bars : [(prix, attraits)]. Rend, par bar, le nombre de clients de
    chaque public. « maison » : un bar de plus, le canape, d autant plus tentant que
    la rue est chere.
    """
    venus = [[0] * len(_P) for _ in bars]
    for k, p in enumerate(_P):
        poids = [a[k] * p["prix"] ** (prix - LP_CONFIG["prix"]["min"]) for prix, a in bars]
        total = sum(poids) + p["maison"] * len(bars)
        for i, w in enumerate(poids):
            venus[i][k] = round(foule[k] * w / total)
    return venus


def _classement(etat):
    return sorted(range(etat["nb_joueurs"]), key=lambda i: (*lp_ordre(etat, i), i))


# =============================================================
# CREATION
# =============================================================
def lp_initialiser(noms, maintenant, semaines=None, doses=None):
    n = len(noms)
    if not _entier(semaines) or semaines not in LP_CONFIG["semaines"]["choix"]:
        semaines = LP_CONFIG["semaines"]["defaut"]
    nouvelles = list(range(len(LP_CONFIG["nouvelles"])))
    random.shuffle(nouvelles)
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "nb_soirs": semaines * 7,
        "soir": 0,
        "phase": "journee",
        "surprise": None,            # SECRET jusqu a la soiree
        "foule": [0] * len(_P),      # le vrai nombre de sorties : SECRET jusqu a la soiree
        "inities": [],               # Grande Soiree : ceux qui les connaissent
        "nouvelle": None,
        "nouvelles": nouvelles,      # ordre de tirage
        "ordres": [None] * n,        # SECRET
        "prix": [LP_CONFIG["prix"]["defaut"]] * n,      # celui de la derniere soiree : public
        "argent": [LP_CONFIG["argent"]] * n,            # SECRET
        "caves": [LP_CONFIG["cave"]] * n,               # en pintes : SECRET
        "equipes": [{e: 0 for e in _EMPLOYES} for _ in range(n)],
        "travaux": [[] for _ in range(n)],
        "etoiles": [_X["depart"]] * n,
        "rangs": list(range(n)),      # la place de chacun dans la rue, 0 = premier
        "fortunes": None,            # publiees le dimanche soir et a la fin
        "valides": [False] * n,
        "suivants": [False] * n,
        "gorgees": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "tournees": [0] * n,         # soirees ou il a fait la meilleure recette
        "servis": [0] * n,           # pintes servies en tout
        "meilleur": [0] * n,         # plus grosse recette en une soiree
        "reussis": [0] * n,          # coups bas reussis : SECRET jusqu a la fin
        "demasques": [0] * n,        # saboteurs attrapes ou trouves
        "cloture": None,             # le resultat de la soiree
        "auteurs": {},               # str(victime) -> auteurs de ses coups anonymes : SECRET
        "bilans": [None] * n,        # les comptes de chacun : SECRET
        "final": None,
        "echeance": None,
        "fin_journee": None,
        "message": "",
    }
    _ouvrir_soir(etat, maintenant)
    etat["echeance"] = etat["fin_journee"] = maintenant + _D["journee"] + _D["premier"]
    return etat


def _ouvrir_soir(etat, maintenant):
    n, s = etat["nb_joueurs"], etat["soir"]
    etat.update(cloture=None, auteurs={}, bilans=[None] * n, inities=[], valides=[False] * n, suivants=[False] * n)
    if len(_presents(etat)) < 2:
        etat.update(phase="attente", echeance=maintenant + _D["attente"],
                    message="Il faut être deux pour se faire concurrence. On attend du monde.")
        return
    if s % 7 == 0 and s:
        tirage = etat["nouvelles"]
        etat["nouvelle"] = dict(LP_CONFIG["nouvelles"][tirage[(s // 7 - 1) % len(tirage)]])
    etat["surprise"] = dict(random.choice(LP_CONFIG["surprises"])) if s and random.random() < LP_CONFIG["surprise"] else None
    facteurs = etat["surprise"]["publics"] if etat["surprise"] else [1, 1, 1]
    etat["foule"] = [round(x * f) for x, f in zip(_public(etat, s), facteurs)]
    etat["ordres"] = [_defaut(etat, i) for i in range(n)]
    etat["phase"] = "journee"
    etat["echeance"] = etat["fin_journee"] = maintenant + _D["journee"]
    neuf = _J[s]["ouvre"] if s < 7 else None
    etat["message"] = ("Dernière soirée !" if s + 1 == etat["nb_soirs"] else
                       {"equipe": "Nouveau : tu peux embaucher.", "concert": "Nouveau : les concerts.",
                        "coup": "Nouveau : les coups bas.", "travaux": "Nouveau : les travaux."}.get(neuf)
                       or ("Fixe ton prix et remplis ta cave." if not s else "Prépare ta soirée, puis valide."))


# =============================================================
# ETAT PUBLIC
# =============================================================
def lp_etat_public(etat, maintenant):
    delai = None
    if etat["echeance"] is not None:
        delai = max(0, round(etat["echeance"] - maintenant))
    s = min(etat["soir"], etat["nb_soirs"] - 1)
    return {
        "type": "lp_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": etat["phase"],
        "soir": s + 1,
        "nb_soirs": etat["nb_soirs"],
        "jour": _J[s % 7]["titre"],
        "semaine": s // 7 + 1,
        "ouverts": _ouverts(etat),
        "neuf": _J[s]["ouvre"] if s < 7 else None,
        "publics": [{"id": p["id"], "titre": p["titre"], "icone": p["icone"], "texte": p["texte"], "nombre": x}
                    for p, x in zip(_P, _public(etat, s))],
        "nouvelle": etat["nouvelle"] and {k: etat["nouvelle"][k] for k in ("id", "titre", "texte")},
        "catalogue": {"employes": LP_CONFIG["employes"], "embauche": LP_CONFIG["embauche"],
                      "concerts": [dict(c, prix=p) for c, p in zip(_CONCERTS, _prix_concerts(etat))],
                      "travaux": LP_CONFIG["travaux"], "coups": LP_CONFIG["coups"], "prix": LP_CONFIG["prix"],
                      "fut": {"pintes": _F["pintes"], "max": _F["max"]}, "cave_max": LP_CONFIG["cave_max"],
                      "amende": LP_CONFIG["amende"], "travaux_max": LP_CONFIG["travaux_max"]},
        "prix": etat["prix"],
        "equipes": etat["equipes"],
        "travaux": etat["travaux"],
        "etoiles": etat["etoiles"],
        "places": [_places(etat, i) for i in range(etat["nb_joueurs"])],
        "rangs": etat["rangs"],
        "fortunes": etat["fortunes"],
        "valides": etat["valides"],
        "suivants": etat["suivants"],
        "cloture": etat["cloture"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "final": etat["final"],
        "delai": delai,
        "message": etat["message"],
    }


def lp_prive(etat, i):
    """Ce que le joueur i est seul a voir : sa caisse, sa cave, ses ordres, ses comptes."""
    if not 0 <= i < etat["nb_joueurs"] or etat["phase"] == "fin":
        return None
    su = i in etat["inities"] and etat["phase"] == "journee"
    s = etat["surprise"]
    return {"type": "lp_prive", "index": i, "soir": etat["soir"] + 1, "argent": etat["argent"][i], "budget": _budget(etat, i),
            "cave": etat["caves"][i], "prix_fut": _prix_fut(etat, i), "salaires": _salaires(etat, i),
            "ordres": etat["ordres"][i], "bilan": etat["bilans"][i],
            "tuyau": {"publics": etat["foule"], "surprise": s and {k: s[k] for k in ("titre", "texte")}} if su else None}


# =============================================================
# LA SOIREE
# =============================================================
def _coups_bas(etat, coups):
    """
    Les coups du soir, dans le desordre : {auteur, id, cible}. Le videur d abord, puis
    l effet. Rend la liste publique ; les boules puantes jouent plus tard.
    """
    publics, recus = [], [0] * etat["nb_joueurs"]
    double = _nouvelle(etat, "etoiles", 1)
    for c in coups:
        i, j, ident = c["auteur"], c["cible"], c["id"]
        r = {"id": ident, "cible": j, "pris": False, "auteur": None, "detail": None}
        chance = LP_CONFIG["videur"] if etat["equipes"][j]["videur"] else _nouvelle(etat, "police", 0)
        if random.random() < chance:
            r.update(pris=True, auteur=i)
            etat["argent"][i] -= LP_CONFIG["amende"]
            etat["argent"][j] += LP_CONFIG["amende"]
            etat["demasques"][j] += 1
            c["effet"] = "pris"
        elif recus[j] >= LP_CONFIG["coups_max"] or (ident == "debauche" and not any(etat["equipes"][j].values())) \
                or (ident == "vol" and not etat["caves"][j]):
            # Deja bien assez embete, ou rien a prendre : rembourse, et la rue n en sait rien.
            etat["argent"][i] += _COUPS[ident]["prix"]
            c["effet"] = "rate"
            continue
        else:
            recus[j] += 1
            c["effet"] = "reussi"
            etat["reussis"][i] += 1
            if ident == "vol":
                q = min(LP_CONFIG["vol"], etat["caves"][j])
                etat["caves"][j] -= q
                etat["caves"][i] = min(LP_CONFIG["cave_max"], etat["caves"][i] + q)
                r["detail"] = q
            elif ident == "avis":
                etat["etoiles"][j] = max(1, etat["etoiles"][j] - LP_CONFIG["avis"] * double)
            elif ident == "debauche":
                # Son employe le mieux paye que je peux encore prendre, sinon il s en va.
                e = max((x for x, q in etat["equipes"][j].items() if q),
                        key=lambda x: (etat["equipes"][i][x] < _EMPLOYES[x]["max"], _EMPLOYES[x]["salaire"], x))
                etat["equipes"][j][e] -= 1
                etat["equipes"][i][e] = min(_EMPLOYES[e]["max"], etat["equipes"][i][e] + 1)
                r.update(auteur=i, detail=e)
            if ident in _ANONYMES:
                etat["auteurs"].setdefault(str(j), []).append(i)
        publics.append(r)
    return publics


def _jouer_soiree(etat, ev, maintenant):
    n, doses = etat["nb_joueurs"], etat["doses"]
    boit, raisons = [0] * n, [[] for _ in range(n)]

    def boire(i, dose, raison):
        if dose and not etat["partis"][i]:
            boit[i] += dose
            raisons[i].append(raison)

    # 1. Les ordres : on paie, l equipe et les travaux servent tout de suite.
    avant, coups, mouvements = list(etat["argent"]), [], []
    for i in range(n):
        o = etat["ordres"][i]
        etat["argent"][i] -= _cout(etat, i, o)
        etat["caves"][i] = min(LP_CONFIG["cave_max"], etat["caves"][i] + o["futs"] * _F["pintes"])
        etat["prix"][i] = o["prix"]
        if o["renvoi"]:
            etat["equipes"][i][o["renvoi"]] -= 1
        if o["embauche"]:
            etat["equipes"][i][o["embauche"]] += 1
        if o["travaux"]:
            etat["travaux"][i].append(o["travaux"])
        mouvements.append({k: o[k] for k in ("embauche", "renvoi", "travaux")})
        if o["coup"]:
            coups.append({"auteur": i, **o["coup"]})
    random.shuffle(coups)
    publics = _coups_bas(etat, coups)

    # 2. La rue se remplit, puis les boules puantes vident un tiers d une salle dans une autre.
    concerts = [o["concert"] for o in etat["ordres"]]
    venus = _repartir(etat["foule"], [(etat["prix"][i], _attraits(etat["etoiles"][i], etat["travaux"][i], concerts[i]))
                                      for i in range(n)])
    clients = [sum(v) for v in venus]
    fuites = [0] * n
    for c in coups:
        if c["id"] == "puantes" and c["effet"] == "reussi":
            q = int(clients[c["cible"]] * LP_CONFIG["puantes"])
            fuites[c["cible"]] += q
            clients[c["cible"]] -= q
            # Chez moi, seulement s il reste une chaise et une pinte : un coup reussi ne fait pas refuser du monde.
            i = c["auteur"]
            clients[i] += min(q, max(0, min(_places(etat, i), etat["caves"][i]) - clients[i]))

    # 3. On sert, on encaisse, on paie l equipe.
    servis, refuses, recettes = [0] * n, [0] * n, [0] * n
    for i in range(n):
        servis[i] = min(clients[i], _places(etat, i), etat["caves"][i])
        refuses[i] = clients[i] - servis[i]
        etat["caves"][i] -= servis[i]
        recettes[i] = servis[i] * (etat["prix"][i] + LP_CONFIG["cuistot"] * etat["equipes"][i]["cuistot"])
        etat["argent"][i] = max(0, etat["argent"][i] + recettes[i] - _salaires(etat, i))
        etat["servis"][i] += servis[i]
        etat["meilleur"][i] = max(etat["meilleur"][i], recettes[i])

    # 4. La reputation et les gorgees.
    double, humeurs = _nouvelle(etat, "etoiles", 1), [0] * n
    for i in range(n):
        plafond = _X["max"] if etat["equipes"][i]["serveur"] else _X["sans_serveur"]
        etoiles = etat["etoiles"][i]
        if refuses[i] >= LP_CONFIG["refus_seuil"]:
            etat["etoiles"][i] = max(1, etoiles - double)
            boire(i, doses["refus"], "refus")
        elif servis[i] and etoiles < plafond:
            etat["etoiles"][i] = min(plafond, etoiles + double)
        elif etoiles > plafond:
            etat["etoiles"][i] = etoiles - 1
        humeurs[i] = etat["etoiles"][i] - etoiles
    for r in publics:
        if r["pris"]:
            boire(r["auteur"], doses["pris"], "pris")
        elif "victime" not in raisons[r["cible"]]:
            boire(r["cible"], doses["victime"], "victime")
    presents = [i for i in _presents(etat) if servis[i]]
    roi = min(presents, key=lambda i: (-recettes[i], -servis[i], etat["argent"][i], i)) if len(_presents(etat)) > 1 and presents else None
    if roi is not None:
        etat["tournees"][roi] += 1

    for i in range(n):
        etat["gorgees"][i] += boit[i]
        mien = next((c for c in coups if c["auteur"] == i), None)
        etat["bilans"][i] = {"avant": avant[i], "depenses": _cout_paye(etat, i, mien), "recette": recettes[i],
                             "salaires": _salaires(etat, i), "apres": etat["argent"][i],
                             "coup": mien and {k: mien[k] for k in ("id", "cible", "effet")}}
    _ranger(etat)
    if (etat["soir"] + 1) % 7 == 0:
        etat["fortunes"] = [_valeur(etat, i) for i in range(n)]
    s = etat["surprise"]
    etat["cloture"] = {
        "surprise": s and {k: s[k] for k in ("id", "titre", "texte")}, "foule": etat["foule"], "coups": publics,
        "prix": list(etat["prix"]), "concerts": concerts, "mouvements": mouvements, "clients": clients, "fuites": fuites,
        "servis": servis, "refuses": refuses, "recettes": recettes, "humeurs": humeurs, "boit": boit, "raisons": raisons,
        "roi": roi, "tournee": None, "accusations": [],
    }
    etat.update(phase="soiree", inities=[], echeance=maintenant + _D["soiree"],
                message=f"{etat['noms'][roi]} fait la meilleure recette." if roi is not None else "Une soirée bien calme.")
    ev.append(_tous({"type": "lp_soiree", "soir": etat["soir"] + 1, **etat["cloture"]}))


def _cout_paye(etat, i, coup):
    """Ce que la journee a coute, au prix du matin (la brasserie de ce soir ne servait pas encore)."""
    o = etat["ordres"][i]
    cout = _cout(etat, i, o)
    if o["travaux"] == "brasserie":
        cout += o["futs"] * (_prix_fut(etat, i, False) - _prix_fut(etat, i, True))
    return cout - (_COUPS[coup["id"]]["prix"] if coup and coup["effet"] == "rate" else 0)


def _ranger(etat):
    for rang, i in enumerate(_classement(etat)):
        etat["rangs"][i] = rang


def _bilan(etat, maintenant):
    etat["phase"] = "bilan"
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    etat["echeance"] = maintenant + (_D["bilan"] if _presents(etat) else _D["absent"])


def _soir_suivant(etat, ev, maintenant):
    etat["soir"] += 1
    if etat["soir"] >= etat["nb_soirs"]:
        _terminer(etat, ev)
    else:
        _ouvrir_soir(etat, maintenant)


def lp_ordre(etat, i):
    """Le classement : ce que vaut le bar, puis les pintes servies, puis le moins de gorgees."""
    return (-_valeur(etat, i), -etat["servis"][i], etat["gorgees"][i])


def _terminer(etat, ev):
    n = etat["nb_joueurs"]
    etat["fortunes"] = [_valeur(etat, i) for i in range(n)]
    classement = _classement(etat)
    _ranger(etat)
    pire = min(etat["fortunes"])
    derniers = [i for i in range(n) if etat["fortunes"][i] == pire] if pire < max(etat["fortunes"]) else []
    gagnants = [i for i in range(n) if lp_ordre(etat, i) == lp_ordre(etat, classement[0])]
    for i in derniers:
        etat["gorgees"][i] += etat["doses"]["fin_dernier"]

    def titre(valeurs):
        haut = max(valeurs)
        return [i for i in range(n) if haut > 0 and valeurs[i] == haut]
    etat["final"] = {
        "classement": classement,
        "gagnants": gagnants,
        "derniers": [{"joueur": i, "boit": etat["doses"]["fin_dernier"]} for i in derniers],
        "caisses": list(etat["argent"]),
        "servis": etat["servis"],
        "tournees": etat["tournees"],
        "rois": titre(etat["tournees"]),
        "reussis": etat["reussis"],
        "saboteurs": titre(etat["reussis"]),
        "demasques": etat["demasques"],
        "detectives": titre(etat["demasques"]),
        "meilleur": etat["meilleur"],
    }
    etat.update(phase="fin", echeance=None, inities=[],
                message="Le roi de la rue : " + ", ".join(etat["noms"][i] for i in gagnants) + " !")
    ev.append(_tous({"type": "lp_fin", "final": etat["final"]}))


def lp_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : la soiree en cours est la derniere."""
    ev = []
    if etat["phase"] == "fin":
        return ev
    if forcer or etat["phase"] == "attente":
        _terminer(etat, ev)
    else:
        etat["nb_soirs"] = etat["soir"] + 1
        if etat["phase"] == "journee":
            etat["message"] = "Temps écoulé : dernière soirée !"
    etat["version"] += 1
    return ev


# =============================================================
# ACTIONS
# =============================================================
def _lire_ordres(etat, i, m):
    """Les ordres du message, ou la phrase qui dit pourquoi ils ne passent pas."""
    ouverts, p = _ouverts(etat), LP_CONFIG["prix"]
    o = {k: m.get(k) for k in ("prix", "futs", "embauche", "renvoi", "concert", "travaux", "coup")}
    absurde = "Cet ordre ne veut rien dire."
    if not _entier(o["prix"]) or not p["min"] <= o["prix"] <= p["max"] or not _entier(o["futs"]) or not 0 <= o["futs"] <= _F["max"]:
        return absurde
    if not _entier(o["concert"]) or not 0 <= o["concert"] < len(_CONCERTS):
        return absurde
    for cle, table in (("embauche", _EMPLOYES), ("renvoi", _EMPLOYES), ("travaux", _TRAVAUX)):
        if o[cle] is not None and not _connu(o[cle], table):
            return absurde
    if o["coup"] is not None:
        c = o["coup"]
        if not isinstance(c, dict) or not _connu(c.get("id"), _COUPS) or not _entier(c.get("cible")) \
                or not 0 <= c["cible"] < etat["nb_joueurs"] or c["cible"] == i:
            return absurde
        o["coup"] = {"id": c["id"], "cible": c["cible"]}
        if etat["partis"][c["cible"]]:
            return "Il n'est pas là : laisse son bar tranquille."
    if ("equipe" not in ouverts and (o["embauche"] or o["renvoi"])) or ("concert" not in ouverts and o["concert"]) \
            or ("coup" not in ouverts and o["coup"]) or ("travaux" not in ouverts and o["travaux"]):
        return "Pas encore : une nouveauté arrive chaque soir."
    equipe = etat["equipes"][i]
    if o["embauche"] and o["renvoi"]:
        return "Une embauche ou un départ par soir, pas les deux."
    if o["embauche"] and equipe[o["embauche"]] >= _EMPLOYES[o["embauche"]]["max"]:
        return "Tu en as déjà assez."
    if o["renvoi"] and not equipe[o["renvoi"]]:
        return "Il ne travaille pas chez toi."
    if o["travaux"] in etat["travaux"][i]:
        return "C'est déjà construit."
    if o["travaux"] and len(etat["travaux"][i]) >= LP_CONFIG["travaux_max"]:
        return "Deux chantiers par bar, pas plus."
    if o["futs"] and etat["caves"][i] + (o["futs"] - 1) * _F["pintes"] >= LP_CONFIG["cave_max"]:
        return "Ta cave est pleine."
    if _cout(etat, i, o) > _budget(etat, i):
        return "Pas assez d'argent."
    return o


def _ordres(etat, ev, i, message, maintenant):
    """
    Tous les choix de la journee, gardes a chaque appui : si le temps passe, ils
    comptent. Rien ne part aux autres (pas de nouvelle version).
    """
    if etat["phase"] != "journee":
        return _erreur(i, "Les portes sont ouvertes, trop tard.")
    o = _lire_ordres(etat, i, message)
    if isinstance(o, str):
        # La page se remet sur les derniers ordres acceptes.
        return _erreur(i, o) + [_prive(i, lp_prive(etat, i))]
    etat["ordres"][i] = o
    return [_prive(i, lp_prive(etat, i))]


def _valider(etat, ev, i, message, maintenant):
    if etat["phase"] != "journee":
        return _erreur(i, "Les portes sont ouvertes, trop tard.")
    oui = message.get("oui", True) is True
    if etat["valides"][i] == oui:
        return []
    etat["valides"][i] = oui
    _accelerer(etat, maintenant)
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] != "bilan" or etat["suivants"][i]:
        return []
    etat["suivants"][i] = True
    if not _attendus(etat):
        _soir_suivant(etat, ev, maintenant)
    return ev


def _cible(etat, i, message):
    c = message.get("cible")
    return c if _entier(c) and 0 <= c < etat["nb_joueurs"] and c != i and not etat["partis"][c] else None


def _servir(etat, i, dose, raison):
    if dose:
        etat["gorgees"][i] += dose
        etat["cloture"]["boit"][i] += dose
        etat["cloture"]["raisons"][i].append(raison)


def _tournee(etat, ev, i, message, maintenant):
    """La meilleure recette offre sa tournee : une personne boit."""
    c = etat["cloture"]
    if etat["phase"] != "bilan" or c["roi"] != i or c["tournee"] is not None:
        return _erreur(i, "Ce n'est pas à toi d'offrir la tournée.")
    cible = _cible(etat, i, message)
    if cible is None:
        return _erreur(i, "Choisis quelqu'un qui est là.")
    c["tournee"] = cible
    _servir(etat, cible, etat["doses"]["tournee"], "tournee")
    return ev


def _accuser(etat, ev, i, message, maintenant):
    """La victime d un coup anonyme designe un coupable, une fois."""
    c, auteurs = etat["cloture"], etat["auteurs"].get(str(i))
    if etat["phase"] != "bilan" or not auteurs or any(a["par"] == i for a in c["accusations"]):
        return _erreur(i, "Personne à accuser.")
    cible = message.get("cible")
    if not _entier(cible) or not 0 <= cible < etat["nb_joueurs"] or cible == i:
        return _erreur(i, "Choisis quelqu'un.")
    juste = cible in auteurs
    c["accusations"].append({"par": i, "contre": cible, "juste": juste})
    if juste:
        somme = min(LP_CONFIG["amende"], etat["argent"][cible])
        etat["argent"][cible] -= somme
        etat["argent"][i] += somme
        etat["demasques"][i] += 1
        if not etat["partis"][cible]:
            _servir(etat, cible, etat["doses"]["pris"], "pris")
        _ranger(etat)
        if (etat["soir"] + 1) % 7 == 0:
            etat["fortunes"] = [_valeur(etat, j) for j in range(etat["nb_joueurs"])]
    else:
        _servir(etat, i, etat["doses"]["accuse_faux"], "accuse_faux")
    return ev


def lp_objet(etat, i, maintenant):
    """
    Grande Soiree, objet « La voyante du coin » : le vrai nombre de sorties et la
    surprise du soir. Hors de LP_ACTIONS : seul jeux/objets.py l appelle.
    """
    if etat["phase"] != "journee" or i in etat["inities"]:
        return _erreur(i, "Garde-le pour l'après-midi.")
    etat["inities"].append(i)
    etat["version"] += 1
    return [_prive(i, lp_prive(etat, i))]


LP_ACTIONS = {
    "lp_ordres": _ordres,
    "lp_valider": _valider,
    "lp_suivant": _suivant,
    "lp_tournee": _tournee,
    "lp_accuser": _accuser,
}


def lp_action(etat, i, message, maintenant):
    fn = LP_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"]:
        return []
    ev = []
    avant = etat["version"]
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] = avant + 1
    return res


# =============================================================
# MINUTEUR
# =============================================================
def _attendus(etat):
    fini = {"journee": etat["valides"], "bilan": etat["suivants"]}.get(etat["phase"])
    return [] if fini is None else [i for i in _presents(etat) if not fini[i]]


def _accelerer(etat, maintenant):
    """Tout le monde a valide : encore un instant pour se raviser, puis on ouvre."""
    if etat["phase"] == "journee":
        etat["echeance"] = etat["fin_journee"] if _attendus(etat) else min(etat["fin_journee"], maintenant + _D["scelle"])


def lp_prochaine_echeance(etat):
    return etat["echeance"]


def lp_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev = []
    avant = etat["version"]
    if etat["phase"] == "journee":
        _jouer_soiree(etat, ev, maintenant)
    elif etat["phase"] == "soiree":
        _bilan(etat, maintenant)
    elif etat["phase"] == "bilan":
        _soir_suivant(etat, ev, maintenant)
    else:                            # attente : personne n est revenu
        _terminer(etat, ev)
    etat["version"] = avant + 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def lp_ajouter_joueur(etat, nom, maintenant):
    """
    Un retardataire ouvre un bar copie sur celui du dernier des presents : meme
    caisse, meme cave, meme equipe. La rue attire plus de monde avec lui.
    """
    n = etat["nb_joueurs"]
    m = min(_presents(etat) or range(n), key=lambda i: _valeur(etat, i))
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    for cle, v in (("partis", False), ("valides", False), ("suivants", etat["phase"] == "bilan"), ("ordres", None), ("bilans", None),
                   ("rangs", n), ("gorgees", 0), ("tournees", 0), ("servis", 0), ("meilleur", 0), ("reussis", 0), ("demasques", 0)):
        etat[cle].append(v)
    for cle in ("prix", "argent", "caves", "etoiles"):
        etat[cle].append(etat[cle][m])
    etat["equipes"].append(dict(etat["equipes"][m]))
    etat["travaux"].append(list(etat["travaux"][m]))
    if etat["fortunes"]:
        etat["fortunes"].append(etat["fortunes"][m])
    c = etat["cloture"]
    if c:
        for cle, v in (("prix", etat["prix"][n]), ("concerts", 0), ("clients", 0), ("fuites", 0), ("servis", 0), ("refuses", 0),
                       ("recettes", 0), ("humeurs", 0), ("boit", 0), ("raisons", []),
                       ("mouvements", {"embauche": None, "renvoi": None, "travaux": None})):
            c[cle].append(v)
    _ranger(etat)
    etat["version"] += 1
    if etat["phase"] == "attente":
        _ouvrir_soir(etat, maintenant)
    elif etat["phase"] == "journee":
        etat["ordres"][n] = _defaut(etat, n)
        facteurs = etat["surprise"]["publics"] if etat["surprise"] else [1, 1, 1]
        etat["foule"] = [round(x * f) for x, f in zip(_public(etat, etat["soir"]), facteurs)]
        etat["fin_journee"] = max(etat["fin_journee"], maintenant + _D["premier"])
        _accelerer(etat, maintenant)
    etat["message"] = nom + " ouvre un bar dans la rue."


def lp_joueur_parti(etat, index, maintenant):
    """Son bar reste ouvert, au dernier prix, avec de quoi servir toutes ses places."""
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    if etat["phase"] == "journee" and not _attendus(etat):
        _accelerer(etat, maintenant)
    if etat["phase"] == "bilan" and not _attendus(etat):
        etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])


def lp_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    if etat["phase"] == "attente" and len(_presents(etat)) >= 2:
        _ouvrir_soir(etat, maintenant)
    elif etat["phase"] == "journee" and index in _attendus(etat):
        # Le temps de decider, deux fois par soir ; sinon il retrouve le chrono normal.
        if rallonge(etat, index, etat["soir"]):
            etat["fin_journee"] = max(etat["fin_journee"], maintenant + _D["retour"])
        etat["echeance"] = etat["fin_journee"]
