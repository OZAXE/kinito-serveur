"""
Essai du Baratin, hors ligne : la banque de questions, les regles sur des cas
faits a la main, puis des centaines de parties au hasard (textes absurdes,
absents, retardataires, delais depasses), de 3 a 12 joueurs. A CHAQUE etape,
rien de ce qu un joueur recoit ne doit trahir la vraie reponse, un auteur ou
un vote avant la revelation. Enfin l objet « Le tuyau » sur le vrai serveur.
Usage : python tests/baratin_essai.py [nombre de parties]
"""
import asyncio
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import baratin as B
from baratin_questions import BA_CATEGORIES, BA_REPONSE_MAX, QUESTIONS, SOURCES, est_vraie, pareil

SECRETS = {"mensonges", "trouveurs", "auteurs", "tirage", "votes", "envois", "instants", "barrees", "vraie", "deja", "trouve", "mienne"}


# =============================================================
# BANQUE
# =============================================================
def essai_banque():
    vues = set()
    for q in QUESTIONS:
        cat, texte, vraie, variantes, maison, info, source = q
        assert cat in BA_CATEGORIES and source in SOURCES and info, q
        assert "..." in texte and texte not in vues, q
        vues.add(texte)
        assert B.presenter(vraie) and len(vraie) <= BA_REPONSE_MAX, q
        assert len(maison) == 3 and not any(est_vraie(q, m) for m in maison), q
        assert not any(pareil(a, b) for i, a in enumerate(maison) for b in maison[i + 1:]), q
        for v in [vraie] + variantes:
            assert est_vraie(q, v) and est_vraie(q, v.upper() + " !"), (q, v)
        assert "—" not in repr(q), q
    for cat in BA_CATEGORIES:
        assert sum(q[0] == cat for q in QUESTIONS) >= 15, "assez de questions pour une partie longue : " + cat


# =============================================================
# CAS A LA MAIN
# =============================================================
Q = ["science", "Le ciel est ...", "bleu", ["azur"], ["en carton", "à vendre", "fermé le lundi"], "Info.", "ignobel"]


def table(n, **options):
    e = B.ba_initialiser([f"J{i}" for i in range(n)], 0, manches=5, **options)
    e["tirage"][0] = list(Q)
    return e


def ecrire(e, i, texte, t=1):
    return B.ba_action(e, i, {"type": "ba_ecrire", "texte": texte}, t)


def voter(e, i, texte, t=5):
    k = next(k for k, r in enumerate(e["reponses"]) if r["texte"] == texte)
    return B.ba_action(e, i, {"type": "ba_voter", "choix": k}, t)


def refus(ev, i):
    return len(ev) == 1 and ev[0]["a"] == i and ev[0]["msg"]["type"] == "erreur"


def essai_manche():
    e = table(5)
    ecrire(e, 0, "  une   crêpe. ", 1)
    ecrire(e, 1, "Une crêpe", 2)
    assert e["mensonges"]["0"] == "Une crêpe", "meme presentation pour tous"
    # J2 ecrit la vraie reponse : on le lui dit, a lui seul, et il doit encore mentir.
    ev = ecrire(e, 2, "BLEU !", 3)
    assert [x["a"] for x in ev] == [2] and ev[0]["msg"]["trouve"] == "Bleu"
    assert B.ba_etat_public(e, 3)["fait"] == [True, True, False, False, False]
    assert refus(ecrire(e, 2, "azur", 3), 2), "la vraie reponse n est pas un mensonge"
    ecrire(e, 2, "vert", 4)
    ecrire(e, 3, "plat", 4)
    ecrire(e, 4, "loin", 4)
    assert e["phase"] == "vote"
    textes = [r["texte"] for r in e["reponses"]]
    assert sorted(textes) == ["Bleu", "Loin", "Plat", "Une crêpe", "Vert"], "deux mensonges pareils n en font qu un"
    assert refus(voter(e, 0, "Une crêpe"), 0) and refus(voter(e, 1, "Une crêpe"), 1), "pas son propre mensonge"
    assert refus(voter(e, 2, "Plat"), 2), "celui qui sait ne vote pas"
    voter(e, 0, "Plat")
    voter(e, 0, "Bleu")          # il change d avis
    voter(e, 1, "Vert")
    voter(e, 3, "Une crêpe")
    voter(e, 4, "Une crêpe")
    assert e["phase"] == "revelation"
    r = e["resultat"]
    assert e["points"] == [4, 2, 4, 0, 0], e["points"]      # J0 : trouvee 2 + pieges 2 ; J2 : ecrite 3 + piege 1
    assert e["gorgees"] == [0, 1, 0, 1, 1] and e["pieges"] == [2, 2, 1, 0, 0]
    assert r["roi"] == 0 and r["distribution"] == {"joueur": 0, "nb": 2, "pour": None}, "a egalite, le premier a avoir ecrit"
    assert r["ecrite_par"] == [2] and r["trouvee_par"] == [0, 2]
    assert B.ba_action(e, 1, {"type": "ba_distribuer", "pour": [0, 0]}, 6) == []
    assert refus(B.ba_action(e, 0, {"type": "ba_distribuer", "pour": [0, 1]}, 6), 0)
    B.ba_action(e, 0, {"type": "ba_distribuer", "pour": [3, 3]}, 6)
    assert e["gorgees"] == [0, 1, 0, 3, 1]
    for i in range(5):
        B.ba_action(e, i, {"type": "ba_suivant"}, 7)
    assert e["phase"] == "ecriture" and e["manche"] == 1 and not e["mensonges"] and not e["reponses"]
    # Un message parti trop tard ne tombe pas dans la question suivante.
    assert refus(B.ba_action(e, 0, {"type": "ba_ecrire", "manche": 1, "texte": "trop tard"}, 8), 0)


def essai_envois():
    e = table(3)
    for texte in ("a1", "b2", "c3"):
        ecrire(e, 0, texte)
    assert refus(ecrire(e, 0, "bleu"), 0) and e["mensonges"]["0"] == "C3" and not e["trouveurs"], "pas d essais sans fin"
    assert refus(ecrire(e, 1, " ... "), 1) and refus(ecrire(e, 1, 12), 1) and refus(ecrire(e, 1, None), 1)
    ecrire(e, 1, "x" * 500)
    assert len(e["mensonges"]["1"]) == BA_REPONSE_MAX


def essai_maison():
    e = table(3)
    ecrire(e, 0, "en carton")
    ecrire(e, 1, "mou")
    ecrire(e, 2, "sucré")
    textes = [r["texte"] for r in e["reponses"]]
    assert len(textes) == B.BA_CONFIG["reponses_min"] and textes.count("En carton") == 1
    maison = next(r["texte"] for r in e["reponses"] if not r["vraie"] and not r["auteurs"])
    for i in range(3):
        voter(e, i, maison)
    assert e["points"] == [0, 0, 0] and e["gorgees"] == [1, 1, 1] and e["resultat"]["roi"] is None
    # Personne n ecrit ni ne vote : chacun boit une fois, la partie avance.
    e = table(3)
    B.ba_expirer(e, 1000)
    assert e["phase"] == "vote" and len(e["reponses"]) == 4
    B.ba_expirer(e, 2000)
    assert e["phase"] == "revelation" and e["gorgees"] == [1, 1, 1]
    # Tous savaient : pas de vote a attendre.
    e = table(3)
    for i in range(3):
        ecrire(e, i, "bleu")
        ecrire(e, i, f"faux {i}")
    assert e["phase"] == "revelation" and e["points"] == [3, 3, 3] and e["gorgees"] == [0, 0, 0]


def essai_doses():
    """Grande Soiree douce : 1 gorgee tous les 2 pieges, le compte continue d une question a l autre."""
    e = table(3, doses={"coups": 2, "sans_reponse": 0})
    for manche in range(2):
        e["tirage"][manche] = list(Q)
        for i in range(3):
            ecrire(e, i, f"faux {i}")
        voter(e, 0, "Faux 1")
        voter(e, 1, "Bleu")
        voter(e, 2, "Bleu")
        assert e["gorgees"] == [manche, 0, 0] and e["eus"] == [manche + 1, 0, 0]
        for i in range(3):
            B.ba_action(e, i, {"type": "ba_suivant"}, 7)


def essai_retardataire():
    e = table(4)
    e["points"] = [6, 2, 3, 0]
    B.ba_joueur_parti(e, 3, 0)
    B.ba_ajouter_joueur(e, "Tard", 1)
    assert e["points"] == [6, 2, 3, 0, 2], "les points du dernier des presents"
    for i in range(3):
        ecrire(e, i, f"faux {i}")
    assert e["phase"] == "ecriture", "on attend aussi le retardataire"
    B.ba_expirer(e, 1000)
    B.ba_joueur_revenu(e, 3, 1001)
    B.ba_expirer(e, 5000)
    assert e["resultat"]["sans_reponse"] == [0, 1, 2], "rien a boire pour qui n a pas pu ecrire"
    B.ba_ajouter_joueur(e, "Plus tard", 5001)
    for i in range(5):
        B.ba_action(e, i, {"type": "ba_suivant"}, 5002)
    assert e["phase"] == "ecriture" and e["manche"] == 1, "un arrivant ne retient pas la table"


def essai_soiree():
    e1 = B.ba_initialiser(["A", "B", "C"], 0, manches=15)
    e2 = B.ba_initialiser(["A", "B", "C"], 0, manches=15, deja=e1["deja"])
    assert not {q[1] for q in e1["tirage"]} & {q[1] for q in e2["tirage"]}, "une question reposee le meme soir"
    deja = None
    for _ in range(30):
        deja = B.ba_initialiser(["A", "B", "C"], 0, manches=15, categories=["bar"], deja=deja)["deja"]


def essai_tuyau():
    for _ in range(200):
        e = table(3)
        assert refus(B.ba_objet(e, 0, 1), 0), "pas pendant l ecriture"
        for i in range(3):
            ecrire(e, i, f"faux {i}")
        ev = B.ba_objet(e, 0, 2)
        barrees = ev[0]["msg"]["barrees"]
        assert [x["a"] for x in ev] == [0] and len(barrees) == B.BA_CONFIG["tuyau"]
        assert not any(e["reponses"][k]["vraie"] or 0 in e["reponses"][k]["auteurs"] for k in barrees)
        assert "barrees" not in json.dumps(B.ba_etat_public(e, 2)) and B.ba_moi(e, 1)["barrees"] == []
        voter(e, 0, "Bleu")
        assert refus(B.ba_objet(e, 0, 3), 0), "trop tard une fois son vote donne"
    assert B.ba_action(e, 1, {"type": "ba_objet"}, 3) == [], "impossible sans passer par l objet"


# =============================================================
# PARTIES AU HASARD
# =============================================================
def cles(o):
    if isinstance(o, dict):
        return set(o) | {c for v in o.values() for c in cles(v)}
    return {c for v in o for c in cles(v)} if isinstance(o, list) else set()


def verifier_secret(e, evenements=()):
    """Avant la revelation : ni la vraie reponse, ni les auteurs, ni les votes."""
    pub = B.ba_etat_public(e, 0)
    json.dumps(pub)
    if e["phase"] in ("ecriture", "vote"):
        assert not cles(pub) & SECRETS, cles(pub) & SECRETS
        assert pub["resultat"] is None and pub["pieges"] is None
        assert set(pub["question"]) == {"categorie", "nom_categorie", "texte"}
        if e["phase"] == "ecriture":
            assert pub["reponses"] == []
        for i in range(e["nb_joueurs"]):
            moi = B.ba_moi(e, i)
            assert (moi["trouve"] is not None) == (i in e["trouveurs"])
            assert moi["mensonge"] == e["mensonges"].get(str(i))
        for x in evenements:
            if x["msg"]["type"] == "ba_moi":
                assert x["a"] == x["msg"]["index"], "chacun ne recoit que sa partie"


def texte_hasard(e, i):
    q = e["tirage"][e["manche"]]
    return random.choice([None, 7, "", "   ", "\n\t", "<b>gras</b>", "é" * 900, q[2], q[2].upper(), random.choice(q[4]),
                          "la même chose", f"mensonge {i}", f"mensonge {random.randrange(99)}", [], {}])


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    e = B.ba_initialiser([f"J{i}" for i in range(n)], t, manches=random.choice([None, 5, 7, 10, "x", True]),
                         categories=random.choice([None, [], ["bar"], ["inconnue"], [3], ["mots", "monde"]]))
    revelations = 0
    for _ in range(4000):
        verifier_secret(e)
        if e["phase"] == "fin":
            break
        assert e["echeance"] is not None
        r, i, avant, points = random.random(), random.randrange(n), e["phase"], list(e["points"])
        ev = []
        if r < 0.05:
            if e["partis"][i]:
                B.ba_joueur_revenu(e, i, t)
            elif sum(not p for p in e["partis"]) > 1:
                B.ba_joueur_parti(e, i, t)
        elif r < 0.06 and n < B.BA_JOUEURS_MAX:
            B.ba_ajouter_joueur(e, f"J{n}", t)
            n += 1
        elif r < 0.10:
            t = e["echeance"] + 0.1
            ev = B.ba_expirer(e, t)
        elif r < 0.12:
            ev = B.ba_objet(e, i, t)
        elif avant == "ecriture":
            ev = B.ba_action(e, i, {"type": "ba_ecrire", "texte": texte_hasard(e, i)}, t)
        elif avant == "vote":
            ev = B.ba_action(e, i, {"type": "ba_voter", "choix": random.choice([None, -1, True, 99, "0"] + list(range(len(e["reponses"]))) * 3)}, t)
        else:
            ev = B.ba_action(e, i, {"type": random.choice(["ba_suivant", "ba_distribuer", "ba_rien", "ba_voter"]),
                                    "pour": random.choice([None, [i, i], [0], [random.randrange(n), random.randrange(n)]])}, t)
        verifier_secret(e, ev)
        t += random.uniform(0, 3)
        if avant in ("ecriture", "vote") and e["phase"] == "revelation":
            revelations += 1
            res = e["resultat"]
            textes = [x["texte"] for x in res["reponses"]]
            assert sum(x["vraie"] for x in res["reponses"]) == 1 and len(textes) == len(set(textes))
            assert not any(a in x["votes"] for x in res["reponses"] for a in x["auteurs"]), "vote pour son mensonge"
            assert [b - a for a, b in zip(points, e["points"])] == res["points"]
            assert min(res["points"]) >= 0 and min(e["gorgees"]) >= 0
    else:
        raise AssertionError("partie figee")
    assert revelations == e["nb_manches"]
    f = e["final"]
    assert sorted(f["classement"]) == list(range(n)) and f["gagnants"] == [j for j in range(n) if e["points"][j] == max(e["points"])]


# =============================================================
# SUR LE VRAI SERVEUR
# =============================================================
class FauxWS:
    def __init__(self):
        self.query_params = {}
        self.recus = []

    async def send_text(self, t):
        self.recus.append(json.loads(t))

    async def close(self, code=1000):
        pass

    def types(self):
        return [m["type"] for m in self.recus]


async def essai_serveur():
    """Lancement, secret sur les vraies connexions, page rechargee, retardataire, puis l objet en Grande Soiree."""
    import grande_soiree
    import serveur
    salons = serveur.salons
    grande_soiree.CONFIG["durees"].update(lancement=0.05, fin_jeu=0.05)
    code, joueurs = "BARA", []

    async def dire(j, genre, **m):
        async with serveur.verrou(salons[code]):
            await serveur.traiter_message(code, j, {"type": genre, **m})

    async def entrer(nom):
        salon = salons.setdefault(code, serveur.nouveau_salon())
        async with serveur.verrou(salon):
            joueurs.append(await serveur.arrivee(code, salon, FauxWS(), nom))

    for nom in ("J0", "J1", "J2"):
        await entrer(nom)
    await dire(joueurs[0], "gs_creer", jeux=["baratin"])
    await dire(joueurs[0], "gs_regler", nb_jeux=4, programme=["baratin"] * 4)
    await dire(joueurs[0], "gs_lancer")
    gs = serveur.couches[code]["gs"].etat
    gs["programme"] = ["baratin"] * 4
    await dire(joueurs[0], "gs_lancer")
    for _ in range(100):
        if gs["phase"] == "jeu":
            break
        await asyncio.sleep(0.05)
    salon = salons[code]
    etat = salon["etat"]
    assert salon["jeu"] == "baratin" and etat["nb_manches"] == 15
    etat["tirage"][0] = list(Q)
    await entrer("Tard")
    assert etat["nb_joueurs"] == 4 and "ba_etat" in joueurs[3]["ws"].types(), "le retardataire joue tout de suite"
    await dire(joueurs[0], "ba_ecrire", texte="bleu")
    for i in range(4):
        await dire(joueurs[i], "ba_ecrire", texte=f"faux {i}")
    assert etat["phase"] == "vote"
    prives = [[m for m in j["ws"].recus if m["type"] == "ba_moi"] for j in joueurs]
    assert all(m["index"] == i for i, l in enumerate(prives) for m in l) and all(prives)
    assert any(m["trouve"] for m in prives[0]) and not any(m["trouve"] for l in prives[1:] for m in l)
    assert not any(m["type"] == "ba_revelation" for j in joueurs for m in j["ws"].recus)
    # L objet : seulement s il est en poche, et pour lui seul.
    await dire(joueurs[1], "gs_objet", objet="baratin_tuyau")
    assert not etat["barrees"]
    gs["j"]["j1"]["objets"] = ["baratin_tuyau"]
    for _ in range(2):
        await dire(joueurs[1], "gs_objet", objet="baratin_tuyau")
    assert len(etat["barrees"]["1"]) == 2 and not gs["j"]["j1"]["objets"]
    assert [sum(bool(m.get("barrees")) for m in j["ws"].recus) for j in joueurs] == [0, 1, 0, 0]
    serveur.arreter_minuteurs(salon)
    for t in list(serveur._minuteurs_couches.values()):
        t.cancel()


if __name__ == "__main__":
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    for essai in (essai_banque, essai_manche, essai_envois, essai_maison, essai_doses, essai_retardataire, essai_soiree, essai_tuyau):
        essai()
        print("  ok  " + essai.__name__)
    for k in range(nb):
        partie(random.Random(k).randint(B.BA_JOUEURS_MIN, B.BA_JOUEURS_MAX), k)
    asyncio.run(essai_serveur())
    print(f"Le Baratin : {len(QUESTIONS)} questions, {nb} parties, serveur et objet OK")
