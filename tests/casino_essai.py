"""
Essai du moteur du Casino, hors ligne : des centaines de soirees jouees au
hasard (roulette, blackjack, poker, actions valides et invalides, absents,
arrivants, delais depasses), de 1 a 8 joueurs. On verifie qu aucune ne plante
ni ne se fige, que les jetons ne se creent ni ne disparaissent, et que les
regles tiennent (evaluation des mains, pots secondaires).
Usage : python tests/casino_essai.py
"""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import casino as C


# -------------------------------------------------------------
# Regles pures
# -------------------------------------------------------------
def essais_mains():
    m = lambda txt: txt.split()
    v = lambda txt: C.cs_meilleure_main(m(txt))[0]
    assert v("AS KS QS JS TS 2D 3C")[0] == 8
    assert v("AS 2S 3S 4S 5S 9D 9C")[:2] == (8, 3)          # quinte flush au 5
    assert v("9S 9H 9D 9C 2S 3D 4C")[0] == 7
    assert v("9S 9H 9D 2C 2S 3D 4C")[0] == 6
    assert v("2S 7S 9S JS KS 3D 4C")[0] == 5
    assert v("AS 2D 3C 4H 5S 9D KC")[:2] == (4, 3)          # quinte blanche au 5
    assert v("TS JD QC KH AS 2D 3C")[:2] == (4, 12)
    assert v("9S 9H 9D 2C 5S KD 4C")[0] == 3
    assert v("9S 9H 2D 2C 5S KD 4C")[0] == 2
    assert v("9S 9H 3D 2C 5S KD 4C")[0] == 1
    assert v("9S TH 3D 2C 5S KD 4C")[0] == 0
    # Departages
    assert v("AS AH KD 2C 5S 7D 8C") > v("AS AH QD 2C 5S 7D 8C")
    assert v("KS KH 2D 2C 5S 7D 8C") > v("QS QH JD JC 5S 7D 8C")
    assert v("AS 2S 3S 4S 5S 9D 9C") < v("2S 3S 4S 5S 6S 9D 9C")
    assert v("AS AH AD KC KS 2D 2C") == v("AS AH AD KC KD 3S 3C")[:1] + v("AS AH AD KC KS 2D 2C")[1:]
    assert C.cs_valeur_bj(["AS", "KD"]) == (21, True)
    assert C.cs_valeur_bj(["AS", "AD", "9C"])[0] == 21
    assert C.cs_valeur_bj(["KS", "QD", "5C"])[0] == 25
    # Pots : A 100 a tapis, B et C 300, D couche apres 50.
    pots = C.cs_pots([100, 300, 300, 50], [0, 1, 2])
    assert pots[0] == {"montant": 350, "eligibles": [0, 1, 2]}, pots
    assert pots[1] == {"montant": 400, "eligibles": [1, 2]}, pots
    assert sum(p["montant"] for p in pots) == 750
    # Roulette
    assert C.cs_gain_pari("n17", 17) == 35 and C.cs_gain_pari("n17", 18) is None
    assert C.cs_gain_pari("rouge", 0) is None and C.cs_gain_pari("pair", 0) is None
    assert C.cs_gain_pari("c3", 36) == 2 and C.cs_gain_pari("d2", 13) == 2
    assert C.cs_pari_valide("n36") and not C.cs_pari_valide("n37")
    assert not C.cs_pari_valide("n017") and not C.cs_pari_valide("bleu")
    assert sorted(C.CS_ORDRE_ROUE) == list(range(37))
    essai_split()
    essai_bareme()
    essai_vote_hall()
    essai_bj_ensemble()
    essai_tournoi()
    print("regles : ok")


def essai_bareme():
    """Rien sous 50 jetons perdus, et un reglage inconnu retombe sur normal."""
    attendu = {   # perte : gorgees          gain : a distribuer
        "doux": ({99: 0, 100: 1, 200: 1, 201: 2, 5000: 3}, {399: 0, 400: 1, 9000: 3}),
        "normal": ({10: 0, 49: 0, 50: 1, 100: 1, 101: 2, 5000: 6}, {199: 0, 200: 1, 9000: 6}),
        "corse": ({49: 0, 50: 1, 51: 2, 100: 2, 5000: 10}, {99: 0, 100: 1, 9000: 10}),
    }
    for nom, (pertes, gains) in attendu.items():
        etat = C.cs_initialiser(["A"], 0, nom)
        assert etat["intensite"] == nom and C.cs_etat_public(etat, 0)["intensite"] == nom
        for perte, g in pertes.items():
            assert C._gorgees_perte(etat, perte) == g, (nom, perte)
        for gain, g in gains.items():
            assert C._gorgees_gain(etat, gain) == g, (nom, gain)
    for faux in (None, "fou", 3, [], {}):
        assert C.cs_initialiser(["A"], 0, faux)["intensite"] == "normal"


def ouvrir(n, jeu, mode=None):
    etat = C.cs_initialiser(["J%d" % k for k in range(n)], 0.0, None, mode)
    C.cs_action(etat, 0, {"type": "cs_choisir", "jeu": jeu}, 0.0)
    return etat


def essai_vote_hall():
    """Un joueur seul ne ramene plus la table au hall : il faut la majorite des presents."""
    hall = {"type": "cs_hall"}
    for n, requis in ((1, 1), (2, 2), (3, 2), (4, 3), (8, 5)):
        etat = ouvrir(n, "roulette")
        C.cs_action(etat, 0, {"type": "cs_rl_miser", "pari": "rouge", "montant": 100}, 1.0)
        for j in range(requis):
            assert etat["phase"] == "mises", (n, j)
            C.cs_action(etat, j, hall, 1.0)
        assert etat["phase"] == "hall" and etat["jetons"] == [1000] * n, n     # mises rendues
        assert etat["votes_hall"] == [None] * n
    # On retire sa voix en revotant.
    etat = ouvrir(4, "roulette")
    for j in (0, 1, 0, 2):
        C.cs_action(etat, j, hall, 1.0)
    assert etat["phase"] == "mises" and C.cs_etat_public(etat, 1.0)["votes_hall"] == [1, 2]
    assert C.cs_etat_public(etat, 1.0)["votes_requis"] == 3
    # Un absent ne compte plus : 2 voix sur 3 presents suffisent.
    C.cs_joueur_parti(etat, 3, 2.0)
    assert etat["phase"] == "hall"
    # Pendant une donne de poker : on finit le coup, puis on rentre.
    etat = ouvrir(3, "poker")
    C.cs_action(etat, 0, hall, 1.0)
    C.cs_action(etat, 1, hall, 1.0)
    assert etat["phase"] == "jeu"
    while etat["phase"] == "jeu":
        C.cs_action(etat, etat["t"]["courant"], {"type": "cs_pk_coucher"}, 2.0)
    C.cs_expirer(etat, etat["echeance"] + 1)
    assert etat["phase"] == "hall" and sum(etat["jetons"]) == 3000
    # Une voix oubliee s efface : elle vaut jusqu a la fin du coup suivant.
    etat = ouvrir(3, "roulette")
    C.cs_action(etat, 0, hall, 1.0)
    for attendu in ([1, None, None], [None, None, None]):
        for j in range(3):
            C.cs_action(etat, j, {"type": "cs_pret"}, 1.0)
        assert etat["votes_hall"] == attendu, etat["votes_hall"]


def essai_bj_ensemble():
    """Au blackjack, chacun joue quand il veut, avec son propre chrono."""
    vrai_paquet = C._paquet
    C._paquet = lambda: ["5D", "6C", "7H", "4S"] * 13      # ni As ni figure : pas de naturel
    try:
        etat = ouvrir(3, "blackjack")
        for j in range(3):
            C.cs_action(etat, j, {"type": "cs_bj_miser", "montant": 100}, 0.0)
        for j in range(3):
            C.cs_action(etat, j, {"type": "cs_pret"}, 0.0)
    finally:
        C._paquet = vrai_paquet
    t = etat["t"]
    for j in range(3):
        t["mains"][j][0]["cartes"] = ["5D", "6C"]
    t["paquet"] = ["2C"] * 20
    assert C.cs_bj_attendus(etat) == [0, 1, 2] and etat["echeance"] == 30
    # Le dernier siege joue en premier ; son chrono repart, pas celui des autres.
    C.cs_action(etat, 2, {"type": "cs_bj_tirer"}, 10.0)
    assert len(t["mains"][2][0]["cartes"]) == 3 and t["limites"] == [30, 30, 40]
    C.cs_action(etat, 2, {"type": "cs_bj_rester"}, 11.0)
    assert C.cs_bj_attendus(etat) == [0, 1]
    assert C.cs_action(etat, 2, {"type": "cs_bj_tirer"}, 11.0)[0]["msg"]["type"] == "erreur"
    # Chacun se voit comme « courant » (les anciennes pages s en servent).
    vues = [C.cs_etat_public(etat, 20.0, j) for j in range(3)]
    assert [v["table"]["courant"] for v in vues] == [0, 1, 0]
    assert vues[2]["table"]["a_jouer"] == [0, 1] and vues[0]["delai"] == 10
    # Celui qui part ne retient la table que 3 s ; l autre garde son temps.
    C.cs_action(etat, 1, {"type": "cs_bj_tirer"}, 20.0)
    C.cs_joueur_parti(etat, 0, 21.0)
    assert t["limites"] == [24, 50, None] and etat["echeance"] == 24
    C.cs_expirer(etat, 24.1)
    assert C.cs_bj_attendus(etat) == [1] and etat["phase"] == "jeu"
    C.cs_expirer(etat, 50.1)
    assert etat["phase"] == "resultat" and len(etat["bilan"]["lignes"]) == 3


def essai_tournoi():
    assert C.cs_initialiser(["A"], 0, None, "tournoi")["tournoi"] is None      # seul : partie libre
    assert C.cs_initialiser(["A", "B"], 0, None, "autre")["tournoi"] is None
    # Les blinds montent toutes les 4 min, puis restent au plafond.
    etat = ouvrir(3, "poker", "tournoi")
    for t, b in ((0, (10, 20)), (239, (10, 20)), (240, (20, 40)), (500, (30, 60)), (960, (100, 200)), (9999, (100, 200))):
        assert C.cs_blinds(etat, t) == b, t
    assert C.cs_etat_public(etat, 100)["tournoi"]["hausse"] == {"dans": 140, "petite": 20, "grosse": 40}
    t = 0.0
    while etat["phase"] != "fin":
        if etat["phase"] == "jeu":
            C.cs_action(etat, etat["t"]["courant"], {"type": "cs_pk_coucher"}, t)
            t += 5
        else:
            t = etat["echeance"] + 0.01
            C.cs_expirer(etat, t)
            if etat["phase"] == "jeu":
                assert sorted(etat["t"]["mise_tour"])[-2:] == list(C.cs_blinds(etat, t))
                assert C.cs_etat_public(etat, t)["regles"]["grosse"] == C.cs_blinds(etat, t)[1]
    assert C.CS_TOURNOI_DUREE <= t < C.CS_TOURNOI_DUREE + 60, t
    mieux = max(C.cs_net(etat, j) for j in range(3))
    assert etat["tournoi"]["gagnants"] == [j for j in range(3) if C.cs_net(etat, j) == mieux]
    for m in ({"type": "cs_choisir", "jeu": "poker"}, {"type": "cs_hall"}, {"type": "cs_pret"}):
        assert C.cs_action(etat, 0, m, t)[0]["msg"]["type"] == "erreur", m
    # Le chrono court aussi au hall, et la recharge de la banque ne fait pas gagner.
    etat = ouvrir(3, "roulette", "tournoi")
    for j in range(3):
        C.cs_action(etat, j, {"type": "cs_hall"}, 1.0)
    assert etat["phase"] == "hall" and etat["echeance"] == C.CS_TOURNOI_DUREE
    etat["jetons"], etat["recharges"] = [1500, 900, 1000], [1, 0, 0]
    etat["tournoi"].update(coups=10, joues=[10, 5, 4])      # le 3e n a presque pas joue
    C.cs_expirer(etat, C.CS_TOURNOI_DUREE + 0.1)
    assert etat["phase"] == "fin" and etat["tournoi"]["gagnants"] == [1], etat["tournoi"]
    # Personne ne mise jusqu au bout : le tournoi finit quand meme, sans vainqueur.
    etat = ouvrir(2, "blackjack", "tournoi")
    while etat["phase"] == "mises":
        C.cs_expirer(etat, etat["echeance"] + 0.01)
    assert etat["phase"] == "fin" and etat["tournoi"]["gagnants"] == []


def essai_coupures():
    """Reconnexions en boucle et table entierement coupee : la partie avance, et personne n y gagne."""
    for jeu in ("poker", "blackjack"):
        etat = ouvrir(2, jeu)
        if jeu == "blackjack":
            C._paquet, vrai = lambda: ["5D", "6C", "7H", "4S"] * 13, C._paquet
            for j in (0, 1):
                C.cs_action(etat, j, {"type": "cs_bj_miser", "montant": 10}, 0)
                C.cs_action(etat, j, {"type": "cs_pret"}, 0)
            C._paquet = vrai
            C.cs_action(etat, 1, {"type": "cs_bj_rester"}, 0)
        i, t = C.cs_attendus(etat)[0], 0
        while i in C.cs_attendus(etat):
            C.cs_joueur_parti(etat, i, t)
            C.cs_joueur_revenu(etat, i, t + 1)
            t += 2
            C.cs_expirer(etat, t)
            assert t < 40, jeu + " : un telephone qui se reconnecte en boucle bloque la table"
    # Tournoi : toute la table se coupe 20 min. Le premier revenu ne gagne pas tout seul.
    etat = ouvrir(3, "roulette", "tournoi")
    for j in range(3):
        C.cs_joueur_parti(etat, j, 600.0)
    C.cs_joueur_revenu(etat, 1, 1800.0)
    C.cs_expirer(etat, 1801.0)
    assert etat["phase"] == "mises" and etat["tournoi"]["fin"] == C.CS_TOURNOI_DUREE + 1200
    assert C.cs_etat_public(etat, 1800.0)["tournoi"]["reste"] == C.CS_TOURNOI_DUREE - 600


def essai_regles_tournoi():
    """Choix d Enzo (24/12) : la mise minimum suit les blinds, et un joueur coupe a la fin peut gagner."""
    etat = ouvrir(2, "poker", "tournoi")
    C.cs_action(etat, etat["t"]["courant"], {"type": "cs_pk_coucher"}, 0)
    etat["jetons"] = [5000, 5000]
    C.cs_expirer(etat, 1000.0)                  # donne suivante, blinds 100/200
    t = etat["t"]
    while t["tour"] == "preflop":
        C.cs_action(etat, t["courant"], {"type": "cs_pk_suivre"}, 1001.0)
    i = t["courant"]
    assert t["tour"] == "flop" and t["relance_min"] == 200
    assert C.cs_action(etat, i, {"type": "cs_pk_relancer", "montant": 199}, 1002.0)[0]["msg"]["type"] == "erreur"
    C.cs_action(etat, i, {"type": "cs_pk_relancer", "montant": 200}, 1002.0)
    assert t["mise_max"] == 200
    # Le meneur est deconnecte au dernier coup ; un autre absent a trop peu joue.
    etat = ouvrir(3, "roulette", "tournoi")
    etat["jetons"] = [1500, 1200, 3000]
    etat["tournoi"].update(coups=10, joues=[6, 10, 4])
    C.cs_joueur_parti(etat, 0, 1190.0)
    C.cs_joueur_parti(etat, 2, 1190.0)
    C.cs_expirer(etat, C.CS_TOURNOI_DUREE + 0.1)
    assert etat["phase"] == "fin" and etat["tournoi"]["gagnants"] == [0], etat["tournoi"]


def essai_split():
    """Une paire de 8 separee : deux mains, deux mises, jouees l une apres l autre."""
    etat = C.cs_initialiser(["A"], 0)
    C.cs_action(etat, 0, {"type": "cs_choisir", "jeu": "blackjack"}, 0)
    C.cs_action(etat, 0, {"type": "cs_bj_miser", "montant": 100}, 0)
    # La premiere donne doit etre sans blackjack : un naturel (1 fois sur 21)
    # etait paye tout de suite, avant qu on truque la table, et faussait les
    # jetons (test intermittent). Paquet sans As ni figure pour cette donne.
    vrai_paquet = C._paquet
    C._paquet = lambda: ["5D", "6C", "7H", "4S"] * 13
    try:
        C.cs_action(etat, 0, {"type": "cs_pret"}, 0)
    finally:
        C._paquet = vrai_paquet
    assert etat["phase"] == "jeu" and etat["jetons"][0] == 900, (etat["phase"], etat["jetons"])
    t = etat["t"]
    # On truque la donne : 8-8 pour le joueur, 10-7 pour le croupier.
    t["mains"][0] = [C._bj_main(["8S", "8H"], 100)]
    t["croupier"] = ["TS", "7D"]
    t["paquet"] = ["2C", "5C", "3D", "TC"]   # tirees par la fin : TC, 3D, 5C, 2C
    t["courantes"], t["limites"] = [0], [C.CS_DELAI_TOUR]
    etat["phase"] = "jeu"
    C.cs_action(etat, 0, {"type": "cs_bj_splitter"}, 0)
    assert [m["cartes"] for m in t["mains"][0]] == [["8S", "TC"], ["8H", "3D"]], t["mains"][0]
    assert etat["jetons"][0] == 800
    C.cs_action(etat, 0, {"type": "cs_bj_rester"}, 0)          # 18 sur la main 1
    assert t["courantes"] == [1]
    C.cs_action(etat, 0, {"type": "cs_bj_doubler"}, 0)         # 11 + 5 = 16, double
    assert etat["phase"] == "resultat"
    # Croupier 17 : main 1 (18) gagne 200, main 2 (16, doublee a 200) perd.
    assert [m["resultat"] for m in t["mains"][0]] == ["gagné", "perdu"]
    assert etat["jetons"][0] == 1000 - 100 + 0, etat["jetons"]
    assert etat["bilan"]["lignes"][0]["delta"] == -100


# -------------------------------------------------------------
# Invariants
# -------------------------------------------------------------
def essai_tous_passent():
    """Tout le monde passe sans miser (seul a table, par exemple) : un nouveau coup part tout de suite."""
    for jeu in ("blackjack", "roulette"):
        # Seul a table.
        etat = C.cs_initialiser(["Solo"], 0.0)
        C.cs_action(etat, 0, {"type": "cs_choisir", "jeu": jeu}, 0.0)
        for k in range(1, 4):
            manche, version = etat["manche"], etat["version"]
            C.cs_action(etat, 0, {"type": "cs_pret"}, 10.0 * k)
            assert etat["phase"] == "mises" and etat["manche"] == manche + 1, (jeu, etat["phase"], etat["manche"])
            assert etat["t"]["prets"] == [False], jeu
            assert etat["echeance"] == 10.0 * k + C.CS_DELAI_MISES, jeu
            assert etat["version"] > version and "Personne n'a misé" in etat["message"], etat["message"]
        assert etat["jetons"] == [C.CS_JETONS_DEPART] and etat["gorgees"] == [0]
        # A deux : on attend le second ; s il s en va, le coup repart aussi.
        etat = C.cs_initialiser(["A", "B"], 0.0)
        C.cs_action(etat, 0, {"type": "cs_choisir", "jeu": jeu}, 0.0)
        C.cs_action(etat, 0, {"type": "cs_pret"}, 1.0)
        assert etat["manche"] == 1 and etat["t"]["prets"] == [True, False]
        C.cs_joueur_parti(etat, 1, 2.0)
        assert etat["manche"] == 2 and etat["t"]["prets"] == [False, False]
        # Le dernier s en va a son tour : rien ne tourne dans le vide.
        C.cs_joueur_parti(etat, 0, 3.0)
        assert etat["manche"] == 2
        # Chrono ecoule sans mise : ceux qui avaient passe peuvent rejouer.
        etat = C.cs_initialiser(["A", "B"], 0.0)
        C.cs_action(etat, 0, {"type": "cs_choisir", "jeu": jeu}, 0.0)
        C.cs_action(etat, 0, {"type": "cs_pret"}, 1.0)
        C.cs_expirer(etat, etat["echeance"] + 0.01)
        assert etat["phase"] == "mises" and etat["t"]["prets"] == [False, False]


def jetons_en_jeu(etat):
    """Jetons poses sur la table (pas encore rendus ni gagnes)."""
    t = etat["t"]
    if t is None:
        return 0
    if etat["jeu"] == "roulette":
        if etat["phase"] == "resultat":
            return 0
        return sum(m["montant"] for ms in t["mises"] for m in ms)
    if etat["jeu"] == "blackjack":
        if etat["phase"] == "resultat":
            return 0
        if etat["phase"] == "mises":
            return sum(t["mises"])
        return sum(m["mise"] for mains in t["mains"] for m in mains)
    if etat["jeu"] == "poker":
        return 0 if etat["phase"] == "resultat" else sum(t["engage"])
    return 0


def verifier(etat, banque):
    n = etat["nb_joueurs"]
    for k in ("noms", "partis", "jetons", "gorgees", "recharges", "distribuees", "votes_hall"):
        assert len(etat[k]) == n, k
    assert all(j >= 0 for j in etat["jetons"]), etat["jetons"]
    assert etat["phase"] in ("hall", "fin") or etat["echeance"] is not None, "la table attend toujours quelque chose"
    if etat["phase"] in ("hall", "fin"):
        assert etat["jeu"] is None and etat["t"] is None
    t = etat["t"]
    if etat["jeu"] == "poker" and etat["phase"] == "jeu":
        c = t["courant"]
        assert c is not None and t["dans_coup"][c] and not t["couches"][c] and not t["tapis"][c]
        assert len(t["tableau"]) in (0, 3, 4, 5)
        assert len(set(t["tableau"] + sum(t["cartes"], []))) == len(t["tableau"]) + len(sum(t["cartes"], []))
        for j in range(n):
            assert len(t[ "cartes"][j]) == (2 if t["dans_coup"][j] else 0)
    if etat["jeu"] == "blackjack" and etat["phase"] == "jeu":
        assert C.cs_bj_attendus(etat), "plus personne ne joue : le croupier aurait du abattre"
        for c, h in enumerate(t["courantes"]):
            assert len(t["mains"][c]) <= C.CS_BJ_MAINS_MAX
            assert (h is None) == (t["limites"][c] is None)
            if h is None:
                assert all(mm["statut"] != "joue" for mm in t["mains"][c])
                continue
            m = t["mains"][c][h]
            assert m["statut"] == "joue" and C.cs_valeur_bj(m["cartes"])[0] < 21 and not m["double"]
            assert C.cs_etat_public(etat, 0, c)["table"]["courant"] == c
        assert etat["echeance"] == min(x for x in t["limites"] if x is not None)
        for mains in t["mains"]:
            for mm in mains:
                assert len(mm["cartes"]) >= 2
    pub = C.cs_etat_public(etat, 0)
    texte = repr(pub)
    assert "paquet" not in texte
    if etat["jeu"] == "poker" and etat["phase"] == "jeu":
        assert "'cartes'" not in texte
    if etat["jeu"] == "blackjack" and etat["phase"] == "jeu":
        assert pub["table"]["croupier"][1] == "??"
    # Conservation : tout ce qui manque a ete gagne ou perdu contre la banque.
    total = sum(etat["jetons"]) + jetons_en_jeu(etat)
    assert total == banque["total"], (total, banque["total"], etat["jeu"], etat["phase"])


def recompter(etat, banque, bilan_avant):
    """Apres un coup solde, la banque a gagne ou perdu le bilan, et recharge."""
    b = etat["bilan"]
    if b is None or b["num"] == bilan_avant:
        return
    for ligne in b["lignes"]:
        if etat["jeu"] == "poker" or b["jeu"] == "poker":
            pass   # le poker est a somme nulle entre joueurs
        else:
            banque["total"] += ligne["delta"]
        if ligne["cul_sec"]:
            banque["total"] += C.CS_RECHARGE
        assert ligne["gorgees"] == 0 or ligne["delta"] < 0
        assert ligne["distribue"] == 0 or ligne["delta"] >= C.CS_INTENSITES[etat["intensite"]]["par_distrib"]
        assert ligne["gorgees"] == 0 or -ligne["delta"] >= 50
    if b["jeu"] == "poker":
        assert sum(l["delta"] for l in b["lignes"]) == 0, b


# -------------------------------------------------------------
# Actions au hasard
# -------------------------------------------------------------
PARIS = list(C.CS_PARIS_SIMPLES) + ["n%d" % k for k in range(37)] + ["n37", "bleu", None, 5]


def action_au_hasard(etat, i):
    jeu, phase, t = etat["jeu"], etat["phase"], etat["t"]
    r = random.random()
    if r < 0.03:
        return {"type": random.choice(list(C.CS_ACTIONS)), "montant": random.choice([None, -5, 0, 10**9, "x", 30])}
    if phase == "hall":
        return {"type": "cs_choisir", "jeu": random.choice(list(C.CS_JEUX) + ["belote"])}
    if r < 0.05:
        return {"type": "cs_hall"}
    if phase == "mises":
        if r < 0.45:
            m = random.choice([10, 20, 50, 100, 500, 5, etat["jetons"][i]])
            if jeu == "roulette":
                return {"type": "cs_rl_miser", "pari": random.choice(PARIS), "montant": m}
            if r < 0.07:
                return {"type": "cs_bj_miser" if jeu == "blackjack" else "cs_rl_miser",
                        "pari": random.choice(PARIS), "tapis": True}
            return {"type": "cs_bj_miser", "montant": m}
        if r < 0.5:
            return {"type": "cs_rl_annuler" if jeu == "roulette" else "cs_bj_annuler"}
        return {"type": "cs_pret"}
    if phase == "jeu" and jeu == "blackjack":
        return {"type": random.choice(["cs_bj_tirer", "cs_bj_rester", "cs_bj_doubler",
                                       "cs_bj_splitter", "cs_bj_splitter"])}
    if phase == "jeu" and jeu == "poker":
        k = random.random()
        if k < 0.15:
            return {"type": "cs_pk_coucher"}
        if k < 0.6:
            return {"type": "cs_pk_suivre"}
        if k < 0.7:
            return {"type": "cs_pk_relancer", "tapis": True}
        base = t["mise_max"] + t["relance_min"]
        return {"type": "cs_pk_relancer", "montant": random.choice([base, base * 2, base - 1, 15, 10**6])}
    return {"type": "cs_pret"}


def soiree(n, graine):
    random.seed(graine)
    t = 1000.0
    etat = C.cs_initialiser(["J%d" % k for k in range(n)], t, random.choice(list(C.CS_INTENSITES)),
                             random.choice(C.CS_MODES))
    banque = {"total": sum(etat["jetons"])}
    coups = {"roulette": 0, "blackjack": 0, "poker": 0}
    for _ in range(4000):
        verifier(etat, banque)
        if etat["phase"] == "fin":
            break
        avant = etat["bilan"]["num"] if etat["bilan"] else 0
        r = random.random()
        if r < 0.02 and etat["nb_joueurs"] < C.CS_JOUEURS_MAX:
            C.cs_ajouter_joueur(etat, "N%d" % etat["nb_joueurs"], t)
            banque["total"] += C.CS_JETONS_DEPART
        elif r < 0.05:
            j = random.randrange(etat["nb_joueurs"])
            if etat["partis"][j]:
                C.cs_joueur_revenu(etat, j, t)
            elif sum(not p for p in etat["partis"]) > 1:
                C.cs_joueur_parti(etat, j, t)
        elif r < 0.25:
            if etat["echeance"] is not None:
                t = max(t, etat["echeance"]) + 0.01
                C.cs_expirer(etat, t)
        else:
            # Le joueur attendu agit plus souvent que les autres.
            att = C.cs_attendus(etat)
            i = random.choice(att) if att and random.random() < 0.7 else random.randrange(etat["nb_joueurs"])
            if etat["partis"][i]:
                continue
            msg = action_au_hasard(etat, i)
            res = C.cs_action(etat, i, msg, t)
            assert isinstance(res, list)
            t += random.random() * 3
        if etat["bilan"] and etat["bilan"]["num"] != avant:
            coups[etat["bilan"]["jeu"]] += 1
        recompter(etat, banque, avant)
    return coups


def main():
    essais_mains()
    essai_tous_passent()
    essai_coupures()
    essai_regles_tournoi()
    totaux = {"roulette": 0, "blackjack": 0, "poker": 0}
    nb = 0
    for n in range(1, 9):
        for graine in range(25):
            c = soiree(n, graine * 100 + n)
            for k in totaux:
                totaux[k] += c[k]
            nb += 1
    print("soirees : %d, coups joues : %s" % (nb, totaux))
    assert all(v > 100 for v in totaux.values()), totaux
    print("ok")


if __name__ == "__main__":
    main()
