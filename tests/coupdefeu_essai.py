"""
Essai du moteur du Coup de feu, hors ligne : des parties au hasard (2 a 12 joueurs,
actions valides et absurdes, absents, retardataires, delais depasses), des cas a la
main, la non-fuite des commandes et des postes, et l equilibre : une table qui se parle
bien tient le bar a toutes les tailles, une table qui ne se parle pas le perd.
Usage : python tests/coupdefeu_essai.py [nombre de parties]
"""
import json
import os
import random
import re
import statistics as st
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import coupdefeu as C
from coupdefeu_carte import BOUTONS, COMMANDES

K = C.CF_CONFIG
COMPTES = ("noms", "partis", "votes", "roles", "prets", "postes", "commandes", "bloques", "pouvoirs", "gestes", "ignores", "endormis",
           "doubles", "servis_le", "casses_service", "points", "donnes", "servies", "casses", "gorgees")


def agir(e, i, type_, t, **champs):
    return C.cf_action(e, i, {"type": type_, **champs}, t)


def verifier(e, t):
    n = e["nb_joueurs"]
    json.dumps(e)
    pub = json.dumps(C.cf_etat_public(e, t), ensure_ascii=False)
    for c in COMPTES:
        assert len(e[c]) == n, c
    assert (e["echeance"] is None) == (e["phase"] == "fin")
    assert 0 <= e["vies"] <= K["vies"] and min(e["points"]) >= 0 and e["caisse"] >= 0
    boutons = [b for p in e["postes"] for b in p]
    assert len(boutons) == len(set(boutons)), "un bouton n est que sur un poste"
    if e["phase"] == "service":
        assert e["faches"] < e["limite"]
        for i, c in enumerate(e["commandes"]):
            if c:
                assert not all(x["fait"] for x in c["etapes"]) and not e["partis"][i]
                for x in c["etapes"]:
                    assert x["fait"] or C._tenant(e, x["id"]) is not None, "un ingredient que personne n a"
        # Secret : ni les postes ni les ingredients ne sont dans l etat commun.
        for b in {x["id"] for c in e["commandes"] if c for x in c["etapes"]} | set(boutons):
            nom = json.dumps(BOUTONS[b]["nom"], ensure_ascii=False)
            assert nom not in pub, ("fuite", nom)
        for i in range(n):
            p = C.cf_prive(e, i, t)
            assert [b["id"] for b in p["poste"]] == e["postes"][i] and (p["carte"] is None) == (e["roles"][i] != "chef")
            assert (p["commande"] is None) == (e["commandes"][i] is None)
            assert "desc" not in json.dumps(p)
    if e["phase"] == "fin":
        assert C.cf_prive(e, 0, t) is None


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    e = C.cf_initialiser([f"J{i}" for i in range(n)], t, difficulte=random.choice([None, "enfer", "tranquille", "x", 3, []]))
    assert e["difficulte"] in K["difficultes"]
    for _ in range(40000):
        verifier(e, t)
        if e["phase"] == "fin":
            break
        r, i = random.random(), random.randrange(e["nb_joueurs"])
        if r < 0.02:
            (C.cf_joueur_revenu if e["partis"][i] else C.cf_joueur_parti)(e, i, t)
        elif r < 0.023 and e["nb_joueurs"] < C.CF_JOUEURS_MAX + 6:
            C.cf_ajouter_joueur(e, "Neuf", t)
        elif r < 0.03:
            t = max(t, e["echeance"] + 0.1)
        elif r < 0.035:
            C.cf_objet(e, i, t)
        else:
            bouton = random.choice(e["postes"][i] or ["b1"]) if random.random() < 0.95 else random.choice([None, 3, [], "zzz", {}])
            vals = BOUTONS[bouton]["valeurs"] if isinstance(bouton, str) and bouton in BOUTONS else []
            C.cf_action(e, i, random.choice([
                {"type": "cf_appuyer", "bouton": bouton, "valeur": random.choice([*vals, *vals, None, 5, []])},
                {"type": "cf_appuyer", "bouton": bouton, "valeur": random.choice(vals or [None])},
                {"type": "cf_role", "role": random.choice([*C._ROLES, None, [], 4])},
                {"type": "cf_voter", "choix": random.choice([*C._AMELIORATIONS, "garder", 0, 1, 99, -1, True, None, []])},
                {"type": "cf_pouvoir"}, {"type": "cf_pousser"}, {"type": "cf_pret"}, {"type": "cf_present"}, {"type": "cf_rien"}]), t)
        t += random.uniform(0, 1.2)
        while e["echeance"] is not None and e["echeance"] <= t:
            avant = e["echeance"]
            C.cf_expirer(e, t)
            assert e["echeance"] is None or e["echeance"] > min(avant, t), "un minuteur qui tourne a vide"
    else:
        raise AssertionError("partie figee")
    f = e["final"]
    assert sorted(f["classement"]) == list(range(e["nb_joueurs"])) and f["gagne"] == (e["vies"] > 0)
    assert len(f["historique"]) <= 5


# =============================================================
# CAS A LA MAIN
# =============================================================
def en_service(n=4, service=0, graine=1, imprevus=()):
    random.seed(graine)
    e = C.cf_initialiser([f"J{i}" for i in range(n)], 0)
    if service:
        e["service"] = service
        C._ouvrir_briefing(e, 0)
    e["imprevus"] = list(imprevus)
    C.cf_expirer(e, e["echeance"])
    t = e["fin_phase"] - C._D["service"]
    assert e["phase"] == "service"
    return e, t


def jusqua(e, test):
    for _ in range(3000):
        if test():
            return
        C.cf_expirer(e, e["echeance"])
    raise AssertionError("jamais arrive")


def donner(e, i, t):
    """Chacun donne ce que la commande de i demande."""
    ev = []
    while e["commandes"][i]:
        x = next(x for x in e["commandes"][i]["etapes"] if not x["fait"])
        ev += agir(e, C._tenant(e, x["id"]), "cf_appuyer", t, bouton=x["id"], valeur=x["val"])
    return ev


def carte():
    """Le touriste decrit sans nommer, et chaque nom est unique (sinon on ne saurait pas qui sert)."""
    noms = [b["nom"].casefold() for b in BOUTONS.values()]
    assert len(set(noms)) == len(noms) and len({b["desc"] for b in BOUTONS.values()}) == len(noms) == 70
    for b in BOUTONS.values():
        mots = {m for m in re.findall(r"\w{4,}", b["nom"].casefold())} - {"patron", "petit"}
        assert not mots & set(re.findall(r"\w{4,}", b["desc"].casefold())), b["nom"]
        assert len(b["nom"]) <= 24, b["nom"]
    assert len(BOUTONS) >= 12 * 4 + 12 and len(set(COMMANDES)) == len(COMMANDES)


def commande():
    """Servie, appui pour rien, double appui, poste bloque, sosie, dosage."""
    e, t = en_service()
    jusqua(e, lambda: e["commandes"][0])
    c = e["commandes"][0]
    t = c["fin"] - c["duree"] + 1
    assert all(C._tenant(e, x["id"]) != 0 for x in c["etapes"]), "les ingredients sont chez les autres"
    ev = donner(e, 0, t)
    assert [x["msg"]["type"] for x in ev].count("cf_servie") == 1 and e["servies"][0] == 1 and e["caisse"] == e["recette"] > 0
    assert e["points"][0] == len(c["etapes"]) and sum(e["donnes"]) == len(c["etapes"])
    x = c["etapes"][-1]
    j = C._tenant(e, x["id"])
    pts = e["points"][j]
    voulu = {y["id"] for o in e["commandes"] if o for y in o["etapes"]}
    assert x["id"] in voulu or agir(e, j, "cf_appuyer", t + 0.4, bouton=x["id"], valeur=x["val"]) == [], "un double appui passe"
    e["commandes"] = [None] * 4
    ev = agir(e, j, "cf_appuyer", t + 5, bouton=x["id"], valeur=x["val"])
    assert ev[0]["msg"] == {"type": "cf_casse", "joueur": j} and e["casses"][j] == 1 and e["points"][j] == max(0, pts - 1)
    assert agir(e, j, "cf_appuyer", t + 6, bouton=x["id"], valeur=x["val"]) == [] and e["casses"][j] == 1, "bloque : rien ne part"
    assert agir(e, j, "cf_appuyer", t + 9, bouton=x["id"], valeur=x["val"])[0]["msg"]["type"] == "cf_casse"
    # Un mauvais dosage n est pas ce qu on a demande.
    e["postes"][1][0], e["bloques"][1] = "dose", None
    dose = next(b for b in BOUTONS.values() if b["genre"] == "dose" and b["id"] not in C._pris(e))
    e["postes"][1][0] = dose["id"]
    e["commandes"][0] = {"no": 9, "nom": "x", "fin": t + 40, "duree": 28, "change": None,
                         "etapes": [{"id": dose["id"], "val": dose["valeurs"][0], "touriste": False, "fait": False}] * 1}
    assert agir(e, 1, "cf_appuyer", t + 10, bouton=dose["id"])[0]["msg"]["type"] == "erreur"
    assert agir(e, 1, "cf_appuyer", t + 10, bouton=dose["id"], valeur=dose["valeurs"][1])[0]["msg"]["type"] == "cf_casse"
    assert agir(e, 1, "cf_appuyer", t + 14, bouton=dose["id"], valeur=dose["valeurs"][0])[0]["msg"]["type"] == "cf_donne"
    # A deux sur le meme ingredient, le plus presse passe d abord.
    etape = lambda: {"id": dose["id"], "val": dose["valeurs"][0], "touriste": False, "fait": False}
    autre = {"id": e["postes"][2][0], "val": None, "touriste": False, "fait": False}
    e["commandes"][0] = {"no": 10, "nom": "x", "fin": t + 40, "duree": 28, "change": None, "etapes": [etape(), autre]}
    e["commandes"][3] = {"no": 11, "nom": "x", "fin": t + 30, "duree": 28, "change": None, "etapes": [etape(), dict(autre)]}
    agir(e, 1, "cf_appuyer", t + 15, bouton=dose["id"], valeur=dose["valeurs"][0])
    assert e["commandes"][3]["etapes"][0]["fait"] and not e["commandes"][0]["etapes"][0]["fait"]


def rate_et_perdu():
    """Personne ne sert : la limite atteinte, une vie en moins, tout le monde boit ; trois fois, le bar ferme."""
    e, t = en_service()
    for k in range(3):
        jusqua(e, lambda: e["phase"] != "service")
        assert e["phase"] == "bilan" and e["bilan"]["rate"] and e["vies"] == 2 - k
        assert e["gorgees"] == [e["doses"]["rate"] * (k + 1)] * 4
        jusqua(e, lambda: e["phase"] in ("service", "fin"))
    assert e["phase"] == "fin" and not e["final"]["gagne"] and e["final"]["tenus"] == 0 and e["service"] == 3
    assert e["gorgees"] == [e["doses"]["rate"] * 3 + e["doses"]["ferme"]] * 4


def servir_tout(e):
    while e["phase"] == "service":
        for i in range(e["nb_joueurs"]):
            if e["commandes"][i]:
                c = e["commandes"][i]
                donner(e, i, c["fin"] - c["duree"] + 2)
        if e["fut"]:
            for i in range(e["nb_joueurs"]):
                agir(e, i, "cf_pousser", e["fut"]["fin"] - 2 if e["fut"] else 0)
        if e["phase"] == "service":
            C.cf_expirer(e, e["echeance"])


def parfait():
    """Tout est servi : la table designe qui boit ; cinq services de suite, le bar a tenu."""
    e, _ = en_service()
    for k in range(5):
        servir_tout(e)
        assert e["phase"] == "tournee" and e["bilan"]["parfait"], (k, e["phase"], e["bilan"])
        t = e["fin_phase"] - 10
        for i, v in enumerate((2, 2, 1, 0)):
            assert agir(e, i, "cf_voter", t, choix="garder")[0]["msg"]["type"] == "erreur"
            agir(e, i, "cf_voter", t, choix=v)
        assert e["echeance"] == t + C._D["scelle"], "tout le monde a vote : on n attend plus"
        C.cf_expirer(e, e["echeance"])
        assert e["bilan"]["choisis"] == [2] and e["bilan"]["boit"][2] == e["doses"]["parfait"]
        for i in range(4):
            agir(e, i, "cf_pret", t + 5)
        C.cf_expirer(e, e["echeance"])
        if k < 4:
            assert e["phase"] == "briefing" and len(e["offres"]) == 3
            payable = next(o for o in e["offres"] if o["prix"] <= e["caisse"])
            avant = e["caisse"]
            for i in (0, 1):
                agir(e, i, "cf_voter", e["fin_phase"] - 20, choix=payable["id"])
            agir(e, 2, "cf_voter", e["fin_phase"] - 20, choix="garder")
            C.cf_expirer(e, e["echeance"])
            assert e["achats"][-1] == payable["id"] and e["caisse"] == avant - payable["prix"]
    assert e["phase"] == "fin" and e["final"]["gagne"] and e["final"]["tenus"] == 5 and e["final"]["boit"] == [0] * 4
    assert sorted(len(p) for p in e["postes"]) == [0] * 4


def roles():
    """Une place par role a cinq ou moins, deux au-dela ; chaque pouvoir fait ce qu il dit."""
    e = C.cf_initialiser(list("ABCD"), 0)
    assert agir(e, 0, "cf_role", 1, role="chef") == [] and e["roles"][0] == "chef"
    assert agir(e, 1, "cf_role", 1, role="chef")[0]["msg"]["type"] == "erreur"
    for i, r in ((1, "videur"), (2, "extra"), (3, "patron")):
        agir(e, i, "cf_role", 1, role=r)
    assert len(C.cf_prive(e, 0, 1)["carte"]) == 3 and C.cf_prive(e, 1, 1)["carte"] is None
    C.cf_expirer(e, e["echeance"])
    assert e["roles"] == ["chef", "videur", "extra", "patron"]
    jusqua(e, lambda: sum(c is not None for c in e["commandes"]) > 1)
    t = max(e["pouvoirs"]) + 0.1
    presse = min((c["fin"], j) for j, c in enumerate(e["commandes"]) if c)[1]
    c = e["commandes"][presse]
    fin = c["fin"]
    assert agir(e, 0, "cf_pouvoir", t)[0]["msg"]["type"] == "erreur", "le chef n a pas de bouton"
    agir(e, 1, "cf_pouvoir", t)
    assert c["fin"] == fin + K["pouvoirs"]["videur"]
    assert agir(e, 1, "cf_pouvoir", t + 1)[0]["msg"]["type"] == "erreur", "pas deux fois de suite"
    faits = lambda: sum(x["fait"] for c in e["commandes"] if c for x in c["etapes"]) + 9 * sum(e["servies"])
    avant = faits()
    agir(e, 2, "cf_pouvoir", t)
    assert faits() > avant
    assert agir(e, 3, "cf_pouvoir", t)[0]["msg"]["type"] == "erreur" and e["pouvoirs"][3] <= t, "personne de fache : il garde son verre"
    e["faches"] = 2
    agir(e, 3, "cf_pouvoir", t)
    assert e["faches"] == 1
    e = C.cf_initialiser(list("ABCDEF"), 0)
    for i in range(3):
        agir(e, i, "cf_role", 1, role="extra")
    assert e["roles"][:3] == ["extra", "extra", None]


def imprevus():
    avant = K["sommeil"], K["limite"]
    K.update(sommeil=999, limite={"2": 99})      # personne ne joue : ni sommeil, ni service rate avant l imprevu
    try:
        _imprevus()
    finally:
        K.update(sommeil=avant[0], limite=avant[1])


def _imprevus():
    e, t = en_service(5, 1, imprevus=["echange"])
    postes = [list(p) for p in e["postes"]]
    jusqua(e, lambda: len(e["agenda"]) == 1)
    assert sorted(map(sorted, postes)) == sorted(map(sorted, e["postes"])) and all(a != b for a, b in zip(postes, e["postes"]))
    e, t = en_service(3, 1, imprevus=["fut"])
    jusqua(e, lambda: e["fut"])
    fut, f = e["fut"], e["faches"]
    agir(e, 0, "cf_pousser", fut["fin"] - 3), agir(e, 1, "cf_pousser", fut["fin"] - 3)
    assert e["fut"]
    agir(e, 2, "cf_pousser", fut["fin"] - 2)
    assert e["fut"] is None and e["faches"] == f
    e, t = en_service(3, 1, imprevus=["fut"])
    jusqua(e, lambda: e["fut"])
    f = e["rates"]
    agir(e, 0, "cf_pousser", e["fut"]["fin"] - 3)
    jusqua(e, lambda: not e["fut"])
    assert e["rates"] > f and [m["chez"] for m in e["manques"][-1]["manque"]] == [1, 2]
    e, t = en_service(4, 3, imprevus=["touriste"])
    vus = set()
    for _ in range(60):
        vus |= {x["touriste"] for c in e["commandes"] if c for x in c["etapes"]}
        for i, c in enumerate(e["commandes"]):
            for x in c["etapes"] if c else []:
                p = C.cf_prive(e, i, t)["commande"]["etapes"]
                assert any((BOUTONS[x["id"]]["desc"] if x["touriste"] else BOUTONS[x["id"]]["nom"]) in y["texte"] for y in p)
        if e["phase"] == "service":
            C.cf_expirer(e, e["echeance"])
    assert vus == {True, False}
    random.seed(3)
    e, t = en_service(4, 1, imprevus=["penible"])
    jusqua(e, lambda: any(c and c["change"] for c in e["commandes"]))
    i, c = next((i, c) for i, c in enumerate(e["commandes"]) if c and c["change"])
    avant, fin = [x["id"] for x in c["etapes"]], c["fin"]
    jusqua(e, lambda: c["change"] is None)
    assert sum(a != x["id"] for a, x in zip(avant, c["etapes"])) == 1 and c["fin"] > fin
    e, t = en_service(4, 1, imprevus=["panne"])
    jusqua(e, lambda: e["noir"])
    assert C.cf_etat_public(e, e["noir"] - 1)["noir"] == 1


def presence():
    """Endormi, depart en plein service, table a un, retour, retardataire, temps ecoule."""
    e, t = en_service(4)
    jusqua(e, lambda: any(e["endormis"]) or e["phase"] != "service")
    assert any(e["endormis"]), "qui ne touche a rien finit par ne plus compter"
    j = e["endormis"].index(True)
    assert e["commandes"][j] is None and not any(x["id"] in e["postes"][j] for c in e["commandes"] if c for x in c["etapes"] if not x["fait"])
    agir(e, j, "cf_present", e["echeance"] - 0.1)
    assert not e["endormis"][j] and e["casses"][j] == 0
    # A deux : l autre part, le temps s arrete ; il revient, tout reprend ou c en etait.
    e, t = en_service(2)
    jusqua(e, lambda: e["commandes"][0] and e["commandes"][1])
    t = e["echeance"] - 1
    reste, fin = e["fin_phase"] - t, e["commandes"][0]["fin"] - t
    C.cf_joueur_parti(e, 1, t)
    assert e["phase"] == "attente" and C.cf_etat_public(e, t + 30)["commandes"][1] is None
    C.cf_joueur_revenu(e, 1, t + 50)
    assert e["phase"] == "service" and abs(e["fin_phase"] - t - 50 - reste) < 0.01 and e["postes"][1]
    assert e["commandes"][0] is None or abs(e["commandes"][0]["fin"] - t - 50 - fin) < 0.01
    C.cf_joueur_parti(e, 0, t + 60), C.cf_joueur_parti(e, 1, t + 61)
    C.cf_expirer(e, e["echeance"])
    assert e["phase"] == "fin"
    # Un retardataire : les points du dernier, un poste et un role tout de suite.
    e, t = en_service(3)
    e["points"] = [9, 4, 12]
    C.cf_ajouter_joueur(e, "D", t + 5)
    assert e["points"][3] == 4 and len(e["postes"][3]) == 3 and e["roles"][3]
    verifier(e, t + 5)
    # Ce qu on attendait de celui qui part est offert.
    jusqua(e, lambda: e["commandes"][0])
    k = C._tenant(e, e["commandes"][0]["etapes"][0]["id"])
    C.cf_joueur_parti(e, k, e["echeance"] - 0.1)
    assert e["commandes"][0] is None or e["commandes"][0]["etapes"][0]["fait"]
    for phase in ("briefing", "service", "tournee", "bilan"):
        for force in (False, True):
            e = C.cf_initialiser(list("ABC"), 0) if phase == "briefing" else en_service(3)[0]
            if phase == "tournee":
                servir_tout(e)
            elif phase == "bilan":
                jusqua(e, lambda: e["phase"] == "bilan")
            assert e["phase"] == phase
            C.cf_arreter(e, force)
            assert (e["phase"] == "fin") == (force or phase in ("briefing", "bilan"))
            jusqua(e, lambda: e["phase"] == "fin")
            assert e["service"] <= 1 and e["final"]


def objet():
    e, t = en_service()
    assert C.cf_objet(C.cf_initialiser(list("AB"), 0), 0, 1)[0]["msg"]["type"] == "erreur", "pas au briefing"
    jusqua(e, lambda: e["commandes"][0])
    c = e["commandes"][0]
    t = c["fin"] - 20
    assert C.cf_objet(e, 0, t) == []
    donner(e, 0, t + 1)
    assert e["points"][0] == 2 * len(c["etapes"])


# =============================================================
# EQUILIBRE : des humains simules
# =============================================================
def jouer(n, qualite, difficulte="normal", graine=0):
    """
    Une table au pas de 0,5 s. Le crieur lit sa commande (2 s), puis la voix est partagee : chaque
    ingredient crie prend la parole 1,5 s, et a plusieurs on s entend moins bien. Celui qui l entend
    (`qualite`, moins le bruit) le cherche sur son poste, sinon il faut repeter. Deux conversations a la fois.
    """
    random.seed(graine)
    e = C.cf_initialiser([str(i) for i in range(n)], 0, difficulte)
    t, voix, taches, rappel, services = 0.0, [0.0, 0.0], {}, {}, []
    while e["phase"] != "fin":
        if e["phase"] == "briefing" and e["offres"]:
            payables = [o for o in e["offres"] if o["prix"] <= e["caisse"]]
            for i in range(n):
                if payables:
                    agir(e, i, "cf_voter", t, choix=payables[0]["id"])
        if e["phase"] == "tournee":
            for i in range(n):
                agir(e, i, "cf_voter", t, choix=e["service"] % n)
        if e["phase"] != "service":
            if e["phase"] == "bilan" and len(services) < e["service"] + 1:
                services.append(e["historique"][-1])
            t = e["echeance"]
            C.cf_expirer(e, t)
            taches, voix = {}, [t, t]
            continue
        bruit = 0.03 * sum(c is not None for c in e["commandes"])
        for i, c in sorted(((i, c) for i, c in enumerate(e["commandes"]) if c), key=lambda x: x[1]["fin"]):
            for x in c["etapes"]:
                cle = (c["no"], x["id"])
                if x["fait"] or cle in taches or t < c["fin"] - c["duree"] + 2 or t < rappel.get(cle, 0):
                    continue
                k = voix.index(min(voix))
                if voix[k] > t:
                    break
                voix[k] = t + (2.4 if x["touriste"] else 1.5)
                if random.random() < qualite - bruit - 0.15 * x["touriste"]:
                    noir = 2 if e["noir"] and t < e["noir"] else 0
                    taches[cle] = (voix[k] + random.uniform(0.8, 2.8) + noir + 1.2 * (BOUTONS[x["id"]]["genre"] == "tenir"), x["id"], x["val"])
                else:
                    rappel[cle] = voix[k] + 1.5
        for cle, (quand, ident, val) in sorted(taches.items(), key=lambda x: x[1][0]):
            j = C._tenant(e, ident)
            if quand <= t and e["phase"] == "service" and not (e["bloques"][j] or 0) > t:
                if random.random() < 0.03:
                    ident = random.choice(e["postes"][j])
                    val = random.choice(BOUTONS[ident]["valeurs"] or [None])
                agir(e, j, "cf_appuyer", t, bouton=ident, valeur=val)
                del taches[cle]
        for i in range(n):
            e["gestes"][i] = t       # les humains simules ne s endorment pas
            if e["phase"] == "service" and e["fut"] and random.random() < 0.15:
                agir(e, i, "cf_pousser", t)
            if e["phase"] == "service" and (e["pouvoirs"][i] or 0) <= t and random.random() < 0.05:
                agir(e, i, "cf_pouvoir", t)
        t += 0.5
        while e["phase"] == "service" and e["echeance"] <= t:
            C.cf_expirer(e, t)
    return e["vies"] > 0, e["historique"], t, e["gorgees"], e["points"], sum(e["servies"])


def _mesure(a):
    return jouer(*a)


def equilibre(bassin, parties):
    ok = True
    for difficulte, qualite, cible in (("normal", 0.95, (0.9, 1)), ("normal", 0.6, (0.1, 1)), ("normal", 0.4, (0, 0.5)), ("tranquille", 0.6, (0.6, 1)), ("enfer", 0.8, None)):
        print(f"{difficulte}, une oreille a {qualite:.0%}")
        for n in (2, 3, 4, 6, 8, 10, 12):
            r = bassin.map(_mesure, [(n, qualite, difficulte, g) for g in range(parties)])
            tenu = st.mean(x[0] for x in r)
            par = [[h[1][k] for h in r if len(h[1]) > k] for k in range(5)]
            print(f"  a {n:2d} : bar tenu {tenu:4.0%}, en {st.mean(x[2] for x in r) / 60:4.1f} min, {st.mean(x[5] for x in r):3.0f} commandes, "
                  f"{st.mean(st.mean(x[3]) for x in r):4.1f} gorgees | rates "
                  + " ".join(f"{p.count('rate') / max(1, len(p)):4.0%}" for p in par) + " | parfaits "
                  + " ".join(f"{p.count('parfait') / max(1, len(p)):4.0%}" for p in par))
            if cible and not cible[0] <= tenu <= cible[1]:
                print("  HORS CIBLE", cible)
                ok = False
    return ok


if __name__ == "__main__":
    for cas in (carte, commande, rate_et_perdu, parfait, roles, imprevus, presence, objet):
        cas()
        print("ok   " + cas.__name__)
    parties = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    with Pool() as bassin:
        bassin.starmap(partie, [(2 + g % 11, g) for g in range(parties)])
        print(f"ok   {parties} parties au hasard")
        assert equilibre(bassin, max(12, parties // 8)), "equilibre"
    print("TOUT PASSE")
