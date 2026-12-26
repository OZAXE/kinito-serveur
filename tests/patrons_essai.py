"""
Essai du moteur des Patrons de bar, hors ligne : des parties au hasard (3 a 12
joueurs, ordres valides et absurdes, absents, retardataires, delais depasses), des
cas a la main, la non-fuite des caisses, des ordres, de la surprise et des
saboteurs, et l equilibre : aucune facon de tenir son bar ne gagne toujours,
reflechir paie, saboter tous les soirs n est ni ruineux ni gagnant d office.
Usage : python tests/patrons_essai.py [nombre de parties]
"""
import json
import os
import random
import statistics as st
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import bots
import patrons as P

COMPTES = ("noms", "partis", "valides", "suivants", "ordres", "prix", "argent", "caves", "equipes", "travaux", "etoiles", "rangs",
           "gorgees", "tournees", "servis", "meilleur", "reussis", "demasques", "bilans")
RIEN = {"embauche": None, "renvoi": None, "concert": 0, "travaux": None, "coup": None}


def agir(e, i, type_, t=1, **champs):
    return P.lp_action(e, i, {"type": type_, **champs}, t)


def ordre(e, i, prix=5, futs=2, **o):
    return agir(e, i, "lp_ordres", prix=prix, futs=futs, **{**RIEN, **o})


def refuse(res):
    return res[0]["msg"]["type"] == "erreur"


def avancer(e, phase=None):
    """Laisse passer les delais jusqu a cette phase (ou une seule echeance)."""
    while True:
        P.lp_expirer(e, e["echeance"] + 0.1)
        if phase is None or e["phase"] in (phase, "fin"):
            return


def au_soir(e, soir):
    while e["soir"] < soir or e["phase"] != "journee":
        avancer(e)


def calme(e):
    """Pas de surprise ce soir : la foule annoncee est la vraie."""
    e["surprise"], e["foule"] = None, P._public(e, e["soir"])


def verifier(e):
    n = e["nb_joueurs"]
    pub = P.lp_etat_public(e, 0)
    texte = json.dumps(pub)
    json.dumps(e)
    for c in COMPTES:
        assert len(e[c]) == n, c
    # Rien de secret dans l etat public.
    assert not {"surprise", "foule", "ordres", "argent", "caves", "inities", "auteurs", "bilans", "reussis"} & set(pub)
    assert '"auteurs"' not in texte and '"effet"' not in texte
    if e["phase"] == "journee":
        assert pub["cloture"] is None
        for i in range(n):
            p = P.lp_prive(e, i)
            assert p["index"] == i and (p["tuyau"] is None) == (i not in e["inities"])
            assert P._cout(e, i, e["ordres"][i]) <= P._budget(e, i)
    c = e["cloture"]
    if c:
        # Un coup anonyme ne porte jamais de nom, sauf si le videur a attrape son auteur.
        assert all(r["pris"] or r["id"] == "debauche" or r["auteur"] is None for r in c["coups"])
        assert all(c["servis"][i] + c["refuses"][i] == c["clients"][i] and min(c["servis"][i], c["refuses"][i]) >= 0
                   for i in range(n))
        assert sum(c["clients"]) <= sum(e["foule"]) + len(c["clients"]) * 3
    assert (e["echeance"] is None) == (e["phase"] == "fin")
    assert min(e["caves"]) >= 0 and max(e["caves"]) <= P.LP_CONFIG["cave_max"]
    assert e["phase"] == "journee" or min(e["argent"]) >= 0
    assert all(1 <= x <= P._X["max"] for x in e["etoiles"]) and sorted(e["rangs"]) == list(range(n))
    assert all(0 <= q <= P._EMPLOYES[k]["max"] for eq in e["equipes"] for k, q in eq.items())
    assert all(len(t) == len(set(t)) <= P.LP_CONFIG["travaux_max"] for t in e["travaux"])


def au_hasard(e, i):
    r = random.random
    return {"type": "lp_ordres", "prix": random.randint(3, 9), "futs": random.randint(0, 5),
            "embauche": random.choice([None, *P._EMPLOYES]) if r() < 0.4 else None,
            "renvoi": random.choice([None, *P._EMPLOYES]) if r() < 0.2 else None,
            "concert": random.randint(0, 2) if r() < 0.4 else 0, "travaux": random.choice([None, *P._TRAVAUX]) if r() < 0.3 else None,
            "coup": {"id": random.choice(list(P._COUPS)), "cible": random.randrange(e["nb_joueurs"])} if r() < 0.5 else None}


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    e = P.lp_initialiser([f"J{i}" for i in range(n)], t, semaines=random.choice([None, 1, 2, "x", True, 9]))
    assert e["nb_soirs"] in (7, 14, 21)
    for _ in range(9000):
        verifier(e)
        if e["phase"] == "fin":
            break
        r, i = random.random(), random.randrange(e["nb_joueurs"])
        if r < 0.03:
            (P.lp_joueur_revenu if e["partis"][i] else P.lp_joueur_parti)(e, i, t)
        elif r < 0.035 and e["nb_joueurs"] < P.LP_JOUEURS_MAX:
            mini = min([P._valeur(e, j) for j in P._presents(e)] or [P._valeur(e, j) for j in range(e["nb_joueurs"])])
            P.lp_ajouter_joueur(e, "Neuf", t)
            assert P._valeur(e, e["nb_joueurs"] - 1) == mini
        elif r < 0.12:
            t = max(t, e["echeance"] + 0.1)
            P.lp_expirer(e, t)
        elif r < 0.13:
            P.lp_objet(e, i, t)
        elif r < 0.55:
            P.lp_action(e, i, au_hasard(e, i), t)
        else:
            m = au_hasard(e, i)
            m[random.choice([k for k in m if k != "type"])] = random.choice(
                [None, -1, 99, "5", True, 1.5, [], {}, {"id": "vol"}, {"id": [], "cible": 1}, {"id": "vol", "cible": True}])
            P.lp_action(e, i, random.choice([
                m, {"type": "lp_valider", "oui": random.choice([True, False, None])}, {"type": "lp_suivant"}, {"type": "lp_rien"},
                {"type": "lp_tournee", "cible": random.choice([None, "1", True, -1, *range(e["nb_joueurs"])])},
                {"type": "lp_accuser", "cible": random.choice([None, [], -1, *range(e["nb_joueurs"])])}]), t)
        t += random.uniform(0, 3)
    else:
        raise AssertionError("partie figee")
    f = e["final"]
    assert sorted(f["classement"]) == list(range(e["nb_joueurs"]))
    assert all(e["fortunes"][g] == max(e["fortunes"]) for g in f["gagnants"])


def scenario():
    """Trois bars : le premier soir, les nouveautes un soir apres l autre, les comptes."""
    random.seed(1)
    e = P.lp_initialiser(["A", "B", "C"], 0, semaines=1)
    calme(e)
    pub = P.lp_etat_public(e, 0)
    assert pub["ouverts"] == [] and [p["nombre"] for p in pub["publics"]] == [34, 34, 8] and pub["places"] == [20] * 3
    # Les ordres tout prets : de quoi remplir la salle.
    assert e["ordres"][0] == {"prix": 5, "futs": 2, **RIEN}
    assert refuse(ordre(e, 0, embauche="barman")) and refuse(ordre(e, 0, concert=1))
    assert refuse(ordre(e, 0, coup={"id": "vol", "cible": 1})) and refuse(ordre(e, 0, travaux="scene"))
    assert refuse(ordre(e, 0, futs=9)), "120 € ne paient pas neuf futs"
    version = e["version"]
    ev = ordre(e, 0, 3, 5)
    assert [x["a"] for x in ev] == [0] and e["version"] == version, "un ordre ne se voit pas"
    ordre(e, 1, 5, 2)
    ordre(e, 2, 9, 2)
    for i in range(3):
        agir(e, i, "lp_valider", 10)
    assert e["echeance"] == 10 + P._D["scelle"]
    agir(e, 1, "lp_valider", 11, oui=False)
    assert e["echeance"] == e["fin_journee"], "on peut rouvrir ses ordres"
    avancer(e)
    c = e["cloture"]
    assert c["clients"][0] > c["clients"][1] > c["clients"][2], "le moins cher attire le plus"
    # A refuse du monde : une demi-etoile et une gorgee en moins ; 20 places seulement.
    assert c["servis"][0] == 20 and c["refuses"][0] >= 5 and c["humeurs"][0] == -1 and c["raisons"][0] == ["refus"]
    assert e["argent"][0] == 120 - 5 * 15 + 20 * 3 and e["caves"][0] == 30
    assert c["recettes"][1] == c["servis"][1] * 5 and c["roi"] == 1
    assert P.lp_prive(e, 0)["bilan"] == {"avant": 120, "depenses": 75, "recette": 60, "salaires": 0, "apres": 105, "coup": None}
    assert refuse(ordre(e, 0)), "les portes sont ouvertes"
    avancer(e, "bilan")
    # La tournee : le roi seulement, une fois, pour un autre.
    assert refuse(agir(e, 0, "lp_tournee", cible=1)) and refuse(agir(e, 1, "lp_tournee", cible=1))
    agir(e, 1, "lp_tournee", cible=2)
    assert e["gorgees"][2] == P._G["tournee"] and c["tournee"] == 2 and refuse(agir(e, 1, "lp_tournee", cible=0))
    for i in range(3):
        agir(e, i, "lp_suivant", 50)
    # Mardi : l equipe. Le prix est garde.
    assert e["phase"] == "journee" and e["soir"] == 1 and e["ordres"][0]["prix"] == 3
    assert not refuse(ordre(e, 0, 5, 0, embauche="barman")) and refuse(ordre(e, 0, embauche="barman", renvoi="barman"))
    assert refuse(ordre(e, 0, renvoi="barman")) and e["ordres"][0]["embauche"] == "barman", "un refus garde les derniers ordres"
    avancer(e)
    assert e["equipes"][0]["barman"] == 1 and P._places(e, 0) == 35 and e["bilans"][0]["salaires"] == 15
    for soir, neuf in ((2, "concert"), (3, "coup"), (4, "travaux")):
        au_soir(e, soir)
        assert neuf in P._ouverts(e) and P.lp_etat_public(e, 0)["neuf"] == neuf
    e["argent"] = [1000] * 3
    e["travaux"][0] = ["scene", "terrasse"]
    assert refuse(ordre(e, 0, travaux="brasserie")) and refuse(ordre(e, 0, travaux="scene")) and not refuse(ordre(e, 1, travaux="scene"))
    e["caves"][2] = 115
    assert not refuse(ordre(e, 2, futs=1)) and refuse(ordre(e, 2, futs=2)), "la cave est pleine"
    # Les fortunes ne sortent que le dimanche.
    assert e["fortunes"] is None
    au_soir(e, 6)
    avancer(e)
    assert e["fortunes"] == [P._valeur(e, i) for i in range(3)]
    avancer(e, "fin")
    assert e["phase"] == "fin" and e["final"]["classement"][0] == e["rangs"].index(0)


def ardoise():
    """Ruine, on peut toujours remplir un peu sa cave, et la caisse ne finit jamais sous zero."""
    e = P.lp_initialiser(list("ABC"), 0)
    e["argent"], e["caves"] = [0, 0, 0], [0, 0, 0]
    assert not refuse(ordre(e, 0, 5, 2)) and refuse(ordre(e, 0, 5, 3))
    avancer(e)
    assert min(e["argent"]) >= 0 and e["servis"][0]


def coups():
    """Chaque coup bas, le videur, l accusation."""
    def table(ident, videur=False, graine=0, places=0):
        random.seed(graine)
        e = P.lp_initialiser(list("ABCD"), 0)
        au_soir(e, 3)
        calme(e)
        e["argent"], e["etoiles"], e["caves"] = [500] * 4, [6] * 4, [60] * 4
        e["equipes"][0]["barman"] = places
        e["equipes"][1].update(barman=1, videur=int(videur))
        for i in range(4):
            ordre(e, i, 5, 0, coup={"id": ident, "cible": 1} if i == 0 else None)
        avancer(e)
        return e, e["cloture"]
    amende = P.LP_CONFIG["amende"]
    e, c = table("vol")
    assert c["coups"] == [{"id": "vol", "cible": 1, "pris": False, "auteur": None, "detail": 30}] and e["auteurs"] == {"1": [0]}
    assert e["caves"][0] == 90 - c["servis"][0] and e["caves"][1] == 30 - c["servis"][1]
    assert e["bilans"][0]["coup"] == {"id": "vol", "cible": 1, "effet": "reussi"} and e["bilans"][1]["coup"] is None
    # Rien ne dit a la victime qui c est, ni dans son message, ni chez les autres.
    assert all("vol" not in json.dumps(P.lp_prive(e, i)["bilan"]) for i in (1, 2, 3))
    avancer(e, "bilan")
    assert refuse(agir(e, 2, "lp_accuser", cible=0)), "seule la victime accuse"
    argent, bu = list(e["argent"]), list(e["gorgees"])
    agir(e, 1, "lp_accuser", cible=0)
    assert e["argent"][0] == argent[0] - amende and e["argent"][1] == argent[1] + amende and e["gorgees"][0] == bu[0] + P._G["pris"]
    assert c["accusations"] == [{"par": 1, "contre": 0, "juste": True}] and refuse(agir(e, 1, "lp_accuser", cible=2))
    e, c = table("vol")
    avancer(e, "bilan")
    bu = list(e["gorgees"])
    agir(e, 1, "lp_accuser", cible=3)
    assert not c["accusations"][0]["juste"] and e["gorgees"][1] == bu[1] + P._G["accuse_faux"]
    e, c = table("avis")
    assert e["etoiles"][1] == 6 - P.LP_CONFIG["avis"] + max(0, c["humeurs"][1]) and e["etoiles"][1] < 6
    e, c = table("puantes")
    assert c["fuites"][1] and c["clients"][1] < c["clients"][2] == c["clients"][0], "sa salle est deja pleine : personne de plus"
    e, c = table("puantes", places=3)
    assert c["clients"][0] == c["clients"][2] + c["fuites"][1], "les clients filent chez le saboteur"
    e, c = table("debauche")
    assert e["equipes"][0]["barman"] == 1 and e["equipes"][1]["barman"] == 0 and c["coups"][0]["auteur"] == 0 and not e["auteurs"]
    # Le videur : deux fois sur trois, et le nom tombe.
    pris = 0
    for g in range(200):
        e, c = table("vol", True, g)
        r = c["coups"][0]
        pris += r["pris"]
        if r["pris"]:
            assert r["auteur"] == 0 and not e["auteurs"] and c["raisons"][0][-1] == "pris" and e["bilans"][0]["coup"]["effet"] == "pris"
    assert 0.55 < pris / 200 < 0.78, pris
    # Pas plus de deux coups par victime : les suivants sont rembourses, sans bruit.
    random.seed(2)
    e = P.lp_initialiser(list("ABCDE"), 0)
    au_soir(e, 3)
    e["argent"] = [500] * 5
    for i in (0, 2, 3, 4):
        ordre(e, i, 5, 2, coup={"id": "avis", "cible": 1})
    avancer(e)
    effets = [e["bilans"][i]["coup"]["effet"] for i in (0, 2, 3, 4)]
    assert sorted(effets) == ["rate", "rate", "reussi", "reussi"] and len(e["cloture"]["coups"]) == 2
    assert all((e["bilans"][i]["depenses"] == 30) == (e["bilans"][i]["coup"]["effet"] == "rate") for i in (0, 2, 3, 4))
    for i in range(5):
        b = e["bilans"][i]
        assert b["apres"] == b["avant"] - b["depenses"] + b["recette"] - b["salaires"], "les comptes tombent juste"
    # On ne s en prend pas a un absent.
    avancer(e, "journee")
    P.lp_joueur_parti(e, 1, 0)
    assert refuse(ordre(e, 0, coup={"id": "vol", "cible": 1}))


def nouvelles():
    for k, x in enumerate(P.LP_CONFIG["nouvelles"]):
        random.seed(k)
        e = P.lp_initialiser(list("ABC"), 0)
        e["soir"] = 7
        def photo():
            return (P._prix_fut(e, 0), P._prix_concerts(e), P._public(e, 7), P._nouvelle(e, "police", 0), P._nouvelle(e, "etoiles", 1))
        neutre = photo()
        e["nouvelle"] = dict(x)
        assert photo() != neutre, x["id"]


def objet():
    random.seed(4)
    e = P.lp_initialiser(list("ABC"), 0)
    ev = P.lp_objet(e, 0, 1)
    assert ev[0]["a"] == 0 and ev[0]["msg"]["tuyau"]["publics"] == e["foule"] and P.lp_prive(e, 1)["tuyau"] is None
    assert refuse(P.lp_objet(e, 0, 1))
    verifier(e)
    avancer(e)
    assert refuse(P.lp_objet(e, 1, 1))


def presence():
    """Arrivees, departs, table deserte, temps ecoule."""
    e = P.lp_initialiser(list("ABC"), 0)
    e["argent"] = [90, 70, 120]
    e["equipes"][1]["videur"] = 1
    foule = P._public(e, 0)
    P.lp_ajouter_joueur(e, "D", 5)
    assert e["argent"][3] == 70 and e["equipes"][3] == e["equipes"][1] and e["equipes"][3] is not e["equipes"][1]
    assert P._public(e, 0) > foule and e["ordres"][3]["futs"] == 2, "la rue grandit avec lui"
    for i in (1, 2, 3):
        P.lp_joueur_parti(e, i, 6)
    avancer(e, "attente")
    assert e["phase"] == "attente"
    P.lp_joueur_revenu(e, 2, 200)
    assert e["phase"] == "journee"
    # Un telephone qui part et revient sans arret ne fige pas la table.
    for k in range(50):
        P.lp_joueur_parti(e, 2, 200 + 5 * k), P.lp_joueur_revenu(e, 2, 202 + 5 * k)
    assert e["fin_journee"] <= 200 + P._D["journee"] + P._D["retour"]
    P.lp_joueur_parti(e, 2, 300)
    avancer(e, "attente")
    avancer(e)
    assert e["phase"] == "fin", "personne ne revient : on classe"
    for phase in ("journee", "soiree", "bilan"):
        for force in (False, True):
            e = P.lp_initialiser(list("ABC"), 0)
            while e["phase"] != phase:
                avancer(e)
            P.lp_arreter(e, force)
            assert (e["phase"] == "fin") == force
            while e["phase"] != "fin":
                avancer(e)
            assert e["soir"] <= 1 and e["final"]


# =============================================================
# EQUILIBRE
# =============================================================
CASSES = {"casse les prix (4 €)": 4, "toujours 5 €": 5, "toujours 9 €": 9}
EQUIPE = {"toujours un videur": "videur", "toujours un serveur": "serveur", "toujours un cuistot": "cuistot"}
CHANTIER = {t["titre"].lower() + " d'abord": t["id"] for t in P.LP_CONFIG["travaux"]}
COUPS = {"sabote tous les soirs": 1, "ne sabote jamais": 0}
AUTRES = ["sans équipe ni travaux", "sans concert", "vedette tous les soirs", "au hasard", "ne touche à rien"]


def strategie(nom, e, i, concerts):
    if nom == "ne touche à rien":
        return None
    d = bots.lp_decider(e, i, concerts, coups=COUPS.get(nom, 0.45), prix_force=CASSES.get(nom))
    ouverts, equipe, budget = P._ouverts(e), e["equipes"][i], P._budget(e, i)
    if nom == "au hasard":
        d = {**P._defaut(e, i), "prix": random.randint(3, 9), "futs": random.randint(0, 4)}
    elif nom == "sans équipe ni travaux":
        d["embauche"] = d["travaux"] = None
    elif nom == "sans concert":
        d["concert"] = 0
    elif nom == "vedette tous les soirs" and "concert" in ouverts:
        d["concert"] = 2
    elif nom in EQUIPE and "equipe" in ouverts:
        if not equipe[EQUIPE[nom]]:
            d.update(embauche=EQUIPE[nom], renvoi=None)
        elif d["renvoi"] == EQUIPE[nom]:
            d["renvoi"] = None
    elif nom in CHANTIER and "travaux" in ouverts and not e["travaux"][i]:
        d["travaux"] = CHANTIER[nom] if budget >= P._TRAVAUX[CHANTIER[nom]]["prix"] + 30 else None
    for cle, rien in (("coup", None), ("embauche", None), ("travaux", None), ("concert", 0)):
        if P._cout(e, i, d) > budget:
            d[cle] = rien
    while P._cout(e, i, d) > budget or (d["futs"] and e["caves"][i] + (d["futs"] - 1) * P._F["pintes"] >= P.LP_CONFIG["cave_max"]):
        d["futs"] -= 1
    return d


def jouer(noms, semaines):
    """Rend l etat final et la valeur des bars a mi-partie."""
    n, concerts, milieu = len(noms), None, None
    e = P.lp_initialiser([str(i) for i in range(n)], 0, semaines)
    while e["phase"] != "fin":
        if e["phase"] == "journee":
            if e["soir"] == semaines * 7 // 2:
                milieu = [P._valeur(e, i) for i in range(n)]
            for i in range(n):
                o = strategie(noms[i], e, i, concerts)
                assert o is None or not refuse(agir(e, i, "lp_ordres", **o)), o
        elif e["phase"] == "bilan":
            c = e["cloture"]
            concerts = c["concerts"]
            for i in [c["roi"]] if c["roi"] is not None else []:
                agir(e, i, "lp_tournee", cible=random.choice([j for j in range(n) if j != i]))
            for v in map(int, list(e["auteurs"])):
                if random.random() < 0.6:
                    agir(e, v, "lp_accuser", cible=random.choice([j for j in range(n) if j != v]))
        avancer(e)
    return e, milieu


def _rang(valeurs, i):
    """0 : premier, 1 : dernier ; les ex aequo partagent."""
    return (sum(v > valeurs[i] for v in valeurs) + (valeurs.count(valeurs[i]) - 1) / 2) / (len(valeurs) - 1)


def equilibre():
    random.seed(7)
    bonnes = ["réfléchit", *EQUIPE, *CHANTIER, *COUPS]
    noms = [*bonnes, *CASSES, *AUTRES]
    for semaines in (1, 3):
        rangs = {s: [] for s in noms}
        for _ in range(500 if semaines == 1 else 260):
            table = [random.choice(noms) for _ in range(random.choice([3, 4, 5, 6, 8]))]
            e, _m = jouer(table, semaines)
            for i, s in enumerate(table):
                rangs[s].append(_rang(e["fortunes"], i))
        moyenne = {s: st.mean(v) for s, v in rangs.items()}
        print(f"{semaines} semaine(s), rang moyen, tables melangees (0 = toujours premier, 1 = toujours dernier) :")
        for s, m in sorted(moyenne.items(), key=lambda x: x[1]):
            print(f"  {m:.2f}  {s}")
        assert min(moyenne.values()) > 0.12, "une facon de jouer gagne toujours"
        assert all(moyenne[s] < 0.62 for s in bonnes), "un choix de l ecran est un piege"
        assert moyenne["réfléchit"] + 0.25 < min(moyenne["ne touche à rien"], moyenne["au hasard"])
        for n in (3, 5, 8, 12):
            tenus, ecarts, bu, prix = [], [], [], []
            for _ in range(20 if n < 8 else 10):
                e, milieu = jouer(["réfléchit"] * n, semaines)
                f = e["fortunes"]
                tenus.append(f[milieu.index(max(milieu))] == max(f))
                ecarts.append(max(f) / st.median(f))
                bu.append(st.mean(e["gorgees"]))
                prix += e["prix"]
            print(f"  à {n} : prix moyen {st.mean(prix):.1f} €, premier / médian {st.mean(ecarts):.2f}, le premier à mi-partie gagne "
                  f"{st.mean(tenus):.0%}, {st.mean(bu):.1f} gorgées")
            assert st.mean(ecarts) < 1.4


def main():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    scenario()
    ardoise()
    coups()
    nouvelles()
    objet()
    presence()
    equilibre()
    for k in range(nb):
        partie(random.Random(k).randint(P.LP_JOUEURS_MIN, P.LP_JOUEURS_MAX), k)
    print(f"Les Patrons de bar : {nb} parties au hasard OK.")


if __name__ == "__main__":
    main()
