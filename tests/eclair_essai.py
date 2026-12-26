"""
Essai du moteur des Epreuves eclair, hors ligne : des centaines de parties jouees
au hasard (de 2 a 8 joueurs, departs, retours, retardataires, delais depasses,
messages absurdes). On verifie qu aucune ne plante ni ne se fige, que les scores
restent secrets jusqu aux resultats, et que les regles tiennent.
Usage : python tests/eclair_essai.py [nombre de parties]
"""
import copy
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import eclair as E
import suivi
from jeux.eclair import ec_rangs


def verifier(etat, t):
    n = etat["nb_joueurs"]
    for cle in ("noms", "partis", "points", "points_manche", "victoires", "gorgees", "remontees", "suivants"):
        assert len(etat[cle]) == n, cle
    pub = E.ec_etat_public(etat, t)
    json.dumps(pub)
    assert len(set(etat["joues"])) == len(etat["joues"]) == etat["epreuve"] <= etat["nb_epreuves"]
    assert all(E._minijeu(m).get("format") is None or m in E.EC_CONFIG["ensemble"]["jeux"] for m in etat["joues"])
    if etat["phase"] == "epreuve":
        mj = pub["minijeu"]
        assert mj["finale"] == (etat["epreuve"] == etat["nb_epreuves"])
        if mj["equipes"]:
            assert not mj["finale"] and len({len(q) for q in mj["equipes"]}) == 1, "equipes inegales"
        # Secret : on sait qui a joue, jamais ce qu il a fait.
        assert pub["resultat"] is None and "scores" not in pub
        assert pub["a_joue"] == [str(i) in etat["scores"] for i in range(n)]
        for i in range(n):
            assert (E.ec_score(etat, i) is not None) == (str(i) in etat["scores"])
    else:
        assert pub["minijeu"] is None
    if etat["phase"] == "fin":
        assert etat["echeance"] is None and sorted(etat["final"]["classement"]) == list(range(n))
        rangs = ec_rangs(etat)
        cles = [rangs[j]["cle"] for j in etat["final"]["classement"]]
        assert cles == sorted(cles), "le podium et le classement de la Grande Soiree different"
    else:
        assert etat["echeance"] is not None


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    etat = E.ec_initialiser([f"J{i}" for i in range(n)], t, epreuves=random.choice([None, 5, 10, 15, 7, "x", True]),
                            recents=random.choice([None, ["fut", 3, None], []]))
    assert etat["nb_epreuves"] in (5, 10, 15)
    for _ in range(4000):
        verifier(etat, t)
        if etat["phase"] == "fin":
            return etat
        n = etat["nb_joueurs"]
        i, r = random.randrange(n), random.random()
        if r < 0.05:
            if etat["partis"][i]:
                E.ec_joueur_revenu(etat, i, t)
            elif len(E._presents(etat)) > 1:
                E.ec_joueur_parti(etat, i, t)
        elif r < 0.06 and n < E.EC_JOUEURS_MAX and etat["phase"] == "resultats":
            avant = [etat["points"][j] for j in E._presents(etat)]
            E.ec_ajouter_joueur(etat, f"J{n}", t)
            assert etat["points"][-1] == min(avant or etat["points"][:-1])
        elif r < 0.09:
            E.ec_objet(etat, i)
        elif r < 0.12:
            t = etat["echeance"] + 0.1
            E.ec_expirer(etat, t)
        else:
            graine_mj = etat["minijeu"]["graine"] if etat["minijeu"] else None
            E.ec_action(etat, i, {
                "type": random.choice(["ec_score", "ec_score", "ec_suivant", "ec_suivant", "ec_rien", None]),
                "score": random.choice([0, 3, 12.5, 40, 250, -4, None, "9", True, float("nan"), float("inf"), 1e9]),
                "gorgees": random.choice([None, 0, 1, 99, -3, "2", True]),
                "graine": random.choice([graine_mj] * 6 + [None, 1, "a"])}, t)
            t += random.uniform(0, 3)
            if etat["echeance"] is not None and t > etat["echeance"]:
                E.ec_expirer(etat, t)
    raise AssertionError("partie figee")


def prete(n, epreuves=5, **options):
    """Une partie dont la premiere epreuve est lancee."""
    e = E.ec_initialiser([f"J{i}" for i in range(n)], 0, epreuves=epreuves, **options)
    for i in range(n):
        E.ec_action(e, i, {"type": "ec_suivant"}, 0)
    return e


def imposer(e, ident, equipes=None):
    """Change l epreuve en cours, pour un essai precis."""
    m = E._minijeu(ident)
    e["minijeu"].update(id=ident, nom=m["nom"], sens=m["sens"], duree=m["duree"], format=m.get("format"),
                        gorgees_max=m.get("gorgees_max", 0), equipes=equipes)
    e["joues"][-1] = ident


def jouer(e, scores, t=1):
    for i, s in enumerate(scores):
        if s is not None:
            E.ec_action(e, i, {"type": "ec_score", "score": s}, t)
    if e["phase"] == "epreuve":
        E.ec_expirer(e, e["echeance"])


def continuer(e, t=1):
    for i in E._presents(e):
        E.ec_action(e, i, {"type": "ec_suivant"}, t)


def scenario_points():
    grand = next(m["id"] for m in E._SEULS if m["sens"] == "grand" and m["max"] >= 40)
    petit = next(m["id"] for m in E._SEULS if m["sens"] == "petit")
    # Le plus grand gagne ; a egalite, les memes points ; sans score, zero, et dernier.
    e = prete(5)
    imposer(e, grand)
    jouer(e, [30, 40, 30, 10, None])
    lignes = {l["joueur"]: l for l in e["resultat"]["lignes"]}
    assert e["points"] == [8, 10, 8, 5, 0], e["points"]
    assert [lignes[j]["rang"] for j in range(5)] == [2, 1, 2, 4, 5]
    assert [lignes[j]["boit"] for j in range(5)] == [0, 0, 0, 0, e["doses"]["dernier"]]
    assert e["victoires"] == [0, 1, 0, 0, 0]
    # Le plus petit gagne quand c est la regle du mini-jeu.
    continuer(e)
    assert e["phase"] == "epreuve" and e["epreuve"] == 2
    imposer(e, petit)
    jouer(e, [3, 9, 5, 1, 7])
    assert [l["joueur"] for l in e["resultat"]["lignes"]] == [3, 0, 2, 4, 1]
    # Tout le monde a egalite : personne ne boit.
    continuer(e)
    imposer(e, grand)
    jouer(e, [20] * 5)
    assert all(l["points"] == 10 and l["boit"] == 0 for l in e["resultat"]["lignes"])
    # La derniere epreuve compte double, et ferme la manche.
    continuer(e)
    jouer(e, [None] * 5)
    assert e["resultat"]["gagnants"] == [] and e["resultat"]["manche"] is None
    continuer(e)
    avant = list(e["points"])
    assert e["minijeu"]["finale"]
    imposer(e, grand)
    jouer(e, [1, 2, 3, 4, 5])
    assert [a - b for a, b in zip(e["points"], avant)] == [8, 10, 12, 16, 20]
    assert e["resultat"]["manche"]["numero"] == 1
    continuer(e)
    assert e["phase"] == "fin" and e["points"][e["final"]["gagnants"][0]] == max(e["points"])


def scenario_equipes():
    # Deux contre deux : chaque equipe recoit la moyenne des places qu elle occupe.
    e = prete(4)
    imposer(e, "tir_corde", [[0, 2], [1, 3]])
    jouer(e, [30, 10, 20, 12])
    assert e["points"] == [9, 6, 9, 6] and e["victoires"] == [1, 0, 1, 0], (e["points"], e["victoires"])
    # Jamais d equipe a un nombre impair, au plus une par manche, jamais en finale.
    vus = 0
    for graine in range(120):
        random.seed(graine)
        n = 3 + graine % 6
        e = E.ec_initialiser([f"J{i}" for i in range(n)], 0)
        continuer(e)
        par_manche = [0, 0, 0]
        while e["phase"] != "fin":
            if e["phase"] == "epreuve":
                if e["minijeu"]["equipes"]:
                    assert n % 2 == 0 and not e["minijeu"]["finale"]
                    par_manche[(e["epreuve"] - 1) // 5] += 1
                jouer(e, [random.randrange(1, 40) for _ in range(n)])
            else:
                continuer(e)
        assert max(par_manche) <= 1
        vus += sum(par_manche)
    assert vus > 20, "les mini-jeux en equipes ne sortent jamais"
    # D une partie a l autre, on ne ressert pas les mini-jeux qu on vient de voir.
    suite = E.ec_initialiser(["A", "B", "C"], 0, epreuves=5, recents=e["recents"])
    anciens = set(suite["recents"])
    continuer(suite)
    while suite["phase"] != "fin":
        if suite["phase"] == "epreuve":
            jouer(suite, [1, 2, 3])
        else:
            continuer(suite)
    assert not anciens & set(suite["joues"])


def scenario_retour_a_neuf():
    """Un joueur s en va, un autre prend sa place, puis le premier revient : neuf a jouer, huit places payees."""
    grand = next(m["id"] for m in E._SEULS if m["sens"] == "grand" and m["max"] >= 40)
    e = prete(8)
    E.ec_ajouter_joueur(e, "Neuf", 1)
    imposer(e, grand)
    jouer(e, list(range(10, 19)))
    assert e["phase"] == "resultats" and e["points"] == [1, 1, 2, 3, 4, 5, 6, 8, 10], e["points"]


def scenario_objet():
    grand = next(m["id"] for m in E._SEULS if m["sens"] == "grand" and m["max"] >= 40)
    e = prete(3)
    assert E.ec_objet(e, 0)[0]["msg"]["type"] == "erreur", "pas pendant une epreuve"
    imposer(e, grand)
    jouer(e, [1, 2, 3])
    assert E.ec_objet(e, 0) == [{"a": None, "msg": {"type": "ec_double", "joueur": 0}}]
    assert E.ec_objet(e, 0)[0]["msg"]["type"] == "erreur", "une fois par epreuve"
    continuer(e)
    imposer(e, grand)
    jouer(e, [30, 20, 10])
    assert e["points"] == [6 + 20, 8 + 8, 10 + 6] and e["doubles"] == [] and e["remontees"] == [1, 0, 0]
    for _ in range(2):
        continuer(e)
        jouer(e, [1, 2, 3])
    assert "finale" in E.ec_objet(e, 0)[0]["msg"]["message"], "la finale compte deja double"
    e = prete(3)
    jouer(e, [1, 2, 3])
    e["suivi"] = suivi.creer(3)
    e["suivi"]["arret"] = True
    assert "plus d'épreuve" in E.ec_objet(e, 0)[0]["msg"]["message"], "la soiree arrete le jeu : rien a doubler"
    continuer(e)
    assert e["phase"] == "fin" and e["epreuve"] == 1
    # Exploit : trois fois de dernier a premier a peu de joueurs, deux fois a partir de cinq.
    for n, seuil in ((3, 3), (4, 3), (5, 2), (8, 2)):
        x = prete(n)
        x["remontees"][0] = seuil - 1
        assert ec_rangs(x)[0]["exploit"] is None
        x["remontees"][0] = seuil
        assert str(seuil) in ec_rangs(x)[0]["exploit"]


def scenario_absences():
    grand = next(m["id"] for m in E._SEULS if m["sens"] == "grand" and m["max"] >= 40)
    e = prete(3)
    imposer(e, grand)
    # Un score d une epreuve passee, ou envoye deux fois, ne compte pas.
    assert E.ec_action(e, 0, {"type": "ec_score", "score": 9, "graine": e["minijeu"]["graine"] + 1}, 1) == []
    E.ec_action(e, 0, {"type": "ec_score", "score": 9, "graine": e["minijeu"]["graine"]}, 1)
    E.ec_action(e, 0, {"type": "ec_score", "score": 39}, 1)
    assert e["scores"] == {"0": 9}
    # Le wifi du joueur 2 saute : on l attend un peu, et il peut encore finir.
    E.ec_action(e, 1, {"type": "ec_score", "score": 12}, 5)
    E.ec_joueur_parti(e, 2, 6)
    assert e["phase"] == "epreuve" and e["echeance"] > 6
    E.ec_joueur_revenu(e, 2, 8)
    assert e["echeance"] == e["fin_minijeu"]
    E.ec_action(e, 2, {"type": "ec_score", "score": 20}, 9)
    assert e["phase"] == "resultats" and e["points"] == [6, 8, 10]
    # Parti pour de bon : la partie continue sans l attendre, et il garde ses points.
    E.ec_joueur_parti(e, 2, 10)
    continuer(e, 10)
    imposer(e, grand)
    jouer(e, [5, 4], 60)
    assert e["phase"] == "resultats" and e["points"] == [16, 16, 10]
    # Un retardataire part des points du dernier des presents.
    E.ec_ajouter_joueur(e, "Tard", 61)
    assert e["points"][3] == 16 and e["victoires"][3] == 0
    # Un score jamais envoye : le chrono tranche.
    continuer(e, 62)
    assert E.ec_expirer(copy.deepcopy(e), e["echeance"] - 1) == []
    E.ec_expirer(e, e["echeance"])
    assert e["phase"] == "resultats"
    # Arret force au milieu d une epreuve : un vrai classement, tout de suite.
    continuer(e, 200)
    E.ec_arreter(e, forcer=True)
    assert e["phase"] == "fin" and len(e["final"]["classement"]) == 4


if __name__ == "__main__":
    scenario_points()
    scenario_equipes()
    scenario_retour_a_neuf()
    scenario_objet()
    scenario_absences()
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    finies = [partie(2 + g % 7, g) for g in range(nb)]
    print(f"{nb} parties au hasard terminées, {sum(e['epreuve'] for e in finies)} épreuves jouées. Tout est bon.")
