"""
Essai du moteur de La Bourse du comptoir, hors ligne : des parties au hasard (3 a
12 joueurs, ordres valides et absurdes, absents, retardataires, delais
depasses), des cas a la main, la non-fuite des tuyaux, et l equilibre : bien lire
ses infos bat le hasard, personne ne s envole, mentir n est ni gratuit ni idiot.
Usage : python tests/bourse_essai.py [nombre de parties]
"""
import json
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import bourse as B

N = len(B.BR_CONFIG["boissons"])
CAVE = B.BR_CONFIG["cave"]
COMPTES = ("noms", "partis", "valides", "suivants", "argent", "cave", "fortunes", "gorgees", "hausses", "bernes", "vraies",
           "fausses", "meilleur", "flairs")


def agir(e, i, type_, t=1, **champs):
    return B.br_action(e, i, {"type": type_, **champs}, t)


def cave(**q):
    ids = [b["id"] for b in B.BR_CONFIG["boissons"]]
    return [q.get(x, 0) for x in ids]


def avancer(e, phase=None):
    """Laisse passer les delais jusqu a cette phase (ou une seule echeance)."""
    while True:
        B.br_expirer(e, e["echeance"] + 0.1)
        if phase is None or e["phase"] in (phase, "fin"):
            return


def verifier(e):
    n = e["nb_joueurs"]
    pub = B.br_etat_public(e, 0)
    json.dumps(pub), json.dumps(e)
    for c in COMPTES:
        assert len(e[c]) == n, c
    # Rien de secret dans l etat public : ni tuyau, ni ordre, ni cours a venir, ni argent, ni krach.
    assert not {"tuyaux", "ordres", "mouvements", "krach", "argent", "cave", "hausses"} & set(pub)
    if e["phase"] == "marche":
        assert pub["cloture"] is None
        for i in range(n):
            assert B.br_prive(e, i)["index"] == i
            for t in e["tuyaux"].get(str(i), []):
                if t["sens"] == "krach":
                    assert e["krach"]
                else:
                    assert (e["mouvements"][t["boisson"]] > 0) == (t["sens"] == "monte"), "un tuyau dit toujours vrai"
    assert (e["echeance"] is None) == (e["phase"] == "fin")
    assert all(a >= 0 for a in e["argent"]) and all(0 <= sum(c) <= CAVE and min(c) >= 0 for c in e["cave"])
    q = B.BR_CONFIG["prix"]
    assert all(q["min"] <= p <= q["max"] for p in e["prix"]) and 0 <= e["chaleur"] <= B.BR_CONFIG["chaleur"]["max"]


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    e = B.br_initialiser([f"J{i}" for i in range(n)], t, seances=random.choice([None, 8, 12, "x", True, 9]))
    assert e["nb_seances"] in (8, 12, 20)
    for _ in range(9000):
        verifier(e)
        if e["phase"] == "fin":
            break
        r, i = random.random(), random.randrange(e["nb_joueurs"])
        if r < 0.03:
            (B.br_joueur_revenu if e["partis"][i] else B.br_joueur_parti)(e, i, t)
        elif r < 0.035 and e["nb_joueurs"] < B.BR_JOUEURS_MAX:
            mini = min([B._valeur(e, j) for j in B._presents(e)] or [B.BR_CONFIG["argent"]])
            B.br_ajouter_joueur(e, "Neuf", t)
            assert e["fortunes"][-1] == mini
        elif r < 0.15:
            t = max(t, e["echeance"] + 0.1)
            B.br_expirer(e, t)
        elif r < 0.16:
            B.br_objet(e, i, t)
        else:
            m = random.choice([
                {"type": "br_ordres", "cave": [random.randint(0, 3) for _ in range(N)]},
                {"type": "br_ordres", "cave": random.choice([None, [], [1] * 5, [-1] + [0] * 5, [99] * 6, ["1"] * 6, [True] * 6, [1.5] * 6])},
                {"type": "br_rumeur", "sens": random.choice([*B.SENS, None, 3, []]), "boisson": random.choice([0, 5, 6, -1, None, True, "0", 2])},
                {"type": "br_valider", "oui": random.choice([True, False, None])},
                {"type": "br_suivant"}, {"type": "br_rien"}])
            avant = [B._valeur(e, j) for j in range(e["nb_joueurs"])] if e["phase"] == "marche" else None
            B.br_action(e, i, m, t)
            assert avant is None or avant == [B._valeur(e, j) for j in range(e["nb_joueurs"])], "une action ne donne jamais d argent"
        t += random.uniform(0, 3)
    else:
        raise AssertionError("partie figee")
    f = e["final"]
    assert sorted(f["classement"]) == list(range(e["nb_joueurs"]))
    assert all(e["fortunes"][g] == max(e["fortunes"]) for g in f["gagnants"])


def _seance(e, mouvements, krach=False):
    """Impose le tirage de la seance en cours."""
    e["mouvements"], e["krach"] = list(mouvements), krach


def scenario():
    """Quatre joueurs : ordres, pression, rumeurs vraies et fausses, krach, renflouement."""
    random.seed(1)
    e = B.br_initialiser(["A", "B", "C", "D"], 0, seances=8)
    e["prix"] = [10] * N
    _seance(e, [3, -3, 1, -1, 5, -5])
    assert agir(e, 0, "br_ordres", cave=cave(biere=11))[0]["msg"]["type"] == "erreur", "cave pleine"
    e["argent"][3] = 40
    refus = agir(e, 3, "br_ordres", cave=cave(biere=5))
    assert refus[0]["msg"]["type"] == "erreur" and refus[1]["msg"]["ordres"] == [0] * N, "pas assez d argent"
    e["argent"][3] = 100
    version = e["version"]
    ev = agir(e, 0, "br_ordres", cave=cave(biere=10))
    assert [x["a"] for x in ev] == [0] and e["version"] == version, "un ordre ne se voit pas"
    agir(e, 1, "br_ordres", cave=cave(vin=4))
    agir(e, 0, "br_rumeur", sens="monte", boisson=1)      # faux, B le suit
    assert agir(e, 0, "br_rumeur", sens="krach")[0]["msg"]["type"] == "erreur", "une seule rumeur"
    agir(e, 2, "br_rumeur", sens="monte", boisson=0)      # vrai, A le suit
    agir(e, 3, "br_rumeur", sens="monte", boisson=5)      # faux, personne ne suit : D boit
    for i in range(4):
        agir(e, i, "br_valider", 10)
    assert e["echeance"] == 10 + B._D["scelle"]
    agir(e, 1, "br_valider", 11, oui=False)
    assert e["echeance"] == e["fin_marche"], "on peut rouvrir ses ordres"
    agir(e, 1, "br_valider", 12)
    avancer(e)
    c, k, g = e["cloture"], B.BR_CONFIG["commission"], B._G
    # 10 bouteilles a quatre : 2,5 par tete, plafonne a 2. 4 bouteilles : 1.
    assert c["pression"] == [2, 1, 0, 0, 0, 0] and c["ecarts"] == [5, -2, 1, -1, 5, -5]
    assert c["gains"] == [50 + k["fausse"], -8, k["vraie"], 0]
    assert c["boit"] == [0, g["berne"], 0, g["menteur"]] and c["raisons"][1] == ["berne"]
    assert e["bernes"] == [1, 0, 0, 0] and e["vraies"] == [0, 0, 1, 0] and e["fausses"] == [1, 0, 0, 1]
    assert agir(e, 0, "br_ordres", cave=cave())[0]["msg"]["type"] == "erreur", "le marche est ferme"
    avancer(e, "bilan")
    for i in range(4):
        agir(e, i, "br_suivant", 50)
    assert e["phase"] == "marche" and e["seance"] == 1 and e["rumeurs"] == []
    # Krach : tout est divise par deux, A garde sa cave et boit, B a vendu a temps.
    e["argent"], e["cave"] = [0, 0, 60, 100], [cave(biere=10), cave(vin=6), cave(), cave()]
    e["prix"] = [15, 9, 10, 10, 10, 10]
    _seance(e, [3] * N, krach=True)
    agir(e, 1, "br_ordres", cave=cave())
    agir(e, 3, "br_rumeur", sens="krach")
    avancer(e)
    assert e["prix"] == [7, 4, 5, 5, 5, 5] and e["chaleur"] == 0
    assert e["cloture"]["boit"] == [g["krach"], 0, 0, 0] and e["flairs"] == [0, 1, 0, 0]
    assert e["cloture"]["rumeurs"][0]["vraie"] and e["cloture"]["rumeurs"][0]["suiveurs"] == [1]
    # Sous le plancher, le patron renfloue.
    avancer(e, "marche")
    e["argent"], e["cave"] = [30, 100, 100, 100], [cave() for _ in range(4)]
    _seance(e, [1] * N)
    avancer(e)
    assert e["fortunes"][0] == B.BR_CONFIG["plancher"] and e["cloture"]["renfloues"] == [0]
    assert e["cloture"]["boit"] == [g["renfloue"], 0, 0, 0] and e["cloture"]["gains"][0] == 0


def surchauffe():
    """Le risque monte quand la table achete, redescend quand elle vend, et les inities sont prevenus."""
    random.seed(2)
    e = B.br_initialiser(list("ABCDE"), 0)
    for i in range(5):
        agir(e, i, "br_ordres", cave=cave(biere=5, vin=5))
    avancer(e)
    haut = e["chaleur"]
    assert haut >= 15
    avancer(e, "marche")
    e["krach"] = False
    for i in range(5):
        agir(e, i, "br_ordres", cave=cave())
    avancer(e)
    assert e["chaleur"] < haut
    vus = 0
    for g in range(300):
        random.seed(g)
        n = 3 + g % 6
        e = B.br_initialiser([str(i) for i in range(n)], 0)
        avancer(e, "bilan")
        e["chaleur"] = 60
        avancer(e, "marche")
        inities = [i for i in range(n) if any(t["sens"] == "krach" for t in e["tuyaux"][str(i)])]
        assert len(inities) == ((2 if n >= 5 else 1) if e["krach"] else 0)
        vus += e["krach"]
    assert 130 < vus < 230, vus


def tuyaux_egaux():
    """Personne n est abonne aux mauvaises nouvelles : a une pres ou presque, autant de hausses chacun."""
    ecarts = []
    for n in range(3, 13):
        random.seed(n)
        e = B.br_initialiser([str(i) for i in range(n)], 0, seances=20)
        while e["phase"] != "fin":
            avancer(e, "marche")
        ecarts.append(max(e["hausses"]) - min(e["hausses"]))
    assert max(ecarts) <= 3, ecarts


def objet():
    random.seed(4)
    e = B.br_initialiser(list("ABC"), 0)
    assert B.br_objet(e, 0, 1)[0]["a"] == 0 and len(e["tuyaux"]["0"]) == 2
    a, b = e["tuyaux"]["0"]
    assert a["boisson"] != b["boisson"]
    verifier(e)
    avancer(e)
    assert B.br_objet(e, 0, 1)[0]["msg"]["type"] == "erreur"


def presence():
    """Arrivees, departs, table deserte, temps ecoule."""
    e = B.br_initialiser(list("ABC"), 0)
    e["argent"] = [90, 70, 120]
    B.br_ajouter_joueur(e, "D", 5)
    assert e["fortunes"][3] == 70 and e["tuyaux"]["3"], "le retardataire joue tout de suite"
    for i in (1, 2, 3):
        B.br_joueur_parti(e, i, 6)
    avancer(e, "attente")
    assert e["phase"] == "attente"
    B.br_joueur_revenu(e, 2, 200)
    assert e["phase"] == "marche" and "2" in e["tuyaux"]
    # Un telephone qui part et revient sans arret ne fige pas la table.
    for k in range(50):
        B.br_joueur_parti(e, 2, 200 + 5 * k), B.br_joueur_revenu(e, 2, 202 + 5 * k)
    assert e["fin_marche"] <= 200 + B._D["marche"] + B._D["retour"]
    B.br_joueur_parti(e, 2, 300)
    avancer(e, "attente")
    avancer(e)
    assert e["phase"] == "fin", "personne ne revient : on classe"
    for phase in ("marche", "cloture", "bilan"):
        for force in (False, True):
            e = B.br_initialiser(list("ABC"), 0)
            while e["phase"] != phase:
                avancer(e)
            B.br_arreter(e, force)
            assert (e["phase"] == "fin") == force
            while e["phase"] != "fin":
                avancer(e)
            assert e["seance"] <= 1 and e["final"]


# =============================================================
# EQUILIBRE
# =============================================================
def _remplir(e, i, note):
    c, prix = [0] * N, e["prix"]
    argent = e["argent"][i] + sum(q * p for q, p in zip(e["cave"][i], prix))
    for b in sorted(range(N), key=lambda b: -note[b]):
        while note[b] > 0.3 and sum(c) < CAVE and argent >= prix[b]:
            c[b] += 1
            argent -= prix[b]
    return c


def strategie(nom, e, i):
    prix, mien = e["prix"], e["tuyaux"].get(str(i), [])
    if nom == "ne fait rien":
        return e["cave"][i]
    if nom == "au hasard":
        return _remplir(e, i, [random.uniform(-1, 1) for _ in prix])
    if nom == "garde tout":
        return e["cave"][i] if sum(e["cave"][i]) == CAVE else _remplir(e, i, [50 - p for p in prix])
    if any(t["sens"] == "krach" for t in mien):
        return [0] * N
    note = [0.0] * N
    if nom == "lit tout":            # le cours, la surchauffe, son tuyau, et la reputation des autres
        note = [(12 - p) * 0.18 - e["chaleur"] / 100 * p / 2 for p in prix]
        for r in e["rumeurs"]:
            v, f = e["vraies"][r["joueur"]], e["fausses"][r["joueur"]]
            if r["joueur"] != i and r["boisson"] is not None:
                note[r["boisson"]] += (4 * (v + 1) / (v + f + 2) - 2) * (1 if r["sens"] == "monte" else -1)
    for t in mien:
        note[t["boisson"]] += 4 if t["sens"] == "monte" else -5
    return _remplir(e, i, note)


def jouer(noms, seances, mensonge):
    """mensonge : la part de fausses rumeurs de chacun. Rend l etat final et la fortune de chacun a mi-partie."""
    n = len(noms)
    e = B.br_initialiser([str(i) for i in range(n)], 0, seances)
    milieu = None
    while e["phase"] != "fin":
        if e["phase"] == "marche":
            if e["seance"] == seances // 2:
                milieu = list(e["fortunes"])
            for i in random.sample(range(n), n):
                t = e["tuyaux"][str(i)][0]
                sens, b = t["sens"], t["boisson"]
                if random.random() < 0.75:
                    if random.random() < mensonge[i]:
                        sens = "baisse" if sens == "monte" else "monte"
                        b = random.randrange(N) if b is None else b
                    agir(e, i, "br_rumeur", sens=sens, boisson=b)
            for i in range(n):
                r = agir(e, i, "br_ordres", cave=strategie(noms[i], e, i))
                assert r[0]["msg"]["type"] == "br_prive"
        avancer(e)
    return e, milieu


def _rang(valeurs, i):
    """0 : premier, 1 : dernier ; les ex aequo partagent."""
    return (sum(v > valeurs[i] for v in valeurs) + (valeurs.count(valeurs[i]) - 1) / 2) / (len(valeurs) - 1)


def equilibre():
    random.seed(7)
    noms = ["lit tout", "suit son tuyau", "au hasard", "garde tout", "ne fait rien"]
    rangs = {s: [] for s in noms}
    for _ in range(400):
        table = [random.choice(noms) for _ in range(random.choice([3, 4, 5, 6, 8]))]
        e, _m = jouer(table, 12, [0.4] * len(table))
        for i, s in enumerate(table):
            rangs[s].append(_rang(e["fortunes"], i))
    moyenne = {s: st.mean(v) for s, v in rangs.items()}
    print("Rang moyen par strategie, tables melangees (0 = toujours premier, 1 = toujours dernier) :")
    for s, m in sorted(moyenne.items(), key=lambda x: x[1]):
        print(f"  {m:.2f}  {s}")
    assert moyenne["lit tout"] < 0.25 and moyenne["lit tout"] + 0.15 < moyenne["suit son tuyau"], "lire la table doit payer"
    assert moyenne["suit son tuyau"] + 0.12 < min(moyenne[s] for s in noms[2:]), "le tuyau doit battre le hasard"
    for seances in (12, 20):
        tenus, ecarts, bu = [], [], []
        for _ in range(120):
            e, milieu = jouer(["lit tout"] * 8, seances, [0.4] * 8)
            f = e["fortunes"]
            tenus.append(f[milieu.index(max(milieu))] == max(f))
            ecarts.append(max(f) / st.median(f))
            bu.append(st.mean(e["gorgees"]))
        print(f"  {seances} seances a 8 : le premier a mi-partie gagne {st.mean(tenus):.0%} du temps, premier / median "
              f"{st.mean(ecarts):.2f} (au pire {max(ecarts):.2f}), {st.mean(bu):.1f} gorgees chacun")
        assert st.mean(tenus) < 0.7 and st.mean(ecarts) < 1.35, "un joueur s envole"
    menteurs = {}
    for m in (0, 0.5, 1):
        r = []
        for _ in range(200):
            e, _m = jouer(["lit tout"] * 6, 20, [m] + [0.4] * 5)
            r.append(_rang(e["fortunes"], 0))
        menteurs[m] = st.mean(r)
    print("  rang selon la part de mensonges : " + ", ".join(f"{m:.0%} -> {r:.2f}" for m, r in menteurs.items()))
    assert abs(menteurs[0.5] - menteurs[0]) < 0.12, "mentir de temps en temps doit valoir dire vrai"
    assert menteurs[1] > menteurs[0.5] - 0.03, "mentir tout le temps ne doit pas payer"


def main():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    scenario()
    surchauffe()
    tuyaux_egaux()
    objet()
    presence()
    equilibre()
    for k in range(nb):
        partie(random.Random(k).randint(B.BR_JOUEURS_MIN, B.BR_JOUEURS_MAX), k)
    print(f"La Bourse du comptoir : {nb} parties au hasard OK.")


if __name__ == "__main__":
    main()
