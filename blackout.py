"""
Moteur de regles de Black-out (produire l electricite de la ville, prefixe bl_).

Meme principe que bourse.py : moteur PUR, sans reseau ni horloge implicite (le
temps est passe en parametre). Chaque action prend l etat (un dict serialisable
en JSON) et renvoie la liste des messages a envoyer, au format
{"a": index ou None pour tous, "msg": {...}}. jeux/blackout.py diffuse bl_etat
quand la version change. Chiffres : blackout_config.json.

Regles :
  - Chacun est producteur d electricite. Un tour = une saison, quatre par an.
    Le plus riche a la fin gagne (argent + centrales revendues moitie prix).
  - Phase « marche » : tout le monde decide en meme temps, en secret. Construire
    une centrale au plus, et fixer UN prix pour ses centrales a gaz et nucleaires.
    Elles ne sont jamais offertes sous leur cout (max(cout, prix)).
  - Phase « cloture » : la vraie meteo tombe (l annonce se trompe parfois), et la
    ville (qui a parfois un pic de consommation imprevu) appelle les centrales de la moins chere a la plus chere, jusqu a couvrir
    sa demande. Solaire et eolien passent toujours en premier, et sont payes au prix
    de la DERNIERE centrale appelee, comme sur le vrai marche de gros. Le gaz et le
    nucleaire sont payes au prix qu ils ont demande, comme sur le vrai marche
    d ajustement : payes au dernier prix eux aussi, demander 0 gagnait toujours
    (mesure par simulation), et le prix ne servait plus a rien. A prix egal, on
    sert en alternance, le plus pauvre d abord.
  - Production totale sous la demande : black-out. Personne n est paye, tout le
    monde boit.
  - Le gaz produit tout de suite, solaire et eolien a la saison suivante, le
    nucleaire au bout de deux. Ce qui equilibre les energies : le solaire de tout le
    monde produit en meme temps et fait tomber son propre prix.
  - Le prix du gaz bouge a chaque saison, une loi change une regle chaque annee
    a partir de la deuxieme.
"""
import json
import os
import random

import suivi
from doses import lire_doses
from scrutin import rallonge

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "blackout_config.json"), encoding="utf-8") as _f:
    BL_CONFIG = json.load(_f)

BL_JOUEURS_MIN = BL_CONFIG["joueurs"]["min"]
BL_JOUEURS_MAX = BL_CONFIG["joueurs"]["max"]
_D = BL_CONFIG["delais"]
_G = BL_CONFIG["gorgees"]
_E = BL_CONFIG["energies"]
_IDS = [e["id"] for e in _E]
_NB = len(_E)
_S = BL_CONFIG["saisons"]
_M = {m["id"]: m for m in BL_CONFIG["meteos"]}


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


def _loi(etat, ident):
    return etat["loi"] is not None and etat["loi"]["id"] == ident


def _valeur(etat, i):
    """L argent, plus les centrales (et les chantiers) revendues moitie prix."""
    parc = sum(q * e["achat"] for q, e in zip(etat["parcs"][i], _E))
    parc += sum(_E[c["energie"]]["achat"] for c in etat["chantiers"][i])
    return etat["argent"][i] + int(parc * BL_CONFIG["revente"])


def _achats(etat):
    """Le prix de construction de chaque energie, cette annee."""
    vert = BL_CONFIG["loi_vert"] if _loi(etat, "vert") else 0
    return [e["achat"] - (vert if e["id"] in ("solaire", "eolien") else 0) for e in _E]


def _couts(etat):
    """Ce que coute un MW produit, par energie."""
    gaz = etat["gaz"] + BL_CONFIG["loi_carbone"] * (_loi(etat, "carbone") - _loi(etat, "gazoduc"))
    return [gaz if e["id"] == "gaz" else e["cout"] for e in _E]


def _plafond(etat):
    return BL_CONFIG["loi_plafond"] if _loi(etat, "plafond") else BL_CONFIG["prix_max"]


def _par_centrale(saison, meteo):
    """Les MW d une centrale de chaque energie, a cette saison et par cette meteo."""
    s, m = _S[saison % 4], _M[meteo]
    return {"solaire": max(0, s["soleil"] + m.get("soleil", 0)), "eolien": max(0, s["vent"] + m.get("vent", 0)),
            "nucleaire": int(_E[_IDS.index("nucleaire")]["mw"] * m.get("nucleaire", 1)), "gaz": _E[_IDS.index("gaz")]["mw"]}


def _productions(saison, meteo):
    p = _par_centrale(saison, meteo)
    return [p[x] for x in _IDS]


def _demande(etat, saison, meteo, pic=False):
    d = BL_CONFIG["demande"]
    tete = (d["depart"] + d["par_an"] * (saison // 4)) * _S[saison % 4]["demande"]
    if _loi(etat, "voitures") and saison // 4 == etat["saison"] // 4:
        tete *= 1 + BL_CONFIG["loi_voitures"]
    tete *= 1 + _M[meteo].get("demande", 0) + (BL_CONFIG["pic"]["demande"] if pic else 0)
    return round(tete * etat["nb_joueurs"])


def _total(parcs, prod):
    return sum(q * p for parc in parcs for q, p in zip(parc, prod))


def _meteos(saison):
    ident = _S[saison % 4]["id"]
    return [m for m in BL_CONFIG["meteos"] if ident in m.get("saisons", [ident])]


def _chances(saison, annonce):
    """La probabilite de chaque meteo, l annonce connue. Public : l annonce et sa fiabilite le sont."""
    autres = [m for m in _meteos(saison) if m["id"] != annonce]
    poids = sum(m["poids"] for m in autres)
    chances = {m["id"]: (1 - BL_CONFIG["fiabilite"]) * m["poids"] / poids for m in autres}
    chances[annonce] = BL_CONFIG["fiabilite"]
    return chances


def _risque(etat):
    """Le risque de black-out de la saison, en pourcent, si personne ne construit de gaz."""
    s, rare = etat["saison"], BL_CONFIG["pic"]["chance"]
    return round(100 * sum(c * (rare if pic else 1 - rare)
                           for m, c in _chances(s, etat["annonce"]).items() for pic in (False, True)
                           if _total(etat["parcs"], _productions(s, m)) < _demande(etat, s, m, pic)))


def _suite(etat):
    """La saison d apres, par temps de saison : ce qui sera la si personne ne construit plus."""
    s = etat["saison"] + 1
    parcs = [[q + sum(c["energie"] == k and c["reste"] <= 1 for c in ch) for k, q in enumerate(parc)]
             for parc, ch in zip(etat["parcs"], etat["chantiers"])]
    return {"saison": s % 4, "demande": _demande(etat, s, "saison"), "production": _total(parcs, _productions(s, "saison"))}


# =============================================================
# CREATION
# =============================================================
def bl_initialiser(noms, maintenant, annees=None, doses=None):
    n = len(noms)
    if not _entier(annees) or annees not in BL_CONFIG["annees"]["choix"]:
        annees = BL_CONFIG["annees"]["defaut"]
    lois = list(range(len(BL_CONFIG["lois"])))
    random.shuffle(lois)
    parc = [BL_CONFIG["depart"].count(x) for x in _IDS]
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "nb_saisons": annees * 4,
        "saison": 0,
        "phase": "marche",
        "annonce": "saison",         # la meteo annoncee
        "meteo": "saison",           # la vraie : SECRETE jusqu a la cloture
        "pic": None,                 # un pic de consommation imprevu (son texte) : SECRET jusqu a la cloture
        "initie": [],                # Grande Soiree : ceux qui la connaissent
        "gaz": _E[_IDS.index("gaz")]["cout"],
        "loi": None,
        "lois": lois,                # ordre de tirage
        "ordres": {},                # str(joueur) -> {construire} : SECRET
        "prix": [0] * n,             # le prix de chacun, garde d une saison a l autre : SECRET
        "argent": [BL_CONFIG["argent"]] * n,
        "parcs": [list(parc) for _ in range(n)],
        "chantiers": [[] for _ in range(n)],     # {energie, reste}
        "fortunes": [0] * n,
        "valides": [False] * n,
        "suivants": [False] * n,
        "gorgees": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "fixes": [0] * n,            # saisons ou sa centrale a fixe le prix
        "vendus": [0] * n,           # MW vendus en tout
        "meilleur": [0] * n,         # plus gros gain en une saison
        "pannes": 0,
        "historique": [],            # le prix de chaque saison, None pour un black-out
        "cloture": None,             # le resultat de la saison
        "final": None,
        "echeance": None,
        "fin_marche": None,
        "message": "",
    }
    etat["fortunes"] = [_valeur(etat, i) for i in range(n)]
    _ouvrir_saison(etat, maintenant)
    etat["echeance"] = etat["fin_marche"] = maintenant + _D["marche"] + _D["premier"]
    return etat


def _ouvrir_saison(etat, maintenant):
    n, s = etat["nb_joueurs"], etat["saison"]
    presents = _presents(etat)
    etat.update(ordres={}, cloture=None, initie=[], valides=[False] * n, suivants=[False] * n)
    if len(presents) < 2:
        etat.update(phase="attente", echeance=maintenant + _D["attente"],
                    message="Il faut être deux pour faire un marché. On attend du monde.")
        return
    if s % 4 == 0 and s:
        etat["loi"] = dict(BL_CONFIG["lois"][etat["lois"][(s // 4 - 1) % len(etat["lois"])]])
    if s:
        g = BL_CONFIG["gaz"]
        etat["gaz"] = max(g["min"], min(g["max"], etat["gaz"] + random.randint(-g["pas"], g["pas"])))
    possibles = _meteos(s)
    etat["annonce"] = random.choices(possibles, [m["poids"] for m in possibles])[0]["id"]
    chances = _chances(s, etat["annonce"])
    etat["meteo"] = random.choices(list(chances), list(chances.values()))[0]
    pic = BL_CONFIG["pic"]
    etat["pic"] = random.choice(pic["textes"]) if random.random() < pic["chance"] else None
    etat["phase"] = "marche"
    etat["echeance"] = etat["fin_marche"] = maintenant + _D["marche"]
    suite = _suite(etat)
    manque = suite["demande"] - suite["production"]
    etat["message"] = ("Dernière saison !" if s + 1 == etat["nb_saisons"] else
                       "La ville compte sur vous." if not s else
                       f"Il manque {manque} MW pour la saison prochaine." if manque > 0 else
                       "Construis, fixe ton prix, valide.")


# =============================================================
# ETAT PUBLIC
# =============================================================
def bl_etat_public(etat, maintenant):
    delai = None
    if etat["echeance"] is not None:
        delai = max(0, round(etat["echeance"] - maintenant))
    s = min(etat["saison"], etat["nb_saisons"] - 1)
    ouvert = etat["phase"] == "marche"
    prod = _productions(s, etat["annonce"])
    return {
        "type": "bl_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": etat["phase"],
        "saison": s + 1,
        "nb_saisons": etat["nb_saisons"],
        "saisons": _S,
        "energies": [dict(e, achat=a, cout=c, mw=p) for e, a, c, p in zip(_E, _achats(etat), _couts(etat), prod)],
        "annonce": {k: _M[etat["annonce"]][k] for k in ("id", "titre", "texte")},
        "fiabilite": BL_CONFIG["fiabilite"],
        "demande": _demande(etat, s, etat["annonce"]),
        "production": _total(etat["parcs"], prod),
        "risque": _risque(etat) if ouvert else None,
        "suite": _suite(etat) if ouvert and s + 1 < etat["nb_saisons"] else None,
        "loi": etat["loi"],
        "prix_max": _plafond(etat),
        "facture_salee": BL_CONFIG["facture_salee"],
        "parcs": etat["parcs"],
        "chantiers": etat["chantiers"],
        "fortunes": etat["fortunes"],
        "valides": etat["valides"],
        "suivants": etat["suivants"],
        "historique": etat["historique"],
        "cloture": etat["cloture"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "final": etat["final"],
        "delai": delai,
        "message": etat["message"],
    }


def bl_prive(etat, i):
    """Ce que le joueur i est seul a voir : son argent, son prix, ce qu il construit."""
    if not 0 <= i < etat["nb_joueurs"] or etat["phase"] == "fin":
        return None
    m = _M[etat["meteo"]] if i in etat["initie"] and etat["phase"] == "marche" else None
    return {"type": "bl_prive", "index": i, "saison": etat["saison"] + 1, "argent": etat["argent"][i],
            "prix": min(etat["prix"][i], _plafond(etat)),
            "construire": etat["ordres"].get(str(i), {}).get("construire"),
            "meteo": m and {"id": m["id"], "titre": m["titre"]}}


# =============================================================
# DEROULEMENT
# =============================================================
def _appeler(etat, prod, demande):
    """
    L ordre d appel des centrales, de la moins chere a la plus chere. Rend les offres
    ({joueur, energie, mw, prix, vendu}) et le prix de la derniere appelee.
    """
    couts, plafond = _couts(etat), _plafond(etat)
    offres = []
    for i, parc in enumerate(etat["parcs"]):
        for k, q in enumerate(parc):
            if q * prod[k]:
                offres.append({"joueur": i, "energie": k, "mw": q * prod[k], "vendu": 0,
                               "prix": 0 if _E[k].get("prioritaire") else max(couts[k], min(etat["prix"][i], plafond))})
    reste, prix = demande, 0
    for p in sorted({o["prix"] for o in offres}):
        # A prix egal, un MW chacun son tour, le plus pauvre d abord ; chez lui, le moins cher a produire d abord.
        libres = {}
        for o in sorted((o for o in offres if o["prix"] == p), key=lambda o: couts[o["energie"]]):
            libres.setdefault(o["joueur"], []).append(o)
        tour = sorted(libres, key=lambda i: (etat["fortunes"][i], i))
        while reste and tour:
            for i in list(tour):
                if not reste:
                    break
                o = next((o for o in libres[i] if o["vendu"] < o["mw"]), None)
                if o is None:
                    tour.remove(i)
                    continue
                o["vendu"] += 1
                reste -= 1
                prix = p
        if not reste:
            break
    offres.sort(key=lambda o: (o["prix"], o["vendu"] == 0, couts[o["energie"]], o["joueur"]))
    return offres, prix


def _cloturer(etat, ev, maintenant):
    n, s, doses = etat["nb_joueurs"], etat["saison"], etat["doses"]
    boit, raisons = [0] * n, [[] for _ in range(n)]

    def boire(i, dose, raison):
        if dose and not etat["partis"][i]:
            boit[i] += dose
            raisons[i].append(raison)

    # Les chantiers d avant d abord, puis ce qu on lance aujourd hui : le gaz tourne tout de suite.
    livres, lances = [], [None] * n
    for i in range(n):
        for c in etat["chantiers"][i]:
            c["reste"] -= 1
        k = etat["ordres"].get(str(i), {}).get("construire")
        if k is not None:
            etat["argent"][i] -= _achats(etat)[k]
            etat["chantiers"][i].append({"energie": k, "reste": _E[k]["delai"]})
            lances[i] = k
        for c in etat["chantiers"][i]:
            if c["reste"] == 0:
                etat["parcs"][i][c["energie"]] += 1
                livres.append({"joueur": i, "energie": c["energie"]})
        etat["chantiers"][i] = [c for c in etat["chantiers"][i] if c["reste"]]
    prod, demande, couts = _productions(s, etat["meteo"]), _demande(etat, s, etat["meteo"], bool(etat["pic"])), _couts(etat)
    production = _total(etat["parcs"], prod)
    offres, prix = _appeler(etat, prod, demande)
    panne = production < demande
    gains, vendus, fixeurs = [0] * n, [0] * n, []
    if panne:
        etat["pannes"] += 1
        for i in range(n):
            boire(i, doses["panne"], "panne")
        etat["message"] = f"BLACK-OUT ! Il manquait {demande - production} MW."
    else:
        for o in offres:
            gains[o["joueur"]] += o["vendu"] * ((prix if _E[o["energie"]].get("prioritaire") else o["prix"]) - couts[o["energie"]])
            vendus[o["joueur"]] += o["vendu"]
            if o["vendu"] and o["prix"] == prix and prix and o["joueur"] not in fixeurs:
                fixeurs.append(o["joueur"])
        for i in range(n):
            if not vendus[i]:
                boire(i, doses["invendu"], "invendu")
        for i in fixeurs:
            etat["fixes"][i] += 1
            if prix >= BL_CONFIG["facture_salee"]:
                boire(i, doses["salee"], "salee")
        etat["message"] = f"Prix de la saison : {prix} € le MW." if prix else "Trop de courant : le prix tombe à 0 €."
    for i in range(n):
        etat["argent"][i] += gains[i]
        etat["vendus"][i] += vendus[i]
        etat["meilleur"][i] = max(etat["meilleur"][i], gains[i])
        etat["gorgees"][i] += boit[i]
    etat["historique"].append(None if panne else prix)
    etat["fortunes"] = [_valeur(etat, i) for i in range(n)]
    m = _M[etat["meteo"]]
    etat["cloture"] = {"meteo": {k: m[k] for k in ("id", "titre", "texte")}, "juste": etat["meteo"] == etat["annonce"], "pic": etat["pic"],
                       "panne": panne, "demande": demande, "production": production, "par_centrale": prod, "couts": couts,
                       "prix": None if panne else prix, "offres": offres, "fixeurs": fixeurs, "gains": gains,
                       "vendus": vendus, "lances": lances, "livres": livres, "boit": boit, "raisons": raisons}
    etat.update(phase="cloture", ordres={}, initie=[], echeance=maintenant + _D["cloture"])
    ev.append(_tous({"type": "bl_cloture", "saison": s + 1, **etat["cloture"]}))


def _bilan(etat, maintenant):
    etat["phase"] = "bilan"
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    etat["echeance"] = maintenant + (_D["bilan"] if _presents(etat) else _D["absent"])


def _saison_suivante(etat, ev, maintenant):
    etat["saison"] += 1
    if etat["saison"] >= etat["nb_saisons"]:
        _terminer(etat, ev)
    else:
        _ouvrir_saison(etat, maintenant)


def bl_ordre(etat, i):
    """Le classement : la fortune, puis les MW vendus, puis le moins de gorgees."""
    return (-_valeur(etat, i), -etat["vendus"][i], etat["gorgees"][i])


def _terminer(etat, ev):
    n = etat["nb_joueurs"]
    etat["fortunes"] = [_valeur(etat, i) for i in range(n)]
    ordre = {i: bl_ordre(etat, i) for i in range(n)}
    classement = sorted(range(n), key=lambda i: (ordre[i], i))
    pire = min(etat["fortunes"])
    derniers = [i for i in range(n) if etat["fortunes"][i] == pire] if pire < max(etat["fortunes"]) else []
    gagnants = [i for i in range(n) if ordre[i] == ordre[classement[0]]]
    for i in derniers:
        etat["gorgees"][i] += etat["doses"]["fin_dernier"]

    def titre(valeurs):
        haut = max(valeurs)
        return [i for i in range(n) if haut > 0 and valeurs[i] == haut]
    etat["final"] = {
        "classement": classement,
        "gagnants": gagnants,
        "derniers": [{"joueur": i, "boit": etat["doses"]["fin_dernier"]} for i in derniers],
        "fixes": etat["fixes"],
        "fixeurs": titre(etat["fixes"]),
        "vendus": etat["vendus"],
        "fournisseurs": titre(etat["vendus"]),
        "meilleur": etat["meilleur"],
        "pannes": etat["pannes"],
    }
    etat.update(phase="fin", echeance=None, ordres={}, initie=[],
                message="Le plus riche : " + ", ".join(etat["noms"][i] for i in gagnants) + " !")
    ev.append(_tous({"type": "bl_fin", "final": etat["final"]}))


def bl_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : la saison en cours est la derniere."""
    ev = []
    if etat["phase"] == "fin":
        return ev
    if forcer or etat["phase"] == "attente":
        _terminer(etat, ev)
    else:
        etat["nb_saisons"] = etat["saison"] + 1
        if etat["phase"] == "marche":
            etat["message"] = "Temps écoulé : dernière saison !"
    etat["version"] += 1
    return ev


# =============================================================
# ACTIONS
# =============================================================
def _ordres(etat, ev, i, message, maintenant):
    """
    Le prix et le chantier voulus, gardes a chaque appui : si le temps passe, ils
    comptent. Rien ne part aux autres (pas de nouvelle version).
    """
    if etat["phase"] != "marche":
        return _erreur(i, "Le marché est fermé.")
    prix, k = message.get("prix"), message.get("construire")
    if not _entier(prix) or not 0 <= prix <= BL_CONFIG["prix_max"] or not (k is None or (_entier(k) and 0 <= k < _NB)):
        return _erreur(i, "Cet ordre ne veut rien dire.")
    if k is not None and _achats(etat)[k] > etat["argent"][i]:
        # La page se remet sur les derniers ordres acceptes.
        return _erreur(i, "Pas assez d'argent.") + [_prive(i, bl_prive(etat, i))]
    etat["prix"][i] = min(prix, _plafond(etat))
    etat["ordres"][str(i)] = {"construire": k}
    return [_prive(i, bl_prive(etat, i))]


def _valider(etat, ev, i, message, maintenant):
    if etat["phase"] != "marche":
        return _erreur(i, "Le marché est fermé.")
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
        _saison_suivante(etat, ev, maintenant)
    return ev


def bl_objet(etat, i, maintenant):
    """
    Grande Soiree, objet « La grenouille meteo » : la vraie meteo de la saison. Hors
    de BL_ACTIONS : seul jeux/objets.py l appelle, pour qui a l objet.
    """
    if etat["phase"] != "marche" or i in etat["initie"]:
        return _erreur(i, "Garde-le pour une saison ouverte.")
    etat["initie"].append(i)
    etat["version"] += 1
    return [_prive(i, bl_prive(etat, i))]


BL_ACTIONS = {
    "bl_ordres": _ordres,
    "bl_valider": _valider,
    "bl_suivant": _suivant,
}


def bl_action(etat, i, message, maintenant):
    fn = BL_ACTIONS.get(message.get("type"))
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
    presents = _presents(etat)
    if etat["phase"] == "marche":
        return [i for i in presents if not etat["valides"][i]]
    if etat["phase"] == "bilan":
        return [i for i in presents if not etat["suivants"][i]]
    return []


def _accelerer(etat, maintenant):
    """Tout le monde a valide : encore un instant pour se raviser, puis on ferme."""
    if etat["phase"] == "marche":
        etat["echeance"] = etat["fin_marche"] if _attendus(etat) else min(etat["fin_marche"], maintenant + _D["scelle"])


def bl_prochaine_echeance(etat):
    return etat["echeance"]


def bl_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev = []
    avant = etat["version"]
    if etat["phase"] == "marche":
        _cloturer(etat, ev, maintenant)
    elif etat["phase"] == "cloture":
        _bilan(etat, maintenant)
    elif etat["phase"] == "bilan":
        _saison_suivante(etat, ev, maintenant)
    else:                            # attente : personne n est revenu
        _terminer(etat, ev)
    etat["version"] = avant + 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def bl_ajouter_joueur(etat, nom, maintenant):
    """
    Un retardataire reprend la copie de l entreprise du dernier des presents : meme
    argent, memes centrales, memes chantiers. La ville grandit d une tete avec lui.
    """
    n = etat["nb_joueurs"]
    modele = min(_presents(etat) or range(n), key=lambda i: _valeur(etat, i))
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["valides"].append(False)
    etat["suivants"].append(etat["phase"] == "bilan")
    etat["prix"].append(0)
    etat["argent"].append(etat["argent"][modele])
    etat["parcs"].append(list(etat["parcs"][modele]))
    etat["chantiers"].append([dict(c) for c in etat["chantiers"][modele]])
    etat["fortunes"].append(_valeur(etat, n))
    for compte in ("gorgees", "fixes", "vendus", "meilleur"):
        etat[compte].append(0)
    if etat["cloture"]:
        for cle, v in (("gains", 0), ("vendus", 0), ("boit", 0), ("lances", None)):
            etat["cloture"][cle].append(v)
        etat["cloture"]["raisons"].append([])
    etat["version"] += 1
    if etat["phase"] == "attente":
        _ouvrir_saison(etat, maintenant)
    elif etat["phase"] == "marche":
        etat["fin_marche"] = max(etat["fin_marche"], maintenant + _D["premier"])
        _accelerer(etat, maintenant)
    etat["message"] = nom + " reprend une entreprise."


def bl_joueur_parti(etat, index, maintenant):
    """Ses centrales continuent de tourner, a son dernier prix : la ville compte dessus."""
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    if etat["phase"] == "marche" and not _attendus(etat):
        _accelerer(etat, maintenant)
    if etat["phase"] == "bilan" and not _attendus(etat):
        etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])


def bl_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    if etat["phase"] == "attente" and len(_presents(etat)) >= 2:
        _ouvrir_saison(etat, maintenant)
    elif etat["phase"] == "marche" and index in _attendus(etat):
        # Le temps de decider, deux fois par saison ; sinon il retrouve le chrono normal.
        if rallonge(etat, index, etat["saison"]):
            etat["fin_marche"] = max(etat["fin_marche"], maintenant + _D["retour"])
        etat["echeance"] = etat["fin_marche"]
