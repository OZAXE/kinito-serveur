"""
Essais des Encheres : parties au hasard (departs, retours, retardataires,
messages absurdes), puis chaque regle une par une.
Usage : python tests/encheres_essai.py [nombre de parties]
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import encheres as E
from encheres_themes import EN_THEMES

PAR_JOUEUR = ("noms", "partis", "suivants", "points", "gorgees", "actifs", "reussis", "rates", "defi_max")


def verifier(etat):
    json.dumps(etat)
    n = etat["nb_joueurs"]
    for cle in PAR_JOUEUR:
        assert len(etat[cle]) == n, cle
    pub = E.en_etat_public(etat, 0)
    brut = json.dumps(pub, ensure_ascii=False)
    a_venir = [t[1] for t in etat["tirage"][etat["lot"] + 1:] + etat["reserve"]]
    assert not any(json.dumps(t, ensure_ascii=False) in brut for t in a_venir), "un theme a venir a fui"
    phase, e = etat["phase"], etat["enchere"]
    assert (etat["echeance"] is None) == (phase == "fin"), "une phase sans chrono fige la table"
    if e:
        assert e["n"] <= E.EN_CONFIG["enchere"]["maximum"] and etat["challenger"] != e["joueur"]
    if phase in ("chrono", "jugement"):
        assert 0 <= etat["compte"] <= etat["objectif"] and etat["greffier"] != e["joueur"]
        assert e["joueur"] not in pub["juges"]
    if etat["resultat"]:
        r = etat["resultat"]
        assert len(r["points"]) == len(r["boit"]) == n


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    etat = E.en_initialiser([f"J{i}" for i in range(n)], t, lots=random.choice([None, 6, 10, 15, 7, "x", True, []]))
    lots = etat["nb_lots"]
    assert lots in (6, 10, 15)
    issues = []
    for _ in range(6000):
        verifier(etat)
        if etat["phase"] == "fin":
            break
        r, i = random.random(), random.randrange(-1, n + 1)
        avant, version = etat["phase"], etat["version"]
        if r < 0.04 and 0 <= i < n:
            if etat["partis"][i]:
                E.en_joueur_revenu(etat, i)
            else:
                E.en_joueur_parti(etat, i, t)
        elif r < 0.045 and n < E.EN_JOUEURS_MAX:
            presents = [etat["points"][j] for j in range(n) if not etat["partis"][j]] or etat["points"]
            E.en_ajouter_joueur(etat, f"J{n}")
            n += 1
            assert etat["points"][-1] == min(presents)
        elif r < 0.14:
            t = etat["echeance"] + 0.1
            E.en_expirer(etat, t)
            assert etat["version"] > version
        elif r < 0.145:
            E.en_objet(etat, i, t)
        else:
            e = etat["enchere"]
            base = e["n"] if e else etat["tirage"][etat["lot"]][0] - 1
            m = {"type": random.choice(list(E.EN_ACTIONS) + ["en_rien"]),
                 "n": random.choice([base, base + 1, base + 2, base + 3, base + 50, None, "8", True, -1, 2.5]),
                 "compte": random.choice([etat["compte"] + 1, etat["compte"] + 1, 0, 999, -4, None, "3"]),
                 "reussi": random.choice([True, False, None, 1])}
            E.en_action(etat, i, m, t)
        t += random.uniform(0, 2)
        if etat["phase"] == "resultat" and avant != "resultat":
            issues.append(etat["resultat"]["issue"])
    else:
        raise AssertionError("partie figee")
    assert len(issues) == lots
    f = etat["final"]
    assert sorted(f["classement"]) == list(range(n)) and f["gagnants"]
    return issues


# --- Regles, une par une ---
def table(n=5, **o):
    e = E.en_initialiser(list("ABCDEFGHIJKL"[:n]), 0, **o)
    e["ouvreur"] = 0
    return e


def dire(e, i, quoi, t=1.0, **m):
    return E.en_action(e, i, {"type": "en_" + quoi, **m}, t)


def refuse(ev):
    return bool(ev) and ev[0]["msg"]["type"] == "erreur"


def essai_encheres():
    e = table()
    mise = e["tirage"][0][0]
    assert refuse(dire(e, 1, "encherir", n=mise)), "seul l ouvreur ouvre"
    assert refuse(dire(e, 0, "encherir", n=mise - 1)), "pas sous la mise a prix"
    dire(e, 0, "encherir", n=mise)
    assert refuse(dire(e, 0, "encherir", n=mise + 1)), "on ne monte pas sur soi-meme"
    dire(e, 1, "encherir", n=mise + 2)
    assert refuse(dire(e, 2, "encherir", n=mise + 2)), "le meme nombre arrive trop tard"
    assert refuse(dire(e, 2, "encherir", n=mise + 13)), "un saut enorme est refuse"
    assert refuse(dire(e, 2, "defier", n=mise)), "defi lance juste avant une hausse : refuse"
    assert refuse(dire(e, 1, "defier", n=mise + 2)), "on ne se defie pas"
    dire(e, 2, "defier", n=mise + 2)
    assert e["phase"] == "pret" and e["challenger"] == 2 and e["objectif"] == mise + 2
    # Une enchere qui s eternise finit par s accelerer.
    e = table()
    dire(e, 0, "encherir", 0, n=5)
    dire(e, 1, "encherir", 39, n=6)
    assert e["echeance"] == 39 + E._D["enchere"]
    dire(e, 0, "encherir", 45, n=7)
    assert e["echeance"] == 45 + E._D["nerveux"]


def jusqu_au_chrono(e, n, challenger=None):
    dire(e, 0, "encherir", n=n)
    if challenger is None:
        E.en_expirer(e, e["echeance"])
    else:
        dire(e, challenger, "defier", n=n)
    assert e["phase"] == "pret"
    E.en_expirer(e, e["echeance"])
    assert e["phase"] == "chrono"


def essai_comptage_et_votes():
    e = table()
    jusqu_au_chrono(e, 6, 1)
    assert e["greffier"] == 2, "le greffier est neutre : ni celui qui cite, ni son challenger"
    assert dire(e, 3, "compter", compte=6) == [] and e["compte"] == 0, "lui seul compte"
    dire(e, 2, "compter", compte=4)
    v = e["version"]
    dire(e, 2, "compter", compte=4)
    assert e["version"] == v, "un message double ne compte pas"
    dire(e, 2, "compter", compte=3)
    dire(e, 2, "compter", compte=6)
    assert e["phase"] == "jugement", "le compte y est : le chrono s arrete"
    assert refuse(dire(e, 0, "voter", reussi=True)) and refuse(dire(e, 1, "voter", reussi=False)), "les deux en cause ne jugent pas"
    # Desaccord : la majorite des juges l emporte sur le compte.
    dire(e, 2, "voter", reussi=True)
    dire(e, 3, "voter", reussi=False)
    dire(e, 4, "voter", reussi=False)
    r = e["resultat"]
    assert r["issue"] == "rate" and r["points"] == [-1, 2, 0, 0, 0] and r["boit"] == [2, 0, 0, 0, 0]
    # Egalite, ou personne ne vote : le compte fait foi.
    for votes, compte, issue in (({2: True, 3: False}, 6, "reussi"), ({2: True, 3: False}, 5, "rate"), ({}, 6, "reussi"), ({}, 2, "rate")):
        e = table()
        jusqu_au_chrono(e, 6, 1)
        dire(e, 2, "compter", compte=compte)
        if e["phase"] == "chrono":
            E.en_expirer(e, e["echeance"])
        for j, x in votes.items():
            dire(e, j, "voter", reussi=x)
        E.en_expirer(e, e["echeance"])
        assert e["resultat"]["issue"] == issue
        if issue == "reussi":
            assert e["points"] == [3, -1, 0, 0, 0] and e["gorgees"] == [0, 2, 0, 0, 0] and e["defi_max"][0] == 6
    # Dose « table » (Grande Soiree) : les juges boivent meme quand il y avait un defi.
    e = table(4, doses={"table": 1})
    jusqu_au_chrono(e, 5, 1)
    dire(e, 2, "compter", compte=5)
    E.en_expirer(e, e["echeance"])
    assert e["gorgees"] == [0, 2, 1, 1]
    # A trois, le seul neutre tranche. Personne n a defie : les autres boivent si c est reussi.
    e = table(3)
    jusqu_au_chrono(e, 5, 1)
    assert E.en_etat_public(e, 0)["juges"] == [2]
    e = table(4)
    jusqu_au_chrono(e, 5)
    dire(e, e["greffier"], "compter", compte=5)
    for j in (1, 2, 3):
        dire(e, j, "voter", reussi=True)
    assert e["gorgees"] == [0, 1, 1, 1] and e["points"] == [3, 0, 0, 0]
    # Celui qui cite peut jeter l eponge.
    e = table()
    jusqu_au_chrono(e, 9, 1)
    assert dire(e, 1, "abandonner") == [] and e["phase"] == "chrono"
    dire(e, 0, "abandonner")
    assert e["resultat"]["issue"] == "rate"


def essai_muet():
    """Un joueur qui n encherit jamais ouvre a son tour, d office, et boit ; personne ne l attend."""
    e = table(4)
    ouvertures = [0] * 4
    t = 0
    while e["phase"] != "fin":
        o = e["ouvreur"]
        ouvertures[o] += 1
        if o == 0:
            t = e["echeance"]
            E.en_expirer(e, t)
            assert e["enchere"] == {"joueur": 0, "n": e["tirage"][e["lot"]][0], "office": True}
        else:
            dire(e, o, "encherir", t, n=6)
        autre = next(j for j in (1, 2, 3) if j != e["enchere"]["joueur"])
        dire(e, autre, "encherir", t, n=e["enchere"]["n"] + 1)
        while e["phase"] != "resultat":
            t = e["echeance"]
            E.en_expirer(e, t)
        assert e["resultat"]["boit"][0] == (1 if o == 0 else e["resultat"]["boit"][0])
        t = e["echeance"]
        E.en_expirer(e, t)
    assert ouvertures[0] >= 3, "le plus discret ouvre plus souvent : " + str(ouvertures)


def essai_themes():
    e = table()
    avant = e["tirage"][0]
    assert dire(e, 1, "changer") == [], "l ouvreur seul change de theme"
    dire(e, 0, "changer")
    assert e["tirage"][0] != avant and refuse(dire(e, 0, "changer")), "une fois par lot"
    dire(e, 0, "encherir", n=e["tirage"][0][0])
    assert dire(e, 0, "changer") == []
    assert {avant[1], e["tirage"][0][1]} == set(e["deja"])
    textes = [t[1] for t in EN_THEMES]
    assert len(set(textes)) == len(textes) >= 250, len(textes)
    for mise, texte in EN_THEMES:
        assert 2 < mise < 7 and len(texte) <= 60 and not texte.endswith("."), texte
    # Rien ne revient dans la soiree tant qu il reste des themes.
    deja, vus = [], []
    for _ in range(8):
        e = E.en_initialiser(list("ABC"), 0, lots=15, deja=deja)
        while e["phase"] != "fin":
            E.en_expirer(e, e["echeance"])
        deja = e["deja"]
        vus += [t[1] for t in e["tirage"]]
    assert len(set(vus)) == len(vus) == 120


def essai_absences():
    # L ouvreur part : un autre ouvre ; une table qui clignote ne retarde pas sans fin.
    e = table(3)
    for t in range(1, 40):
        o = e["ouvreur"]
        E.en_joueur_parti(e, o, t)
        E.en_joueur_revenu(e, o)
    assert e["echeance"] <= 3 + E._D["ouverture"]
    # Celui qui doit citer n est pas la : on l attend une fois, puis le lot est annule.
    e = table()
    dire(e, 0, "encherir", n=6)
    dire(e, 1, "defier", n=6)
    E.en_joueur_parti(e, 0, 2)
    E.en_expirer(e, e["echeance"])
    assert e["phase"] == "pret"
    E.en_expirer(e, e["echeance"])
    assert e["resultat"]["issue"] == "annule" and e["points"] == [0] * 5 and e["gorgees"] == [0] * 5
    # Son telephone se coupe pendant qu il parle : il continue.
    e = table()
    jusqu_au_chrono(e, 6, 1)
    E.en_joueur_parti(e, 0, 2)
    assert e["phase"] == "chrono"
    # Le greffier part : un autre reprend le compte la ou il en etait.
    dire(e, 2, "compter", compte=3)
    E.en_joueur_parti(e, 2, 3)
    assert e["greffier"] == 3 and e["compte"] == 3
    # Il ne reste que le challenger : c est lui qui compte et qui juge.
    E.en_joueur_parti(e, 3, 3)
    E.en_joueur_parti(e, 4, 3)
    assert e["greffier"] == 1 and E.en_etat_public(e, 0)["juges"] == [1]
    # Le dernier juge attendu part : on n attend plus personne.
    e = table(4)
    jusqu_au_chrono(e, 5, 1)
    dire(e, 2, "compter", compte=5)
    dire(e, 2, "voter", reussi=True)
    E.en_joueur_parti(e, 3, 10)
    assert e["echeance"] <= 10 + E._D["absent"]
    # Un retardataire : au niveau du dernier, sans ouvrir en premier.
    e = table()
    e["points"] = [3, -2, 0, 1, 1]
    E.en_ajouter_joueur(e, "Z")
    assert e["points"][5] == -2 and e["ouvreur"] == 0


def essai_ristourne_et_arret():
    e = table()
    dire(e, 0, "encherir", n=8)
    assert refuse(E.en_objet(e, 0, 1)), "trop tot"
    dire(e, 1, "defier", n=8)
    assert refuse(E.en_objet(e, 1, 1)), "pas pour les autres"
    E.en_expirer(e, e["echeance"])
    dire(e, 2, "compter", compte=6)
    ev = E.en_objet(e, 0, 5)
    assert ev[0]["a"] is None and e["objectif"] == 6 and e["phase"] == "jugement", "le compte suffit deja : on juge"
    assert dire(e, 0, "ristourne") == [], "jamais par une action du jeu"
    e = table()
    E.en_arreter(e)
    assert e["nb_lots"] == 1 and e["phase"] == "enchere"
    while e["phase"] != "fin":
        E.en_expirer(e, e["echeance"])
    assert e["lot"] == 0
    e = table()
    E.en_arreter(e, forcer=True)
    assert e["phase"] == "fin" and not e["final"]["derniers"], "tous a zero : personne n est dernier"


if __name__ == "__main__":
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    compte = {}
    for g in range(nb):
        for issue in partie(3 + g % 10, g):
            compte[issue] = compte.get(issue, 0) + 1
    print(f"{nb} parties au hasard : {compte}")
    for essai in (essai_encheres, essai_comptage_et_votes, essai_muet, essai_themes, essai_absences, essai_ristourne_et_arret):
        essai()
        print("ok ", essai.__name__)
    print("Tout est bon.")
