"""
Essai de La Guerre des comptoirs, hors ligne : des parties au hasard (2 a 12
joueurs, actions valides et absurdes, absents, retardataires), les pouvoirs un par
un, la mise, le tournoi, les secrets, et l equilibre des cartes joue par des bots.
Usage : python tests/comptoirs_essai.py [nombre de parties] [duels pour l equilibre]
"""
import copy
import json
import os
import random
import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import comptoirs as G
import comptoirs_duel as D
import comptoirs_robot as R

COMPTES = ("noms", "partis", "paquets", "prets", "suivants", "points", "gorgees", "victoires", "ecarts", "flambes", "plus_gros", "fois_libre")
DOSES = G.GC_CONFIG["niveaux"][G.GC_CONFIG["niveau_defaut"]]
MISE, BOIT = G._P["mise"], DOSES["mise"]


# =============================================================
# OUTILS
# =============================================================
def plateau(bars=("bistrot", "bistrot", "bistrot"), tour=3, moi=((), (), ()), lui=((), (), ()), main=(), main_lui=()):
    """Un duel pose a la main : les cartes des deux cotes, et la main du cote 0 (qui revele en premier)."""
    p = [c["id"] for c in D.GC_CONFIG["cartes"]][:12]
    d = D.creer([0, 1], [p, p], bars)
    d.update(tour=tour, mene=0)
    u = iter(range(100, 1000))
    for c, (lots, cartes) in enumerate(((moi, main), (lui, main_lui))):
        d["cotes"][c].update(places=[[{"u": next(u), "id": k, "b": 0, "t": 1} for k in lot] for lot in lots],
                             main=[{"u": next(u), "id": k, "b": 0} for k in cartes], pieces=99, poses=[])
    return d


def poser(d, c, *ou):
    """Les cartes de la main de c, dans l ordre, aux bars donnes."""
    for carte, b in zip(list(d["cotes"][c]["main"]), ou):
        refus = D.refus_pose(d, c, carte["u"], b)
        assert refus is None, refus
        d["cotes"][c]["poses"].append({"u": carte["u"], "bar": b})


def noms(d, c, b):
    return [x["id"] for x in d["cotes"][c]["places"][b]]


def total(d, b, c=0):
    return D.forces(d)[1][b][c]


def verifier(e):
    n = e["nb_joueurs"]
    for c in COMPTES:
        assert len(e[c]) == n, c
    json.dumps(e)
    pub = G.gc_etat_public(e, 0)
    texte = json.dumps(pub)
    assert "poses" not in texte and "pioche" not in texte and "paquets" not in texte and '"main"' not in texte
    for d, q in zip(e["duels"], pub["duels"]):
        assert len(d["cotes"][0]["main"]) <= 7 and len(d["cotes"][1]["main"]) <= 7
        for b in range(3):
            assert (q["bars"][b] is None) == (b >= d["tour"]), "un bar pas encore ouvert reste un mystere"
            for c in range(2):
                assert len(d["cotes"][c]["places"][b]) <= 4
                for x, y in zip(d["cotes"][c]["places"][b], q["places"][c][b]):
                    if x.get("c"):
                        assert set(y) == {"u", "cachee"}, "une carte cachee ne dit rien"
        # Aucune carte en double, aucune perdue de vue.
        for cote in d["cotes"]:
            us = [x["u"] for x in cote["main"] + cote["pioche"] + [x for lot in cote["places"] for x in lot]]
            assert len(us) == len(set(us))
            assert {p["u"] for p in cote["poses"]} <= {x["u"] for x in cote["main"]}
    for i in range(n):
        p = G.gc_prive(e, i)
        if p["jeu"]:
            d = e["duels"][p["duel"]]
            assert d["joueurs"][p["cote"]] == i
            assert {x["u"] for x in p["jeu"]["vues"]} <= set(d["cotes"][p["cote"]]["vues"])
    assert (G.gc_prochaine_echeance(e) is None) == (e["phase"] == "fin")
    assert all(g >= 0 for g in e["gorgees"])


# =============================================================
# PARTIES AU HASARD
# =============================================================
def absurde(e, i):
    d, c = G._mon_duel(e, i)
    tour = d["tour"] if d else 1
    r = random.random()
    if d and r < 0.55:
        cote = d["cotes"][c]
        return {"type": "gc_jouer", "tour": tour, "pret": random.random() < 0.7,
                "poses": random.choice([R._reponse(d, c), R._reponse(d, c), [], None, [{"u": 1, "bar": 9}], [3],
                                        [{"u": x["u"], "bar": random.randrange(3)} for x in cote["main"]]])}
    return random.choice([
        {"type": "gc_paquet", "cartes": random.choice([None, R.paquet_au_hasard(), ["pilier"] * 12, "x", [1] * 12, [[]] * 12]), "pret": random.choice([True, False, 3])},
        {"type": "gc_doubler", "tour": tour}, {"type": "gc_repondre", "suivre": random.choice([True, True, False, None])},
        {"type": "gc_abandonner", "tour": random.choice([tour, 99, None])} if random.random() < 0.1 else {"type": "gc_suivant"},
        {"type": "gc_parier", "duel": random.choice([0, 1, -1, 99, None, True]), "cote": random.choice([0, 1, 2, "0", None])},
        {"type": "gc_suivant"}, {"type": "gc_rien"}, {"type": "gc_jouer"}])


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    e = G.gc_initialiser([f"J{i}" for i in range(n)], t, duels=random.choice([None, 1, 2, 3, 5, "x", True, 7]))
    assert e["nb_manches"] in (1, 2, 3, 5)
    for _ in range(6000):
        verifier(e)
        if e["phase"] == "fin":
            break
        r, i = random.random(), random.randrange(e["nb_joueurs"])
        if r < 0.03:
            (G.gc_joueur_revenu if e["partis"][i] else G.gc_joueur_parti)(e, i, t)
        elif r < 0.035 and e["nb_joueurs"] < G.GC_JOUEURS_MAX:
            G.gc_ajouter_joueur(e, "Neuf", t)
        elif r < 0.15:
            t = max(t, G.gc_prochaine_echeance(e) + 0.1)
            for m in G.gc_expirer(e, t):
                json.dumps(m)
                if m["msg"]["type"] == "gc_film":
                    assert not any("id" in x and x.get("cachee") for p in m["msg"]["pas"] for c in p["places"] for b in c for x in b)
        elif r < 0.155:
            G.gc_objet(e, i)
        else:
            avant = copy.deepcopy(e)
            res = G.gc_action(e, i, absurde(e, i), t)
            if res and res[0]["msg"]["type"] == "erreur":
                assert e == avant, "un refus ne change rien"
        t += random.uniform(0, 3)
    else:
        raise AssertionError("partie figee")
    f = e["final"]
    assert sorted(f["classement"]) == list(range(e["nb_joueurs"])) and f["gagnants"]


# =============================================================
# LES POUVOIRS, UN PAR UN
# =============================================================
def pouvoirs():
    F = {k: c["force"] for k, c in D.TOUTES.items()}
    X = {k: c.get("x") for k, c in D.TOUTES.items()}

    d = plateau(main=["pickpocket"], lui=(["catcheur", "pilier"], [], []))
    poser(d, 0, 0); D.resoudre(d)
    assert total(d, 0) == F["pickpocket"] + X["pickpocket"] and total(d, 0, 1) == F["catcheur"] + F["pilier"] - X["pickpocket"]

    d = plateau(moi=(["stagiaire"], [], []), main=["pilier", "pilier"])
    poser(d, 0, 0, 1); D.resoudre(d)
    assert total(d, 0) == F["stagiaire"] + X["stagiaire"] + F["pilier"], "seules les cartes de son bar comptent"

    d = plateau(main=["videur"], lui=(["catcheur", "relou"], [], []))
    poser(d, 0, 0); D.resoudre(d)
    assert noms(d, 1, 0) == ["catcheur"]
    # Numeros de plateau() : sous 1000. Au-dela, c est l autre Relou, que la pioche peut donner au tour suivant.
    assert [x["b"] for x in d["cotes"][1]["main"] if x["id"] == "relou" and x["u"] < 1000] == [X["relou"]], "le Relou revient, plus fort"

    d = plateau(moi=(["catcheur"], [], []), main=["taxi"])
    poser(d, 0, 0); D.resoudre(d)
    assert noms(d, 0, 0) == ["taxi"] and total(d, 1) == F["catcheur"] + X["taxi"]

    d = plateau(moi=(["fetard"], [], []))
    D.resoudre(d); D.resoudre(d)
    assert noms(d, 0, 2) == ["fetard"] and total(d, 2) == F["fetard"] + 2 * X["fetard"]
    d = plateau(main=["fetard"])
    poser(d, 0, 0); D.resoudre(d)
    assert noms(d, 0, 0) == ["fetard"], "il ne part pas le soir de son arrivee"

    d = plateau(main=["commere"], main_lui=["pilier", "dj", "voisin"])
    poser(d, 0, 0); D.resoudre(d)
    assert len(d["cotes"][0]["vues"]) == X["commere"] and not d["cotes"][1]["vues"]

    for ou, bonus in ((0, X["physio"]), (1, 0)):
        d = plateau(main=["physio"], main_lui=["pilier"])
        poser(d, 0, 0); poser(d, 1, ou); D.resoudre(d)
        assert total(d, 0) == F["physio"] + bonus

    d = plateau(moi=(["pilier"], ["pilier", "catcheur"], []), main=["chanteuse"])
    poser(d, 0, 0); D.resoudre(d)
    assert total(d, 0) == F["pilier"] + F["chanteuse"] + X["chanteuse"] and total(d, 1) == F["pilier"] + F["catcheur"] + X["chanteuse"]

    d = plateau(main=["ardoise"])
    poser(d, 0, 0); D.resoudre(d)
    assert d["tour"] == 4 and d["cotes"][0]["pieces"] == 4 + X["ardoise"] and d["cotes"][1]["pieces"] == 4

    d = plateau(moi=(["pilier", "pilier"], [], []), main=["dj"])
    poser(d, 0, 0); D.resoudre(d)
    assert total(d, 0) == 2 * F["pilier"] + F["dj"] + 2 * X["dj"]
    d["cotes"][1]["main"].insert(0, {"u": 999, "id": "coupure", "b": 0})
    poser(d, 1, 0) if d["cotes"][1]["pieces"] >= 3 else None
    D.resoudre(d)
    assert total(d, 0) == 2 * F["pilier"] + F["dj"], "La Coupure eteint le DJ"

    d = plateau(main=["bande"])
    poser(d, 0, 0); D.resoudre(d)
    assert noms(d, 0, 1) == noms(d, 0, 2) == ["pote"] and total(d, 1) == F["pote"]

    d = plateau(main=["inspecteur"], lui=(["pilier", "catcheur"], ["pilier"], []))
    poser(d, 0, 0); D.resoudre(d)
    assert total(d, 0, 1) == F["pilier"] + F["catcheur"] - 2 * X["inspecteur"] and total(d, 1, 1) == F["pilier"]

    d = plateau(moi=(["pilier", "relou"], [], []), main=["cuistot"])
    poser(d, 0, 0); D.resoudre(d)
    assert noms(d, 0, 0) == ["cuistot"] and total(d, 0) == F["cuistot"] + F["pilier"] + F["relou"] + 2 * X["cuistot"]
    assert any(x["id"] == "relou" for x in d["cotes"][0]["main"])

    d = plateau(main=["sosie"], lui=(["catcheur", "pilier"], [], []))
    poser(d, 0, 0); D.resoudre(d)
    assert total(d, 0) == F["sosie"] + F["catcheur"] + X["sosie"]

    for k, m in enumerate(D.MULTIPLES):
        d = plateau(moi=(["bookmaker"], [], []))
        d["multiple"] = k
        assert total(d, 0) == F["bookmaker"] + X["bookmaker"] * m

    d = plateau(main=["barmaid"])
    poser(d, 0, 0); D.resoudre(d)
    assert len(d["cotes"][0]["main"]) == X["barmaid"] + 1

    d = plateau(moi=(["pilier"], ["dj"], []), main=["anniversaire"])
    poser(d, 0, 0); D.resoudre(d)
    assert total(d, 0) == F["pilier"] + X["anniversaire"] + F["anniversaire"] and total(d, 1) == F["dj"] + X["anniversaire"]

    d = plateau(moi=(["catcheur"], [], []), main=["patron"])
    poser(d, 0, 0); D.resoudre(d)
    assert total(d, 0) == 2 * (F["catcheur"] + F["patron"])

    d = plateau(main=["fermeture"], main_lui=["pilier"])
    poser(d, 0, 0); D.resoudre(d)
    assert D.refus_pose(d, 1, d["cotes"][1]["main"][0]["u"], 0) == "Ce bar est fermé."

    d = plateau(moi=(["stagiaire"], [], []), lui=(["taxi", "catcheur"], ["taxi"], []), main=["voisin"])
    d["cotes"][0]["places"][0][0]["b"] = -1       # la pose du Voisin lui rend 1 : il reste a 1
    poser(d, 0, 0); D.resoudre(d)
    assert noms(d, 0, 0) == ["voisin"] and noms(d, 1, 0) == ["catcheur"] and noms(d, 1, 1) == ["taxi"]

    d = plateau(moi=([], ["pilier", "catcheur"], ["dj"]), main=["tournee"])
    poser(d, 0, 0); D.resoudre(d)
    assert [x["b"] for x in d["cotes"][0]["places"][1]] == [X["tournee"], 0] and d["cotes"][0]["places"][2][0]["b"] == X["tournee"]
    print("Les pouvoirs des 26 cartes : OK.")


def bars():
    F = {k: c["force"] for k, c in D.TOUTES.items()}
    un = lambda bar, **k: plateau(bars=(bar, "bistrot", "bistrot"), **k)
    d = un("terrasse", moi=(["pilier", "catcheur"], [], []))
    assert total(d, 0) == F["pilier"] + 1 + F["catcheur"]
    d = un("club", main=["taxi"])
    assert "Club" in D.refus_pose(d, 0, d["cotes"][0]["main"][0]["u"], 0) and D.refus_pose(d, 0, d["cotes"][0]["main"][0]["u"], 1) is None
    d = un("happy")
    assert (D.cout(d, 0, "legende"), D.cout(d, 0, "pilier"), D.cout(d, 1, "legende")) == (5, 1, 6)
    d = un("cave", moi=(["pilier", "pilier"], [], []), main=["dj"])
    assert "place" in D.refus_pose(d, 0, d["cotes"][0]["main"][0]["u"], 0)
    d = un("pub", moi=(["pilier"] * 4, [], []))
    assert total(d, 0) == 4 * F["pilier"] + D.BARS["pub"]["x"]
    d = un("rooftop", moi=(["pilier"], [], []), lui=(["pilier"] * 2, [], []))
    assert total(d, 0) == F["pilier"] + D.BARS["rooftop"]["x"] and total(d, 0, 1) == 2 * F["pilier"]
    d = un("travaux", main=["pilier"], tour=3)
    assert "fermé" in D.refus_pose(d, 0, d["cotes"][0]["main"][0]["u"], 0)
    D.resoudre(d)
    assert D.refus_pose(d, 0, d["cotes"][0]["main"][0]["u"], 0) is None
    d = un("vestiaire", main=["physio"], main_lui=["pilier"])
    poser(d, 0, 0); poser(d, 1, 0); D.resoudre(d)
    assert total(d, 0) == F["physio"]
    d = un("scene", main=["physio"], main_lui=["pilier"])
    poser(d, 0, 0); poser(d, 1, 0); D.resoudre(d)
    assert total(d, 0) == F["physio"] + 2 * D.CARTES["physio"]["x"]
    d = un("scene", main=["bande"])
    poser(d, 0, 0); D.resoudre(d)
    assert noms(d, 0, 1) == ["pote", "pote"]
    # Clandestin : rien ne se voit, puis tout se revele a la fin.
    d = un("clandestin", main=["catcheur"], main_lui=["pickpocket"], tour=5)
    poser(d, 0, 0); poser(d, 1, 0)
    film = D.resoudre(d)
    assert "catcheur" not in json.dumps(film) and total(d, 0) == 0 and all(x["genre"] in ("pose", "cachee") for x in film)
    d["mene"] = 0       # 0 partout : le jeu a tire au sort qui se revele en premier, et le Pickpocket peut passer trop tot
    film = D.resoudre(d)
    assert d["fini"] and total(d, 0) == F["catcheur"] - 1 and "catcheur" in json.dumps(film)
    random.seed(3)
    d = un("tripot", main=["pilier"])
    poser(d, 0, 0); D.resoudre(d)
    assert F["pilier"] <= total(d, 0) <= F["pilier"] + 3
    print("Les 12 bars : OK.")


# =============================================================
# LE TOURNOI ET LA MISE
# =============================================================
def lancer(n, duels=3):
    e = G.gc_initialiser([f"J{i}" for i in range(n)], 0, duels=duels)
    for i in range(n):
        G.gc_action(e, i, {"type": "gc_paquet", "pret": True}, 1)
    assert e["echeance"] == 1 + G._D["scelle"], "tout le monde est pret : on part"
    G.gc_expirer(e, e["echeance"])
    assert e["phase"] == "duels"
    return e


def finir_duels(e):
    while e["phase"] == "duels":
        G.gc_expirer(e, G.gc_prochaine_echeance(e))


def mise():
    # Le double refuse : la mise d avant. Suivi : la mise double, et la main passe a l autre.
    e = lancer(2)
    d = e["duels"][0]
    a, b = d["joueurs"]
    G.gc_action(e, a, {"type": "gc_doubler", "tour": 1}, 5)
    assert d["double"] == 0 and G.gc_action(e, b, {"type": "gc_doubler", "tour": 1}, 5)[0]["msg"]["type"] == "erreur"
    for i in (a, b):
        G.gc_action(e, i, {"type": "gc_jouer", "tour": 1, "poses": [], "pret": True}, 6)
    assert G.gc_prochaine_echeance(e) == 5 + G._D["reponse"], "la reponse d abord, les cartes ensuite"
    G.gc_action(e, b, {"type": "gc_repondre", "suivre": False}, 7)
    assert d["fini"] == {"gagnant": 0, "comment": "abandon", "bars": None}
    assert e["points"][a] == MISE and e["gorgees"][b] == BOIT and e["points"][b] == e["gorgees"][a] == 0

    e = lancer(2)
    d = e["duels"][0]
    a, b = d["joueurs"]
    for tour, qui, contre in ((1, a, b), (2, b, a)):
        assert G.gc_action(e, qui, {"type": "gc_doubler", "tour": tour}, 8)[0]["msg"]["type"] == "gc_double"
        G.gc_action(e, contre, {"type": "gc_repondre", "suivre": True}, 9)
        assert G.gc_action(e, contre, {"type": "gc_doubler", "tour": tour}, 9)[0]["msg"]["type"] == "erreur", "un double par tour"
        G.gc_expirer(e, d["echeance"])
        if tour == 1:
            assert G.gc_action(e, a, {"type": "gc_doubler", "tour": 2}, 9)[0]["msg"]["type"] == "erreur", "a l autre de relancer"
    G.gc_action(e, a, {"type": "gc_abandonner", "tour": d["tour"]}, 99)
    assert e["points"][b] == 4 * MISE and e["gorgees"][a] == 4 * BOIT and e["flambes"][b] == 1
    assert e["points"][b] >= G.GC_CONFIG["exploit"]

    # Sans reponse, on suit.
    e = lancer(2)
    d = e["duels"][0]
    G.gc_action(e, d["joueurs"][0], {"type": "gc_doubler", "tour": 1}, 5)
    G.gc_expirer(e, G.gc_prochaine_echeance(e))
    assert d["multiple"] == 1 and d["double"] is None and not d["fini"]

    # On ne double pas un absent, et il perd par forfait sans boire.
    e = lancer(2)
    d = e["duels"][0]
    a, b = d["joueurs"]
    G.gc_joueur_parti(e, b, 5)
    assert G.gc_action(e, a, {"type": "gc_doubler", "tour": 1}, 5)[0]["msg"]["type"] == "erreur"
    for tour in (1, 2):
        G.gc_action(e, a, {"type": "gc_jouer", "tour": tour, "poses": [], "pret": True}, G.gc_prochaine_echeance(e) - 40)
        G.gc_expirer(e, G.gc_prochaine_echeance(e))
    assert d["fini"]["comment"] == "forfait" and d["fini"]["gagnant"] == 0 and e["gorgees"][b] == 0
    # Personne ne joue : le duel s arrete aussi.
    e = lancer(2, 1)
    finir_duels(e)
    assert e["duels"][0]["fini"]["comment"] == "forfait" and e["duels"][0]["tour"] <= 4
    print("La mise, l'abandon et le forfait : OK.")


def bars_pris():
    # Passer devant dans un bar fait boire l autre et son parieur ; le garder, ou une egalite, non.
    for niveau, dose in ((None, DOSES["prise"]), ("bidon", DOSES["prise"]), (["x"], DOSES["prise"]), ("tranquille", 0), ("hardcore", 2)):
        e = G.gc_initialiser(["A", "B", "C"], 0, niveau=niveau)
        for i in range(3):
            G.gc_action(e, i, {"type": "gc_paquet", "pret": True}, 1)
        G.gc_expirer(e, e["echeance"])
        d = e["duels"][0]
        a, b = d["joueurs"]
        libre = 3 - a - b
        G.gc_action(e, libre, {"type": "gc_parier", "duel": 0, "cote": 1}, 1)

        def tour(moi, lui):
            for c, lots in enumerate((moi, lui)):
                d["cotes"][c]["places"] = [[{"u": 900 + 10 * c + k, "id": "pilier", "b": 0, "t": 1}] if k in lots else [] for k in range(3)]
            d["bars"] = ["bistrot"] * 3
            G._bars_pris(e, 0, d["tour"])
            return e["gorgees"][a], e["gorgees"][b], e["gorgees"][libre]
        assert tour((0, 1), ()) == (0, 2 * dose, 2 * dose) and d["prise"]["pris"] == [[0, 1], []]
        assert tour((0, 1), (1,)) == (0, 2 * dose, 2 * dose), "une egalite ne fait pas boire"
        assert tour((0, 1), ()) == (0, 2 * dose, 2 * dose), "il l avait deja"
        assert tour((0,), (1, 2)) == (2 * dose, 2 * dose, 2 * dose) and d["prise"]["boit"] == [2 * dose, 0]
        G.gc_joueur_parti(e, b, 2)
        assert tour((0, 1, 2), ()) == (2 * dose, 2 * dose, 4 * dose), "un absent ne boit pas"
        assert G.gc_etat_public(e, 0)["niveau"] == (niveau if dose != DOSES["prise"] else G.GC_CONFIG["niveau_defaut"])
    # Le dernier tour fait boire la mise, pas les bars.
    e = lancer(2, 1)
    d = e["duels"][0]
    d["tour"] = D.TOURS
    d["cotes"][0]["places"][0] = [{"u": 900, "id": "legende", "b": 0, "t": 1}]
    d["bars"] = ["bistrot"] * 3
    G.gc_expirer(e, d["echeance"])
    assert d["fini"]["gagnant"] == 0 and e["gorgees"][d["joueurs"][1]] == BOIT and d["prise"] is None
    # La Grande Soiree donne ses propres doses.
    assert G.gc_initialiser(["A", "B"], 0, doses={"mise": 3, "prise": 0})["doses"]["prise"] == 0
    print("Les bars pris et les niveaux : OK.")


def tournoi():
    for n in range(2, 13):
        random.seed(n)
        e = lancer(n, 5)
        for manche in range(5):
            joueurs = [i for d in e["duels"] for i in d["joueurs"]]
            assert len(e["duels"]) == n // 2 and len(set(joueurs)) == 2 * (n // 2)
            libre = [i for i in range(n) if i not in joueurs]
            if libre:
                i, points, bu = libre[0], e["points"][libre[0]], e["gorgees"][libre[0]]
                assert G.gc_action(e, joueurs[0], {"type": "gc_parier", "duel": 0, "cote": 0}, 1)[0]["msg"]["type"] == "erreur"
                G.gc_action(e, i, {"type": "gc_parier", "duel": 0, "cote": 0}, 1)
                assert G.gc_action(e, i, {"type": "gc_parier", "duel": 0, "cote": 1}, 1)[0]["msg"]["type"] == "erreur", "un seul pari"
                d = e["duels"][0]
                G.gc_action(e, d["joueurs"][manche % 2], {"type": "gc_abandonner", "tour": 1}, 2)
                bon = manche % 2 == 1
                assert e["points"][i] - points == (G._P["pari"] if bon else 0) and e["gorgees"][i] - bu == (0 if bon else DOSES["pari_rate"])
            finir_duels(e)
            assert e["phase"] == "bilan"
            for i in range(n):
                G.gc_action(e, i, {"type": "gc_suivant"}, 5)
            assert manche != 2 or n == 2 or max(e["rencontres"].values()) == 1, "trois adversaires différents en trois duels"
            if manche < 4:
                assert e["phase"] == "compo"
                G.gc_expirer(e, e["echeance"])
        assert e["phase"] == "fin"
        assert max(e["fois_libre"]) - min(e["fois_libre"]) <= 1, "chacun attend son tour"
        assert n < 5 or max(e["rencontres"].values()) <= 2, (n, e["rencontres"])
    # Retardataire, duel a trois, table deserte.
    e = lancer(2)
    G.gc_ajouter_joueur(e, "Neuf", 5)
    G.gc_action(e, 2, {"type": "gc_parier", "duel": 0, "cote": 1}, 6)
    assert e["paris"]["2"]["cote"] == 1 and G.gc_prive(e, 2)["duel"] is None
    finir_duels(e)
    G.gc_expirer(e, e["echeance"]); G.gc_expirer(e, e["echeance"])
    assert e["fois_libre"][2] == 0 or sum(e["fois_libre"]) == 1
    for i in (0, 1):
        G.gc_joueur_parti(e, i, 10)
    finir_duels(e)
    G.gc_expirer(e, e["echeance"])
    assert e["phase"] == "attente"
    G.gc_joueur_revenu(e, 1, 20)
    assert e["phase"] == "compo"
    # Le bilan attend la fin du film de tous les duels, meme si le dernier finit par un abandon.
    e = lancer(4)
    vu, autre = e["duels"]
    vu["fini"], vu["film_fin"] = {"gagnant": 0, "comment": "bars", "bars": None}, 60
    G.gc_action(e, autre["joueurs"][0], {"type": "gc_abandonner", "tour": 1}, 50)
    assert e["echeance"] == 60 + G._D["verdict"]
    # Un parieur parti ne boit pas.
    e = lancer(3)
    d = e["duels"][0]
    libre = next(i for i in range(3) if i not in d["joueurs"])
    G.gc_action(e, libre, {"type": "gc_parier", "duel": 0, "cote": 0}, 2)
    G.gc_joueur_parti(e, libre, 3)
    G.gc_action(e, d["joueurs"][0], {"type": "gc_abandonner", "tour": 1}, 4)
    assert e["paris"][str(libre)]["bon"] is False and e["gorgees"][libre] == 0
    # Temps ecoule, a chaque phase.
    for phase in ("compo", "duels", "bilan"):
        for force in (False, True):
            e = G.gc_initialiser(["A", "B", "C"], 0)
            while e["phase"] != phase:
                G.gc_expirer(e, G.gc_prochaine_echeance(e))
            G.gc_arreter(e, force)
            assert (e["phase"] == "fin") == force
            while e["phase"] != "fin":
                G.gc_expirer(e, G.gc_prochaine_echeance(e))
            assert e["manche"] <= 1 and e["final"]
    # L antiseche : toute la main d en face, pour soi seul.
    e = lancer(2)
    assert not G.gc_objet(e, 0) and len(G.gc_prive(e, 0)["jeu"]["vues"]) == 4 and not G.gc_prive(e, 1)["jeu"]["vues"]
    print("Le tournoi de 2 à 12, les paris, les retardataires : OK.")


# =============================================================
# EQUILIBRE
# =============================================================
def jouer_duel(p, q, moi=(2, 24), lui=(2, 24)):
    """Un duel entre bots (essais, plafond) ; lui=None : des poses au hasard, mais qui depensent bien."""
    d = D.creer([0, 1], [p, q])
    while not d["fini"]:
        avant = json.dumps(d)
        poses = [R.jouer(d, 0, *moi)[0], R.jouer(d, 1, *lui)[0] if lui else R._reponse(d, 1)]
        assert json.dumps(d) == avant, "un bot qui reflechit ne touche pas au vrai duel"
        for c in range(2):
            d["cotes"][c]["poses"] = poses[c]
        D.resoudre(d, muet=True)
    g = d["fini"]["gagnant"]
    return 0.5 if g is None else float(g == 0)


def _lot(a):
    genre, graine, nb = a
    random.seed(graine)
    r = []
    modeles = [p["cartes"] for p in D.GC_CONFIG["paquets"]]
    for k in range(nb):
        if genre == "cartes":
            p, q = R.paquet_au_hasard(), R.paquet_au_hasard()
            r.append((p, q, jouer_duel(p, q)))
        elif genre == "paquets":
            i, j = random.sample(range(len(modeles)), 2)
            r.append((i, j, jouer_duel(modeles[i], modeles[j])))
        else:
            r.append(jouer_duel(random.choice(modeles), random.choice(modeles), (3, 50), None))
    return r


def equilibre(nb):
    lots = [("cartes", g, 25) for g in range(nb // 25)] + [("paquets", 500 + g, 25) for g in range(nb // 50)] + [("adresse", 900 + g, 25) for g in range(max(2, nb // 200))]
    with ProcessPoolExecutor() as ex:
        res = list(zip(lots, ex.map(_lot, lots)))
    cartes = {k: [] for k in D.CARTES}
    for lot, r in res:
        if lot[0] == "cartes":
            for p, q, v in r:
                for k in p:
                    cartes[k].append(v)
                for k in q:
                    cartes[k].append(1 - v)
    taux = {k: sum(v) / len(v) for k, v in cartes.items()}
    ordre = sorted(taux, key=taux.get)
    print("Duels gagnés quand la carte est dans le paquet : de " + ", ".join(f"{D.CARTES[k]['titre']} {taux[k]:.0%}" for k in (ordre[0], ordre[-1])))
    marge = 1.5 / (nb ** 0.5)         # trois ecarts-types
    assert all(0.46 - marge < v < 0.54 + marge for v in taux.values()), taux
    paquets = [[] for _ in D.GC_CONFIG["paquets"]]
    for lot, r in res:
        if lot[0] == "paquets":
            for i, j, v in r:
                paquets[i].append(v)
                paquets[j].append(1 - v)
    p = [sum(v) / len(v) for v in paquets]
    print("Paquets conseillés : " + ", ".join(f"{q['titre']} {v:.0%}" for q, v in zip(D.GC_CONFIG["paquets"], p)))
    assert all(0.40 - 2 * marge < v < 0.60 + 2 * marge for v in p), p
    adresse = [v for lot, r in res if lot[0] == "adresse" for v in r]
    bien = sum(adresse) / len(adresse)
    print(f"Un joueur qui réfléchit bat des poses au hasard dans {bien:.0%} des duels.")
    assert bien > 0.65, "il faut que reflechir paie"


def main():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    for p in D.GC_CONFIG["paquets"]:
        assert D.paquet_valide(p["cartes"]), p["id"]
    pouvoirs()
    bars()
    mise()
    bars_pris()
    tournoi()
    for k in range(nb):
        partie(random.Random(k).randint(G.GC_JOUEURS_MIN, G.GC_JOUEURS_MAX), k)
    print(f"La Guerre des comptoirs : {nb} parties au hasard OK.")
    equilibre(int(sys.argv[2]) if len(sys.argv) > 2 else 1500)


if __name__ == "__main__":
    main()
