"""
Le Petit Bac du comptoir hors ligne : categories et lettres, comparaison des
reponses, deroulement, points et gorgees, non-fuite, objet, puis des parties au
hasard (absences, retardataires, arret de la Grande Soiree) qui doivent finir.

Usage : python tests/petitbac_essai.py [nombre de parties]
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import petitbac as P
import suivi
from petitbac_categories import PB_CATEGORIES, PB_LETTRES, PB_MOTS_BOTS, PB_RARES, PB_THEMES
from petitbac_mots import initiales, memes, regrouper

N = P.NB_CATEGORIES


def fixer(etat, lettre="M", genres=(None,) * 5):
    """Une manche connue : la lettre, et cinq categories sans surprise."""
    etat["tirage"][etat["manche"]] = {"lettre": lettre, "categories": [
        {"theme": "bar", "nom_theme": "Au comptoir", "texte": f"Categorie {k}", "genre": g} for k, g in enumerate(genres)]}


def agir(etat, i, genre, t=10, **m):
    if genre in ("pb_ecrire", "pb_bac"):
        m.setdefault("manche", etat["manche"] + 1)
    return P.pb_action(etat, i, {"type": genre, **m}, t)


def manche(feuilles, noms=None, **options):
    """Une partie amenee jusqu au controle avec ces feuilles."""
    etat = P.pb_initialiser(noms or [f"J{i}" for i in range(len(feuilles))], 0, **options)
    fixer(etat)
    P.pb_expirer(etat, etat["echeance"])
    for i, f in enumerate(feuilles):
        agir(etat, i, "pb_ecrire", reponses=(f + [""] * N)[:N])
    P.pb_expirer(etat, etat["echeance"])
    return etat


def tous_suivants(etat, t=20):
    phase = etat["phase"]
    for i in range(etat["nb_joueurs"]):
        if etat["phase"] == phase and not etat["partis"][i]:
            agir(etat, i, "pb_suivant", t, phase=phase)


def groupe(etat, texte):
    return next(g for g in etat["groupes"] if g["texte"] == texte)


def essai_categories():
    textes = [c[1] for c in PB_CATEGORIES]
    assert len(textes) >= 150 and len(set(textes)) == len(textes)
    toutes = set(PB_LETTRES + PB_RARES)
    assert not toutes & set("KQUWXYZ"), "aucune lettre impossible"
    for theme, texte, sans, genre in PB_CATEGORIES:
        assert theme in PB_THEMES and set(sans) <= toutes and genre in (None, "nom", "prenom"), texte
        assert len(texte) <= 60, texte
    for lettre in toutes:
        assert all(initiales(m) == {lettre} for m in PB_MOTS_BOTS[lettre]), lettre
        for theme in PB_THEMES:
            assert any(c[0] == theme and lettre not in c[2] for c in PB_CATEGORIES), (lettre, theme)
    sans = {c[1]: c[2] for c in PB_CATEGORIES}
    deja, lettres = [], []
    for _ in range(300):
        e = P.pb_initialiser(["A", "B", "C"], 0, manches=8, deja=deja, lettres=lettres)
        tirees = [t["lettre"] for t in e["tirage"]]
        assert len(set(tirees)) == 8 and sum(x in PB_RARES for x in tirees) <= 1
        posees = [c["texte"] for t in e["tirage"] for c in t["categories"]]
        for t in e["tirage"]:
            themes = [c["theme"] for c in t["categories"]]
            assert len(set(themes)) == N and "classique" in themes and {"bar", "soiree"} & set(themes)
            assert not any(t["lettre"] in sans[c["texte"]] for c in t["categories"]), "categorie infaisable"
        assert len(set(posees)) >= 38, "les categories ne reviennent pas"
        deja, lettres = e["deja"], e["lettres"]
    print(f"categories : {len(textes)}, lettres : {len(toutes)}")


def essai_mots():
    for a, b in (("Le mojito", "Mojitos"), ("Mojto", "mojito"), ("Élephant", "elephan"), ("Tequila", "Tekila"),
                 ("vodca", "Vodka"), ("Rhum", "Rum"), ("l'œuf", "Oeuf"), ("Camenbert", "camembert"), ("Moijto", "mojito"),
                 ("Chausette", "Chaussettes"), ("Boulanger", "boulangère"), ("Jus de tomate", "jus tomates")):
        assert memes(a, b) and memes(b, a), (a, b)
    for a, b in (("Iran", "Irak"), ("Poire", "Poivre"), ("Canard", "Canari"), ("Niger", "Nigeria"), ("Rocky 2", "Rocky 3"),
                 ("Bar", "Bac"), ("Slovénie", "Slovaquie"), ("Mojito", "Moscow mule"), ("Mule", "Moule")):
        assert not memes(a, b) and not memes(b, a), (a, b)
    assert memes("Mathieu", "Matthieu", "prenom") and not memes("Marie", "Maria", "prenom")
    assert initiales("Le mojito") == {"M"} and initiales("L'éléphant") == {"E"} and initiales("Œuf") == {"O"}
    assert initiales("La Rochelle", "nom") == {"L", "R"} and initiales("Mon ex") == {"M", "E"}
    assert initiales("!!") == set() and initiales("La") == {"L"}
    g = regrouper([(0, "mojito"), (1, "Margarita"), (2, "Le mojito"), (3, "mojito")])
    assert g == [{"texte": "mojito", "joueurs": [0, 2, 3]}, {"texte": "Margarita", "joueurs": [1]}], g


def essai_points():
    e = manche([["Mojito", "Moule", "Maman", "Merguez", "Mouton"],
                ["mojitos", "Bière", "Mamie", "", ""],
                ["Margarita", "", "", "m", ""]])
    assert e["phase"] == "controle"
    assert [(r["texte"], r["raison"]) for r in e["rejets"]] == [("Bière", "lettre"), ("m", "court")]
    assert groupe(e, "Mojito")["joueurs"] == [0, 1]
    # Rien de conteste : directement aux points.
    tous_suivants(e)
    assert e["phase"] == "resultat" and e["resultat"]["gains"] == [9, 3, 2], e["resultat"]
    assert e["resultat"]["derniers"] == [2] and e["gorgees"] == [0, 0, 1] and e["uniques"] == [4, 1, 1]
    tous_suivants(e)
    assert e["phase"] == "lettre" and e["manche"] == 1 and e["reponses"] == {}

    # Contester : ni la sienne, ni plus de deux, et on peut se raviser.
    e = manche([["Mojito", "Moule", "Maman"], ["Margarita", "Mule"], ["Martini", "Mygale", "Mamie"], ["Mojito"]])
    m = groupe(e, "Mojito")
    assert agir(e, 0, "pb_contester", groupe=m["id"])[0]["msg"]["type"] == "erreur"
    for texte in ("Margarita", "Mule"):
        agir(e, 0, "pb_contester", groupe=groupe(e, texte)["id"])
    assert agir(e, 0, "pb_contester", groupe=groupe(e, "Martini")["id"])[0]["msg"]["type"] == "erreur"
    agir(e, 0, "pb_contester", groupe=groupe(e, "Mule")["id"], oui=False)
    agir(e, 1, "pb_contester", groupe=m["id"])
    tous_suivants(e)
    assert e["phase"] == "vote" and P.pb_etat_public(e, 20)["a_vote"] == [True, True, False, False]
    assert agir(e, 0, "pb_voter", groupe=m["id"], valable=True)[0]["msg"]["type"] == "erreur", "pas sur sa propre reponse"
    assert agir(e, 1, "pb_voter", groupe=groupe(e, "Mule")["id"], valable=True)[0]["msg"]["type"] == "erreur"
    agir(e, 1, "pb_voter", groupe=m["id"], valable=False)
    agir(e, 2, "pb_voter", groupe=m["id"], valable=False)
    agir(e, 2, "pb_voter", groupe=groupe(e, "Margarita")["id"], valable=True)
    agir(e, 3, "pb_voter", groupe=groupe(e, "Margarita")["id"], valable=True)
    assert e["phase"] == "resultat", "tout le monde a vote"
    assert not m["valable"] and groupe(e, "Margarita")["valable"]
    # J0 : reponse refusee et fausse alerte. J3 : reponse refusee, et derniere feuille.
    assert e["resultat"]["gains"] == [4, 4, 6, 0] and e["resultat"]["boit"] == [2, 0, 0, 2], e["resultat"]

    # Egalite des votes : la reponse reste. Une contestation sans vote : refusee.
    for votes, garde in ((((2, True),), True), ((), False)):
        e = manche([["Mojito"], ["Margarita"], ["Martini"]])
        agir(e, 1, "pb_contester", groupe=0)
        tous_suivants(e)
        for i, v in votes:
            agir(e, i, "pb_voter", groupe=0, valable=v)
        if not votes:
            P.pb_expirer(e, e["echeance"])
        assert e["phase"] == "resultat" and e["groupes"][0]["valable"] is garde

    # Personne n a rien ecrit : pas de controle, personne ne boit.
    e = manche([[], [], []])
    assert e["phase"] == "resultat" and e["resultat"]["boit"] == [0, 0, 0]


def essai_bac():
    e = P.pb_initialiser(["A", "B", "C"], 0)
    fixer(e)
    assert agir(e, 0, "pb_ecrire", reponses=["Mule"] * N) == [] and not e["reponses"], "rien avant la lettre"
    P.pb_expirer(e, e["echeance"])
    pleine = ["Mojito", "Moule", "Maman", "Merguez", "Mouton"]
    r = agir(e, 0, "pb_bac", reponses=pleine[:4] + [""])
    assert r[-1]["msg"]["type"] == "erreur" and e["bac"] is None
    r = agir(e, 0, "pb_bac", reponses=pleine[:4] + ["Vache"])
    assert "Vache" in r[-1]["msg"]["message"] and e["bac"] is None
    assert agir(e, 0, "pb_bac", manche=7, reponses=pleine)[0]["msg"]["type"] == "erreur", "feuille d une autre manche"
    agir(e, 0, "pb_bac", reponses=pleine)
    assert e["bac"] == 0 and e["echeance"] == 10 + P._D["bac"] + P._D["reseau"]
    assert P.pb_etat_public(e, 10)["delai"] == P._D["bac"]
    agir(e, 0, "pb_ecrire", reponses=["Triche"] * N)
    assert e["reponses"]["0"] == pleine, "feuille rendue"
    agir(e, 1, "pb_ecrire", reponses=["Mule"])
    assert "1" not in e["reponses"], "liste incomplete ignoree"
    agir(e, 1, "pb_bac", reponses=["Mygale", "Manchot", "Melon", "Moto", "Mur"])
    assert e["phase"] == "ecriture"
    P.pb_joueur_parti(e, 2, 11)
    assert e["echeance"] <= 11 + P._D["absent"], "plus personne n est attendu"
    P.pb_expirer(e, e["echeance"])
    tous_suivants(e)
    # Bac sans faute : il distribue, pas a lui-meme ni a un absent.
    d = e["resultat"]["distribution"]
    assert d == {"joueur": 0, "nb": 2, "pour": None} and e["resultat"]["cartons"] == [0, 1]
    assert agir(e, 0, "pb_distribuer", pour=[2, 1])[0]["msg"]["type"] == "erreur"
    agir(e, 0, "pb_distribuer", pour=[1, 1])
    assert e["gorgees"][1] == 2 and agir(e, 0, "pb_distribuer", pour=[1, 1]) == []

    # Une reponse refusee dans la feuille : rien a distribuer.
    e = P.pb_initialiser(["A", "B", "C"], 0)
    fixer(e)
    P.pb_expirer(e, e["echeance"])
    for i in range(3):
        agir(e, i, "pb_bac", reponses=[f"M{c * 3}{i}x" for c in "abcde"])
    assert e["phase"] == "controle", "tout le monde a fini"
    agir(e, 1, "pb_contester", groupe=next(g["id"] for g in e["groupes"] if g["joueurs"] == [0]))
    tous_suivants(e)
    agir(e, 2, "pb_voter", groupe=e["groupes"][0]["id"], valable=False)
    assert e["phase"] == "resultat" and e["resultat"]["distribution"] is None


def essai_secrets():
    e = P.pb_initialiser(["A", "B", "C"], 0, manches=4)
    fixer(e, "M")
    a_venir = [c["texte"] for t in e["tirage"][1:] for c in t["categories"]]
    pub = P.pb_etat_public(e, 0)
    assert pub["lettre"] is None and len(pub["categories"]) == N
    P.pb_expirer(e, e["echeance"])
    agir(e, 0, "pb_ecrire", reponses=["Mzecret"] + [""] * 4)
    P.pb_objet(e, 0)
    texte = json.dumps(P.pb_etat_public(e, 10))
    assert "Mzecret" not in texte and not any(c in texte for c in a_venir)
    assert json.loads(texte)["secours"] == {} and json.loads(texte)["remplis"] == [1, 0, 0] and json.loads(texte)["groupes"] is None
    assert P.pb_prive(e, 0)["reponses"][0] == "Mzecret" and P.pb_prive(e, 0)["secours"]
    assert "Mzecret" not in json.dumps(P.pb_prive(e, 1))
    agir(e, 1, "pb_ecrire", reponses=["Mule"] + [""] * 4)
    P.pb_expirer(e, e["echeance"])
    agir(e, 1, "pb_contester", groupe=groupe(e, "Mzecret")["id"])
    tous_suivants(e)
    pub = P.pb_etat_public(e, 20)
    assert pub["phase"] == "vote" and not any("contre" in g or "valable" in g for g in pub["groupes"]) and "votes" not in pub
    assert P.pb_prive(e, 1)["votes"] == {str(groupe(e, "Mzecret")["id"]): False} and P.pb_prive(e, 2)["votes"] == {}
    # Un texte recu reste une ligne bornee.
    e = manche([["M" + "a" * 500, "  Mi\nroir\u0000  ", 12, None, ["M"]]] + [[]] * 2)
    assert len(e["reponses"]["0"][0]) == P.PB_CONFIG["longueur_max"] and e["reponses"]["0"][1:] == ["Mi roir", "", "", ""]


def essai_objet():
    e = P.pb_initialiser(["A", "B", "C"], 0)
    e["suivi"] = suivi.creer(3)
    assert P.pb_objet(e, 0)[0]["msg"]["type"] == "erreur", "pas avant la lettre"
    P.pb_expirer(e, e["echeance"])
    ev = P.pb_objet(e, 0)
    lettre, manche_ = e["secours"]["0"], e["tirage"][0]
    assert [x["a"] for x in ev] == [0] and lettre != manche_["lettre"]
    sans = {c[1]: c[2] for c in PB_CATEGORIES}
    assert not any(lettre in sans[c["texte"]] for c in manche_["categories"])
    assert P.pb_objet(e, 0)[0]["msg"]["type"] == "erreur", "une seule par feuille"
    assert agir(e, 0, "pb_objet") == [], "impossible sans passer par l objet"
    mots = PB_MOTS_BOTS[lettre][:2] + PB_MOTS_BOTS[manche_["lettre"]][:3]
    agir(e, 0, "pb_ecrire", reponses=mots)
    agir(e, 1, "pb_ecrire", reponses=mots)
    P.pb_expirer(e, e["echeance"])
    assert P.pb_etat_public(e, 90)["secours"] == {"0": lettre}
    assert [r["joueur"] for r in e["rejets"]] == [1, 1], "la deuxieme lettre ne vaut que pour lui"


def essai_arret_et_retard():
    e = P.pb_initialiser(["A", "B", "C"], 0, manches=6)
    e["suivi"] = suivi.creer(3)
    P.pb_arreter(e)
    assert e["phase"] == "lettre" and e["nb_manches"] == 1, "la premiere lettre se joue"
    P.pb_expirer(e, e["echeance"])
    mot = PB_MOTS_BOTS[e["tirage"][0]["lettre"]][0]
    agir(e, 0, "pb_ecrire", reponses=[mot] + [""] * 4)
    P.pb_ajouter_joueur(e, "D", 60)
    assert e["echeance"] >= 60 + P._D["arrivee"]
    agir(e, 3, "pb_ecrire", reponses=[mot] + [""] * 4)
    P.pb_expirer(e, e["echeance"])
    P.pb_ajouter_joueur(e, "E", 90)
    for i in range(4):
        agir(e, i, "pb_suivant", 91)
    assert e["phase"] == "resultat", "on n attend pas le retardataire"
    P.pb_ajouter_joueur(e, "F", 92)
    P.pb_expirer(e, e["echeance"])
    assert e["phase"] == "fin" and e["final"]["gagnants"] == [0, 3] and len(e["gorgees"]) == 6

    e = P.pb_initialiser(["A", "B", "C"], 0, manches=6)
    P.pb_expirer(e, 10), P.pb_expirer(e, 100), P.pb_expirer(e, 200)
    assert e["phase"] == "lettre" and e["manche"] == 1
    P.pb_arreter(e)
    assert e["phase"] == "fin", "entre deux lettres : tout de suite"
    e = P.pb_initialiser(["A", "B", "C"], 0)
    P.pb_arreter(e, forcer=True)
    assert e["phase"] == "fin" and P.pb_etat_public(e, 0)["lettre"] is None
    P.pb_arreter(e, forcer=True)
    assert e["gorgees"] == [0, 0, 0]


def partie_au_hasard():
    n = random.randint(3, 12)
    e = P.pb_initialiser([f"J{i}" for i in range(n)], 0, manches=random.choice([4, 6, 8, 10, None, "x", True]))
    if random.random() < 0.5:
        e["suivi"] = suivi.creer(n)
    t = 0.0
    for _ in range(6000):
        if e["phase"] == "fin":
            break
        json.dumps(e)
        pub = P.pb_etat_public(e, t)
        json.dumps(pub)
        n = e["nb_joueurs"]
        assert all(len(e[k]) == n for k in ("noms", "partis", "finis", "suivants", "points", "gorgees", "uniques"))
        if e["phase"] in ("lettre", "ecriture"):
            assert pub["groupes"] is None and pub["rejets"] is None and pub["secours"] == {}
        assert e["echeance"] is not None and e["echeance"] - t <= 100
        t += random.random() * 3
        r = random.random()
        i = random.randrange(n)
        if t >= e["echeance"]:
            P.pb_expirer(e, t)
        elif r < 0.02:
            (P.pb_joueur_revenu if e["partis"][i] else P.pb_joueur_parti)(e, i, t)
        elif r < 0.023 and n < 12:
            P.pb_ajouter_joueur(e, f"J{n}", t)
        elif r < 0.0235:
            P.pb_arreter(e)
        elif r < 0.03:
            P.pb_objet(e, i)
        elif not e["partis"][i]:
            mots = PB_MOTS_BOTS[e["tirage"][e["manche"]]["lettre"]] + ["", "Zut", "x"]
            P.pb_action(e, i, {
                "type": random.choice(list(P.PB_ACTIONS) + ["pb_suivant"] * 3 + ["pb_rien"]),
                "manche": e["manche"] + 1, "reponses": random.choice([[random.choice(mots) for _ in range(N)], None, [1]]),
                "groupe": random.choice([0, 1, 2, 5, -1, None, "a", True]), "valable": random.choice([True, False, None]),
                "oui": random.choice([True, True, False]), "pour": [random.randrange(n) for _ in range(2)]}, t)
    assert e["phase"] == "fin", "la partie finit"
    assert t < 60 * 30
    f = e["final"]
    assert sorted(f["classement"]) == list(range(e["nb_joueurs"])) and f["gagnants"]
    return t


if __name__ == "__main__":
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    for essai in (essai_categories, essai_mots, essai_points, essai_bac, essai_secrets, essai_objet, essai_arret_et_retard):
        essai()
        print("ok ", essai.__name__)
    for graine in range(nb):
        random.seed(graine)
        try:
            partie_au_hasard()
        except Exception:
            print("graine", graine)
            raise
    print(f"{nb} parties au hasard finies. TOUT EST BON")
