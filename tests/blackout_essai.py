"""
Essai du moteur de Black-out, hors ligne : des parties au hasard (3 a 12
joueurs, ordres valides et absurdes, absents, retardataires, delais depasses),
des cas a la main, la non-fuite de la vraie meteo et des ordres, et l equilibre :
aucune energie ni aucun prix fixe ne gagne toujours, reflechir paie, personne ne s envole.
Usage : python tests/blackout_essai.py [nombre de parties]
"""
import json
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import blackout as B
import bots

SOL, EOL, NUC, GAZ = range(4)
COMPTES = ("noms", "partis", "valides", "suivants", "prix", "argent", "parcs", "chantiers", "fortunes", "gorgees", "fixes",
           "vendus", "meilleur")


def agir(e, i, type_, t=1, **champs):
    return B.bl_action(e, i, {"type": type_, **champs}, t)


def ordre(e, i, prix, construire=None):
    return agir(e, i, "bl_ordres", prix=prix, construire=construire)


def avancer(e, phase=None):
    """Laisse passer les delais jusqu a cette phase (ou une seule echeance)."""
    while True:
        B.bl_expirer(e, e["echeance"] + 0.1)
        if phase is None or e["phase"] in (phase, "fin"):
            return


def verifier(e):
    n = e["nb_joueurs"]
    pub = B.bl_etat_public(e, 0)
    json.dumps(pub), json.dumps(e)
    for c in COMPTES:
        assert len(e[c]) == n, c
    # Rien de secret dans l etat public : ni vraie meteo, ni prix demande, ni chantier choisi, ni argent.
    assert not {"meteo", "pic", "ordres", "prix", "argent", "initie"} & set(pub)
    if e["phase"] == "marche":
        assert pub["cloture"] is None and pub["annonce"]["id"] == e["annonce"]
        for i in range(n):
            p = B.bl_prive(e, i)
            assert p["index"] == i and (p["meteo"] is None) == (i not in e["initie"])
    c = e["cloture"]
    if c:
        assert (c["production"] < c["demande"]) == c["panne"]
        assert sum(o["vendu"] for o in c["offres"]) == min(c["production"], c["demande"])
        assert all(0 <= o["vendu"] <= o["mw"] for o in c["offres"]) and min(c["gains"]) >= 0
        # Une centrale moins chere tourne toujours avant une plus chere.
        appele = [o["prix"] for o in c["offres"] if o["vendu"]]
        assert all(o["vendu"] == o["mw"] for o in c["offres"] if appele and o["prix"] < max(appele))
    assert (e["echeance"] is None) == (e["phase"] == "fin")
    assert min(e["argent"]) >= 0 and all(min(p) >= 0 for p in e["parcs"])


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    e = B.bl_initialiser([f"J{i}" for i in range(n)], t, annees=random.choice([None, 3, 5, "x", True, 9]))
    assert e["nb_saisons"] in (12, 20, 28)
    for _ in range(9000):
        verifier(e)
        if e["phase"] == "fin":
            break
        r, i = random.random(), random.randrange(e["nb_joueurs"])
        if r < 0.03:
            (B.bl_joueur_revenu if e["partis"][i] else B.bl_joueur_parti)(e, i, t)
        elif r < 0.035 and e["nb_joueurs"] < B.BL_JOUEURS_MAX:
            mini = min([B._valeur(e, j) for j in B._presents(e)] or e["fortunes"])
            B.bl_ajouter_joueur(e, "Neuf", t)
            assert e["fortunes"][-1] == mini
        elif r < 0.15:
            t = max(t, e["echeance"] + 0.1)
            B.bl_expirer(e, t)
        elif r < 0.16:
            B.bl_objet(e, i, t)
        else:
            m = random.choice([
                {"type": "bl_ordres", "prix": random.randint(0, 20), "construire": random.choice([None, 0, 1, 2, 3])},
                {"type": "bl_ordres", "prix": random.choice([None, -1, 21, "5", True, 1.5, []]), "construire": None},
                {"type": "bl_ordres", "prix": 5, "construire": random.choice([-1, 4, True, "0", [], 0.0])},
                {"type": "bl_valider", "oui": random.choice([True, False, None])},
                {"type": "bl_suivant"}, {"type": "bl_rien"}])
            B.bl_action(e, i, m, t)
        t += random.uniform(0, 3)
    else:
        raise AssertionError("partie figee")
    f = e["final"]
    assert sorted(f["classement"]) == list(range(e["nb_joueurs"]))
    assert all(e["fortunes"][g] == max(e["fortunes"]) for g in f["gagnants"])


def scenario():
    """Trois joueurs au printemps : ordre d appel, prix paye, chantiers, black-out."""
    random.seed(1)
    e = B.bl_initialiser(["A", "B", "C"], 0, annees=3)
    e["annonce"], e["meteo"], e["pic"] = "saison", "saison", None
    # Printemps : un panneau fait 2 MW, un gaz 3. Demande : 5 par tete, 15 ; production : 15.
    pub = B.bl_etat_public(e, 0)
    assert pub["demande"] == 15 and pub["production"] == 15 and pub["energies"][GAZ]["mw"] == 3
    assert ordre(e, 0, 9, NUC)[0]["msg"]["type"] == "erreur", "pas assez d argent"
    version = e["version"]
    ev = ordre(e, 0, 9, GAZ)
    assert [x["a"] for x in ev] == [0] and e["version"] == version, "un ordre ne se voit pas"
    ordre(e, 1, 12)
    ordre(e, 2, 20)
    for i in range(3):
        agir(e, i, "bl_valider", 10)
    assert e["echeance"] == 10 + B._D["scelle"]
    agir(e, 1, "bl_valider", 11, oui=False)
    assert e["echeance"] == e["fin_marche"], "on peut rouvrir ses ordres"
    agir(e, 1, "bl_valider", 12)
    avancer(e)
    c = e["cloture"]
    # Le gaz de A tourne tout de suite : 6 de solaire, 6 de A a 9 €, 3 de B a 12 €, rien pour le gaz de C.
    assert c["production"] == 18 and c["prix"] == 12 and c["fixeurs"] == [1] and c["lances"] == [GAZ, None, None]
    assert c["gains"] == [2 * 12 + 6 * (9 - 8), 2 * 12 + 3 * (12 - 8), 2 * 12], c["gains"]
    assert e["argent"][0] == 60 - 50 + 30 and c["boit"] == [0, 0, 0]
    assert ordre(e, 0, 9)[0]["msg"]["type"] == "erreur", "le marche est ferme"
    avancer(e, "bilan")
    for i in range(3):
        agir(e, i, "bl_suivant", 50)
    # Ete : le nucleaire est livre deux saisons plus tard, le prix est garde.
    assert e["phase"] == "marche" and e["saison"] == 1 and B.bl_prive(e, 1)["prix"] == 12
    e["argent"] = [200, 200, 0]
    ordre(e, 0, 0, NUC)
    ordre(e, 1, 0, EOL)
    avancer(e)
    assert e["parcs"][0][NUC] == 0 and e["parcs"][1][EOL] == 0
    avancer(e, "marche")
    avancer(e)
    assert e["parcs"][0][NUC] == 0 and e["parcs"][1][EOL] == 1
    avancer(e, "marche")
    # Hiver sans vent : il manque du courant, personne n est paye, tout le monde boit, sauf l absent.
    e["annonce"], e["meteo"] = "saison", "grisaille"
    B.bl_joueur_parti(e, 2, 60)
    avant = list(e["argent"])
    bu = list(e["gorgees"])
    avancer(e)
    c, g = e["cloture"], B._G
    assert e["parcs"][0][NUC] == 1 and c["panne"] and not c["juste"] and c["prix"] is None and e["historique"][-1] is None
    assert e["argent"] == avant and [a - b for a, b in zip(e["gorgees"], bu)] == [g["panne"], g["panne"], 0]
    # Facture salee, et celui qui n a rien vendu boit.
    e = B.bl_initialiser(["A", "B", "C"], 0, annees=3)
    e["annonce"], e["meteo"], e["pic"] = "saison", "saison", None
    e["parcs"] = [[1, 0, 0, 1], [0, 0, 0, 5], [0, 0, 0, 1]]
    ordre(e, 0, 0), ordre(e, 1, 18), ordre(e, 2, 19)
    avancer(e)
    assert e["cloture"]["boit"] == [0, g["salee"], g["invendu"]] and e["cloture"]["raisons"][1] == ["salee"]


def pic():
    e = B.bl_initialiser(["A", "B", "C"], 0)
    e["annonce"], e["meteo"], e["pic"] = "saison", "saison", "Finale"
    avancer(e)
    assert e["cloture"]["demande"] == 20 and e["cloture"]["panne"] and e["cloture"]["pic"] == "Finale"


def egalite():
    """A prix egal, un MW chacun son tour, le plus pauvre d abord."""
    e = B.bl_initialiser(["A", "B", "C"], 0)
    e["meteo"] = "saison"
    e["parcs"], e["fortunes"] = [[0, 0, 0, 2]] * 3, [30, 10, 20]
    e["prix"] = [9, 9, 9]
    offres, prix = B._appeler(e, B._productions(0, "saison"), 5)
    assert prix == 9 and [next(o["vendu"] for o in offres if o["joueur"] == i) for i in range(3)] == [1, 2, 2]


def lois():
    random.seed(3)
    for k, l in enumerate(B.BL_CONFIG["lois"]):
        e = B.bl_initialiser(["A", "B", "C"], 0)
        neutre = (B._achats(e), B._couts(e), B._plafond(e), B._demande(e, 0, "saison"))
        e["loi"] = dict(l)
        assert (B._achats(e), B._couts(e), B._plafond(e), B._demande(e, 0, "saison")) != neutre, l["id"]
        assert B._couts(e)[GAZ] > 0
    e["loi"] = dict(next(l for l in B.BL_CONFIG["lois"] if l["id"] == "plafond"))
    assert ordre(e, 0, 20)[0]["msg"]["prix"] == B.BL_CONFIG["loi_plafond"]


def meteo():
    """L annonce tombe juste comme promis, et le risque affiche dit vrai."""
    random.seed(5)
    justes = risques = pannes = nb = 0
    for g in range(150):
        e = B.bl_initialiser(["A", "B", "C", "D"], 0, annees=3)
        while e["phase"] != "fin":
            if e["phase"] == "marche":
                risques += B._risque(e)
                nb += 1
            elif e["phase"] == "cloture":
                justes += e["cloture"]["juste"]
                pannes += e["cloture"]["panne"]
            avancer(e)
    assert abs(justes / nb - B.BL_CONFIG["fiabilite"]) < 0.05
    assert abs(risques / 100 - pannes) < nb * 0.04, (risques / 100, pannes)


def objet():
    random.seed(4)
    e = B.bl_initialiser(list("ABC"), 0)
    ev = B.bl_objet(e, 0, 1)
    assert ev[0]["a"] == 0 and ev[0]["msg"]["meteo"]["id"] == e["meteo"] and B.bl_prive(e, 1)["meteo"] is None
    assert B.bl_objet(e, 0, 1)[0]["msg"]["type"] == "erreur"
    verifier(e)
    avancer(e)
    assert B.bl_objet(e, 1, 1)[0]["msg"]["type"] == "erreur"


def presence():
    """Arrivees, departs, table deserte, temps ecoule."""
    e = B.bl_initialiser(list("ABC"), 0)
    e["argent"] = [90, 70, 120]
    e["chantiers"][1] = [{"energie": NUC, "reste": 2}]
    e["argent"][1] = 0
    demande = B.bl_etat_public(e, 0)["demande"]
    B.bl_ajouter_joueur(e, "D", 5)
    assert e["parcs"][3] == e["parcs"][1] and e["chantiers"][3] == e["chantiers"][1] and e["chantiers"][3][0] is not e["chantiers"][1][0]
    assert B.bl_etat_public(e, 0)["demande"] > demande, "la ville grandit avec lui"
    for i in (1, 2, 3):
        B.bl_joueur_parti(e, i, 6)
    avancer(e, "attente")
    assert e["phase"] == "attente"
    B.bl_joueur_revenu(e, 2, 200)
    assert e["phase"] == "marche"
    # Un telephone qui part et revient sans arret ne fige pas la table.
    for k in range(50):
        B.bl_joueur_parti(e, 2, 200 + 5 * k), B.bl_joueur_revenu(e, 2, 202 + 5 * k)
    assert e["fin_marche"] <= 200 + B._D["marche"] + B._D["retour"]
    B.bl_joueur_parti(e, 2, 300)
    avancer(e, "attente")
    avancer(e)
    assert e["phase"] == "fin", "personne ne revient : on classe"
    for phase in ("marche", "cloture", "bilan"):
        for force in (False, True):
            e = B.bl_initialiser(list("ABC"), 0)
            while e["phase"] != phase:
                avancer(e)
            B.bl_arreter(e, force)
            assert (e["phase"] == "fin") == force
            while e["phase"] != "fin":
                avancer(e)
            assert e["saison"] <= 1 and e["final"]


# =============================================================
# EQUILIBRE
# =============================================================
FIXES = {"au prix coûtant": 0, "toujours 11 €": 11, "toujours 15 €": 15}
SEULES = {"tout solaire": SOL, "tout éolien": EOL, "tout nucléaire": NUC, "tout gaz": GAZ}


def strategie(nom, e, i, vus):
    argent, achats, reste = e["argent"][i], B._achats(e), e["nb_saisons"] - e["saison"]
    if nom == "ne fait rien":
        return 0, None
    if nom == "au hasard":
        k = random.randrange(4)
        return random.randint(0, 15), k if achats[k] <= argent else None
    if nom in SEULES:
        k = SEULES[nom]
        return bots.bl_prix(e, i, vus), k if achats[k] <= argent and reste > B._E[k]["delai"] + 3 else None
    k = bots.bl_construire(e, i)
    return FIXES.get(nom, None) if nom in FIXES else bots.bl_prix(e, i, vus), k


def jouer(noms, annees):
    """Rend l etat final et les fortunes a mi-partie."""
    n, vus, milieu = len(noms), {}, None
    e = B.bl_initialiser([str(i) for i in range(n)], 0, annees)
    while e["phase"] != "fin":
        if e["phase"] == "marche":
            if e["saison"] == annees * 2:
                milieu = list(e["fortunes"])
            for i in range(n):
                p, k = strategie(noms[i], e, i, vus)
                assert ordre(e, i, p, k)[0]["msg"]["type"] == "bl_prive"
            vus = dict(enumerate(e["prix"]))
        avancer(e)
    return e, milieu


def _rang(valeurs, i):
    """0 : premier, 1 : dernier ; les ex aequo partagent."""
    return (sum(v > valeurs[i] for v in valeurs) + (valeurs.count(valeurs[i]) - 1) / 2) / (len(valeurs) - 1)


def equilibre():
    random.seed(7)
    noms = ["réfléchit", *FIXES, *SEULES, "au hasard", "ne fait rien"]
    for annees in (3, 7):
        rangs = {s: [] for s in noms}
        for _ in range(260 if annees == 3 else 180):
            table = [random.choice(noms) for _ in range(random.choice([3, 4, 5, 6, 8]))]
            e, _m = jouer(table, annees)
            for i, s in enumerate(table):
                rangs[s].append(_rang(e["fortunes"], i))
        moyenne = {s: st.mean(v) for s, v in rangs.items()}
        print(f"{annees} ans, rang moyen par strategie, tables melangees (0 = toujours premier, 1 = toujours dernier) :")
        for s, m in sorted(moyenne.items(), key=lambda x: x[1]):
            print(f"  {m:.2f}  {s}")
        assert all(moyenne[s] > 0.12 for s in SEULES), "une energie gagne toujours"
        assert moyenne["réfléchit"] < 0.42 and moyenne["réfléchit"] + 0.08 < min(moyenne[s] for s in FIXES), "le prix doit se reflechir"
        assert moyenne["réfléchit"] + 0.25 < moyenne["ne fait rien"]
        for n in (3, 5, 8, 12):
            tenus, ecarts, bu, prix, pannes, parcs = [], [], [], [], 0, [0] * 4
            nb = 14 if n < 8 else 8
            for _ in range(nb):
                e, milieu = jouer(["réfléchit"] * n, annees)
                f = e["fortunes"]
                tenus.append(f[milieu.index(max(milieu))] == max(f))
                ecarts.append(max(f) / st.median(f))
                bu.append(st.mean(e["gorgees"]))
                prix += [p for p in e["historique"] if p is not None]
                pannes += e["pannes"]
                parcs = [a + sum(p[k] for p in e["parcs"]) / n / nb for k, a in enumerate(parcs)]
            print(f"  à {n} : black-out {pannes / nb / annees / 4:.0%} des saisons, prix moyen {st.mean(prix):.0f} €, prix nul "
                  f"{prix.count(0) / len(prix):.0%}, premier / médian {st.mean(ecarts):.2f}, le premier à mi-partie gagne "
                  f"{st.mean(tenus):.0%}, {st.mean(bu):.1f} gorgées, parc moyen " + " ".join(f"{x:.1f}" for x in parcs))
            assert st.mean(ecarts) < 1.35 and prix.count(0) / len(prix) < 0.15 and 0.02 < pannes / nb / annees / 4 < 0.3


def main():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    scenario()
    pic()
    egalite()
    lois()
    meteo()
    objet()
    presence()
    equilibre()
    for k in range(nb):
        partie(random.Random(k).randint(B.BL_JOUEURS_MIN, B.BL_JOUEURS_MAX), k)
    print(f"Black-out : {nb} parties au hasard OK.")


if __name__ == "__main__":
    main()
