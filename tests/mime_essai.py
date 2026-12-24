"""
Essai du moteur du Mime du comptoir, hors ligne : des centaines de parties
jouees au hasard (de 4 a 20 joueurs, departs, retours, retardataires, delais
depasses, messages absurdes). On verifie qu aucune ne plante ni ne se fige, que
le mot ne part que vers celui qui le fait deviner, et que les regles tiennent.
Usage : python tests/mime_essai.py [nombre de parties]
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import mime as M
from mime_mots import MM_MOTS


def verifier_mots():
    assert len(MM_MOTS) >= 300 and len({m.casefold() for m in MM_MOTS}) == len(MM_MOTS), "mots en double"
    for m in MM_MOTS:
        assert 2 <= len(m) <= 32 and m == m.strip() and "—" not in m and "poitiers" not in m.lower(), m


def verifier(etat, t):
    n = etat["nb_joueurs"]
    for cle in ("noms", "partis", "equipes", "passages", "manques", "trouves", "gorgees", "suivants"):
        assert len(etat[cle]) == n, cle
    pub = M.mm_etat_public(etat, t)
    json.dumps(pub)
    m = etat["manche"]
    if etat["phase"] in ("pret", "tour"):
        assert len(etat["pile"]) + sum(etat["scores"][m]) == len(etat["mots"]), "mots perdus ou en double"
        assert len(set(etat["pile"])) == len(etat["pile"]) > 0
        assert etat["equipes"][etat["joueur"]] == etat["equipe"]
        # Un mot encore dans la pile ne fuit pas : ni dans l etat public, ni chez les autres.
        texte = json.dumps({k: v for k, v in pub.items() if k != "message"}, ensure_ascii=False)
        assert not any(f'"{mot}"' in texte for mot in etat["pile"]), "un mot fuit"
        assert pub["abandon"] == (etat["phase"] == "tour" and len(etat["pile"]) <= 3)
        if pub["message"] and "retire «" not in pub["message"]:
            assert "«" not in pub["message"]
        for i in range(n):
            assert (M.mm_mot(etat, i) is not None) == (etat["phase"] == "tour" and i == etat["joueur"])
    if etat["phase"] == "fin":
        assert etat["echeance"] is None and etat["final"]
    else:
        assert etat["echeance"] is not None
    assert sum(etat["trouves"]) == sum(M._totaux(etat))
    assert all(g >= 0 for g in etat["gorgees"])


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    etat = M.mm_initialiser([f"J{i}" for i in range(n)], t, mots=random.choice([None, 20, 30, 40, 7, "x", True]))
    assert len(etat["mots"]) in (20, 30, 40)
    assert abs(sum(etat["equipes"]) * 2 - n) <= 1, "equipes a un joueur pres"
    for _ in range(6000):
        verifier(etat, t)
        if etat["phase"] == "fin":
            break
        n = etat["nb_joueurs"]
        i = random.randrange(n)
        r = random.random()
        if r < 0.03:
            if etat["partis"][i]:
                M.mm_joueur_revenu(etat, i, t)
            elif len(M._presents(etat)) > 1:
                M.mm_joueur_parti(etat, i, t)
        elif r < 0.035 and n < M.MM_JOUEURS_MAX:
            M.mm_ajouter_joueur(etat, f"J{n}")
        elif r < 0.10:
            t = etat["echeance"] + 0.1
            M.mm_expirer(etat, t)
        else:
            j = etat["joueur"] if etat["joueur"] is not None and random.random() < 0.8 else i
            typ = random.choice(list(M.MM_ACTIONS) + ["mm_trouve"] * 6 + ["mm_rien"])
            msg = {"type": typ, "numero": random.choice([etat["numero"]] * 8 + [None, "a", -1]),
                   "equipe": random.choice([0, 1, 2, None, "b"]),
                   "mot": random.choice(etat["tour"]["trouves"] or ["?"]) if etat["tour"] else ["x"]}
            for e in M.mm_action(etat, j, msg, t):
                if e["msg"]["type"] == "mm_mot":
                    assert e["a"] == etat["joueur"] == e["msg"]["index"], "le mot part chez un autre"
            t += random.uniform(0, 4)
            if etat["echeance"] is not None and t > etat["echeance"]:
                M.mm_expirer(etat, t)
    else:
        raise AssertionError("partie figee")
    return etat


def jouer_tour(e, t, nb):
    """Le joueur attendu fait trouver nb mots, puis le chrono sonne (s il reste des mots)."""
    j = e["joueur"]
    M.mm_action(e, j, {"type": "mm_commencer"}, t)
    for _ in range(nb):
        M.mm_action(e, j, {"type": "mm_trouve", "numero": e["numero"]}, t)
    if e["phase"] == "tour":
        M.mm_expirer(e, e["echeance"])
    return j


def scenario():
    """Une partie a la main, a 5 joueurs."""
    random.seed(1)
    e = M.mm_initialiser(list("ABCDE"), 0, mots=20)
    # Equipes : il en faut deux de chaque cote pour lancer.
    for i in range(5):
        M.mm_action(e, i, {"type": "mm_camp", "equipe": 0 if i < 4 else 1}, 0)
    assert e["equipes"] == [0, 0, 0, 0, 1]
    assert M.mm_action(e, 0, {"type": "mm_lancer"}, 0)[0]["msg"]["type"] == "erreur"
    M.mm_action(e, 3, {"type": "mm_camp", "equipe": 1}, 0)
    e["equipe"] = 0
    M.mm_action(e, 2, {"type": "mm_lancer"}, 0)
    assert e["phase"] == "pret" and e["joueur"] == 0
    # Seul le joueur attendu lance ; il est le seul a recevoir le mot.
    assert M.mm_action(e, 1, {"type": "mm_commencer"}, 1) == [] and e["phase"] == "pret"
    ev = M.mm_action(e, 0, {"type": "mm_commencer"}, 1)
    assert [x["a"] for x in ev] == [0] and e["echeance"] == 1 + M._D["tour"]
    # Double appui : le deuxieme vise l ancien mot, il ne compte pas.
    num, mot = e["numero"], e["pile"][0]
    M.mm_action(e, 0, {"type": "mm_trouve", "numero": num}, 2)
    assert M.mm_action(e, 0, {"type": "mm_trouve", "numero": num}, 2) == []
    assert e["scores"][0] == [1, 0] and e["tour"]["trouves"] == [mot]
    # Passer et faute : le mot retourne au bout de la pile, la faute coute 1 gorgee.
    passe = e["pile"][0]
    M.mm_action(e, 0, {"type": "mm_passer", "numero": e["numero"]}, 3)
    assert e["pile"][-1] == passe and e["gorgees"][0] == 0
    M.mm_action(e, 0, {"type": "mm_faute", "numero": e["numero"]}, 3)
    assert e["gorgees"][0] == 1 and e["scores"][0] == [1, 0] and len(e["pile"]) == 19
    # Le chrono sonne : a l autre equipe. A retire un mot compte par erreur.
    M.mm_expirer(e, e["echeance"])
    assert e["phase"] == "pret" and e["equipe"] == 1 and e["joueur"] == 3
    assert M.mm_action(e, 1, {"type": "mm_retirer", "mot": mot}, 50) == []
    M.mm_action(e, 0, {"type": "mm_retirer", "mot": mot}, 50)
    assert e["scores"][0] == [0, 0] and len(e["pile"]) == 20 and e["trouves"][0] == 0
    # D trouve 6 mots, puis B, E, C : chacun son tour dans son equipe.
    assert [jouer_tour(e, 60, k) for k in (6, 5, 2, 7)] == [3, 1, 4, 2]
    assert e["phase"] == "manche" and e["scores"][0] == [12, 8]
    assert e["bilan"]["perdante"] == 1 and e["bilan"]["gorgees"] == 3 and e["bilan"]["boivent"] == [3, 4]
    assert e["gorgees"] == [1, 0, 0, 3, 3]
    for i in range(5):
        M.mm_action(e, i, {"type": "mm_suivant"}, 70)
    # Manche 2 : memes mots, et l equipe qui n a pas joue en dernier commence.
    assert e["phase"] == "pret" and e["manche"] == 1 and sorted(e["pile"]) == sorted(e["mots"]) and e["equipe"] == 1
    jouer_tour(e, 80, 10)
    jouer_tour(e, 80, 10)
    assert e["bilan"]["perdante"] is None and e["bilan"]["boivent"] == [] and e["gorgees"] == [1, 0, 0, 3, 3]
    M.mm_expirer(e, e["echeance"])
    jouer_tour(e, 90, 9)
    jouer_tour(e, 90, 11)
    assert e["bilan"]["gorgees"] == 2
    M.mm_expirer(e, e["echeance"])
    assert e["phase"] == "fin"
    f = e["final"]
    assert f["totaux"][0] + f["totaux"][1] == 60 and f["gagnante"] == 0 and f["gagnants"] == [0, 1, 2]


def scenario_absences():
    random.seed(2)
    e = M.mm_initialiser(list("ABCDEF"), 0, mots=20)
    e["equipes"], e["equipe"] = [0, 0, 0, 1, 1, 1], 0
    M.mm_action(e, 0, {"type": "mm_lancer"}, 0)
    # A a son telephone en veille : on l attend un peu, il revient, il garde son tour.
    M.mm_joueur_parti(e, 0, 0)
    assert e["joueur"] == 0 and e["echeance"] == M._D["absent"]
    M.mm_joueur_revenu(e, 0, 5)
    assert e["joueur"] == 0 and e["echeance"] == 5 + M._D["pret"]
    # Il repart pour de bon : B prend la main pour la meme equipe, puis on ne l attend plus.
    M.mm_joueur_parti(e, 0, 6)
    M.mm_expirer(e, e["echeance"])
    assert e["joueur"] == 1 and e["equipe"] == 0
    joues = [jouer_tour(e, 100, 1) for _ in range(8)]
    assert joues == [1, 3, 2, 4, 1, 5, 2, 3], joues
    # Un retardataire va dans l equipe la moins nombreuse et joue sans rattraper les tours passes.
    M.mm_ajouter_joueur(e, "G")
    assert e["equipes"][6] == 0 and e["passages"][6] == 2
    M.mm_joueur_revenu(e, 0, 200)
    assert e["joueur"] == 0 or M._prochain(e, 0) == 0
    # Toute une equipe s en va : l autre continue, la partie finit.
    for i in (3, 4, 5):
        M.mm_joueur_parti(e, i, 200)
    for _ in range(200):
        if e["phase"] == "fin":
            break
        if e["phase"] == "pret" and not e["partis"][e["joueur"]]:
            jouer_tour(e, 300, 2)
        else:
            M.mm_expirer(e, e["echeance"])
    assert e["phase"] == "fin"
    # Telephones tous poses : la partie s arrete toute seule au lieu de tourner sans fin.
    e = M.mm_initialiser(list("ABCD"), 0, mots=20)
    for k in range(40):
        if e["phase"] == "fin":
            break
        M.mm_expirer(e, e["echeance"])
    assert e["phase"] == "fin" and k < 12
    # Un mot introuvable : des tours lances, mais rien de trouve. On joue, la partie continue.
    e = M.mm_initialiser(list("ABCD"), 0, mots=20)
    M.mm_action(e, 0, {"type": "mm_lancer"}, 0)
    for _ in range(12):
        jouer_tour(e, 0, 0)
    assert e["phase"] == "pret"
    # Le dernier mot est introuvable : « Passer » le redonne, l abandon finit la manche.
    e = M.mm_initialiser(list("ABCD"), 0, mots=20)
    M.mm_action(e, 0, {"type": "mm_lancer"}, 0)
    j = e["joueur"]
    M.mm_action(e, j, {"type": "mm_commencer"}, 0)
    dire = lambda qui, quoi: M.mm_action(e, qui, {"type": quoi, "numero": e["numero"]}, 0)
    assert dire(j, "mm_abandonner") == [] and len(e["pile"]) == 20, "pas d abandon avec une pile pleine"
    for _ in range(19):
        dire(j, "mm_trouve")
    dernier = e["pile"][0]
    dire(j, "mm_passer")
    assert e["pile"] == [dernier]
    assert dire((j + 1) % 4, "mm_abandonner") == []
    dire(j, "mm_abandonner")
    assert e["phase"] == "manche" and dernier not in e["mots"] and sum(e["scores"][0]) == 19
    assert M.mm_etat_public(e, 0)["nb_mots"] == 20
    M.mm_expirer(e, e["echeance"])
    assert e["manche"] == 1 and len(e["pile"]) == 19 and dernier not in e["pile"]
    # Toute une equipe en veille : l autre, bien la, prend la main au lieu de voir la partie finir.
    e = M.mm_initialiser(list("ABCDEFGH"), 0, mots=20)
    e["equipes"], e["equipe"] = [0, 0, 0, 0, 1, 1, 1, 1], 0
    M.mm_action(e, 0, {"type": "mm_lancer"}, 0)
    for i in range(4):
        M.mm_joueur_parti(e, i, 0)
    for _ in range(4):
        M.mm_expirer(e, e["echeance"])
    assert e["phase"] == "pret" and e["equipe"] == 1


def soiree():
    """Des parties de suite dans un salon : pas de mot rejoue tant qu il en reste."""
    e, vus = None, []
    for _ in range(len(MM_MOTS) // 40):
        e = M.mm_initialiser(list("ABCD"), 0, mots=40, deja=(e or {}).get("deja"))
        assert not set(vus) & set(e["mots"]), "mot rejoue le meme soir"
        vus += e["mots"]
    e = M.mm_initialiser(list("ABCD"), 0, mots=40, deja=e["deja"])
    assert len(e["mots"]) == 40
    assert len(M.mm_initialiser(list("ABCD"), 0)["mots"]) == 30
    assert len(M.mm_initialiser([str(i) for i in range(16)], 0)["mots"]) == 40


def main():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    verifier_mots()
    soiree()
    scenario()
    scenario_absences()
    for k in range(nb):
        partie(random.Random(k).randint(M.MM_JOUEURS_MIN, M.MM_JOUEURS_MAX), k)
    print(f"Le Mime du comptoir : {nb} parties au hasard OK, {len(MM_MOTS)} mots.")


if __name__ == "__main__":
    main()
