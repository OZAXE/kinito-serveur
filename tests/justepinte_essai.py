"""
Essai du moteur du Juste Pinte, hors ligne : des centaines de parties jouees
au hasard (reponses valides et absurdes, absents, delais depasses), de 2 a 12
joueurs, avec toutes les categories. On verifie qu aucune ne plante ni ne se
fige, que les reponses ne fuient pas avant la revelation, et que les regles
tiennent (classement, points, gorgees, fin).
Usage : python tests/justepinte_essai.py [nombre de parties]
"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import justepinte as J
from justepinte_questions import QUESTIONS, JP_CATEGORIES, famille


def verifier_banque():
    vues = set()
    for q in QUESTIONS:
        assert len(q) == 6, q
        cat, texte, rep, unite, tol, info = q
        assert cat in JP_CATEGORIES, q
        assert texte not in vues, "question en double : " + texte
        vues.add(texte)
        assert isinstance(rep, (int, float)) and not isinstance(rep, bool), q
        assert isinstance(unite, str), q
        assert tol is None or tol >= 0, q
        assert "poitiers" not in texte.lower(), "pas de question sur Poitiers : " + texte
        if unite == "année":
            assert 1000 < rep < 2100 and isinstance(rep, int), q


def verifier(etat):
    pub = J.jp_etat_public(etat, 0)
    if etat["phase"] == "question":
        assert etat["echeance"] is not None
        assert "reponse" not in pub["question"], "la bonne reponse fuit"
        assert pub["resultat"] is None, "les reponses fuient"
        texte = repr(pub)
        assert "'reponses'" not in texte and "'tirage'" not in texte
    elif etat["phase"] == "revelation":
        assert etat["echeance"] is not None
        assert pub["question"]["reponse"] == etat["tirage"][etat["manche"]][2]
        assert pub["resultat"] is not None
    else:
        assert etat["phase"] == "fin" and etat["echeance"] is None and etat["final"]
        assert pub["question"] is None
    assert all(p >= 0 for p in etat["points"]) and all(g >= 0 for g in etat["gorgees"])


def verifier_revelation(etat, avant_points):
    res = etat["resultat"]
    q = etat["tirage"][etat["manche"]]
    lignes = res["lignes"]
    ecarts = [l["ecart"] for l in lignes]
    assert ecarts == sorted(ecarts), "classement par ecart"
    for l in lignes:
        assert abs(l["ecart"] - abs(l["valeur"] - q[2])) < 1e-6
        assert l["mille"] == (l["ecart"] <= J.tolerance(q) + 1e-9)
        if l["mille"]:
            assert l["boit"] == 0
        assert etat["points"][l["joueur"]] - avant_points[l["joueur"]] == l["points"]
    d = res["distribution"]
    premiers = [l["joueur"] for l in lignes if l["mille"] and l["rang"] == 1]
    assert (d is None) == (not premiers), "un seul distribue, s il est dans le mille"
    if d:
        assert d["joueur"] in premiers and d["pour"] is None
        assert [m["joueur"] for m in res["mille"] if m["distribue"]] == [d["joueur"]] == [res["mille"][0]["joueur"]]
    if lignes and lignes[0]["ecart"] < lignes[-1]["ecart"] and not lignes[-1]["mille"]:
        assert lignes[-1]["boit"] == J._G["dernier"], "le plus loin boit"
    if len({l["rang"] for l in lignes}) <= 1:
        assert all(l["boit"] == 0 for l in lignes), "tous ex aequo : personne ne boit"


def valeur_hasard(q):
    r = random.random()
    if r < 0.05:
        return random.choice(["abc", None, True, "1e999", float("nan"), "", [], {}, 10 ** 15])
    if r < 0.15:
        return q[2]
    if r < 0.25:
        return str(q[2] * random.uniform(0.8, 1.2)).replace(".", ",")
    return q[2] * random.uniform(0, 3) + random.choice([0, 1, -1, 10])


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    cats = random.choice([None, [], ["alcool"], ["fete", "culture"], ["inconnue"], list(JP_CATEGORIES)])
    manches = random.choice([None, 5, 10, 15, 7, "x"])
    etat = J.jp_initialiser([f"J{i}" for i in range(n)], t, manches=manches, categories=cats)
    assert etat["nb_manches"] in (5, 10, 15) or etat["nb_manches"] <= len(QUESTIONS)
    reveles = 0
    for _ in range(2000):
        verifier(etat)
        if etat["phase"] == "fin":
            break
        r = random.random()
        i = random.randrange(n)
        avant_phase = etat["phase"]
        avant_points = list(etat["points"])
        if r < 0.05:
            if etat["partis"][i]:
                J.jp_joueur_revenu(etat, i, t)
            elif sum(not p for p in etat["partis"]) > 1:
                J.jp_joueur_parti(etat, i, t)
        elif r < 0.06 and n < J.JP_JOUEURS_MAX:
            # Un retardataire s assoit, au niveau du dernier des presents.
            mini = min(etat["points"][j] for j in range(n) if not etat["partis"][j])
            J.jp_ajouter_joueur(etat, f"J{n}", t)
            n += 1
            assert etat["points"][-1] == mini and etat["phase"] == avant_phase
        elif r < 0.12:
            t = etat["echeance"] + 0.1
            J.jp_expirer(etat, t)
        elif etat["phase"] == "question":
            q = etat["tirage"][etat["manche"]]
            J.jp_action(etat, i, {"type": "jp_repondre", "valeur": valeur_hasard(q)}, t)
        else:
            d = etat["resultat"]["distribution"]
            libre = d is not None and d["pour"] is None
            total = sum(etat["gorgees"])
            pour = random.choice([None, [i] * 3, [0], [-1, 0, n], [random.randrange(n) for _ in range(3)]])
            ev = J.jp_action(etat, i, {"type": random.choice(["jp_suivant", "jp_repondre", "jp_rien", "jp_distribuer",
                                                              "jp_distribuer"]), "pour": pour}, t)
            if any(e["msg"]["type"] == "jp_distribution" for e in ev):
                assert libre and i == d["joueur"] and i not in pour
                assert sum(etat["gorgees"]) == total + 3
        t += random.uniform(0, 3)
        if avant_phase == "question" and etat["phase"] == "revelation":
            reveles += 1
            verifier_revelation(etat, avant_points)
    else:
        raise AssertionError("partie figee")
    assert reveles == etat["nb_manches"] == len(etat["historique"])
    assert len(set(h["question"] for h in etat["historique"])) == etat["nb_manches"]
    final = etat["final"]
    assert sorted(final["classement"]) == list(range(n))
    meilleur = max(etat["points"])
    assert final["gagnants"] == [j for j in range(n) if etat["points"][j] == meilleur]
    return etat


def soiree():
    """Deux parties de suite dans un salon : pas de question reposee."""
    e1 = J.jp_initialiser(["A", "B"], 0, manches=15)
    e2 = J.jp_initialiser(["A", "B"], 0, manches=15, deja=e1["deja"])
    q1 = {q[1] for q in e1["tirage"]}
    q2 = {q[1] for q in e2["tirage"]}
    assert not q1 & q2, "une question reposee le meme soir"


def limites():
    """Toutes categories : au plus 3 annees et 3 degres, meme en enchainant les parties."""
    deja = None
    for _ in range(40):
        e = J.jp_initialiser(["A", "B"], 0, manches=15, deja=deja)
        deja = e["deja"]
        familles = [famille(q) for q in e["tirage"]]
        assert len(familles) == 15
        assert familles.count("annee") <= 3 and familles.count("degre") <= 3, familles
    # Une seule categorie : la partie garde sa longueur, quitte a depasser.
    for cat in JP_CATEGORIES:
        assert J.jp_initialiser(["A", "B"], 0, manches=15, categories=[cat])["nb_manches"] == 15


def scenario():
    """Un cas a la main : 3 joueurs, reponses connues."""
    e = J.jp_initialiser(["A", "B", "C"], 0, manches=5)
    q = e["tirage"][0]
    q[2], q[3], q[4] = 100, "cl", None   # tolerance 5 %
    J.jp_action(e, 0, {"type": "jp_repondre", "valeur": 103}, 1)
    J.jp_action(e, 1, {"type": "jp_repondre", "valeur": "80"}, 1)
    assert e["phase"] == "question"
    pub = J.jp_etat_public(e, 1)
    assert pub["a_repondu"] == [True, True, False]
    J.jp_action(e, 2, {"type": "jp_repondre", "valeur": "250,5"}, 2)
    assert e["phase"] == "revelation"
    l = {x["joueur"]: x for x in e["resultat"]["lignes"]}
    assert l[0]["mille"] and l[0]["points"] == 4 and l[0]["boit"] == 0
    assert l[1]["points"] == 2 and l[1]["boit"] == 0
    assert l[2]["points"] == 1 and l[2]["boit"] == 2
    assert e["gorgees"] == [0, 0, 2]
    for j in range(3):
        J.jp_action(e, j, {"type": "jp_suivant"}, 3)
    assert e["phase"] == "question" and e["manche"] == 1
    # Personne ne repond : chacun boit, personne ne marque.
    J.jp_expirer(e, e["echeance"] + 1)
    assert e["phase"] == "revelation" and e["gorgees"] == [2, 2, 4]


def distribution():
    """Le plus proche dans le mille distribue seul ; a egalite, le plus rapide."""
    e = J.jp_initialiser(["A", "B", "C", "D"], 0, manches=5)
    q = e["tirage"][0]
    q[2], q[3], q[4] = 100, "cl", None
    J.jp_action(e, 2, {"type": "jp_repondre", "valeur": 100}, 1)
    J.jp_action(e, 1, {"type": "jp_repondre", "valeur": 100}, 2)
    J.jp_action(e, 2, {"type": "jp_repondre", "valeur": 100}, 3)     # la meme : il garde son rang
    J.jp_action(e, 0, {"type": "jp_repondre", "valeur": 103}, 4)
    J.jp_action(e, 3, {"type": "jp_repondre", "valeur": 300}, 5)
    d = e["resultat"]["distribution"]
    assert d["joueur"] == 2 and d["egalite"] and [m["distribue"] for m in e["resultat"]["mille"]] == [3, 0, 0]
    assert J.jp_action(e, 1, {"type": "jp_distribuer", "pour": [0, 0, 0]}, 6) == []
    assert J.jp_action(e, 2, {"type": "jp_distribuer", "pour": [2, 0, 0]}, 6)[0]["msg"]["type"] == "erreur"
    J.jp_action(e, 2, {"type": "jp_distribuer", "pour": [3, 0, 3]}, 6)
    assert e["gorgees"] == [1, 0, 0, 4] and d["pour"] == [0, 3, 3]
    assert J.jp_action(e, 2, {"type": "jp_distribuer", "pour": [0, 0, 0]}, 7) == [], "une seule fois"


def retardataire():
    """D arrive pendant une question, E pendant la revelation."""
    e = J.jp_initialiser(["A", "B", "C"], 0, manches=5)
    e["points"] = [6, 2, 0]
    J.jp_joueur_parti(e, 2, 0)          # C est parti : ses 0 point ne comptent pas
    e["echeance"] = 5
    J.jp_ajouter_joueur(e, "D", 1)
    assert e["points"] == [6, 2, 0, 2] and e["echeance"] == 1 + J._D["arrivee"]
    for i in (0, 1):
        J.jp_action(e, i, {"type": "jp_repondre", "valeur": 1}, 2)
    assert e["phase"] == "question", "on attend aussi la reponse de D"
    J.jp_action(e, 3, {"type": "jp_repondre", "valeur": 2}, 2)
    assert e["phase"] == "revelation"
    J.jp_ajouter_joueur(e, "E", 3)
    assert J.jp_etat_public(e, 3)["joueurs"] == ["A", "B", "C", "D", "E"]
    for i in (0, 1, 3):
        J.jp_action(e, i, {"type": "jp_suivant"}, 3)
    assert e["phase"] == "question" and e["manche"] == 1, "E ne retient pas la table"


if __name__ == "__main__":
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    verifier_banque()
    scenario()
    retardataire()
    soiree()
    limites()
    distribution()
    for k in range(nb):
        partie(random.Random(k).randint(J.JP_JOUEURS_MIN, J.JP_JOUEURS_MAX), k)
    print(f"Juste Pinte : {len(QUESTIONS)} questions, {nb} parties OK")
