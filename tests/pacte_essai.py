"""
Essai du moteur du Pacte, hors ligne : des centaines de parties au hasard (3 a
12 joueurs, signatures valides et absurdes, absents, retardataires, delais
depasses), des cas a la main, et l equilibre : trahir a chaque fois ne doit
jamais etre la meilleure strategie.
Usage : python tests/pacte_essai.py [nombre de parties]
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import pacte as P

COMPTES = ("noms", "partis", "suivants", "points", "confiance", "gorgees", "partages", "trahisons", "rafles", "plus_gros",
           "fois_indic")


def signer(e, i, choix, t=1):
    return P.pa_action(e, i, {"type": "pa_signer", "choix": choix}, t)


def avancer(e, phase=None):
    """Laisse passer les delais jusqu a cette phase (ou une seule echeance)."""
    while True:
        P.pa_expirer(e, e["echeance"] + 0.1)
        if phase is None or e["phase"] in (phase, "fin"):
            return


def verifier(e):
    n = e["nb_joueurs"]
    pub = P.pa_etat_public(e, 0)
    json.dumps(pub)
    for c in COMPTES:
        assert len(e[c]) == n, c
    # Rien d un pacte pas encore decouvert ne sort, ni le pari de l indic, ni l avocat.
    for k, p in enumerate(pub["paires"]):
        if k >= e["devoiles"]:
            assert p["choix"] is p["issue"] is p["gains"] is p["boit"] is p["avocat"] is None
    assert not {"choix", "pari", "avocats"} & set(pub)
    if e["phase"] == "nego":
        assert "trahir" not in repr({k: v for k, v in pub.items() if k != "souvenirs"})
        assert pub["indic_resultat"] is None
        assis = [i for p in e["paires"] for i in p["joueurs"]]
        assert len(assis) == len(set(assis)) and e["indic"] not in assis
    assert (e["echeance"] is None) == (e["phase"] == "fin")
    assert all(0 <= c <= P._C["max"] for c in e["confiance"]) and all(g >= 0 for g in e["gorgees"])


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    e = P.pa_initialiser([f"J{i}" for i in range(n)], t, manches=random.choice([None, 6, 10, 14, "x", True, 7]))
    assert e["nb_manches"] in (6, 10, 14)
    for _ in range(5000):
        verifier(e)
        if e["phase"] == "fin":
            break
        r, i = random.random(), random.randrange(e["nb_joueurs"])
        points = list(e["points"])
        if r < 0.05:
            if e["partis"][i]:
                P.pa_joueur_revenu(e, i, t)
            else:
                P.pa_joueur_parti(e, i, t)
        elif r < 0.06 and e["nb_joueurs"] < P.PA_JOUEURS_MAX:
            mini = min([e["points"][j] for j in P._presents(e)] or e["points"])
            P.pa_ajouter_joueur(e, "Neuf", t)
            assert e["points"][-1] == mini
        elif r < 0.2:
            t = max(t, e["echeance"] + 0.1)
            P.pa_expirer(e, t)
        elif r < 0.22:
            P.pa_objet(e, i, t)
        else:
            m = random.choice([
                {"type": "pa_signer", "choix": random.choice(["partager", "trahir", "trahir", None, 3, []])},
                {"type": "pa_parier", "paire": random.choice([0, 1, -1, 99, None, True, "0"]), "issue": random.choice([*P.ISSUES, "rompu", None, {}])},
                {"type": "pa_suivant"}, {"type": "pa_rien"}])
            P.pa_action(e, i, m, t)
            assert e["phase"] == "fin" or e["points"] == points, "une action ne donne jamais de points"
        t += random.uniform(0, 3)
    else:
        raise AssertionError("partie figee")
    f = e["final"]
    assert sorted(f["classement"]) == list(range(e["nb_joueurs"]))
    assert set(f["gagnants"]) <= {i for i, p in enumerate(e["points"]) if p == max(e["points"])}


def rotation():
    """Personne ne s ennuie : chacun croise tout le monde, l indic tourne."""
    for n in range(3, 13):
        random.seed(n)
        e = P.pa_initialiser([f"J{i}" for i in range(n)], 0, manches=14)
        while e["phase"] != "fin":
            avancer(e, "nego")
        assert max(e["fois_indic"]) - min(e["fois_indic"]) <= 1, (n, e["fois_indic"])
        assert sum(e["fois_indic"]) == (14 if n % 2 else 0)
        vus = [e["rencontres"].get(P._cle(a, b), 0) for a in range(n) for b in range(a)]
        assert min(vus) >= 1 and max(vus) - min(vus) <= (3 if n % 2 else 2), (n, vus)


def scenario():
    """Quatre joueurs : les quatre issues, la confiance et les gorgees."""
    random.seed(1)
    e = P.pa_initialiser(["A", "B", "C", "D"], 0, manches=6)
    (a, b), (c, d) = (p["joueurs"] for p in e["paires"])
    assert [p["cagnotte"] for p in e["paires"]] == [6, 6]
    assert signer(e, a, "rien")[0]["msg"]["type"] == "erreur"
    ev = signer(e, a, "trahir")
    assert ev == [{"a": a, "msg": {"type": "pa_choix", "index": a, "manche": 1, "choix": "trahir", "pari": None, "avocat": False}}]
    assert P.pa_choix(e, a)["choix"] == "trahir" and P.pa_choix(e, b) is None
    signer(e, a, "partager")                # on peut changer d avis
    signer(e, b, "partager")
    signer(e, c, "partager")
    assert e["echeance"] == 60
    signer(e, d, "trahir", 10)
    assert e["echeance"] == 10 + P._D["scelle"], "tout le monde a signe : on ouvre bientot"
    avancer(e)
    assert e["phase"] == "revelation" and signer(e, a, "trahir")[0]["msg"]["type"] == "erreur"
    avancer(e)
    assert e["paires"][0]["issue"] == "partage" and e["paires"][1]["issue"] is None, "un pacte a la fois"
    avancer(e, "bilan")
    pts = {a: 3, b: 3, c: 0, d: 6}
    assert e["points"] == [pts[i] for i in range(4)]
    assert e["confiance"] == [{a: 2, b: 2, c: 2, d: 0}[i] for i in range(4)]
    assert e["gorgees"] == [{c: P._G["trahi"]}.get(i, 0) for i in range(4)]
    assert e["rafles"][d] == 1 and e["plus_gros"][d] == 6 and e["souvenirs"][f"{d}>{c}"] == "trahir"
    for i in range(4):
        P.pa_action(e, i, {"type": "pa_suivant"}, 50)
    assert e["phase"] == "nego" and e["manche"] == 1
    # Deux traitres : tout est perdu. Une signature manque : celui qui a signe garde sa moitie.
    (a, b), (c, d) = (p["joueurs"] for p in e["paires"])
    avant, bu = list(e["points"]), list(e["gorgees"])
    signer(e, a, "trahir"), signer(e, b, "trahir"), signer(e, c, "trahir")
    avancer(e, "bilan")
    assert [p["issue"] for p in e["paires"]] == ["double", "rompu"]
    gains = {c: e["paires"][1]["cagnotte"] // 2}
    boit = {a: P._G["double"], b: P._G["double"], d: P._G["sans_signature"]}
    assert e["points"] == [avant[i] + gains.get(i, 0) for i in range(4)]
    assert e["gorgees"] == [bu[i] + boit.get(i, 0) for i in range(4)]
    # Manche 3 : une clause, cagnottes doublees.
    avancer(e, "nego")
    assert e["clause"]["fois"] == 2
    for p in e["paires"]:
        assert p["cagnotte"] == 2 * (2 + 2 * sum(e["confiance"][i] for i in p["joueurs"]))
    # L absent ne boit pas.
    (a, b), _ = (p["joueurs"] for p in e["paires"])
    bu = list(e["gorgees"])
    P.pa_joueur_parti(e, a, 100)
    avancer(e, "bilan")
    assert e["gorgees"][a] == bu[a] and e["gorgees"][b] == bu[b] + P._G["sans_signature"]
    # Trahir quelqu un sans aucun coeur ne coute rien.
    e["partis"] = [False] * 4
    avancer(e, "nego")
    (a, b), (c, d) = (p["joueurs"] for p in e["paires"])
    e["confiance"][a], e["confiance"][b], e["confiance"][c], e["confiance"][d] = 3, 0, 2, 2
    for i, choix in ((a, "trahir"), (b, "partager"), (c, "trahir"), (d, "partager")):
        signer(e, i, choix)
    avancer(e, "bilan")
    assert [e["confiance"][i] for i in (a, b, c, d)] == [3, 1, 0, 3]
    # Fin : les coeurs rapportent, le dernier boit.
    while e["phase"] != "fin":
        points, coeurs = list(e["points"]), list(e["confiance"])
        avancer(e)
    assert e["points"] == [p + 3 * k for p, k in zip(points, coeurs)] and e["final"]["bonus"] == [3 * k for k in coeurs]


def indic():
    """Table impaire : l indic parie sur un pacte, resultat au moment ou il s ouvre."""
    for issue, choix in (("partage", ("partager", "partager")), ("trahison", ("partager", "trahir")), ("double", ("trahir", "trahir"))):
        for pari in P.ISSUES:
            e = P.pa_initialiser(["A", "B", "C"], 0)
            i, (a, b) = e["indic"], e["paires"][0]["joueurs"]
            assert signer(e, i, "partager")[0]["msg"]["type"] == "erreur"
            assert P.pa_action(e, a, {"type": "pa_parier", "paire": 0, "issue": pari}, 1)[0]["msg"]["type"] == "erreur"
            P.pa_action(e, i, {"type": "pa_parier", "paire": 0, "issue": pari}, 1)
            assert P.pa_etat_public(e, 1)["a_signe"][i] and P.pa_choix(e, a) is None
            assert P.pa_choix(e, i)["pari"] == {"paire": 0, "issue": pari}
            signer(e, a, choix[0]), signer(e, b, choix[1])
            avancer(e, "bilan")
            bon = pari == issue
            assert e["points"][i] == (P.PA_CONFIG["indic"][issue] if bon else 0)
            assert e["gorgees"][i] == (0 if bon else P._G["indic_rate"])
    e = P.pa_initialiser(["A", "B", "C"], 0)
    avancer(e, "bilan")
    assert e["gorgees"][e["indic"]] == P._G["sans_signature"], "l indic aussi doit jouer"


def avocat():
    """Objet de Grande Soiree : la confiance amortie, en secret."""
    for choix, attendu in (("trahir", 2), ("partager", 4)):
        e = P.pa_initialiser(["A", "B"] + ["C", "D"], 0)
        a, b = e["paires"][0]["joueurs"]
        e["confiance"] = [3] * 4
        if choix == "partager":
            e["confiance"][a] = 2
        assert P.pa_objet(e, a, 1)[0]["a"] == a and "avocats" not in P.pa_etat_public(e, 1)
        assert P.pa_objet(e, a, 1)[0]["msg"]["type"] == "erreur", "un seul par pacte"
        signer(e, a, choix), signer(e, b, "partager")
        avancer(e, "revelation")
        assert P.pa_objet(e, b, 1)[0]["msg"]["type"] == "erreur"
        avancer(e, "bilan")
        assert e["confiance"][a] == attendu and e["confiance"][b] == 4
        avancer(e, "nego")
        assert not e["avocats"], "il ne sert qu une fois"


def presence():
    """Arrivees, departs, table deserte, temps ecoule."""
    e = P.pa_initialiser(["A", "B", "C", "D"], 0)
    e["points"] = [5, 3, 9, 4]
    P.pa_ajouter_joueur(e, "E", 1)
    assert e["points"][4] == 3 and e["indic"] == 4, "le retardataire fait l indic tout de suite"
    P.pa_ajouter_joueur(e, "F", 1)
    avancer(e, "bilan")
    assert e["gorgees"][5] == 0, "le second attend la manche suivante, sans boire"
    avancer(e, "nego")
    assert len(e["paires"]) == 3 and e["indic"] is None
    for i in range(1, 6):
        P.pa_joueur_parti(e, i, 100)
    avancer(e, "attente")
    assert e["phase"] == "attente"
    P.pa_joueur_revenu(e, 2, 200)
    assert e["phase"] == "nego" and e["paires"][0]["joueurs"] == [0, 2]
    P.pa_joueur_parti(e, 2, 200)
    avancer(e, "attente")
    avancer(e)
    assert e["phase"] == "fin", "personne ne revient : on classe"
    for phase in ("nego", "revelation", "bilan"):
        for force in (False, True):
            e = P.pa_initialiser(["A", "B", "C"], 0)
            while e["phase"] != phase:
                avancer(e)
            P.pa_arreter(e, force)
            assert (e["phase"] == "fin") == force
            while e["phase"] != "fin":
                avancer(e)
            assert e["manche"] <= 1 and e["final"]


# =============================================================
# EQUILIBRE
# =============================================================
def _rancunier(e, i, autre, pot):
    return e["confiance"][autre] == 0 or e["souvenirs"].get(f"{autre}>{i}") == "trahir"


STRATEGIES = {
    "partage toujours": lambda e, i, autre, pot: False,
    "trahit toujours": lambda e, i, autre, pot: True,
    "trahit une fois sur deux": lambda e, i, autre, pot: random.random() < 0.5,
    "trahit un peu": lambda e, i, autre, pot: random.random() < 0.25,
    "rancunier": _rancunier,
    "justicier": lambda e, i, autre, pot: e["confiance"][autre] == 0,
    "trahit les gros": lambda e, i, autre, pot: pot >= 14,
    "trahit a la fin": lambda e, i, autre, pot: e["manche"] + 1 == e["nb_manches"] or _rancunier(e, i, autre, pot),
}


def _jouer(noms_strat):
    n = len(noms_strat)
    e = P.pa_initialiser([str(i) for i in range(n)], 0)
    while e["phase"] != "fin":
        if e["phase"] == "nego":
            for p in e["paires"]:
                for i, autre in (p["joueurs"], p["joueurs"][::-1]):
                    signer(e, i, "trahir" if STRATEGIES[noms_strat[i]](e, i, autre, p["cagnotte"]) else "partager")
            if e["indic"] is not None:
                P.pa_action(e, e["indic"], {"type": "pa_parier", "paire": 0, "issue": random.choice(["partage", "trahison"])}, 1)
        avancer(e)
    ordre = [P.pa_ordre(e, i) for i in range(n)]
    # Rang ramene entre 0 (premier) et 1 (dernier) ; les ex aequo partagent.
    rangs = [(sum(o < x for o in ordre) + (ordre.count(x) - 1) / 2) / (n - 1) for x in ordre]
    return rangs, n - len(set(ordre)), e


def equilibre():
    random.seed(7)
    rangs = {s: [] for s in STRATEGIES}
    egaux = joueurs = 0
    pactes, paris = [], []
    for _ in range(1200):
        n = random.choice([3, 4, 5, 6, 8])
        choix = [random.choice(list(STRATEGIES)) for _ in range(n)]
        r, eg, e = _jouer(choix)
        egaux, joueurs = egaux + eg, joueurs + n
        for s, x in zip(choix, r):
            rangs[s].append(x)
    moyenne = {s: sum(v) / len(v) for s, v in rangs.items()}
    print("Rang moyen par strategie, tables melangees (0 = toujours premier, 1 = toujours dernier) :")
    for s, m in sorted(moyenne.items(), key=lambda x: x[1]):
        print(f"  {m:.2f}  {s}")
    ordre = sorted(moyenne, key=moyenne.get)
    assert moyenne["trahit toujours"] > 0.6, "trahir a chaque fois paie trop"
    assert ordre[0] not in ("trahit toujours", "partage toujours"), "la meilleure strategie doit lire les autres"
    # Un traitre permanent face a des gens qui se vengent.
    seul = [_jouer(["trahit toujours"] + ["rancunier"] * (n - 1))[0][0] for n in (4, 5, 6, 8) for _ in range(60)]
    assert sum(seul) / len(seul) > 0.7, "la table doit pouvoir punir un traitre"
    part = egaux / joueurs
    print(f"  ex aequo : {part:.1%} des joueurs ; traitre permanent chez des rancuniers : {sum(seul) / len(seul):.2f}")
    assert part < 0.05, part


def main():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    rotation()
    scenario()
    indic()
    avocat()
    presence()
    equilibre()
    for k in range(nb):
        partie(random.Random(k).randint(P.PA_JOUEURS_MIN, P.PA_JOUEURS_MAX), k)
    print(f"Le Pacte : {nb} parties au hasard OK.")


if __name__ == "__main__":
    main()
