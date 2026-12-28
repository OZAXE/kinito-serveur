"""
Essai du moteur du Gribouillophone, hors ligne : des parties jouees au
hasard (contributions valides et invalides, retards, absents, revenants,
votes de travers), de 3 a 8 joueurs, dans toutes les sources et vitesses.
On verifie qu aucune ne plante ni ne se fige, que la rotation est juste,
qu aucun contenu ne fuit avant son heure (etat public et taches), et que
les votes et les gorgees suivent les regles.
Usage : python tests/telephone_essai.py [nb_parties]
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import telephone as T
from telephone import TD_CONFIG

B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def enc(v):
    return B64[v // 64] + B64[v % 64]


def dessin_au_hasard(rng, marque):
    traits = []
    for _ in range(rng.randint(0, 6)):
        pts = "".join(enc(rng.randint(0, 400)) + enc(rng.randint(0, 300)) for _ in range(rng.randint(1, 30)))
        traits.append({"c": rng.randint(0, 8), "e": rng.randint(0, 2), "p": pts})
    # Un trait reconnaissable : sa signature ne doit jamais fuir avant l heure.
    traits.append({"c": 0, "e": 0, "p": marque})
    return traits


def contenus_secrets(etat, montre_par_album):
    """Ce qui n a pas encore ete devoile, sous une forme cherchable dans du JSON."""
    out, vus = [], set()
    for a, album in enumerate(etat["albums"]):
        for k, c in enumerate(album):
            s = json.dumps(c["contenu"], ensure_ascii=False)
            if k >= montre_par_album.get(a, 0):
                out.append(s)
            else:
                vus.add(s)
    # Knock-Off : la meme phrase ouvre tous les albums, deja devoilee une fois.
    return [s for s in out if s not in vus]


def verifier_secret(etat, maintenant):
    pub = json.dumps(T.td_etat_public(etat, maintenant), ensure_ascii=False)
    montre = {}
    phase = etat["phase"]
    if phase in ("revelation", "resultat_album"):
        r = etat["revelation"]
        for a in range(r["album"]):
            montre[a] = len(etat["albums"][a])
        montre[r["album"]] = r["montre"]
    elif phase in ("vote_final", "fin"):
        montre = {a: len(al) for a, al in enumerate(etat["albums"])}
    for secret in contenus_secrets(etat, montre):
        if len(secret) > 8:              # "..." ou "[]" se retrouvent partout
            assert secret not in pub, "un contenu fuit dans td_etat : " + secret[:60]
    # Le detail des albums deja passes n est pas renvoye non plus (seul l album courant).
    if phase in ("revelation", "resultat_album"):
        r = etat["revelation"]
        auteur = etat["albums"][r["album"]][0]["auteur"]
        auteur = r["album"] if auteur is None else auteur
        assert T._meneur(etat) == (etat["hote"] if etat["partis"][auteur] else auteur)
        for a in range(r["album"]):
            for c in etat["albums"][a]:
                s = json.dumps(c["contenu"], ensure_ascii=False)
                if len(s) > 8 and all(s != json.dumps(x["contenu"], ensure_ascii=False)
                                      for x in etat["albums"][r["album"]]):
                    assert s not in pub
    assert ("td_galerie" in json.dumps(T.td_galerie(etat))) == (phase in ("vote_final", "fin"))
    # Taches : seulement la contribution precedente de SON album.
    for i in range(etat["nb_joueurs"]):
        t = T.td_tache(etat, i)
        if phase != "etape":
            assert t is None
            continue
        k = etat["etape"]
        a = T.album_de(etat, i)
        if k == 0:
            assert t["modele"] is None
        else:
            assert t["modele"] == etat["albums"][a][k - 1]["contenu"]
        texte = json.dumps(t, ensure_ascii=False)
        for b, album in enumerate(etat["albums"]):
            for kk, c in enumerate(album):
                if (b, kk) == (a, k - 1) or c["contenu"] == t["modele"]:
                    continue
                s = json.dumps(c["contenu"], ensure_ascii=False)
                if len(s) > 8:
                    assert s not in texte, "une tache montre plus que la contribution precedente"


def verifier(etat):
    n = etat["nb_joueurs"]
    phase = etat["phase"]
    if phase != "fin":
        # Une revelation a l arret attend quelqu un, puis donne la main a tout le monde.
        assert (etat["echeance"] is None) == etat["relais"], "la table attend toujours quelque chose (" + phase + ")"
        assert not etat["relais"] or phase in ("pret", "revelation", "resultat_album")
    if phase == "etape":
        k = etat["etape"]
        for a, album in enumerate(etat["albums"]):
            assert len(album) in (k, k + 1)
    # Rotation : chacun au plus une fois par album, jamais deux contributions a la meme etape.
    for a, album in enumerate(etat["albums"]):
        auteurs = [c["auteur"] for c in album if c["auteur"] is not None]
        assert len(auteurs) == len(set(auteurs)), "un joueur revient sur le meme album (ou dessine sa propre phrase)"
        for k, c in enumerate(album):
            if c["auteur"] is not None:
                assert T.album_de(etat, c["auteur"], k) == a, "mauvaise rotation"
                if etat["mode"] != "speedrun":
                    assert (c["auteur"] + k) % n == a, "mauvaise rotation"
            assert c["type"] == ("dessin" if T.nature_etape(k, etat["mode"]) == "dessin" else "texte")
            if c["type"] == "texte":
                assert isinstance(c["contenu"], str) and 1 <= len(c["contenu"]) <= TD_CONFIG["texte_max"]
            else:
                assert T.valider_dessin(c["contenu"]) is not None
    # Chaque joueur sur un album different a chaque etape.
    for k, aff in enumerate(etat["affectations"]):
        if aff is not None:
            assert sorted(aff) == list(range(n)), "deux joueurs sur le meme album"
    if etat["mode"] == "knockoff":
        assert len({json.dumps(al[0]) for al in etat["albums"]}) == 1, "Knock-Off : une seule phrase de depart"
    assert 0 <= etat["hote"] < n


def partie(n, graine):
    rng = random.Random(graine)
    t = 1000.0
    noms = [f"J{i}" for i in range(n)]
    source = rng.choice(["libre", "banque", "mixte", "potes", "nimporte"])
    mode = rng.choice(["normal", "knockoff", "speedrun", "nimporte"])
    vitesse = rng.choice(["flash", "normal", "long", None])
    etapes = rng.choice([None, 1, 2, n - 1, n + 3, "x"])
    etat = T.td_initialiser(noms, t, hote=rng.randrange(n), vitesse=vitesse, source=source,
                            etapes=etapes, mode=mode, rng=rng)
    if mode == "knockoff":
        maxi = n
    elif n % 2:
        maxi = n - 1
    else:
        maxi = n if source in ("banque", "potes") else n - 2
    defaut = min(maxi, TD_CONFIG["speedrun"]["etapes_defaut"]) if mode == "speedrun" else maxi
    attendu = defaut if not isinstance(etapes, int) or not 1 <= etapes <= maxi else etapes
    if mode != "knockoff":
        attendu += attendu % 2
    assert etat["nb_etapes"] == attendu
    assert etat["etape"] == (1 if source in ("banque", "potes") or mode == "knockoff" else 0)
    compteur = [0]

    def marque():
        compteur[0] += 1
        return enc(compteur[0] % 400) + enc(299) + enc(compteur[0] // 400) + enc(1) + enc(77) + enc(77)

    coups = 0
    while etat["phase"] != "fin":
        coups += 1
        if graine % 3 == 0 and etat["phase"] == "etape" and etat["etape"] == 0 and n < 8 and rng.random() < 0.1:
            T.td_ajouter_joueur(etat, f"J{n}", t, rng)
            n += 1
        assert coups < 20000, "partie figee"
        verifier(etat)
        verifier_secret(etat, t)
        t += rng.choice([0.1, 0.5, 2, 5])
        i = rng.randrange(n)
        r = rng.random()
        if r < 0.04:
            T.td_joueur_parti(etat, i, t) if not etat["partis"][i] else T.td_joueur_revenu(etat, i, t)
            continue
        if r < 0.12 and etat["echeance"] is not None:
            T.td_expirer(etat, etat["echeance"] + 0.01)
            t = max(t, (etat["echeance"] or t))
            continue
        if etat["partis"][i]:
            continue
        phase = etat["phase"]
        if phase == "etape":
            nature = T.nature_etape(etat["etape"], etat["mode"])
            if nature == "dessin":
                contenu = dessin_au_hasard(rng, marque())
                if rng.random() < 0.05:
                    contenu = [{"c": 99, "e": 0, "p": "AAAA"}]
            else:
                compteur[0] += 1
                contenu = rng.choice(["", "   ", "n%d " % compteur[0] + "x" * 200,
                                      "phrase numéro %d bien longue" % compteur[0], 42])
            typ = "td_brouillon" if rng.random() < 0.3 else "td_contribuer"
            avant = list(etat["envoyes"])
            T.td_action(etat, i, {"type": typ, "contenu": contenu, "auto": rng.random() < 0.1}, t)
            if typ == "td_contribuer" and avant[i] and etat["phase"] == "etape":
                assert etat["envoyes"][i]
        elif phase == "pret":
            j = etat["hote"] if rng.random() < 0.7 else i
            T.td_action(etat, j, {"type": "td_reveler", "auto": rng.random() < 0.3}, t)
        elif phase in ("revelation", "resultat_album"):
            j = etat["hote"] if rng.random() < 0.8 else i
            typ = rng.choice(["td_suivant", "td_suivant", "td_auto", "td_reaction"])
            ev = T.td_action(etat, j, {"type": typ, "actif": rng.random() < 0.5, "emoji": "😂",
                                       "album": rng.choice([0, 1, "x"]), "cible": rng.randrange(-1, 9)}, t)
            if etat["phase"] == "revelation":
                rv = etat["revelation"]
                assert all(0 <= k < rv["montre"] and etat["albums"][rv["album"]][k]["auteur"] not in (None, q)
                           for k, q in rv["reactions"]) and len(rv["reactions"]) == len({tuple(x) for x in rv["reactions"]})
            if typ == "td_reaction":
                assert all(e["msg"]["type"] == "td_reaction" for e in ev)
        elif phase == "vote_final":
            cands = T._candidats_final(etat)
            a, k = rng.choice(cands) if rng.random() < 0.9 else (0, 99)
            avant = dict(etat["votes_final"])
            T.td_action(etat, i, {"type": "td_voter", "album": a, "cible": k}, t)
            if etat["phase"] == "vote_final" and 0 <= k < len(etat["albums"][a]) \
                    and etat["albums"][a][k]["auteur"] == i:
                assert etat["votes_final"].get(str(i)) == avant.get(str(i)), "vote pour son propre dessin accepte"
    verifier(etat)
    verifier_secret(etat, t)
    # Fin : un resultat par album, et des gorgees coherentes.
    assert len(etat["resultats"]) == n
    if mode != "knockoff":
        assert all(al[-1]["type"] == "texte" for al in etat["albums"]), "un album finit sur un dessin"
    assert len({a for a, _ in T._candidats_final(etat)}) == len(T._candidats_final(etat)) == n, "un dessin par album"
    assert sum(etat["retards"]) == sum(g["raison"] == "retard" for g in etat["gorgees"])
    mult = TD_CONFIG["vitesses"][etat["vitesse"]]["multiplicateur"]
    for g in etat["gorgees"]:
        base = TD_CONFIG["gorgees"][g["raison"] if g["raison"] != "retard" else "retard"]
        assert g["n"] == max(1, int(base * mult + 0.5))
        assert (g["sens"] == "boit") == (g["raison"] in ("retard", "mal_compris"))
    for r in etat["resultats"]:
        album = etat["albums"][r["album"]]
        for k in r["gagnants"]:
            assert album[k]["auteur"] is not None
    pub = T.td_etat_public(etat, t)
    assert pub["final"] is not None and pub["resultats"] is not None
    return etat


def scenario_simple():
    """3 joueurs, tout le monde joue le jeu : rotation exacte et secret."""
    t = 0.0
    e = T.td_initialiser(["A", "B", "C"], t, hote=1, source="libre")
    assert e["nb_etapes"] == 2
    for i in range(3):
        assert T.td_tache(e, i)["nature"] == "phrase"
        T.td_action(e, i, {"type": "td_contribuer", "contenu": f"phrase de {i}"}, t)
    assert e["etape"] == 1
    # A l etape 1, le joueur 0 dessine la phrase de l album 1 (celle de B).
    assert T.td_tache(e, 0) ["modele"] == "phrase de 1"
    assert "phrase de" not in json.dumps(T.td_etat_public(e, t))
    d = [{"c": 1, "e": 1, "p": enc(10) + enc(10) + enc(20) + enc(20)}]
    for i in range(3):
        T.td_action(e, i, {"type": "td_contribuer", "contenu": d}, t)
    assert e["etape"] == 2 and T.td_tache(e, 0)["modele"] == d
    T.td_action(e, 0, {"type": "td_contribuer", "contenu": "un truc"}, t)
    ev = T.td_action(e, 0, {"type": "td_contribuer", "contenu": "encore"}, t)
    assert ev and ev[0]["msg"]["type"] == "erreur", "une seule contribution par etape"
    T.td_action(e, 1, {"type": "td_brouillon", "contenu": "brouillon de B"}, t)
    ev = T.td_expirer(e, e["echeance"] + 0.1)
    assert e["phase"] == "pret"
    assert e["albums"][(1 + 2) % 3][2]["contenu"] == "brouillon de B"
    assert e["albums"][(2 + 2) % 3][2]["contenu"] == "..."
    assert [g["joueur"] for g in e["gorgees"]] == [2], "seule la page vide boit, pas le brouillon de B"
    # Seul l hote lance la revelation ; ensuite chacun fait defiler son album (ou l hote).
    assert T.td_action(e, 0, {"type": "td_reveler"}, t)[0]["msg"]["type"] == "erreur"
    T.td_action(e, 1, {"type": "td_reveler"}, t)
    pub = T.td_etat_public(e, t)
    assert len(pub["revelation"]["contributions"]) == 1
    assert "un truc" not in json.dumps(pub)
    assert pub["revelation"]["meneur"] == 0
    assert T.td_action(e, 2, {"type": "td_suivant"}, t)[0]["msg"]["type"] == "erreur"

    def reagir(i, k=None, t=t + 10):
        T.td_action(e, i, {"type": "td_reaction", "emoji": "😂", "album": 0, "cible": k}, t)
    # Album 0 : phrase de A (0), dessin de C (2), texte de B (1).
    reagir(0)                              # sur sa propre phrase : ne compte pas
    reagir(2)
    T.td_action(e, 0, {"type": "td_suivant"}, t)
    for i, tt in ((0, 1), (1, 1), (1, 3), (2, 3)):
        reagir(i, 1, t + 10 + tt)
    T.td_action(e, 1, {"type": "td_suivant"}, t)
    reagir(0, 7, t + 19)                   # contribution pas encore devoilee : compte pour la derniere
    assert e["revelation"]["reactions"] == [[0, 2], [1, 0], [1, 1], [2, 0]]
    T.td_action(e, 0, {"type": "td_suivant"}, t)
    assert e["phase"] == "resultat_album" and e["resultats"][0]["gagnants"] == [1]
    assert e["resultats"][0]["votes"] == {"0": 1, "1": 2, "2": 1}
    assert e["gorgees"][-1] == {"joueur": 2, "n": 2, "sens": "distribue", "raison": "meilleur_album"}
    print("  scenario a 3 joueurs : ok")


def scenario_jamais_sa_phrase():
    """De 3 a 8 joueurs, avec ou sans retardataire : personne ne recoit sa propre phrase, ni son album."""
    for mode in ("normal", "speedrun"):
        for source in ("libre", "mixte"):
            for n in range(3, 9):
                for tard in ((0, 1) if n < 8 else (0,)):
                    e = T.td_initialiser([f"J{i}" for i in range(n)], 0.0, mode=mode, source=source)
                    if tard:
                        T.td_ajouter_joueur(e, "Tard", 0.0)
                    while e["phase"] == "etape":
                        k = e["etape"]
                        for i in range(n + tard):
                            if k == 1:
                                assert T.td_tache(e, i)["modele"] != f"phrase de {i}", "il dessine sa propre phrase"
                            contenu = [] if T.nature_etape(k) == "dessin" else f"phrase de {i}" if k == 0 else "suite"
                            T.td_action(e, i, {"type": "td_contribuer", "contenu": contenu}, 0.0)
                    for album in e["albums"]:
                        auteurs = [c["auteur"] for c in album]
                        assert len(set(auteurs)) == len(auteurs) and album[-1]["type"] == "texte"
    print("  Jamais sa propre phrase : ok")


def scenario_knockoff():
    """Knock-Off : meme phrase partout, copies de memoire, de moins en moins de temps."""
    t = 0.0
    e = T.td_initialiser(["A", "B", "C", "D"], t, mode="knockoff", vitesse="normal", source="libre")
    assert e["source"] == "banque" and e["etape"] == 1 and e["nb_etapes"] == 4
    phrase = e["albums"][0][0]["contenu"]
    assert all(al[0]["contenu"] == phrase for al in e["albums"])
    assert T.td_tache(e, 2, t)["modele"] == phrase and not T.td_tache(e, 2, t)["copie"]
    v = TD_CONFIG["vitesses"]["normal"]
    assert e["fin_etape"] - t == v["dessin"]
    durees = []
    for k in range(1, 5):
        debut = t
        d = [{"c": k, "e": 0, "p": enc(k) + enc(k) + enc(50 + k) + enc(60)}]
        for i in range(4):
            T.td_action(e, i, {"type": "td_contribuer", "contenu": d}, t)
        if k < 4:
            assert e["etape"] == k + 1
            durees.append(e["fin_etape"] - t - v["visionnage"])
            tache = T.td_tache(e, 0, t + 1)
            assert tache["copie"] and tache["nature"] == "dessin" and tache["modele"] == d
            assert 0 < tache["vision"] <= v["visionnage"]
            # Le temps de visionnage passe : le modele n est plus envoye.
            tard = T.td_tache(e, 0, e["fin_vision"] + 0.1)
            assert tard["modele"] is None and tard["vision"] == 0
            assert "phrase" not in json.dumps(tard)
    assert durees == sorted(durees, reverse=True) and min(durees) >= TD_CONFIG["knockoff"]["minimum"]
    assert e["phase"] == "pret"
    assert all(al[k]["type"] == "dessin" for al in e["albums"] for k in range(1, 5))
    print("  Knock-Off : ok", [round(x) for x in durees])


def scenario_speedrun():
    """Speedrun : minuteurs courts, peu d etapes, repartition au hasard sans repasser."""
    for n in range(3, 9):
        for graine in range(30):
            rng = random.Random(graine)
            e = T.td_initialiser([f"J{i}" for i in range(n)], 0.0, mode="speedrun", vitesse="flash",
                                 etapes=n - 2 + n % 2, rng=rng)
            assert e["fin_etape"] == TD_CONFIG["vitesses"]["flash"]["speedrun_phrase"]
            for k in range(e["nb_etapes"] + 1):
                for i in range(n):
                    T.td_action(e, i, {"type": "td_contribuer", "contenu": "x%d %d" % (k, i)
                                       if T.nature_etape(e["etape"], "speedrun") != "dessin" else []}, 0.0)
            assert e["phase"] == "pret"
            for album in e["albums"]:
                auteurs = [c["auteur"] for c in album]
                assert len(auteurs) == n - (n % 2 == 0), "tout le monde, sauf un a nombre pair"
                assert len(set(auteurs)) == len(auteurs), "chacun une fois au plus par album"
    e = T.td_initialiser(["A", "B", "C", "D", "E", "F", "G", "H"], 0.0, mode="speedrun")
    assert e["nb_etapes"] == TD_CONFIG["speedrun"]["etapes_defaut"]
    print("  Speedrun : ok")


def scenario_envoi_en_retard():
    """Un envoi de l etape d avant, arrive trop tard, ne compte pas pour l etape suivante."""
    e = T.td_initialiser(["A", "B", "C"], 0.0, mode="knockoff")
    t1 = [{"c": 0, "e": 0, "p": enc(1) + enc(1)}]
    for i in range(3):
        T.td_action(e, i, {"type": "td_contribuer", "etape": 1, "contenu": t1}, 1.0)
    assert e["etape"] == 2
    for genre in ("td_contribuer", "td_brouillon"):
        T.td_action(e, 0, {"type": genre, "etape": 1, "contenu": t1}, 1.1)
    assert not e["envoyes"][0] and e["brouillons"][0] is None
    T.td_action(e, 0, {"type": "td_contribuer", "contenu": t1}, 1.2)      # vieille page : sans etape
    assert e["envoyes"][0]
    assert T.valider_dessin([{"c": 0, "e": 0, "p": "AAA\n"}]) is None
    T.td_initialiser(["A", "B", "C"], 0.0, vitesse=["flash"])             # reglage absurde : defaut
    print("  Envoi en retard : ok")


def scenario_coupures():
    """L hote pose son telephone, un autre se reconnecte en boucle : la partie avance quand meme."""
    e = T.td_initialiser(["A", "B", "C"], 0.0, hote=0, source="banque")
    t = 0.0
    while e["phase"] == "etape":
        T.td_joueur_parti(e, 1, t)
        T.td_joueur_revenu(e, 1, t + 1)
        t += 5
        T.td_expirer(e, t)
        assert t < 400, "les reconnexions en boucle repoussent la fin de l etape"
    relais = TD_CONFIG["revelation"]["relais"]
    for typ in ("td_reveler", "td_suivant"):
        # A (l hote, et le meneur du premier album) ne touche plus a rien.
        assert T.td_action(e, 2, {"type": typ}, t)[0]["msg"]["type"] == "erreur"
        t += relais + 1
        T.td_expirer(e, t)
        assert T.td_etat_public(e, t)["relais"] and T.td_prochaine_echeance(e) is None
        T.td_action(e, 2, {"type": typ}, t)
        assert not e["relais"], "un appui, et la main revient au meneur"
    assert e["phase"] == "revelation" and e["revelation"]["montre"] == 2
    print("  coupures et hote endormi : ok")


def scenario_retardataire():
    etat = T.td_initialiser(["A", "B", "C"], 0.0, source="libre", rng=random.Random(4))
    etat["fin_etape"], etat["echeance"] = 5.0, 7.5
    T.td_ajouter_joueur(etat, "Tard", 0.0)
    assert etat["fin_etape"] == TD_CONFIG["delai_arrivee"], "le temps d ecrire sa phrase"
    for i in range(4):
        T.td_action(etat, i, {"type": "td_contribuer", "contenu": "phrase %d" % i}, 1.0)
    assert etat["etape"] == 1 and len(etat["albums"]) == 4
    assert T.td_tache(etat, 3, 1.0)["modele"].startswith("phrase")
    # Celui qui regarde (index 4) ne peut que reagir et voter a la fin.
    assert T.td_action(etat, 4, {"type": "td_contribuer", "contenu": "x"}, 1.0) == []
    while etat["phase"] == "etape":
        T.td_expirer(etat, etat["echeance"] + 0.01)
    T.td_action(etat, 0, {"type": "td_reveler"}, 9.0)
    assert T.td_action(etat, 4, {"type": "td_suivant"}, 9.0) == [], "il ne fait pas defiler"
    T.td_action(etat, 4, {"type": "td_reaction", "emoji": TD_CONFIG["reactions"][0]}, 9.0)
    while etat["phase"] == "revelation":
        T.td_action(etat, 0, {"type": "td_suivant"}, 9.0)
    assert etat["phase"] == "resultat_album" and sum(etat["resultats"][0]["votes"].values()) == 1, "sa reaction compte"
    while etat["phase"] in ("revelation", "resultat_album"):
        T.td_action(etat, 0, {"type": "td_suivant"}, 9.0)
    a, k = T._candidats_final(etat)[0]
    T.td_action(etat, 4, {"type": "td_voter", "album": a, "cible": k}, 9.0)
    assert etat["phase"] == "vote_final" and "4" in etat["votes_final"], "il vote, on ne l attend pas"
    print("  ok    retardataire et vote du public")


def scenario_pages_vides():
    """A zero, un dessin commence ne coute rien ; une page vide coute une gorgee (tous les modes)."""
    d = [{"c": 1, "e": 1, "p": enc(10) + enc(10)}]
    gomme = [{"c": T.GOMME, "e": 1, "p": enc(10) + enc(10)}]
    for mode in TD_CONFIG["modes"]:
        e = T.td_initialiser(["A", "B", "C", "D"], 0.0, mode=mode, source="banque")
        for i, c in enumerate((d, [], gomme)):
            T.td_action(e, i, {"type": "td_contribuer", "contenu": c, "auto": True}, 1.0)
        assert [g["joueur"] for g in e["gorgees"]] == [1, 2], (mode, e["gorgees"])
    print("  Pages vides : ok")


def scenario_potes():
    """Phrases « entre potes » : chaque prenom est le heros d un album, tout tient dans la limite."""
    noms = ["Alexandre-Maximilien XII"[:24], "B{a}", "Chloé", "D"]
    for g in range(40):
        e = T.td_initialiser(noms, 0.0, source="potes", rng=random.Random(g))
        phrases = [al[0]["contenu"] for al in e["albums"]]
        assert e["etape"] == 1 and len(set(phrases)) == 4 and all("{b}" not in p for p in phrases)
        assert any("Alexandre" in p for p in phrases) and any("Chlo" in p for p in phrases)
    for p in T.PHRASES_POTES:
        assert "{a}" in p and " de {" not in p and " que {" not in p
        assert len(p.replace("{a}", "x" * 16).replace("{b}", "x" * 16)) <= TD_CONFIG["texte_max"], p
    print("  Entre potes : ok")


def scenario_vote_final():
    """Un dessin par album : le plus mal compris, jamais une page blanche s il y a mieux."""
    d = [{"c": 1, "e": 1, "p": enc(10) + enc(10)}]
    e = T.td_initialiser(["A", "B", "C", "D"], 0.0, source="libre")
    bons, faux = ["un chat noir", "un chat noir !", "une fusee"], ["un chat noir", "un camion", "un camion"]
    for a, album in enumerate(e["albums"]):
        textes = faux if a % 2 else bons
        for k in range(5):
            album.append({"auteur": (a + k) % 4, "type": "dessin" if k % 2 else "texte", "auto": False,
                          "contenu": d if k % 2 else textes[k // 2]})
    assert T._candidats_final(e) == [[0, 3], [1, 1], [2, 3], [3, 1]], T._candidats_final(e)
    e["albums"][0][3]["contenu"] = []
    assert T._candidats_final(e)[0] == [0, 1]
    print("  Vote final : ok")


def main():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    scenario_simple()
    scenario_jamais_sa_phrase()
    scenario_knockoff()
    scenario_speedrun()
    scenario_envoi_en_retard()
    scenario_coupures()
    scenario_retardataire()
    scenario_pages_vides()
    scenario_vote_final()
    scenario_potes()
    for g in range(nb):
        partie(3 + g % 6, g)
    print(f"  {nb} parties au hasard (3 a 8 joueurs) : ok")
    print("OK")


if __name__ == "__main__":
    main()
