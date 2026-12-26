"""
Moteur de regles du Casse (braquer ensemble, puis se partager le butin, prefixe ca_).

Meme principe que bourse.py : moteur PUR, sans reseau ni horloge implicite (le
temps est passe en parametre). Chaque action prend l etat (un dict serialisable
en JSON) et renvoie la liste des messages a envoyer, au format
{"a": index ou None pour tous, "msg": {...}}. jeux/casse.py diffuse ca_etat
quand la version change. Chiffres : casse_config.json.

Regles, pour chaque coup :
  - Chacun a un role (vu de tous) et un objectif (secret, juge a la fin du coup).
  - Phase « salle », trois fois : deux a quatre obstacles, chacun avec un lot et une
    force a reunir. Personne ne voit toutes les forces : il faut se parler. Chacun
    se place (vu de tous), puis bosse ou se sert (secret). Bosser est paye une
    brique. Se servir en met trois en poche et retire un point de force a l obstacle.
  - Phase « obstacles » : force reunie, le lot rejoint la table. Sinon la jauge de
    police monte. Le nombre de voleurs se voit, jamais leur nom. Un plan ou tout
    passe existe toujours : la force demandee part d une vraie repartition.
  - Phase « fouille » : chacun montre un suspect. Le plus montre (deux voix au
    moins) est fouille. Coupable : sa poche revient sur la table et il boit.
    Innocent : il est dedommage, et ceux qui l ont montre boivent.
  - Phase « partage », par tours : chacun montre un lot en meme temps. A plusieurs
    sur le meme, celui qui a le moins l emporte ; a egalite, c est la bagarre et
    personne ne l a, et le bruit fait monter la jauge. Jauge pleine : la police
    arrive, ce qui reste sur la table est perdu. Un pince ne touche a rien au
    premier tour : sans ca, se servir payait toujours.
  - Jauge pleine avant le partage : le coup est rate, poches et objectifs ne valent
    rien. Seul le travail honnete reste paye : saboter pour garder son avance coute.
  - Le plus de briques a la fin gagne ; puis celui qui a le plus bosse.
"""
import json
import os
import random

import suivi
from doses import lire_doses
from scrutin import rallonge

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "casse_config.json"), encoding="utf-8") as _f:
    CA_CONFIG = json.load(_f)

CA_JOUEURS_MIN = CA_CONFIG["joueurs"]["min"]
CA_JOUEURS_MAX = CA_CONFIG["joueurs"]["max"]
_D = CA_CONFIG["delais"]
_G = CA_CONFIG["gorgees"]
_O = CA_CONFIG["objectifs"]
_ROLES = CA_CONFIG["roles"]
_TYPES = [t["id"] for t in CA_CONFIG["types"]]
_LOTS = {x["id"]: x for x in CA_CONFIG["lots"]}
RIEN = -1               # ne montrer personne, ne prendre aucun lot


# =============================================================
# OUTILS
# =============================================================
def _tous(msg):
    return {"a": None, "msg": msg}


def _prive(i, msg):
    return {"a": i, "msg": msg}


def _erreur(i, texte):
    return [_prive(i, {"type": "erreur", "message": texte})]


def _entier(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _presents(etat):
    return [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i]]


def _joueurs(etat):
    """Les presents qui sont du coup (un arrivant tardif attend le suivant)."""
    return [i for i in _presents(etat) if etat["dedans"][i]]


def _palier(table, n):
    """La valeur du plus grand palier qui ne depasse pas n."""
    return table[str(max([int(k) for k in table if int(k) <= n], default=min(map(int, table))))]


def _cible(etat, ident):
    return etat["cible"]["id"] == ident


def _larcin(etat):
    return CA_CONFIG["larcin"] + _cible(etat, "bijouterie")


def _nb_fouilles(etat):
    return _palier(CA_CONFIG["fouilles"], len(_joueurs(etat))) + _cible(etat, "commissariat")


def _force(etat, i, type_):
    return 2 if _ROLES[etat["roles"][i]]["type"] == type_ else 1


def _sac(etat, i):
    """Ce qu il a pris au partage, vu de tous (la poche, elle, reste secrete)."""
    return sum(x["valeur"] for x in etat["sacs"][i])


# =============================================================
# CREATION
# =============================================================
def ca_initialiser(noms, maintenant, coups=None, doses=None):
    n = len(noms)
    if not _entier(coups) or coups not in CA_CONFIG["coups"]["choix"]:
        coups = CA_CONFIG["coups"]["defaut"]
    cibles = list(range(1, len(CA_CONFIG["cibles"])))
    random.shuffle(cibles)
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "nb_coups": coups,
        "coup": 0,
        "cibles": [0] + cibles,      # le premier coup est toujours sans surprise
        "cible": None,
        "phase": "salle",
        "salle": 0,
        "presse": False,             # Grande Soiree, temps ecoule : cette salle est la derniere
        "plan": [],                  # les obstacles des trois salles
        "obstacles": [],             # ceux de la salle en cours ; « besoin » est SECRET jusqu au resultat
        "traces": [],                # ce que la table a vu, salle par salle
        "jauge": 0,
        "jauge_max": 0,
        "roles": [0] * n,
        "objectifs": [None] * n,     # SECRET jusqu au bilan
        "indices": [[] for _ in range(n)],   # obstacles dont il connait la force : SECRET
        "dedans": [True] * n,
        "postes": [None] * n,        # public
        "choix": [None] * n,         # « bosser » ou « servir » : SECRET
        "poches": [0] * n,           # SECRET jusqu a la fouille ou au bilan
        "larcins": [0] * n,          # SECRET, de ce coup
        "boulots": [0] * n,          # SECRET, de ce coup
        "montres": [None] * n,       # le suspect, puis le lot : SECRET jusqu a la revelation
        "verdict": None,
        "table": [],                 # les lots a partager
        "tour": 0,
        "mains": None,
        "sacs": [[] for _ in range(n)],
        "bagarres": [0] * n,
        "suspects": [None] * n,      # qui il a montre a la fouille
        "suivants": [False] * n,
        "bilan": None,
        "points": [0] * n,
        "travail": [0] * n,
        "gorgees": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "discrets": [0] * n,         # larcins jamais trouves, sur la partie
        "reussis": [0] * n,          # objectifs remplis
        "meilleur": [0] * n,         # plus gros gain en un coup
        "final": None,
        "echeance": None,
        "fin_phase": None,
        "message": "",
    }
    _ouvrir_coup(etat, maintenant)
    etat["echeance"] = etat["fin_phase"] = etat["fin_phase"] + _D["premier"]
    return etat


def _tirer_roles(etat, presents):
    """Des roles differents tant qu il y en a ; les specialistes d abord, le guetteur ensuite."""
    n = etat["nb_joueurs"]
    paquet = []
    while len(paquet) < n:
        lot = list(range(len(_ROLES)))
        random.shuffle(lot)
        paquet += lot
    ordre = presents + [i for i in range(n) if i not in presents]
    for i, r in zip(ordre, paquet):
        etat["roles"][i] = r


def _tirer_objectifs(etat, presents):
    """Un objectif chacun, tous differents ; ceux qui visent quelqu un visent un present."""
    n = etat["nb_joueurs"]
    genres = sorted({o["genre"] for salle in etat["plan"] for o in salle})
    total = sum(map(len, etat["plan"]))
    paquet = [("lot", g) for g in genres] + [(x, None) for x in ("gros", "klepto", "flair", "martyr", "calme", "deux")]
    if len(presents) >= _O["taupe"]["des"]:
        paquet.append(("taupe", None))
    paquet += [(x, "joueur") for x in ("rival", "ami", "jaloux")] * 2
    random.shuffle(paquet)
    etat["objectifs"] = [None] * n
    for i in range(n):
        ident, sur = paquet[i % len(paquet)]
        o = {"id": ident, "points": _O[ident]["points"], "joueur": None, "genre": None}
        if sur == "joueur":
            o["joueur"] = random.choice([j for j in presents if j != i])
        elif ident == "lot":
            o["genre"] = sur
        elif ident == "taupe":
            o["seuil"] = max(2, round(total * _O["taupe"]["part"]))
        qui = "" if o["joueur"] is None else etat["noms"][o["joueur"]]
        o["texte"] = {
            "lot": lambda: f"Repars du partage avec {_LOTS[sur]['un']}.",
            "gros": lambda: "Repars avec le plus gros lot du partage.",
            "rival": lambda: f"Au partage, prends plus que {qui}.",
            "ami": lambda: f"{qui} doit prendre au moins {_O['ami']['seuil']} briques au partage.",
            "jaloux": lambda: f"{qui} ne doit rien avoir au partage.",
            "klepto": lambda: f"Sers-toi au moins {_O['klepto']['seuil']} fois sans te faire fouiller.",
            "flair": lambda: "À la fouille, montre quelqu'un qui s'est vraiment servi.",
            "martyr": lambda: "Fais-toi fouiller sans avoir rien pris.",
            "taupe": lambda: f"Fais rater au moins {o['seuil']} obstacles, sans que la police arrive avant le partage.",
            "calme": lambda: "Repars avec au moins un lot, sans aucune bagarre.",
            "deux": lambda: "Repars du partage avec au moins deux lots.",
        }[ident]()
        etat["objectifs"][i] = o


def _attendre(etat, maintenant):
    etat.update(phase="attente", echeance=maintenant + _D["attente"],
                message="Il faut être deux pour un braquage. On attend du monde.")


def _ouvrir_coup(etat, maintenant):
    n, presents = etat["nb_joueurs"], _presents(etat)
    etat.update(plan=[], obstacles=[], traces=[], table=[], tour=0, salle=0, verdict=None, mains=None, bilan=None,
                postes=[None] * n, choix=[None] * n, poches=[0] * n, larcins=[0] * n, boulots=[0] * n,
                montres=[None] * n, suspects=[None] * n, sacs=[[] for _ in range(n)], bagarres=[0] * n,
                suivants=[False] * n, indices=[[] for _ in range(n)], dedans=[False] * n)
    etat["cible"] = CA_CONFIG["cibles"][etat["cibles"][etat["coup"] % len(etat["cibles"])]]
    if len(presents) < 2:
        return _attendre(etat, maintenant)
    nb, v = _palier(CA_CONFIG["obstacles"], len(presents)), CA_CONFIG["valeur"]
    for s in range(CA_CONFIG["salles"]):
        etat["plan"].append([{"type": t, "genre": random.choice(list(_LOTS)),
                              "valeur": random.randint(v["min"], v["max"]) + 2 * _cible(etat, "casino")}
                             for t in random.sample(_TYPES, nb)])
    etat["jauge_max"] = CA_CONFIG["jauge"][str(nb)]
    etat["jauge"] = int(_cible(etat, "villa"))
    _tirer_roles(etat, presents)
    _tirer_objectifs(etat, presents)
    _ouvrir_salle(etat, maintenant)


def _exiger(etat, joueurs):
    """
    La force demandee a chaque obstacle : on repartit les presents pour de vrai (les
    specialistes plutot a leur place), puis on enleve une petite marge. Le plan
    parfait existe donc toujours, et la marge laisse parfois passer un voleur.
    """
    obstacles = etat["obstacles"]
    groupes = [[] for _ in obstacles]
    for i in random.sample(joueurs, len(joueurs)):
        vides = [k for k, g in enumerate(groupes) if not g]
        siens = [k for k, o in enumerate(obstacles) if _force(etat, i, o["type"]) == 2]
        if siens and (not groupes[siens[0]] or random.random() < 0.6):
            groupes[siens[0]].append(i)
        else:
            petit = min(map(len, groupes))
            groupes[random.choice(vides or [k for k, g in enumerate(groupes) if len(g) <= petit + 1])].append(i)
    forces = [sum(_force(etat, i, o["type"]) for i in g) for o, g in zip(obstacles, groupes)]
    for _ in range(random.randint(0, _palier(CA_CONFIG["marge"], len(joueurs)))):
        k = max(range(len(forces)), key=lambda x: (forces[x], random.random()))
        forces[k] = max(1, forces[k] - 1)
    for o, f in zip(obstacles, forces):
        o["besoin"] = max(1, f)


def _ouvrir_salle(etat, maintenant):
    n, joueurs = etat["nb_joueurs"], _presents(etat)
    if len(joueurs) < 2:
        return _attendre(etat, maintenant)
    for i in joueurs:
        etat["dedans"][i] = True
    etat.update(postes=[None] * n, choix=[None] * n, indices=[[] for _ in range(n)],
                obstacles=[dict(o, besoin=0) for o in etat["plan"][etat["salle"]]])
    _exiger(etat, joueurs)
    nb = len(etat["obstacles"])
    # Chaque force est connue de quelqu un, et les indices sont repartis a egalite.
    ordre = random.sample(range(nb), nb)
    for k, i in enumerate(random.sample(joueurs, len(joueurs))):
        etat["indices"][i] = [ordre[k % nb]]
        if _ROLES[etat["roles"][i]]["id"] == "guetteur" or len(joueurs) < nb:
            etat["indices"][i].append(ordre[(k + 1) % nb])
    etat["phase"] = "salle"
    etat["echeance"] = etat["fin_phase"] = maintenant + (_D["salle"] // 2 if _cible(etat, "train") else _D["salle"])
    etat["message"] = ("Dites ce que vous savez, et répartissez-vous." if etat["salle"] == 0 else
                       "Dernière salle avant le partage." if etat["salle"] == CA_CONFIG["salles"] - 1 else "On continue, sans bruit.")


# =============================================================
# ETAT PUBLIC
# =============================================================
def ca_etat_public(etat, maintenant):
    delai = None if etat["echeance"] is None else max(0, round(etat["echeance"] - maintenant))
    ouvert = etat["phase"] in ("salle", "attente")
    return {
        "type": "ca_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "dedans": etat["dedans"],
        "phase": etat["phase"],
        "coup": min(etat["coup"] + 1, etat["nb_coups"]),
        "nb_coups": etat["nb_coups"],
        "cible": etat["cible"],
        "salle": etat["salle"] + 1,
        "nb_salles": CA_CONFIG["salles"],
        "types": CA_CONFIG["types"],
        "lots": CA_CONFIG["lots"],
        "roles": [_ROLES[r] for r in etat["roles"]],
        # En salle, ni la force demandee, ni un champ qui dirait qui se sert.
        "obstacles": [{c: v for c, v in o.items() if not (ouvert and c == "besoin")} for o in etat["obstacles"]],
        "traces": etat["traces"],
        "jauge": etat["jauge"],
        "jauge_max": etat["jauge_max"],
        "postes": etat["postes"],
        "prets": _prets(etat),
        "punis": [i for i in range(etat["nb_joueurs"]) if _puni(etat, i)],
        "larcin": _larcin(etat),
        "dedommagement": CA_CONFIG["dedommagement"],
        "salaire": CA_CONFIG["salaire"],
        "nb_fouilles": _nb_fouilles(etat),
        "verdict": etat["verdict"],
        "table": etat["table"],
        "tour": etat["tour"],
        "mains": etat["mains"],
        "sacs": etat["sacs"],
        "bilan": etat["bilan"],
        "points": etat["points"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "final": etat["final"],
        "delai": delai,
        "message": etat["message"],
    }


def _puni(etat, i):
    """Pris la main dans le sac a la fouille : il regarde le premier tour du partage."""
    return etat["phase"] == "partage" and etat["tour"] == 1 and etat["verdict"] is not None and any(
        f["joueur"] == i and f["coupable"] for f in etat["verdict"]["fouilles"])


def _prets(etat):
    if etat["phase"] == "salle":
        return [c is not None for c in etat["choix"]]
    if etat["phase"] in ("fouille", "partage"):
        return [m is not None for m in etat["montres"]]
    return list(etat["suivants"])


def ca_prive(etat, i):
    """Ce que le joueur i est seul a voir : son objectif, ce qu il a repere, son choix, sa poche."""
    if not 0 <= i < etat["nb_joueurs"] or etat["phase"] == "fin":
        return None
    return {"type": "ca_prive", "index": i, "coup": etat["coup"] + 1, "salle": etat["salle"] + 1,
            "objectif": etat["objectifs"][i],
            "indices": [{"obstacle": k, "besoin": etat["obstacles"][k]["besoin"]} for k in etat["indices"][i]
                        if k < len(etat["obstacles"])],
            "choix": etat["choix"][i], "poche": etat["poches"][i], "montre": etat["montres"][i]}


# =============================================================
# LE BRAQUAGE
# =============================================================
def _boire(etat, i, dose):
    if dose and not etat["partis"][i]:
        etat["gorgees"][i] += dose
        return dose
    return 0


def _resoudre_salle(etat, ev, maintenant):
    n, joueurs = etat["nb_joueurs"], _joueurs(etat)
    for i in joueurs:
        # Place sans avoir choisi : il bosse. Pas place : il n a rien fait.
        if etat["postes"][i] is not None and etat["choix"][i] is None:
            etat["choix"][i] = "bosser"
    trace, boit = [], [0] * n
    for k, o in enumerate(etat["obstacles"]):
        la = [i for i in joueurs if etat["postes"][i] == k]
        voleurs = [i for i in la if etat["choix"][i] == "servir"]
        o["force"] = sum(_force(etat, i, o["type"]) for i in la) - len(voleurs)
        o["passe"] = o["force"] >= o["besoin"]
        for i in la:
            if i in voleurs:
                etat["poches"][i] += _larcin(etat)
                etat["larcins"][i] += 1
            else:
                etat["boulots"][i] += 1
                etat["travail"][i] += 1
        if o["passe"]:
            etat["table"].append({"id": len(etat["table"]), "genre": o["genre"], "valeur": o["valeur"]})
        else:
            etat["jauge"] += 1
            for i in la:
                boit[i] = _boire(etat, i, etat["doses"]["obstacle"])
        trace.append({"type": o["type"], "genre": o["genre"], "valeur": o["valeur"], "qui": la, "voleurs": len(voleurs),
                      "force": o["force"], "besoin": o["besoin"], "passe": o["passe"]})
    etat["traces"].append({"obstacles": trace, "boit": boit})
    rates = sum(not o["passe"] for o in trace)
    etat["message"] = "Tout est passé." if not rates else f"{rates} obstacle{'s' if rates > 1 else ''} raté{'s' if rates > 1 else ''}."
    # Le choix de chacun ne sert plus : il ne reste que le compte dans les poches.
    etat.update(phase="obstacles", choix=[None] * n, echeance=maintenant + _D["obstacles"])
    ev.append(_tous({"type": "ca_salle", "salle": etat["salle"] + 1, "obstacles": trace, "boit": boit}))


def _apres_salle(etat, ev, maintenant):
    if etat["jauge"] >= etat["jauge_max"]:
        _bilan(etat, ev, maintenant, rate=True)
    elif etat["salle"] + 1 < CA_CONFIG["salles"] and not etat["presse"]:
        etat["salle"] += 1
        _ouvrir_salle(etat, maintenant)
    elif any(o["voleurs"] for t in etat["traces"] for o in t["obstacles"]):
        etat.update(phase="fouille", montres=[None] * etat["nb_joueurs"], obstacles=[],
                    echeance=maintenant + _D["fouille"], fin_phase=maintenant + _D["fouille"],
                    message="Quelqu'un s'est servi. Qui a les poches pleines ?")
    else:
        # Personne n a triche : une fouille ne trouverait rien.
        etat["obstacles"] = []
        _ouvrir_tour(etat, ev, maintenant)
        if etat["phase"] == "partage":
            etat["message"] = "Personne ne s'est servi : pas de fouille. " + etat["message"]


def _fouiller(etat, ev, maintenant):
    n = etat["nb_joueurs"]
    etat["suspects"] = suspects = list(etat["montres"])
    voix = [sum(s == j for s in suspects) for j in range(n)]
    boit, trouves = [0] * n, []
    rangs = sorted({v for v in voix if v >= 2}, reverse=True)
    places = _nb_fouilles(etat)
    for v in rangs:                  # une egalite de trop : ceux-la ne sont pas fouilles
        groupe = [j for j in range(n) if voix[j] == v]
        if len(groupe) > places:
            break
        places -= len(groupe)
        trouves += groupe
    fouilles = []
    for j in trouves:
        coupable, magot = etat["larcins"][j] > 0, etat["poches"][j]
        if coupable:
            etat["poches"][j] = 0
            etat["table"].append({"id": len(etat["table"]), "genre": "magot", "valeur": magot})
            boit[j] += _boire(etat, j, etat["doses"]["pince"])
        else:
            etat["poches"][j] += CA_CONFIG["dedommagement"]
            for i in range(n):
                if suspects[i] == j:
                    boit[i] += _boire(etat, i, etat["doses"]["accuse"])
        fouilles.append({"joueur": j, "coupable": coupable, "magot": magot if coupable else 0})
    etat["verdict"] = {"voix": list(suspects), "fouilles": fouilles, "boit": boit}
    pinces = [etat["noms"][f["joueur"]] for f in fouilles if f["coupable"]]
    etat["message"] = ("Personne n'est fouillé." if not fouilles else
                       ("Les poches de " + " et ".join(pinces) + " étaient pleines !") if pinces else "Fouille pour rien : innocent.")
    etat.update(phase="verdict", montres=[None] * n, echeance=maintenant + _D["verdict"])
    ev.append(_tous({"type": "ca_verdict", **etat["verdict"]}))


# =============================================================
# LE PARTAGE
# =============================================================
def _ouvrir_tour(etat, ev, maintenant):
    if not etat["table"] or etat["jauge"] >= etat["jauge_max"] or (etat["mains"] and etat["mains"]["passe"]):
        _bilan(etat, ev, maintenant)
        return
    etat["tour"] += 1
    etat.update(phase="partage", montres=[None] * etat["nb_joueurs"], mains=None,
                echeance=maintenant + _D["partage"], fin_phase=maintenant + _D["partage"])
    reste = etat["jauge_max"] - etat["jauge"]
    etat["message"] = "La police est au coin de la rue : une bagarre de plus et c'est fini." if reste == 1 else "Montre le lot que tu veux."


def _servir_table(etat, ev, maintenant):
    n = etat["nb_joueurs"]
    montres, boit, resultats = list(etat["montres"]), [0] * n, []
    sacs = [_sac(etat, i) for i in range(n)]
    bagarre = False
    for lot in list(etat["table"]):
        veulent = [i for i in range(n) if montres[i] == lot["id"]]
        if not veulent:
            continue
        mini = min(sacs[i] for i in veulent)
        premiers = [i for i in veulent if sacs[i] == mini]
        gagnant = premiers[0] if len(premiers) == 1 else None
        if gagnant is None:
            bagarre = True
            for i in premiers:
                etat["bagarres"][i] += 1
                boit[i] = _boire(etat, i, etat["doses"]["bagarre"])
        else:
            etat["sacs"][gagnant].append(lot)
            etat["table"].remove(lot)
        resultats.append({"lot": lot, "veulent": veulent, "gagnant": gagnant, "bagarre": premiers if gagnant is None else []})
    etat["jauge"] = min(etat["jauge_max"], etat["jauge"] + bagarre)
    etat["mains"] = {"montres": montres, "resultats": resultats, "boit": boit, "bagarre": bagarre, "passe": not resultats and not any(_puni(etat, i) for i in _joueurs(etat))}
    etat["message"] = ("Ça se bat, et ça s'entend dans toute la rue." if bagarre else
                       "Personne ne prend rien : on file." if not resultats else "Chacun remplit son sac.")
    if etat["jauge"] >= etat["jauge_max"] and etat["table"]:
        etat["message"] += " La police arrive !"
    etat.update(phase="mains", montres=[None] * n, echeance=maintenant + _D["mains"])
    ev.append(_tous({"type": "ca_mains", "tour": etat["tour"], **etat["mains"]}))


# =============================================================
# LE BILAN
# =============================================================
def _rempli(etat, i):
    """L objectif de i est-il rempli ? Une cible partie ne fait perdre personne."""
    o = etat["objectifs"][i]
    if o is None:
        return False
    ident, j, sacs = o["id"], o["joueur"], etat["sacs"]
    if j is not None and etat["partis"][j]:
        return True
    fouilles = [f["joueur"] for f in (etat["verdict"] or {"fouilles": []})["fouilles"]]
    s = etat["suspects"][i]
    return bool({
        "lot": lambda: any(x["genre"] == o["genre"] for x in sacs[i]),
        "gros": lambda: sacs[i] and max(x["valeur"] for x in sacs[i]) == max(x["valeur"] for sac in sacs for x in sac),
        "rival": lambda: _sac(etat, i) > _sac(etat, j),
        "ami": lambda: _sac(etat, j) >= _O["ami"]["seuil"],
        "jaloux": lambda: not sacs[j],
        "klepto": lambda: etat["larcins"][i] >= _O["klepto"]["seuil"] and i not in fouilles,
        "flair": lambda: s is not None and s != RIEN and etat["larcins"][s] > 0,
        "martyr": lambda: i in fouilles and not etat["larcins"][i],
        "taupe": lambda: sum(not x["passe"] for t in etat["traces"] for x in t["obstacles"]) >= o["seuil"],
        "calme": lambda: sacs[i] and not etat["bagarres"][i],
        "deux": lambda: len(sacs[i]) >= 2,
    }[ident]())


def _solder(etat, rate=False):
    """Compte les briques du coup. Rate : poches, sacs et objectifs ne valent rien, le travail est paye."""
    n = etat["nb_joueurs"]
    lignes, boit = [], [0] * n
    fouilles = [f["joueur"] for f in (etat["verdict"] or {"fouilles": []})["fouilles"]]
    for i in range(n):
        o, ok = etat["objectifs"][i], not rate and _rempli(etat, i)
        paie = etat["boulots"][i] * CA_CONFIG["salaire"]
        if rate:
            ligne = {"partage": 0, "poche": 0, "objectif": 0, "salaire": paie}
            if etat["dedans"][i]:
                boit[i] = _boire(etat, i, etat["doses"]["prison"])
        else:
            ligne = {"partage": _sac(etat, i), "poche": etat["poches"][i], "objectif": o["points"] if ok else 0, "salaire": paie}
            if i not in fouilles:
                etat["discrets"][i] += etat["larcins"][i]
        gain = sum(ligne.values())
        etat["points"][i] += gain
        etat["reussis"][i] += ok
        etat["meilleur"][i] = max(etat["meilleur"][i], gain)
        lignes.append(dict(ligne, total=gain, larcins=etat["larcins"][i], texte=o["texte"] if o else None, rempli=ok))
    etat["bilan"] = {"rate": rate, "lignes": lignes, "boit": boit, "perdus": [] if rate else list(etat["table"])}


def _bilan(etat, ev, maintenant, rate=False):
    _solder(etat, rate)
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    etat.update(phase="bilan", obstacles=[], montres=[None] * etat["nb_joueurs"], suivants=[False] * etat["nb_joueurs"],
                echeance=maintenant + (_D["bilan"] if _presents(etat) else _D["absent"]))
    etat["message"] = "La police vous a eus : seul le boulot reste payé." if rate else "Chacun compte ses briques."
    ev.append(_tous({"type": "ca_bilan", "coup": etat["coup"] + 1, **etat["bilan"]}))


def _coup_suivant(etat, ev, maintenant):
    etat["coup"] += 1
    if etat["coup"] >= etat["nb_coups"]:
        _terminer(etat, ev)
    else:
        _ouvrir_coup(etat, maintenant)


def ca_ordre(etat, i):
    """Le classement : les briques, puis le travail honnete, puis le moins de gorgees."""
    return (-etat["points"][i], -etat["travail"][i], etat["gorgees"][i])


def _terminer(etat, ev):
    n = etat["nb_joueurs"]
    ordre = {i: ca_ordre(etat, i) for i in range(n)}
    classement = sorted(range(n), key=lambda i: (ordre[i], i))
    gagnants = [i for i in range(n) if ordre[i] == ordre[classement[0]]]
    pire = min(etat["points"])
    derniers = [i for i in range(n) if etat["points"][i] == pire] if pire < max(etat["points"]) else []
    for i in derniers:
        etat["gorgees"][i] += etat["doses"]["fin_dernier"]

    def titre(valeurs):
        haut = max(valeurs)
        return [i for i in range(n) if haut > 0 and valeurs[i] == haut]
    etat["final"] = {
        "classement": classement,
        "gagnants": gagnants,
        "derniers": [{"joueur": i, "boit": etat["doses"]["fin_dernier"]} for i in derniers],
        "discrets": etat["discrets"],
        "voleurs": titre(etat["discrets"]),
        "travail": etat["travail"],
        "bosseurs": titre(etat["travail"]),
        "reussis": etat["reussis"],
    }
    etat.update(phase="fin", echeance=None, obstacles=[], objectifs=[None] * n, choix=[None] * n, montres=[None] * n,
                message="Le plus riche : " + ", ".join(etat["noms"][i] for i in gagnants) + " !")
    ev.append(_tous({"type": "ca_fin", "final": etat["final"]}))


def ca_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : la salle en cours est la derniere, puis on partage."""
    ev = []
    if etat["phase"] == "fin":
        return ev
    if forcer or etat["phase"] == "attente":
        if etat["phase"] in ("fouille", "verdict", "partage", "mains"):
            _solder(etat)
        _terminer(etat, ev)
    else:
        etat["nb_coups"] = etat["coup"] + 1
        etat["presse"] = True
        if etat["phase"] == "salle":
            etat["message"] = "Temps écoulé : dernière salle, puis on partage !"
    etat["version"] += 1
    return ev


# =============================================================
# ACTIONS
# =============================================================
def _placer(etat, ev, i, message, maintenant):
    if etat["phase"] != "salle" or not etat["dedans"][i]:
        return _erreur(i, "Trop tard pour cette salle.")
    k = message.get("obstacle")
    if not (_entier(k) and 0 <= k < len(etat["obstacles"])):
        return _erreur(i, "Cet obstacle n'existe pas.")
    if etat["postes"][i] == k:
        return []
    etat["postes"][i], etat["choix"][i] = k, None
    _accelerer(etat, maintenant)
    return ev


def _choisir(etat, ev, i, message, maintenant):
    if etat["phase"] != "salle" or not etat["dedans"][i]:
        return _erreur(i, "Trop tard pour cette salle.")
    if etat["postes"][i] is None:
        return _erreur(i, "Choisis d'abord un obstacle.")
    choix = message.get("choix")
    if choix not in ("bosser", "servir"):
        return _erreur(i, "Bosser, ou te servir ?")
    if etat["choix"][i] == choix:
        return []
    neuf = etat["choix"][i] is None
    etat["choix"][i] = choix
    if not neuf:
        # Il change d avis : la table n en sait rien.
        return [_prive(i, ca_prive(etat, i))]
    _accelerer(etat, maintenant)
    return ev


def _montrer(etat, ev, i, message, maintenant):
    """Le suspect a la fouille, le lot au partage. On peut changer d avis jusqu a la fin."""
    if etat["phase"] not in ("fouille", "partage") or not etat["dedans"][i]:
        return _erreur(i, "Ce n'est pas le moment.")
    if _puni(etat, i):
        return _erreur(i, "Tu t'es fait pincer : tu regardes le premier tour.")
    v = message.get("cible")
    if etat["phase"] == "fouille":
        ok = _entier(v) and (v == RIEN or (0 <= v < etat["nb_joueurs"] and v != i and etat["dedans"][v]))
    else:
        ok = _entier(v) and (v == RIEN or any(x["id"] == v for x in etat["table"]))
    if not ok:
        return _erreur(i, "Ce choix ne veut rien dire.")
    if etat["montres"][i] == v:
        return []
    neuf = etat["montres"][i] is None
    etat["montres"][i] = v
    if not neuf:
        return [_prive(i, ca_prive(etat, i))]
    _accelerer(etat, maintenant)
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] != "bilan" or etat["suivants"][i]:
        return []
    etat["suivants"][i] = True
    if not _attendus(etat):
        _coup_suivant(etat, ev, maintenant)
    return ev


def ca_objet(etat, i, maintenant):
    """
    Grande Soiree, objet « Les plans du batiment » : la force de tous les obstacles de
    la salle. Hors de CA_ACTIONS : seul jeux/objets.py l appelle, pour qui a l objet.
    """
    if etat["phase"] != "salle" or not etat["dedans"][i] or len(etat["indices"][i]) >= len(etat["obstacles"]):
        return _erreur(i, "Garde-les pour une salle à forcer.")
    etat["indices"][i] = list(range(len(etat["obstacles"])))
    etat["version"] += 1
    return [_prive(i, ca_prive(etat, i))]


CA_ACTIONS = {
    "ca_placer": _placer,
    "ca_choisir": _choisir,
    "ca_montrer": _montrer,
    "ca_suivant": _suivant,
}


def ca_action(etat, i, message, maintenant):
    fn = CA_ACTIONS.get(message.get("type"))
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
    if etat["phase"] in ("salle", "fouille", "partage"):
        prets = _prets(etat)
        return [i for i in _joueurs(etat) if not prets[i] and not _puni(etat, i)]
    if etat["phase"] == "bilan":
        return [i for i in _presents(etat) if not etat["suivants"][i]]
    return []


def _accelerer(etat, maintenant):
    """Tout le monde a choisi : encore un instant pour se raviser, puis on y va."""
    if etat["phase"] in ("salle", "fouille", "partage"):
        etat["echeance"] = etat["fin_phase"] if _attendus(etat) else min(etat["fin_phase"], maintenant + _D["scelle"])


def ca_prochaine_echeance(etat):
    return etat["echeance"]


def ca_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev = []
    avant = etat["version"]
    phase = etat["phase"]
    if phase == "salle":
        _resoudre_salle(etat, ev, maintenant)
    elif phase == "obstacles":
        _apres_salle(etat, ev, maintenant)
    elif phase == "fouille":
        _fouiller(etat, ev, maintenant)
    elif phase in ("verdict", "mains"):
        _ouvrir_tour(etat, ev, maintenant)
    elif phase == "partage":
        _servir_table(etat, ev, maintenant)
    elif phase == "bilan":
        _coup_suivant(etat, ev, maintenant)
    else:                            # attente : personne n est revenu
        _terminer(etat, ev)
    etat["version"] = avant + 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def _reprendre(etat, maintenant):
    if len(_presents(etat)) >= 2:
        (_ouvrir_salle if etat["plan"] else _ouvrir_coup)(etat, maintenant)


def ca_ajouter_joueur(etat, nom, maintenant):
    """
    Un retardataire arrive avec les briques du dernier des presents. En salle, il aide
    tout de suite ; pendant la fouille ou le partage, il attend le coup suivant.
    """
    depart = min([etat["points"][i] for i in _presents(etat)] or [0])
    i = etat["nb_joueurs"]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["points"].append(depart)
    etat["roles"].append(random.randrange(len(_ROLES)))
    etat["dedans"].append(etat["phase"] == "salle")
    for liste, v in (("partis", False), ("postes", None), ("choix", None), ("montres", None), ("suspects", None),
                     ("objectifs", None), ("suivants", False)):
        etat[liste].append(v)
    for liste in ("indices", "sacs"):
        etat[liste].append([])
    for compte in ("poches", "larcins", "boulots", "bagarres", "travail", "gorgees", "discrets", "reussis", "meilleur"):
        etat[compte].append(0)
    for vu in [*etat["traces"], etat["verdict"], etat["mains"], etat["bilan"]]:
        if vu:
            vu["boit"].append(0)
    if etat["bilan"]:
        etat["bilan"]["lignes"].append({"partage": 0, "poche": 0, "objectif": 0, "salaire": 0, "total": 0, "larcins": 0,
                                        "texte": None, "rempli": False})
    if etat["verdict"]:
        etat["verdict"]["voix"].append(None)
    if etat["mains"]:
        etat["mains"]["montres"].append(None)
    etat["version"] += 1
    if etat["phase"] == "attente":
        _reprendre(etat, maintenant)
    elif etat["phase"] == "salle":
        etat["indices"][i] = [random.randrange(len(etat["obstacles"]))]
        etat["fin_phase"] = max(etat["fin_phase"], maintenant + _D["premier"])
        _accelerer(etat, maintenant)
    etat["message"] = nom + " rejoint la bande."


def ca_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    if not _attendus(etat):
        _accelerer(etat, maintenant)
        if etat["phase"] == "bilan":
            etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])


def ca_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    if etat["phase"] == "attente":
        _reprendre(etat, maintenant)
        return
    if etat["phase"] == "salle":
        etat["dedans"][index] = True
        # Absent quand la salle s est ouverte, il n avait rien repere : il doit avoir quelque chose a dire.
        if not etat["indices"][index]:
            etat["indices"][index] = [random.randrange(len(etat["obstacles"]))]
    if etat["phase"] in ("salle", "fouille", "partage") and index in _attendus(etat):
        # Le temps de choisir, deux fois par etape ; sinon il retrouve le chrono normal.
        if rallonge(etat, index, [etat["phase"], etat["coup"], etat["salle"], etat["tour"]]):
            etat["fin_phase"] = max(etat["fin_phase"], maintenant + _D["retour"])
        etat["echeance"] = etat["fin_phase"]
