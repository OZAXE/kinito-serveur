"""
Moteur de regles de La Bourse du comptoir (acheter, vendre, mentir, prefixe br_).

Meme principe que pacte.py : moteur PUR, sans reseau ni horloge implicite (le
temps est passe en parametre). Chaque action prend l etat (un dict serialisable
en JSON) et renvoie la liste des messages a envoyer, au format
{"a": index ou None pour tous, "msg": {...}}. jeux/bourse.py diffuse br_etat
quand la version change. Chiffres : bourse_config.json.

Regles :
  - Six boissons ont un cours. Le plus riche a la fin gagne (argent + cave).
  - Phase « marche » : chacun recoit un tuyau secret sur la seance en cours,
    toujours vrai sauf krach (la pression de la table ne suffit pas a l inverser). Tout le monde achete et vend en meme temps, au cours
    affiche, dix bouteilles au plus en cave. C est ce plafond qui empeche le
    premier de s envoler : riche ou pas, on gagne au plus sur dix bouteilles.
  - Chacun peut lancer une rumeur, signee, vraie ou fausse. Chaque joueur qui
    la suit rapporte une commission a son auteur, plus grosse si c etait faux.
  - Phase « cloture » : les cours bougent. Mouvement tire au sort (celui des
    tuyaux) + pression des achats et des ventes de la table. Une boisson chere
    a plus de chances de baisser, une boisson bradee de monter.
  - Une rumeur est vraie si le cours a vraiment bouge dans ce sens : assez de
    monde qui y croit peut donc la rendre vraie. Fausse, ceux qui l ont suivie
    boivent ; et si personne ne l a crue, c est son auteur qui boit.
  - La surchauffe : le risque de krach, vu de tous, monte avec les achats de la
    table et redescend avec les ventes. Au krach, tous les cours sont divises par
    deux et qui avait des bouteilles boit. Un ou deux inities le savent avant.
  - Sous le plancher, le patron renfloue : personne n est jamais hors jeu.
  - Toutes les trois seances, une actu change une regle.
"""
import json
import os
import random

import suivi
from doses import lire_doses
from scrutin import rallonge

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "bourse_config.json"), encoding="utf-8") as _f:
    BR_CONFIG = json.load(_f)

BR_JOUEURS_MIN = BR_CONFIG["joueurs"]["min"]
BR_JOUEURS_MAX = BR_CONFIG["joueurs"]["max"]
_D = BR_CONFIG["delais"]
_G = BR_CONFIG["gorgees"]
_B = BR_CONFIG["boissons"]
_NB = len(_B)
SENS = ("monte", "baisse", "krach")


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


def _valeur(etat, i):
    """L argent, plus la cave au cours du moment."""
    return etat["argent"][i] + sum(q * p for q, p in zip(etat["cave"][i], etat["prix"]))


def _actu(etat, ident):
    return etat["actu"] is not None and etat["actu"]["id"] == ident


def _commissions(etat):
    """Ce que rapporte chaque joueur qui suit une rumeur. Plus si elle est fausse : sinon, dire vrai serait toujours mieux."""
    fois = 2 if _actu(etat, "pub") else 1
    return {k: v * fois for k, v in BR_CONFIG["commission"].items()}


def _entier(v):
    return isinstance(v, int) and not isinstance(v, bool)


# =============================================================
# CREATION
# =============================================================
def br_initialiser(noms, maintenant, seances=None, doses=None):
    n = len(noms)
    if not _entier(seances) or seances not in BR_CONFIG["seances"]["choix"]:
        seances = BR_CONFIG["seances"]["defaut"]
    actus = list(range(len(BR_CONFIG["actus"]["types"])))
    random.shuffle(actus)
    prix = [b["prix"] for b in _B]
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "nb_seances": seances,
        "seance": 0,
        "phase": "marche",
        "prix": prix,
        "historique": [[p] for p in prix],
        "mouvements": [0] * _NB,     # SECRET jusqu a la cloture
        "krach": False,              # SECRET jusqu a la cloture
        "tuyaux": {},                # str(joueur) -> ses tuyaux : SECRET
        "ordres": {},                # str(joueur) -> la cave qu il veut : SECRET
        "rumeurs": [],               # {joueur, boisson, sens} : public, dans l ordre
        "chaleur": 0,                # risque de krach affiche, en pourcent
        "actu": None,
        "actus": actus,              # ordre de tirage
        "argent": [BR_CONFIG["argent"]] * n,
        "cave": [[0] * _NB for _ in range(n)],
        "fortunes": [BR_CONFIG["argent"]] * n,
        "valides": [False] * n,
        "suivants": [False] * n,
        "gorgees": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "hausses": [0] * n,          # tuyaux a la hausse recus : chacun en a autant
        "bernes": [0] * n,           # joueurs trompes par ses rumeurs
        "vraies": [0] * n,
        "fausses": [0] * n,
        "meilleur": [0] * n,         # plus gros gain en une seance
        "flairs": [0] * n,           # krachs evites en vendant tout juste avant
        "cloture": None,             # le resultat de la seance
        "final": None,
        "echeance": None,
        "fin_marche": None,
        "message": "",
    }
    _ouvrir_seance(etat, maintenant)
    etat["echeance"] = etat["fin_marche"] = maintenant + _D["marche"] + _D["premier"]
    return etat


def _tirer_mouvements(etat):
    """Une boisson chere baisse plus souvent, une boisson bradee monte plus souvent."""
    m, q = BR_CONFIG["mouvements"], BR_CONFIG["prix"]
    fois = 2 if _actu(etat, "folle") else 1
    for _ in range(40):
        res = []
        for p in etat["prix"]:
            haut = max(m["bord"], min(1 - m["bord"], 0.5 - m["rappel"] * (p - q["normal"])))
            # Au plancher ou au plafond, un seul sens est possible : un tuyau reste toujours vrai.
            haut = 1 if p < q["min"] + m["moyen"] else 0 if p > q["max"] - m["moyen"] else haut
            force = random.choices([m["petit"], m["moyen"], m["gros"]], m["poids"])[0]
            res.append(fois * (force if random.random() < haut else -force))
        # De quoi faire les deux sortes de tuyaux (juste apres un krach, tout peut etre au plancher).
        if max(res) >= m["moyen"] and min(res) <= -m["moyen"]:
            break
    if max(map(abs, res)) < m["moyen"]:
        res[min(range(_NB), key=lambda b: etat["prix"][b])] = m["moyen"]
    return res


def _tuyau(etat, b):
    return {"boisson": b, "sens": "monte" if etat["mouvements"][b] > 0 else "baisse",
            "fort": abs(etat["mouvements"][b]) >= BR_CONFIG["mouvements"]["gros"] * (2 if _actu(etat, "folle") else 1)}


def _distribuer_tuyaux(etat, presents):
    """
    La moitie des tuyaux annonce une hausse, l autre une baisse, et ceux qui ont eu le
    moins de hausses jusqu ici passent d abord : le hasard des tuyaux s egalise.
    """
    grands = [b for b in range(_NB) if abs(etat["mouvements"][b]) >= BR_CONFIG["mouvements"]["moyen"]]
    hauts = [b for b in grands if etat["mouvements"][b] > 0]
    bas = [b for b in grands if etat["mouvements"][b] < 0]
    random.shuffle(hauts), random.shuffle(bas)
    ordre = sorted(presents, key=lambda i: (etat["hausses"][i], random.random()))
    moitie = (len(ordre) + random.randint(0, 1)) // 2
    etat["tuyaux"] = {}
    for k, i in enumerate(ordre):
        monte = k < moitie
        liste, autre = (hauts or bas, bas or hauts) if monte else (bas or hauts, hauts or bas)
        recus = [_tuyau(etat, liste[k % len(liste)])]
        if _actu(etat, "double"):
            recus.append(_tuyau(etat, next((b for b in autre[k % len(autre):] + autre + grands
                                            if b != recus[0]["boisson"]), recus[0]["boisson"])))
        etat["hausses"][i] += recus[0]["sens"] == "monte"
        etat["tuyaux"][str(i)] = recus
    if etat["krach"]:
        for i in random.sample(presents, 2 if len(presents) >= BR_CONFIG["chaleur"]["inities_des"] else 1):
            etat["tuyaux"][str(i)] = [{"boisson": None, "sens": "krach", "fort": True}]


def _ouvrir_seance(etat, maintenant):
    n = etat["nb_joueurs"]
    presents = _presents(etat)
    etat.update(ordres={}, rumeurs=[], tuyaux={}, actu=None, cloture=None, krach=False, mouvements=[0] * _NB,
                valides=[False] * n, suivants=[False] * n)
    if len(presents) < 2:
        etat.update(phase="attente", echeance=maintenant + _D["attente"],
                    message="Il faut être deux pour faire un marché. On attend du monde.")
        return
    numero, a = etat["seance"] + 1, BR_CONFIG["actus"]
    if numero % a["tous_les"] == 0:
        etat["actu"] = dict(a["types"][etat["actus"][(numero // a["tous_les"] - 1) % len(etat["actus"])]], boisson=None)
        if etat["actu"]["id"] == "happy":
            b = random.choice(sorted(range(_NB), key=lambda x: -etat["prix"][x])[:3])
            etat["prix"][b] = max(BR_CONFIG["prix"]["min"], etat["prix"][b] - a["remise"])
            etat["actu"].update(boisson=b, texte=f"{_B[b]['le']} perd {a['remise']} € avant l'ouverture. À saisir ?")
            etat["fortunes"] = [_valeur(etat, i) for i in range(n)]
    etat["mouvements"] = _tirer_mouvements(etat)
    etat["krach"] = random.random() * 100 < etat["chaleur"]
    _distribuer_tuyaux(etat, presents)
    etat["phase"] = "marche"
    etat["echeance"] = etat["fin_marche"] = maintenant + _D["marche"]
    etat["message"] = ("Dernière séance !" if numero == etat["nb_seances"] else
                       "Le marché ouvre : lis ton tuyau." if numero == 1 else "Achetez, vendez, mentez.")


# =============================================================
# ETAT PUBLIC
# =============================================================
def br_etat_public(etat, maintenant):
    delai = None
    if etat["echeance"] is not None:
        delai = max(0, round(etat["echeance"] - maintenant))
    return {
        "type": "br_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": etat["phase"],
        "seance": min(etat["seance"] + 1, etat["nb_seances"]),
        "nb_seances": etat["nb_seances"],
        "boissons": _B,
        "prix": etat["prix"],
        "historique": etat["historique"],
        "chaleur": etat["chaleur"],
        "actu": etat["actu"],
        "rumeurs": etat["rumeurs"],
        "commission": _commissions(etat),
        "cave_max": BR_CONFIG["cave"],
        "plancher": BR_CONFIG["plancher"],
        "fortunes": etat["fortunes"],
        "valides": etat["valides"],
        "suivants": etat["suivants"],
        "vraies": etat["vraies"],
        "fausses": etat["fausses"],
        "cloture": etat["cloture"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "final": etat["final"],
        "delai": delai,
        "message": etat["message"],
    }


def br_prive(etat, i):
    """Ce que le joueur i est seul a voir : son argent, sa cave, son tuyau, ses ordres."""
    if not 0 <= i < etat["nb_joueurs"] or etat["phase"] == "fin":
        return None
    return {"type": "br_prive", "index": i, "seance": etat["seance"] + 1, "argent": etat["argent"][i],
            "cave": etat["cave"][i], "tuyaux": etat["tuyaux"].get(str(i), []),
            "ordres": etat["ordres"].get(str(i), etat["cave"][i])}


# =============================================================
# DEROULEMENT
# =============================================================
def _suivre(etat, r, avant):
    """Qui a agi dans le sens de cette rumeur pendant la seance (son auteur ne compte pas)."""
    res = []
    for i in range(etat["nb_joueurs"]):
        if i == r["joueur"]:
            continue
        if r["sens"] == "krach":
            suivi_ = sum(etat["cave"][i]) * 2 <= sum(avant[i]) > 1      # vendre une bouteille, ce n est pas fuir
        else:
            ecart = etat["cave"][i][r["boisson"]] - avant[i][r["boisson"]]
            suivi_ = ecart > 0 if r["sens"] == "monte" else ecart < 0
        if suivi_:
            res.append(i)
    return res


def _cloturer(etat, ev, maintenant):
    n, doses, q = etat["nb_joueurs"], etat["doses"], BR_CONFIG["pression"]
    presents = _presents(etat)
    prix, avant = list(etat["prix"]), [list(c) for c in etat["cave"]]
    depart = [_valeur(etat, i) for i in range(n)]
    boit, raisons = [0] * n, [[] for _ in range(n)]

    def boire(i, dose, raison):
        if dose and not etat["partis"][i]:
            boit[i] += dose
            raisons[i].append(raison)

    for cle, ordre in etat["ordres"].items():
        i = int(cle)
        etat["argent"][i] -= sum((v - a) * p for v, a, p in zip(ordre, avant[i], prix))
        etat["cave"][i] = list(ordre)
    nets = [sum(etat["cave"][i][b] - avant[i][b] for i in range(n)) for b in range(_NB)]
    monde = max(1, len(presents))
    pression = [max(-q["max"], min(q["max"], round(x / monde * q["bouteilles"]))) for x in nets]
    mini, maxi = BR_CONFIG["prix"]["min"], BR_CONFIG["prix"]["max"]
    if etat["krach"]:
        etat["prix"] = [max(mini, p // 2) for p in prix]
    else:
        etat["prix"] = [max(mini, min(maxi, p + m + x)) for p, m, x in zip(prix, etat["mouvements"], pression)]
    ecarts = [b - a for a, b in zip(prix, etat["prix"])]
    for h, p in zip(etat["historique"], etat["prix"]):
        h.append(p)

    # Les rumeurs : jugees sur ce que la table voit, pas sur le tirage.
    tarifs = _commissions(etat)
    rumeurs = []
    for r in etat["rumeurs"]:
        j = r["joueur"]
        vraie = etat["krach"] if r["sens"] == "krach" else ecarts[r["boisson"]] * (1 if r["sens"] == "monte" else -1) > 0
        suiveurs = _suivre(etat, r, avant)
        commission = tarifs["vraie" if vraie else "fausse"] * len(suiveurs)
        etat["argent"][j] += commission
        etat["vraies" if vraie else "fausses"][j] += 1
        if not vraie:
            etat["bernes"][j] += len(suiveurs)
            for i in suiveurs:
                boire(i, doses["berne"], "berne")
            if not suiveurs:
                boire(j, doses["menteur"], "menteur")
        rumeurs.append(dict(r, vraie=vraie, suiveurs=suiveurs, commission=commission))

    if etat["krach"]:
        for i in range(n):
            if sum(etat["cave"][i]):
                boire(i, doses["krach"], "krach")
            elif sum(avant[i]) * 2 >= BR_CONFIG["cave"]:
                etat["flairs"][i] += 1
    gains = [_valeur(etat, i) - depart[i] for i in range(n)]
    renfloues = []
    for i in presents:
        manque = BR_CONFIG["plancher"] - _valeur(etat, i)
        if manque > 0:
            etat["argent"][i] += manque
            renfloues.append(i)
            boire(i, doses["renfloue"], "renfloue")
    for i in range(n):
        etat["gorgees"][i] += boit[i]
        etat["meilleur"][i] = max(etat["meilleur"][i], gains[i])
    etat["fortunes"] = [_valeur(etat, i) for i in range(n)]

    c = BR_CONFIG["chaleur"]
    if etat["krach"]:
        etat["chaleur"] = 0
        etat["message"] = "KRACH ! Tous les cours sont divisés par deux."
    else:
        if etat["seance"] + 2 >= c["debut"]:
            etat["chaleur"] += c["par_seance"]
        etat["chaleur"] = max(0, min(c["max"], etat["chaleur"] + round(c["par_bouteille"] * sum(nets) / monde)))
        fort = max(range(_NB), key=lambda b: abs(ecarts[b]))
        etat["message"] = f"{_B[fort]['le']} {'prend' if ecarts[fort] > 0 else 'perd'} {abs(ecarts[fort])} €."
    etat["cloture"] = {"avant": prix, "ecarts": ecarts, "pression": pression, "krach": etat["krach"], "rumeurs": rumeurs,
                       "gains": gains, "boit": boit, "raisons": raisons, "renfloues": renfloues}
    etat.update(phase="cloture", ordres={}, tuyaux={}, echeance=maintenant + _D["cloture"])
    ev.append(_tous({"type": "br_cloture", "seance": etat["seance"] + 1, **etat["cloture"]}))


def _bilan(etat, maintenant):
    etat["phase"] = "bilan"
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    etat["echeance"] = maintenant + (_D["bilan"] if _presents(etat) else _D["absent"])


def _seance_suivante(etat, ev, maintenant):
    etat["seance"] += 1
    if etat["seance"] >= etat["nb_seances"]:
        _terminer(etat, ev)
    else:
        _ouvrir_seance(etat, maintenant)


def br_ordre(etat, i):
    """Le classement : la fortune, puis les joueurs bernes, puis le moins de gorgees."""
    return (-_valeur(etat, i), -etat["bernes"][i], etat["gorgees"][i])


def _terminer(etat, ev):
    n = etat["nb_joueurs"]
    etat["fortunes"] = [_valeur(etat, i) for i in range(n)]
    ordre = {i: br_ordre(etat, i) for i in range(n)}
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
        "bernes": etat["bernes"],
        "baratineurs": titre(etat["bernes"]),
        "flairs": titre(etat["flairs"]),
        "meilleur": etat["meilleur"],
        "coups": titre(etat["meilleur"]),
    }
    etat.update(phase="fin", echeance=None, ordres={}, tuyaux={}, krach=False, mouvements=[0] * _NB,
                message="Le plus riche : " + ", ".join(etat["noms"][i] for i in gagnants) + " !")
    ev.append(_tous({"type": "br_fin", "final": etat["final"]}))


def br_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : la seance en cours est la derniere."""
    ev = []
    if etat["phase"] == "fin":
        return ev
    if forcer or etat["phase"] == "attente":
        _terminer(etat, ev)
    else:
        etat["nb_seances"] = etat["seance"] + 1
        if etat["phase"] == "marche":
            etat["message"] = "Temps écoulé : dernière séance !"
    etat["version"] += 1
    return ev


# =============================================================
# ACTIONS
# =============================================================
def _ordres(etat, ev, i, message, maintenant):
    """
    La cave voulue a la fin de la seance, gardee a chaque appui : si le temps passe, elle
    compte. Rien ne part aux autres (pas de nouvelle version).
    """
    if etat["phase"] != "marche":
        return _erreur(i, "Le marché est fermé.")
    cave = message.get("cave")
    maxi = BR_CONFIG["cave"]
    if not isinstance(cave, list) or len(cave) != _NB or not all(_entier(q) and 0 <= q <= maxi for q in cave):
        return _erreur(i, "Cet ordre ne veut rien dire.")
    cout = sum((v - a) * p for v, a, p in zip(cave, etat["cave"][i], etat["prix"]))
    refus = None
    if sum(cave) > maxi:
        refus = f"Ta cave est pleine : {maxi} bouteilles au plus."
    elif cout > etat["argent"][i]:
        refus = "Pas assez d'argent."
    if refus:
        # La page se remet sur les derniers ordres acceptes.
        return _erreur(i, refus) + [_prive(i, br_prive(etat, i))]
    etat["ordres"][str(i)] = list(cave)
    return [_prive(i, br_prive(etat, i))]


def _valider(etat, ev, i, message, maintenant):
    if etat["phase"] != "marche":
        return _erreur(i, "Le marché est fermé.")
    oui = message.get("oui", True) is True
    if etat["valides"][i] == oui:
        return []
    etat["valides"][i] = oui
    _accelerer(etat, maintenant)
    return ev


def _rumeur(etat, ev, i, message, maintenant):
    if etat["phase"] != "marche":
        return _erreur(i, "Le marché est fermé.")
    if any(r["joueur"] == i for r in etat["rumeurs"]):
        return _erreur(i, "Une seule rumeur par séance.")
    sens, b = message.get("sens"), message.get("boisson")
    if sens not in SENS or (sens != "krach" and not (_entier(b) and 0 <= b < _NB)):
        return _erreur(i, "Choisis une boisson et un sens.")
    etat["rumeurs"].append({"joueur": i, "boisson": None if sens == "krach" else b, "sens": sens})
    # Que les autres aient le temps de la lire.
    etat["echeance"] = max(etat["echeance"], min(etat["fin_marche"], maintenant + _D["scelle"] * 2))
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] != "bilan" or etat["suivants"][i]:
        return []
    etat["suivants"][i] = True
    if not _attendus(etat):
        _seance_suivante(etat, ev, maintenant)
    return ev


def br_objet(etat, i, maintenant):
    """
    Grande Soiree, objet « Le carnet d adresses » : un tuyau de plus. Hors de
    BR_ACTIONS : seul jeux/objets.py l appelle, pour qui a l objet.
    """
    miens = etat["tuyaux"].get(str(i))
    if etat["phase"] != "marche" or not miens:
        return _erreur(i, "Garde-le pour une séance ouverte.")
    connus = [t["boisson"] for t in miens]
    libres = [b for b in range(_NB) if b not in connus]
    fort = max(abs(etat["mouvements"][b]) for b in libres)
    miens.append(_tuyau(etat, random.choice([b for b in libres if abs(etat["mouvements"][b]) == fort])))
    etat["version"] += 1
    return [_prive(i, br_prive(etat, i))]


BR_ACTIONS = {
    "br_ordres": _ordres,
    "br_valider": _valider,
    "br_rumeur": _rumeur,
    "br_suivant": _suivant,
}


def br_action(etat, i, message, maintenant):
    fn = BR_ACTIONS.get(message.get("type"))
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
    """Tout le monde a valide : encore un instant pour se raviser, puis la cloche sonne."""
    if etat["phase"] == "marche":
        etat["echeance"] = etat["fin_marche"] if _attendus(etat) else min(etat["fin_marche"], maintenant + _D["scelle"])


def br_prochaine_echeance(etat):
    return etat["echeance"]


def br_expirer(etat, maintenant):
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
        _seance_suivante(etat, ev, maintenant)
    else:                            # attente : personne n est revenu
        _terminer(etat, ev)
    etat["version"] = avant + 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def br_ajouter_joueur(etat, nom, maintenant):
    """Un retardataire arrive avec la fortune du dernier des presents, en argent, et joue tout de suite."""
    fortunes = [_valeur(etat, i) for i in _presents(etat)] or [BR_CONFIG["argent"]]
    i = etat["nb_joueurs"]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["valides"].append(False)
    etat["suivants"].append(etat["phase"] == "bilan")
    etat["argent"].append(min(fortunes))
    etat["fortunes"].append(min(fortunes))
    etat["cave"].append([0] * _NB)
    etat["hausses"].append(min(etat["hausses"]))
    for compte in ("gorgees", "bernes", "vraies", "fausses", "meilleur", "flairs"):
        etat[compte].append(0)
    if etat["cloture"]:
        etat["cloture"]["gains"].append(0)
        etat["cloture"]["boit"].append(0)
        etat["cloture"]["raisons"].append([])
    etat["version"] += 1
    if etat["phase"] == "attente":
        _ouvrir_seance(etat, maintenant)
    elif etat["phase"] == "marche":
        grands = [b for b in range(_NB) if abs(etat["mouvements"][b]) >= BR_CONFIG["mouvements"]["moyen"]]
        etat["tuyaux"][str(i)] = [_tuyau(etat, random.choice(grands))]
        etat["hausses"][i] += etat["tuyaux"][str(i)][0]["sens"] == "monte"
        etat["fin_marche"] = max(etat["fin_marche"], maintenant + _D["premier"])
        _accelerer(etat, maintenant)
    etat["message"] = nom + " entre sur le marché."


def br_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    if etat["phase"] == "marche" and not _attendus(etat):
        _accelerer(etat, maintenant)
    if etat["phase"] == "bilan" and not _attendus(etat):
        etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])


def br_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    if etat["phase"] == "attente" and len(_presents(etat)) >= 2:
        _ouvrir_seance(etat, maintenant)
    elif etat["phase"] == "marche" and index in _attendus(etat):
        # Le temps de passer ses ordres, deux fois par seance ; sinon il retrouve le chrono normal.
        if rallonge(etat, index, etat["seance"]):
            etat["fin_marche"] = max(etat["fin_marche"], maintenant + _D["retour"])
        etat["echeance"] = etat["fin_marche"]
