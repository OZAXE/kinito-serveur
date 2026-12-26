"""
Essai du moteur de La Tournee, hors ligne : des centaines de parties jouees
au hasard (des, scores valides et absurdes, absents, delais depasses), de 2
a 8 joueurs. On verifie qu aucune ne plante ni ne se fige, que les scores ne
fuient pas avant les resultats, et que les regles tiennent (deplacements,
capsule d or, cases, objets, boutiques, gains du mini-jeu, fin).
Usage : python tests/tournee_essai.py [nombre de parties]
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import tournee as T

TYPES = {"depart", "pieces", "piege", "evenement", "tournee", "chance", "duel", "trappe",
         "objet", "boutique", "peage", "transport"}


def cases(etat):
    return T.TR_PLATEAUX[etat["plateau"]]["cases"]


def verifier_config():
    assert set(T.TR_PLATEAUX) == {"terrasse", "pub", "cave"} and T.TR_PLATEAU_DEFAUT in T.TR_PLATEAUX
    for p in T.TR_PLATEAUX.values():
        assert p["cases"][0]["type"] == "depart"
        assert {c["type"] for c in p["cases"]} <= TYPES
        for e in p["evenements"]:
            assert e in T._EVENEMENTS, e
        for e in p.get("chance", []):
            assert e in T._CHANCE, e
        for e in p["evenements_plateau"]["liste"]:
            assert e in T._EV_PLATEAU, e
        assert "—" not in p["description"] + p["nom"]
        # Comme Mario Party : de grandes cartes, deux boutiques, des cases objet, des embranchements.
        assert len(p["cases"]) >= 60, p["id"]
        assert sum(c["type"] == "boutique" for c in p["cases"]) == 2
        assert sum(c["type"] == "objet" for c in p["cases"]) >= 4
        assert sum(len(c["suivants"]) > 1 for c in p["cases"]) >= 2
        assert any(c["type"] == "transport" for c in p["cases"])
        assert max(c["y"] for c in p["cases"]) - min(c["y"] for c in p["cases"]) > 0.7, "du relief"
        for c in p["cases"]:
            for o in c.get("stock", []):
                assert o in T._OBJETS, o
        for o in p["objets_case"]:
            assert o in T._OBJETS and not T._OBJETS[o].get("taxi"), o
        assert len(p["capsule_possibles"]) >= 6
    # La difficulte : on boit de plus en plus, et les retournements arrivent au Pub et a la Cave.
    b = [T.TR_PLATEAUX[x]["boire"] for x in ("terrasse", "pub", "cave")]
    for cle in ("piege", "minijeu_dernier", "fin_dernier"):
        assert b[0][cle] <= b[1][cle] <= b[2][cle], cle
    assert "vol_capsule" in T.TR_PLATEAUX["cave"]["evenements"] and T.TR_PLATEAUX["cave"]["duel_capsule"]
    assert not any("vol" in T._EVENEMENTS[e] or "vol_capsule" in T._EVENEMENTS[e] for e in T.TR_PLATEAUX["terrasse"]["evenements"])
    for e in list(T.TR_CONFIG["chance"]) + list(T.TR_CONFIG["evenements_plateau"]):
        assert "—" not in e["texte"] and "cul sec" not in e["texte"].lower(), e
    assert T._FACES == 10
    for d in T._DUEL["jeux"]:
        assert T._minijeu(d["id"]) and d["sens"] == T._minijeu(d["id"])["sens"] and d["duree"] <= 12 and "—" not in d["regle"], d
    for o in T.TR_CONFIG["objets"]:
        assert o["prix"] > 0 and o["nom"] and o["icone"] and "—" not in o["texte"] + o["nom"], o
    # La Terrasse ne vend rien pour voler.
    for c in T.TR_PLATEAUX["terrasse"]["cases"]:
        assert not any("vol" in T._OBJETS[o] or T._OBJETS[o].get("vol_objet") for o in c.get("stock", []))
    ids = [m["id"] for m in T.TR_MINIJEUX]
    assert len(ids) == len(set(ids)) >= 3
    for m in T.TR_MINIJEUX:
        assert m["sens"] in ("grand", "petit") and m["max"] > 0 and 5 <= m["duree"] <= 60, m
        assert "—" not in m["regle"] + m["nom"]
    for e in T.TR_CONFIG["evenements"]:
        assert "—" not in e["texte"] and "cul sec" not in e["texte"].lower(), e


def verifier(etat):
    pub = T.tr_etat_public(etat, 0)
    cs = cases(etat)
    n = len(cs)
    assert all(0 <= p < n for p in etat["positions"])
    assert all(p >= 0 for p in etat["pieces"]) and all(g >= 0 for g in etat["gorgees"])
    assert all(c >= 0 for c in etat["capsules"])
    assert all(len(p) <= T._POCHE and all(o in T._OBJETS for o in p) for p in etat["objets"])
    for c, j in etat["pieges_poses"].items():
        assert 0 <= int(c) < n and 0 <= j < etat["nb_joueurs"]
    if etat["phase"] == "boutique":
        assert etat["boutiques"] and all(cs[b["case"]]["type"] == "boutique" for b in etat["boutiques"].values())
    assert 0 <= etat["capsule_case"] < n and cs[etat["capsule_case"]]["type"] not in ("depart", "trappe")
    assert len(pub["plateau"]) == n and pub["carte"]["id"] == etat["plateau"]
    if etat["videur"] is not None:
        assert 0 < etat["videur"] < n
    if etat["phase"] in ("duel", "duel_fin"):
        a, b = etat["duel"]["joueurs"]
        assert a != b and pub["duel"]["jeu"]["graine"] and len(pub["duel"]["faits"]) == 2
        assert "scores_duel" not in pub and (etat["phase"] == "duel") == (pub["duel"]["resultat"] is None), "le duel fuit"
    else:
        assert pub["duel"] is None
    if etat["phase"] == "distribution":
        assert etat["a_distribuer"] and not etat["boutiques"]
    if etat["phase"] == "minijeu":
        assert pub["resultat_minijeu"] is None and "scores" not in pub, "les scores fuient"
        assert pub["minijeu"] and pub["minijeu"]["graine"]
    if etat["phase"] == "fin":
        assert etat["echeance"] is None and etat["final"]
    else:
        assert etat["echeance"] is not None


def verifier_deplacements(etat, avant):
    """Rejoue les deplacements a partir de l etat d avant et compare les positions."""
    res = etat["deplacements"]
    des = [l["de"] for l in res["lignes"]]
    assert des == sorted(des, reverse=True), "ordre des des"
    cs = cases(etat)
    bouge = False
    for l in res["lignes"]:
        j = str(l["joueur"])
        detail = avant["des_detail"].get(j) or etat["des_detail"].get(j)
        assert 1 <= l["de"] <= 4 * T._FACES + 3 and len(l["chemin"]) == l["de"]
        assert detail and all(1 <= d <= T._FACES for d in detail) and sum(detail) <= l["de"] <= sum(detail) + 3
        prec = l["depart"]
        for c in l["chemin"]:
            assert c in cs[prec]["suivants"], "chemin hors du plateau"
            prec = c
        # La route deja decidee avant l echeance est suivie (sauf si un autre joueur l a deplace).
        prevu = avant["trajets"].get(j) or []
        if prevu and l["depart"] == avant["positions"][l["joueur"]]:
            assert l["chemin"][:len(prevu)] == prevu, "la route choisie n est pas suivie"
        payes = sum(1 for c in l["chemin"] if cs[c]["type"] == "peage")
        assert sum(1 for e in l["effets"] if e["type"] == "peage") == (payes if T.TR_PLATEAUX[etat["plateau"]]["peage"] else 0)
        if any("vers" in e or "avec" in e for e in l["effets"]):
            bouge = True
    if not bouge:
        for l in res["lignes"]:
            assert l["arrivee"] == l["chemin"][-1] or any(e["type"] == "videur" for e in l["effets"])
    achats = sum(1 for l in res["lignes"] for e in l["effets"] if e["type"] == "capsule")
    assert sum(etat["capsules"]) - sum(avant["capsules"]) == achats


def verifier_minijeu(etat):
    r = etat["resultat_minijeu"]
    grand = r["sens"] == "grand"
    boit_dernier = T.TR_PLATEAUX[etat["plateau"]]["boire"]["minijeu_dernier"]
    if r["ensemble"]:
        ok = r["ensemble"]["reussi"]
        assert r["equipes"] is None and 1 <= len(r["lignes"]) <= 3
        assert all(l["pieces"] == (T._M["ensemble_pieces"] if ok else 0) and l["boit"] == (0 if ok else boit_dernier) for l in r["lignes"])
        return
    if r["format"] == "duos":
        verifier_duos(r, boit_dernier)
        return
    if r["equipes"]:
        a, b = r["equipes"]
        assert a and b and not set(a) & set(b)
        g = r["bilan_equipes"]["gagnante"]
        for l in r["lignes"]:
            if g is None:
                assert l["pieces"] == T._M["egalite_equipes"] and l["boit"] == 0
            elif l["equipe"] == g:
                assert l["pieces"] == T._M["cagnotte_equipe"] // len(r["equipes"][g]) and l["boit"] == 0
            else:
                assert l["pieces"] == 0 and l["boit"] == T.TR_PLATEAUX[etat["plateau"]]["boire"]["minijeu_dernier"]
        return
    notes = [l["score"] for l in r["lignes"] if l["score"] is not None]
    assert notes == sorted(notes, reverse=grand), "classement du mini-jeu"
    for l in r["lignes"]:
        g = T._M["gains"]
        assert l["pieces"] == (g[l["rang"] - 1] if l["score"] is not None and l["rang"] <= len(g) else 0)
    if len({l["rang"] for l in r["lignes"]}) >= 2:
        pire = max(l["rang"] for l in r["lignes"])
        boit = T.TR_PLATEAUX[etat["plateau"]]["boire"]["minijeu_dernier"]
        assert all(l["boit"] == (boit if l["rang"] == pire else 0) for l in r["lignes"])


def verifier_duos(r, boit_dernier):
    membres = [j for eq in r["equipes"] for j in eq]
    assert len(membres) == len(set(membres)) and all(len(eq) in (2, 3) for eq in r["equipes"])
    notes = [-1 if v is None else v for v in r["bilan_equipes"]["moyennes"]]
    for l in r["lignes"]:
        v = notes[l["equipe"]]
        if max(notes) == min(notes):
            assert l["boit"] == 0 and l["pieces"] == T._M["egalite_equipes"]
        else:
            assert l["boit"] == (boit_dernier if v == min(notes) else 0)
            assert (l["rang"] == 1) == (v == max(notes)) and (l["pieces"] == 0) == (v == min(notes))


def scenario_ensemble():
    """Les trois mini-jeux faits pour jouer ensemble : groupes de 2 a 8, qui gagne, qui boit."""
    attendu = {2: None, 3: None, 4: [2, 2], 5: [2, 3], 6: [2, 2, 2], 7: [2, 2, 3], 8: [2, 2, 2, 2]}
    catalogue = list(T.TR_MINIJEUX)

    def lancer(id_, n):
        T.TR_MINIJEUX[:] = [m for m in catalogue if m["id"] == id_]
        try:
            e = T.tr_initialiser([f"J{k}" for k in range(n)], 0, tours=5, plateau="pub")
            T._lancer_minijeu(e, [], 1.0, random.Random(n))
        finally:
            T.TR_MINIJEUX[:] = catalogue
        return e

    def jouer(e, notes):
        for j, v in notes.items():
            T.tr_action(e, j, {"type": "tr_score", "score": v}, 5.0)
        if e["phase"] == "minijeu":
            T.tr_expirer(e, e["echeance"] + 1)
        return {l["joueur"]: l for l in e["resultat_minijeu"]["lignes"]}

    for n in range(2, 9):
        e = lancer("barman_bavard", n)
        mj = e["minijeu"]
        if attendu[n] is None:
            assert mj["equipes"] is None and sorted(mj["ensemble"]) == list(range(n))
            r = jouer(e, {j: 80 for j in range(n)})
            assert all(l["pieces"] == 5 and l["boit"] == 0 for l in r.values())
            e = lancer("barman_bavard", n)
            r = jouer(e, {j: 79 for j in range(n)})
            assert all(l["pieces"] == 0 and l["boit"] == 2 for l in r.values())
        else:
            assert sorted(len(q) for q in mj["equipes"]) == attendu[n] and mj["ensemble"] is None
            r = jouer(e, {j: 10 * (k + 1) for k, q in enumerate(mj["equipes"]) for j in q})
            assert all((l["boit"] > 0) == (l["equipe"] == 0) for l in r.values())
        for id_, seul in (("patron", 1), ("tir_corde", n // 2)):
            e = lancer(id_, n)
            a, b = e["minijeu"]["equipes"]
            assert len(a) == seul and sorted(a + b) == list(range(n)), (id_, n)
        # Le Patron gagne si le butin moyen reste sous l objectif, quel que soit son propre score.
        for butin, patron_gagne in ((41, True), (42, False)):
            e = lancer("patron", n)
            chef, voleurs = e["minijeu"]["equipes"]
            r = jouer(e, {**{j: butin for j in voleurs}, chef[0]: 0})
            assert (r[chef[0]]["boit"] == 0) == patron_gagne and all((r[j]["boit"] > 0) == patron_gagne for j in voleurs)
        e = lancer("patron", n)
        r = jouer(e, {j: 0 for j in e["minijeu"]["equipes"][1]})
        assert r[e["minijeu"]["equipes"][0][0]]["boit"] > 0, "Patron absent : il perd"


def score_hasard(m):
    r = random.random()
    if r < 0.05:
        return random.choice(["abc", None, True, float("nan"), "1e999", -50, 10 ** 9, [], {}])
    return random.uniform(0, m["max"] * 1.1)


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    tours = random.choice([None, 5, 10, 15, 3, "x"])
    plateau = random.choice([None, "terrasse", "pub", "cave", "lune"])
    etat = T.tr_initialiser([f"J{i}" for i in range(n)], t, tours=tours, plateau=plateau)
    assert etat["nb_tours"] in (5, 10, 15)
    assert etat["plateau"] == (plateau if plateau in T.TR_PLATEAUX else T.TR_PLATEAU_DEFAUT)
    vus = set()
    for _ in range(20000):
        verifier(etat)
        if etat["phase"] == "fin":
            break
        r = random.random()
        i = random.randrange(n)
        phase = etat["phase"]
        avant = {"capsules": list(etat["capsules"]), "options": dict(etat["options"]), "choix": dict(etat["choix"]),
                 "trajets": {k: list(v) for k, v in etat["trajets"].items()}, "positions": list(etat["positions"]),
                 "des_detail": dict(etat["des_detail"])}
        if r < 0.03:
            if etat["partis"][i]:
                T.tr_joueur_revenu(etat, i, t)
            elif sum(not p for p in etat["partis"]) > 1:
                T.tr_joueur_parti(etat, i, t)
        elif r < 0.05 and phase == "des" and n < T.TR_JOUEURS_MAX:
            # Un retardataire : la place et la bourse du dernier des presents, et il lance son de.
            pire = min((etat["capsules"][j], etat["pieces"][j]) for j in range(n) if not etat["partis"][j])
            T.tr_ajouter_joueur(etat, f"J{n}", t)
            n += 1
            assert (etat["capsules"][-1], etat["pieces"][-1]) == pire and n - 1 in T._attendus(etat)
        elif r < 0.12 or phase in ("deplacement", "duel_fin"):
            t = etat["echeance"] + 0.1
            T.tr_expirer(etat, t)
        elif phase == "des":
            if etat["options"].get(str(i)) and random.random() < 0.8:
                k = random.choice([0, 1, 2, 7, -1, "a", True])
                T.tr_action(etat, i, {"type": "tr_chemin", "choix": k}, t)
            elif str(i) not in etat["des"] and random.random() < 0.3:
                o = random.choice(etat["objets"][i] + list(T._OBJETS) + ["x", None, 3])
                T.tr_action(etat, i, {"type": "tr_objet", "objet": o, "cible": random.choice([0, 1, 2, i, -1, 9, None, "a"]),
                                      "valeur": random.choice([1, 5, 10, 0, 11, "a", True])}, t)
            else:
                T.tr_action(etat, i, {"type": "tr_lancer", "des": random.choice([1, 2, 2, None])}, t)
        elif phase == "duel":
            tout = sum(etat["pieces"]), sum(etat["capsules"])
            T.tr_action(etat, i, {"type": "tr_duel", "score": score_hasard(etat["duel"]["jeu"])}, t)
            assert tout == (sum(etat["pieces"]), sum(etat["capsules"])), "un duel ne cree ni pieces ni capsules"
        elif phase in ("boutique", "distribution") and random.random() < 0.5:
            nb = etat["a_distribuer"].get(str(i), 1)
            c = random.choice([[random.randrange(n) for _ in range(nb)], [i] * nb, [], None, "ab", [True] * nb, [9] * nb])
            avant_g = sum(etat["gorgees"])
            res = T.tr_action(etat, i, {"type": "tr_distribuer", "cibles": c}, t)
            servi = any(m["msg"]["type"] == "tr_distribution" for m in res)
            assert sum(etat["gorgees"]) - avant_g == (nb if servi else 0)
        elif phase == "boutique":
            offre = etat["boutiques"].get(str(i))
            o = random.choice(([s["id"] for s in offre["stock"]] if offre else []) + [None, "taxi", "x", 4])
            T.tr_action(etat, i, {"type": "tr_acheter", "objet": o}, t)
        elif phase == "minijeu":
            m = T._minijeu(etat["minijeu"]["id"])
            T.tr_action(etat, i, {"type": "tr_score", "score": score_hasard(m),
                                  "gorgees": random.choice([None, 0, 1, 3, 99, -2, "x"])}, t)
        else:
            T.tr_action(etat, i, {"type": random.choice(["tr_suivant", "tr_lancer", "tr_rien"])}, t)
        t += random.uniform(0, 2)
        if phase == "des" and etat["phase"] == "deplacement":
            verifier_deplacements(etat, avant)
        if phase == "minijeu" and etat["phase"] == "resultats":
            verifier_minijeu(etat)
            vus.add(etat["resultat_minijeu"]["minijeu"])
    else:
        raise AssertionError("partie figee")
    assert len(etat["historique"]) == etat["nb_tours"]
    h = [x["minijeu"] for x in etat["historique"]]
    assert all(a != b for a, b in zip(h, h[1:])), "deux fois le meme mini-jeu de suite"
    f = etat["final"]
    assert sorted(f["classement"]) == list(range(n))
    top = max((etat["capsules"][j], etat["pieces"][j]) for j in range(n))
    assert f["gagnants"] == [j for j in range(n) if (etat["capsules"][j], etat["pieces"][j]) == top]
    return vus, etat


def scenario():
    """Un cas a la main : capsule, depart, cases, mini-jeu."""
    e = T.tr_initialiser(["A", "B", "C"], 0, tours=5, plateau="terrasse")
    rng = random.Random(3)
    cs = cases(e)
    fin_boucle = [c["id"] for c in cs if c["suivants"] == [0] and c["zone"] == cs[c["id"] - 1]["zone"]][0]
    e["capsule_case"] = 4
    e["pieces"] = [25, 5, 10]
    e["positions"] = [0, 0, fin_boucle - 2]
    e["des"] = {"0": 5, "1": 4, "2": 3}
    ev = []
    T._deplacer(e, ev, 1, rng)
    l = {x["joueur"]: x for x in e["deplacements"]["lignes"]}
    assert [x["joueur"] for x in e["deplacements"]["lignes"]] == [0, 1, 2]
    # A passe sur la capsule (case 4) avec 25 pieces : il l achete.
    assert e["capsules"][0] == 1 and any(x["type"] == "capsule" for x in l[0]["effets"])
    assert e["capsule_case"] != 4
    # C (trois cases avant le depart) passe par le depart : +5.
    assert any(x["type"] == "depart" and x["pieces"] == 5 for x in l[2]["effets"])
    assert e["phase"] == "deplacement" and ev[0]["msg"]["type"] == "tr_deplacements"
    # Mini-jeu : B gagne, A deuxieme, C n envoie rien et boit.
    T.tr_expirer(e, e["echeance"] + 0.1)
    assert e["phase"] == "minijeu"
    # Un mini-jeu chacun pour soi : en duos ou tous ensemble, les pieces se partagent autrement.
    while T._minijeu(e["minijeu"]["id"]).get("format"):
        T._lancer_minijeu(e, [], 1.0, random)
    e["minijeu"]["equipes"] = None
    grand = e["minijeu"]["sens"] == "grand"
    p = list(e["pieces"])
    haut = T._minijeu(e["minijeu"]["id"])["max"]
    bas = haut // 2
    T.tr_action(e, 1, {"type": "tr_score", "score": haut if grand else bas}, 2)
    T.tr_action(e, 0, {"type": "tr_score", "score": bas if grand else haut}, 2)
    assert T.tr_score(e, 0)["score"] in (haut, bas)
    assert T.tr_action(e, 0, {"type": "tr_score", "score": 1}, 2) == [], "un seul score par mini-jeu"
    T.tr_expirer(e, e["echeance"] + 0.1)
    r = {x["joueur"]: x for x in e["resultat_minijeu"]["lignes"]}
    assert r[1]["rang"] == 1 and r[1]["pieces"] == 10 and r[0]["pieces"] == 6
    assert r[2]["score"] is None and r[2]["boit"] == T.TR_PLATEAUX["terrasse"]["boire"]["minijeu_dernier"]
    assert e["pieces"][1] - p[1] == 10
    for i in range(3):
        T.tr_action(e, i, {"type": "tr_suivant"}, 3)
    assert e["phase"] == "des" and e["tour"] == 2


def _carrefour(plateau):
    cs = T.TR_PLATEAUX[plateau]["cases"]
    j = [c["id"] for c in cs if len(c["suivants"]) > 1][0]
    avant = [c["id"] for c in cs if c["suivants"] == [j]][0]
    return cs, j, avant


def scenario_chemins():
    """Un embranchement : le joueur choisit en y arrivant, le chemin est suivi ; sans choix, le hasard a l echeance."""
    e = T.tr_initialiser(["A", "B"], 0, tours=5, plateau="terrasse")
    cs, j, avant = _carrefour("terrasse")
    branche = cs[j]["suivants"][1]
    e["positions"] = [avant, avant]
    random.seed(1)
    while True:
        # On attend un de qui passe l embranchement : il faut au moins 2 pas.
        e["des"], e["options"], e["choix"], e["trajets"] = {}, {}, {}, {}
        T.tr_action(e, 0, {"type": "tr_lancer"}, 1)
        if e["options"].get("0"):
            break
    assert e["trajets"]["0"] == [j], "on avance jusqu a l embranchement"
    o = e["options"]["0"]
    assert len(o) == 2 and any("rue du village" in x["libelle"] for x in o), o
    assert T.tr_action(e, 0, {"type": "tr_chemin", "choix": 5}, 1)[0]["msg"]["type"] == "erreur"
    k = [x["chemin"][0] for x in o].index(branche)
    T.tr_action(e, 0, {"type": "tr_chemin", "choix": k}, 1)
    assert e["choix"]["0"] == k and e["phase"] == "des" and not e["options"].get("0")
    assert len(e["trajets"]["0"]) == e["des"]["0"]
    assert T.tr_action(e, 0, {"type": "tr_chemin", "choix": 1 - k}, 1) == [], "un seul choix"
    T.tr_action(e, 1, {"type": "tr_lancer"}, 1)
    if e["phase"] == "des":
        assert e["options"].get("1") and 1 in T._attendus(e)
        T.tr_expirer(e, e["echeance"] + 0.1)
    assert e["phase"] == "deplacement"
    l = [x for x in e["deplacements"]["lignes"] if x["joueur"] == 0][0]
    assert l["chemin"][:2] == [j, branche]


def scenario_peage():
    """Le péage : proposé seulement si on peut payer, et payé au passage."""
    e = T.tr_initialiser(["A", "B"], 0, tours=5, plateau="pub")
    cs = cases(e)
    peage = [c["id"] for c in cs if c["type"] == "peage"][0]
    j = [c["id"] for c in cs if peage in c["suivants"]][0]
    e["positions"] = [j, j]
    e["pieces"] = [3, 30]
    for i in (0, 1):
        e["des"][str(i)] = 4
        e["trajets"][str(i)] = []
        T._planifier(e, i)
    assert not e["options"].get("0") and e["trajets"]["0"][0] != peage, "trop pauvre pour le péage"
    o = e["options"]["1"]
    k = [x["chemin"][0] for x in o].index(peage)
    assert "péage" in o[k]["libelle"]
    T._choisir(e, 1, k)
    T._deplacer(e, [], 1, random.Random(2))
    l = [x for x in e["deplacements"]["lignes"] if x["joueur"] == 1][0]
    assert any(x["type"] == "peage" and x["pieces"] == -T.TR_PLATEAUX["pub"]["peage"] for x in l["effets"])


def scenario_objets():
    """Les objets : un par tour, avant le dé ; double shot, dé pipé, vol, ange gardien, taxi, piège posé."""
    e = T.tr_initialiser(["A", "B", "C"], 0, tours=5, plateau="cave")
    e["objets"] = [["double", "pipe", "pickpocket"], ["bouclier"], ["vide_poche", "taxi", "piege"]]
    e["pieces"] = [10, 20, 20]
    assert T.tr_action(e, 0, {"type": "tr_objet", "objet": "taxi"}, 1)[0]["msg"]["type"] == "erreur"
    assert T.tr_action(e, 1, {"type": "tr_objet", "objet": "bouclier"}, 1)[0]["msg"]["type"] == "erreur"
    T.tr_action(e, 0, {"type": "tr_objet", "objet": "double"}, 1)
    assert e["objets"][0] == ["pipe", "pickpocket"] and e["modif_de"]["0"]["des"] == 2
    assert T.tr_action(e, 0, {"type": "tr_objet", "objet": "pipe", "valeur": 3}, 1)[0]["msg"]["type"] == "erreur", "un seul par tour"
    T.tr_action(e, 0, {"type": "tr_lancer"}, 1)
    assert len(e["des_detail"]["0"]) == 2 and e["des"]["0"] == sum(e["des_detail"]["0"])
    assert T.tr_action(e, 0, {"type": "tr_objet", "objet": "pipe", "valeur": 3}, 1)[0]["msg"]["type"] == "erreur", "après le dé"
    # Vide-poche contre l ange gardien : bloqué, et l ange s en va.
    T.tr_action(e, 2, {"type": "tr_objet", "objet": "vide_poche", "cible": 1}, 1)
    assert e["objets"][1] == [] and e["utilisations"][-1].get("protege")
    # Tour suivant : dé pipé, main baladeuse, taxi.
    e2 = T.tr_initialiser(["A", "B", "C"], 0, tours=5, plateau="cave")
    e2["objets"] = [["pipe"], ["pickpocket"], ["taxi"]]
    e2["pieces"] = [10, 0, 30]
    assert T.tr_action(e2, 0, {"type": "tr_objet", "objet": "pipe", "valeur": 11}, 1)[0]["msg"]["type"] == "erreur"
    T.tr_action(e2, 0, {"type": "tr_objet", "objet": "pipe", "valeur": 7}, 1)
    assert e2["des"]["0"] == 7 and e2["des_detail"]["0"] == [7]
    T.tr_action(e2, 1, {"type": "tr_objet", "objet": "pickpocket", "cible": 2}, 1)
    assert 5 <= e2["pieces"][1] <= 10 and e2["pieces"][1] + e2["pieces"][2] == 30
    T.tr_action(e2, 2, {"type": "tr_objet", "objet": "taxi"}, 1)
    assert e2["capsule_case"] in cases(e2)[e2["positions"][2]]["suivants"], "juste avant la capsule"
    # Verre renversé : le suivant qui s arrête dessus paie.
    e3 = T.tr_initialiser(["A", "B"], 0, tours=5, plateau="terrasse")
    e3["objets"] = [["piege"], []]
    e3["positions"] = [5, 2]
    e3["pieces"] = [0, 30]
    T.tr_action(e3, 0, {"type": "tr_objet", "objet": "piege"}, 1)
    assert e3["pieges_poses"] == {"5": 0}
    e3["capsule_case"] = 40
    e3["des"] = {"0": 1, "1": 3}
    T._deplacer(e3, [], 1, random.Random(1))
    l = [x for x in e3["deplacements"]["lignes"] if x["joueur"] == 1][0]
    assert any(x["type"] == "piege_pose" and x["proprio"] == 0 for x in l["effets"]) and e3["pieces"][0] >= 10
    assert e3["pieges_poses"] == {}


def scenario_boutique():
    """Passer devant une boutique : on achète (ou pas), puis le mini-jeu."""
    e = T.tr_initialiser(["A", "B"], 0, tours=5, plateau="terrasse")
    cs = cases(e)
    b = [c for c in cs if c["type"] == "boutique"][0]
    avant = [c["id"] for c in cs if c["suivants"] == [b["id"]]][0]
    e["positions"] = [avant, 0]
    e["pieces"] = [30, 0]
    e["capsule_case"] = 70
    e["des"] = {"0": 2, "1": 1}
    T._deplacer(e, [], 1, random.Random(1))
    assert list(e["boutiques"]) == ["0"], "B n a pas un sou ou n est pas passé"
    T.tr_expirer(e, e["echeance"] + 0.1)
    assert e["phase"] == "boutique"
    offre = e["boutiques"]["0"]
    assert offre["nom"] == b["nom"] and [s["id"] for s in offre["stock"]] == b["stock"]
    assert T.tr_action(e, 1, {"type": "tr_acheter", "objet": "cafe"}, 2) == []
    assert T.tr_action(e, 0, {"type": "tr_acheter", "objet": "taxi"}, 2)[0]["msg"]["type"] == "erreur"
    prix, avant = offre["stock"][0]["prix"], e["pieces"][0]
    T.tr_action(e, 0, {"type": "tr_acheter", "objet": offre["stock"][0]["id"]}, 2)
    assert e["objets"][0] == [offre["stock"][0]["id"]] and e["pieces"][0] == avant - prix
    assert e["phase"] == "minijeu"


def scenario_variete():
    """10 mini-jeux d affilee : aucune redite tant que le catalogue le permet."""
    rng = random.Random(5)
    e = T.tr_initialiser(["A", "B", "C"], 0, plateau="pub")
    vus = []
    for _ in range(10):
        T._lancer_minijeu(e, [], 0, rng)
        vus.append(e["minijeu"]["id"])
    garde = max(1, len(T.TR_MINIJEUX) // 2)
    for k in range(1, len(vus)):
        assert vus[k] not in vus[max(0, k - garde):k], vus
    for m in T.TR_MINIJEUX:
        assert 0 <= m.get("gorgees_max", 0) <= 2, m["id"]


def scenario_retournements():
    """Cave : vol de capsule, duel pour une capsule, videur, partage, trappe."""
    rng = random.Random(5)
    e = T.tr_initialiser(["A", "B", "C"], 0, tours=5, plateau="cave")
    e["capsules"] = [0, 3, 1]
    e["pieces"] = [2, 40, 9]
    eff = {"type": "evenement"}
    T._appliquer(e, 0, T._EVENEMENTS["vol_capsule"], eff, rng)
    assert e["capsules"] == [1, 2, 1] and eff["victime"] == 1
    cs = cases(e)
    # Le videur : s arreter dessus renvoie au depart, passer devant coute des pieces.
    e["videur"] = 5
    e["capsule_case"] = 30
    e["positions"] = [3, 1, 0]
    e["pieces"] = [10, 10, 10]
    e["des"], e["options"], e["choix"] = {"0": 2, "1": 6, "2": 1}, {}, {}
    T._deplacer(e, [], 1, rng)
    l = {x["joueur"]: x for x in e["deplacements"]["lignes"]}
    assert e["positions"][0] == 0 and any(x["type"] == "videur" for x in l[0]["effets"])
    assert any(x["type"] == "fouille" for x in l[1]["effets"])
    # Partage : toutes les pieces mises en commun.
    e["pieces"] = [1, 50, 9]
    e["tour"] = 3
    T._EV_PLATEAU["partage"]  # existe
    vieux = T.TR_PLATEAUX["cave"]["evenements_plateau"]
    T.TR_PLATEAUX["cave"]["evenements_plateau"] = {"tous_les": 1, "liste": ["partage"]}
    try:
        T._evenement_plateau(e, rng)
    finally:
        T.TR_PLATEAUX["cave"]["evenements_plateau"] = vieux
    assert sorted(e["pieces"]) == [20, 20, 20] and e["evenement_plateau"]["id"] == "partage"
    # Trappe : on ressort par l autre.
    t = [c for c in cs if c["type"] == "trappe"][0]
    effets = []
    T._effet_case(e, 2, t["id"], effets, rng)
    assert e["positions"][2] == t["vers"] and effets[0]["type"] == "trappe"


def scenario_prix_et_rythme():
    """Capsule a 15 pieces en 5 tours, 20 sinon, la promo retire 5 ; a 8, le deplacement dure comme a 4."""
    for tours, prix in ((5, 15), (10, 20), (15, 20)):
        e = T.tr_initialiser(["A", "B"], 0, tours=tours, plateau="terrasse")
        assert T.tr_etat_public(e, 0)["prix_capsule"] == prix
        vieux = T.TR_PLATEAUX["terrasse"]["evenements_plateau"]
        T.TR_PLATEAUX["terrasse"]["evenements_plateau"] = {"tous_les": 1, "liste": ["promo_capsule"]}
        try:
            T._evenement_plateau(e, random.Random(1))
        finally:
            T.TR_PLATEAUX["terrasse"]["evenements_plateau"] = vieux
        assert T._prix(e) == prix - 5 and str(prix - 5) + " pièces" in e["evenement_plateau"]["texte"]
    durees = {}
    for n in (2, 4, 6, 8):
        total = 0
        for g in range(60):
            e = T.tr_initialiser([str(k) for k in range(n)], 0, tours=5, plateau="pub")
            e["des"] = {str(k): 6 for k in range(n)}
            T._deplacer(e, [], 0, random.Random(g))
            total += e["echeance"]
        durees[n] = total / 60
        assert e["deplacements"]["rythme"] == {2: 1, 4: 1, 6: 0.67, 8: 0.5}[n]
    assert durees[2] < durees[4] and abs(durees[8] - durees[4]) < 2, durees


def scenario_duel():
    """Un duel se joue sur les deux telephones : le meilleur score gagne, secret jusqu a la fin."""
    def lancer(plateau="pub", n=3):
        e = T.tr_initialiser(["A", "B", "C"][:n], 0, tours=5, plateau=plateau)
        case = [c["id"] for c in cases(e) if c["type"] == "duel"][0]
        effets = []
        T._effet_case(e, 0, case, effets, random.Random(2))
        assert effets == [{"type": "duel", "adversaire": e["duels"][0][1]}]
        T._apres_deplacement(e, [], 100)
        assert e["phase"] == "duel" and e["duel"]["joueurs"][0] == 0
        return e, e["duel"]["joueurs"][1]
    for sens in ("petit", "grand"):
        e, k = lancer()
        e["duel"]["jeu"]["sens"] = sens
        autre = 3 - k
        assert T.tr_action(e, autre, {"type": "tr_duel", "score": 1}, 101) == [], "un spectateur ne joue pas"
        res = T.tr_action(e, 0, {"type": "tr_duel", "score": 20}, 101)
        assert [m["a"] for m in res] == [0] and '"faits": [true, false]' in json.dumps(T.tr_etat_public(e, 101))
        assert T.tr_action(e, 0, {"type": "tr_duel", "score": 1}, 101) == [], "un seul score"
        T.tr_action(e, k, {"type": "tr_duel", "score": 30}, 102)
        r = e["duel"]["resultat"]
        assert e["phase"] == "duel_fin" and r["gagnant"] == (0 if sens == "petit" else k)
        assert e["pieces"][r["gagnant"]] == 15 and e["pieces"][r["perdant"]] == 5
        assert e["gorgees"][r["perdant"]] == r["boit"] == T.TR_PLATEAUX["pub"]["boire"]["duel"]
        T.tr_expirer(e, e["echeance"])
        assert e["phase"] == "minijeu"
    # Match nul (meme score, ou personne n a joue) : rien ne bouge. Sans score, on perd.
    e, k = lancer()
    T.tr_expirer(e, e["echeance"])
    assert e["duel"]["resultat"]["gagnant"] is None and e["pieces"] == [10] * 3 and e["gorgees"] == [0] * 3
    e, k = lancer()
    T.tr_joueur_parti(e, 0, 101)
    T.tr_action(e, k, {"type": "tr_duel", "score": 0}, 102)
    assert e["phase"] == "duel", "un duelliste coupe est attendu"
    T.tr_expirer(e, e["echeance"])
    assert e["duel"]["resultat"]["gagnant"] == k
    # Dans la Cave, pour une capsule si le perdant en a une.
    e, k = lancer("cave")
    e["capsules"] = [1, 1, 1]
    T.tr_action(e, k, {"type": "tr_duel", "score": 5}, 101)
    T.tr_expirer(e, e["echeance"])
    assert e["capsules"][k] == 2 and e["capsules"][0] == 0 and e["pieces"] == [10] * 3
    # Deux duels le meme tour : l un apres l autre. Un duelliste parti avant : annule.
    e, k = lancer()
    e["duels"] = [[1, 2], [2, 0]]
    T.tr_expirer(e, e["echeance"])
    T.tr_expirer(e, e["echeance"])
    assert e["phase"] == "duel" and e["duel"]["joueurs"] == [1, 2]
    T.tr_expirer(e, e["echeance"])
    T.tr_joueur_parti(e, 0, e["echeance"])
    T.tr_expirer(e, e["echeance"])
    assert e["phase"] == "minijeu"


def scenario_distribution():
    """Case Tournee : on choisit qui boit, et c est compte."""
    def lancer(n):
        e = T.tr_initialiser(["A", "B", "C"][:n], 0, tours=5, plateau="cave")
        case = [c["id"] for c in cases(e) if c["type"] == "tournee"][0]
        effets = []
        T._effet_case(e, 0, case, effets, random.Random(2))
        T._apres_deplacement(e, [], 100)
        return e, effets[0]
    e, ef = lancer(2)
    assert ef["cible"] == 1 and e["gorgees"] == [0, 3] and e["phase"] == "minijeu", "a deux, l autre boit"
    e, ef = lancer(3)
    assert e["phase"] == "distribution" and e["gorgees"] == [0, 0, 0] and "cible" not in ef
    for faux in ([1, 2], [0, 1, 2], [1, 1, 7], None):
        assert T.tr_action(e, 0, {"type": "tr_distribuer", "cibles": faux}, 101)[0]["msg"]["type"] == "erreur"
    assert T.tr_action(e, 1, {"type": "tr_distribuer", "cibles": [2, 2, 2]}, 101) == []
    T.tr_action(e, 0, {"type": "tr_distribuer", "cibles": [1, 2, 2]}, 101)
    assert e["gorgees"] == [0, 1, 2] and e["phase"] == "distribution" and e["echeance"] == 103.5
    assert T.tr_action(e, 0, {"type": "tr_distribuer", "cibles": [1, 2, 2]}, 102) == []
    T.tr_expirer(e, 103.6)
    assert e["phase"] == "minijeu" and sum(e["gorgees"]) == 3
    # Il oublie de choisir : le hasard, puis le mini-jeu.
    e, ef = lancer(3)
    T.tr_expirer(e, e["echeance"])
    assert sum(e["gorgees"]) == 3 and e["gorgees"][0] == 0 and e["phase"] == "distribution"
    T.tr_expirer(e, e["echeance"])
    assert e["phase"] == "minijeu" and sum(e["gorgees"]) == 3
    # Tous les autres sont partis : personne a servir, on n attend pas son choix.
    e, ef = lancer(3)
    T.tr_joueur_parti(e, 1, 101)
    assert e["echeance"] > 101 + T._D["absent"]
    T.tr_joueur_parti(e, 2, 101)
    assert e["echeance"] == 101 + T._D["absent"]
    T.tr_expirer(e, e["echeance"])
    assert e["phase"] == "minijeu" and sum(e["gorgees"]) == 0
    # Il est parti : personne ne boit, on avance.
    e, ef = lancer(3)
    T.tr_joueur_parti(e, 0, 101)
    assert e["echeance"] == 101 + T._D["absent"]
    T.tr_expirer(e, e["echeance"])
    assert e["phase"] == "minijeu" and sum(e["gorgees"]) == 0


def scenario_deux_des():
    """1 ou 2 des au choix a chaque lancer ; le Double shot ajoute un de ; sans precision, un de."""
    e = T.tr_initialiser(["A", "B", "C", "D"], 0, tours=5, plateau="pub")
    e["objets"] = [["double"], [], [], []]
    T.tr_action(e, 0, {"type": "tr_objet", "objet": "double"}, 1)
    T.tr_action(e, 0, {"type": "tr_lancer", "des": 2}, 1)
    assert len(e["des_detail"]["0"]) == 3 and e["des"]["0"] == sum(e["des_detail"]["0"])
    T.tr_action(e, 1, {"type": "tr_lancer", "des": 2}, 1)
    assert len(e["des_detail"]["1"]) == 2
    T.tr_action(e, 2, {"type": "tr_lancer"}, 1)
    assert len(e["des_detail"]["2"]) == 1
    T.tr_action(e, 3, {"type": "tr_lancer", "des": 9}, 1)
    assert e["phase"] != "des" or len(e["des_detail"]["3"]) == 1


def scenario_coupure_minijeu():
    """Un joueur coupe en plein mini-jeu est attendu 10 s ; revenu, il finit ; absent depuis plus longtemps, on avance."""
    def en_minijeu(n=3):
        e = T.tr_initialiser(["A", "B", "C"][:n], 0, tours=5, plateau="pub")
        T._lancer_minijeu(e, [], 100.0)
        assert e["phase"] == "minijeu"
        return e, e["echeance"]
    score = {"type": "tr_score", "score": 5}
    # Coupe a 110, les autres finissent a 112 : attente jusqu a 120, puis on avance sans lui.
    e, fin = en_minijeu()
    T.tr_joueur_parti(e, 2, 110.0)
    T.tr_action(e, 0, score, 111.0)
    assert e["echeance"] == fin
    T.tr_action(e, 1, score, 112.0)
    assert e["phase"] == "minijeu" and e["echeance"] == 120.0
    T.tr_expirer(e, 120.1)
    assert e["phase"] == "resultats" and "2" not in e["scores"]
    # Il revient a temps : il retrouve son delai, et son score compte.
    e, fin = en_minijeu()
    T.tr_action(e, 0, score, 109.0)
    T.tr_action(e, 1, score, 109.0)
    T.tr_joueur_parti(e, 2, 110.0)
    assert e["echeance"] == 120.0
    T.tr_joueur_revenu(e, 2, 115.0)
    assert e["echeance"] == fin
    T.tr_action(e, 2, score, 116.0)
    assert e["phase"] == "resultats" and e["scores"]["2"] == 5
    # Parti depuis plus de 10 s, ou parti avec son score deja donne : personne a attendre.
    e, fin = en_minijeu()
    T.tr_joueur_parti(e, 2, 101.0)
    T.tr_action(e, 0, score, 112.0)
    T.tr_action(e, 1, score, 112.0)
    assert e["phase"] == "resultats"
    e, fin = en_minijeu(2)
    T.tr_action(e, 1, score, 109.0)
    T.tr_joueur_parti(e, 1, 110.0)
    T.tr_action(e, 0, score, 110.5)
    assert e["phase"] == "resultats"
    # Jamais au-dela de la fin prevue du mini-jeu.
    e, fin = en_minijeu(2)
    T.tr_action(e, 0, score, fin - 2)
    T.tr_joueur_parti(e, 1, fin - 1)
    assert e["echeance"] == fin


def scenario_wifi_en_boucle():
    """Un joueur se coupe et revient toutes les 2 s sans lancer : les des partent quand meme."""
    e = T.tr_initialiser(["A", "B", "C"], 0, tours=5, plateau="pub")
    for tour in (1, 2):
        t = debut = e["echeance"] - T._D["des"]
        for j in (1, 2):
            T.tr_action(e, j, {"type": "tr_lancer"}, t)
        while e["phase"] == "des" and t < debut + 200:
            for change in (T.tr_joueur_parti, T.tr_joueur_revenu):
                change(e, 0, t)
                t += 2
                T.tr_expirer(e, t)
        assert e["phase"] != "des", "table figee"
        while e["phase"] != "des":
            T.tr_expirer(e, e["echeance"])
        assert e["graces"] == [], "le compte repart a chaque tour"


def scenario_messages_tordus():
    """Nombre de des ou plateau absurdes, et evenement de plateau quand tout le monde est parti."""
    for des in (2.0, 1.0, "2", None, float("inf"), [2]):
        e = T.tr_initialiser(["A", "B"], 0, tours=5, plateau="pub")
        T.tr_action(e, 0, {"type": "tr_lancer", "des": des}, 1)
        assert e["des"].get("0", 0) >= 1, des
    assert T.tr_initialiser(["A", "B"], 0, tours=5, plateau=["pub"])["plateau"] in T.TR_PLATEAUX
    e = T.tr_initialiser(["A", "B"], 0, tours=5, plateau="cave")
    e["partis"] = [True, True]
    vieux = T.TR_PLATEAUX["cave"]["evenements_plateau"]
    try:
        for quoi in vieux["liste"]:
            T.TR_PLATEAUX["cave"]["evenements_plateau"] = {"tous_les": 1, "liste": [quoi]}
            e["tour"] = 3
            T._evenement_plateau(e, random.Random(1))
    finally:
        T.TR_PLATEAUX["cave"]["evenements_plateau"] = vieux


def main():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    verifier_config()
    scenario()
    scenario_chemins()
    scenario_peage()
    scenario_objets()
    scenario_prix_et_rythme()
    scenario_duel()
    scenario_distribution()
    scenario_deux_des()
    scenario_wifi_en_boucle()
    scenario_messages_tordus()
    scenario_coupure_minijeu()
    scenario_boutique()
    scenario_retournements()
    scenario_variete()
    scenario_ensemble()
    vus = set()
    equipes = 0
    plateaux = set()
    for k in range(nb):
        v, etat = partie(random.Random(k).randint(T.TR_JOUEURS_MIN, T.TR_JOUEURS_MAX), k)
        vus |= v
        plateaux.add(etat["plateau"])
    assert vus == {m["id"] for m in T.TR_MINIJEUX}, vus
    assert plateaux == set(T.TR_PLATEAUX)
    print(f"La Tournée : {nb} parties au hasard OK, {len(T.TR_MINIJEUX)} mini-jeux.")


if __name__ == "__main__":
    main()
