"""
La Bombe : le dictionnaire, les regles, le secret de la meche, puis le vrai serveur sans reseau.

Usage : python tests/bombe_essai.py [nombre de parties au hasard]
"""
import asyncio
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import bombe as B
import bombe_mots as M
import serveur
from jeux import classement, objets

ECHECS = []


def verifier(ok, quoi):
    print(("  ok  " if ok else "  ECHEC  ") + quoi)
    if not ok:
        ECHECS.append(quoi)


def noms(n):
    return [f"J{i}" for i in range(n)]


def mot_pour(etat):
    return M.un_mot(etat["syllabe"], etat["dits"])


def proposer(etat, t, mot=None, i=None, passe=None):
    return B.bo_action(etat, etat["joueur"] if i is None else i,
                       {"type": "bo_proposer", "mot": mot_pour(etat) if mot is None else mot,
                        "passe": etat["passe"] if passe is None else passe}, t)


def allumee(n=4, **options):
    etat = B.bo_initialiser(noms(n), 0, **options)
    B.bo_expirer(etat, etat["echeance"])
    return etat


# =============================================================
def essai_dictionnaire():
    print("Le dictionnaire")
    oui = ["Bière", "BIERES", "chantâmes", "cœur", "coeur", "arc-en-ciel", "aujourd’hui", "chevaux", "finissons", "week-end",
           "apéro", "kiffer", "covid", "abaca", "zythums"]
    verifier(all(M.existe(M.reduire(m)) for m in oui), "accents, pluriels, conjugaisons, tirets et argot acceptes")
    verifier(not any(M.existe(M.reduire(m)) for m in ("blazut", "xx", "", "chat chien poule", "42", "é" * 40, "a\nb", "日本語")), "le reste refuse")
    tous = M.bloc().decode().split()
    verifier(all(M.existe(m) for m in tous[::97]) and tous == sorted(set(tous)), f"{len(tous)} mots, retrouves un par un")
    verifier(all(s.lower() in M.reduire(m) and M.existe(M.reduire(m)) for s, mots in M.EXEMPLES.items() for m in mots),
             f"{len(M.EXEMPLES)} syllabes, tous leurs exemples sont acceptes")
    b = M.bloc()
    verifier(min(b.count(s.lower().encode()) for s in M.EXEMPLES) >= 100, "aucune syllabe a moins de 100 mots possibles")


def essai_regles():
    print("Les regles")
    etat = B.bo_initialiser(noms(4), 0)
    verifier(etat["phase"] == "depart" and B.bo_etat_public(etat, 0)["syllabe"] is None, "pas de syllabe avant l allumage")
    B.bo_expirer(etat, 100)
    j, t = etat["joueur"], 101
    etat["syllabe"] = "TION"
    ev = proposer(etat, t, "maison")
    verifier(ev[0]["msg"]["type"] == "bo_rate" and ev[0]["a"] is None and etat["joueur"] == j, "sans la syllabe : refuse, la table le voit")
    verifier("dictionnaire" in proposer(etat, t, "blationzut")[0]["msg"]["raison"], "mot invente refuse")
    v = etat["version"]
    verifier(proposer(etat, t, "station", i=(j + 1) % 4) == [] and proposer(etat, t, "station", passe=99) == [] and etat["version"] == v,
             "ni un autre joueur, ni un mot parti trop tard")
    ev = proposer(etat, t, "Station")
    verifier(etat["joueur"] == (j + 1) % 4 and etat["points"][j] == 1 and etat["syllabe"] != "TION" and ev[0]["msg"]["mot"] == "station",
             "mot accepte : 1 point, la bombe passe, nouvelle syllabe")
    etat["syllabe"] = "TION"
    verifier(proposer(etat, t, "STATION")[0]["msg"]["raison"] == "déjà dit", "un mot ne sert qu une fois")
    k = etat["joueur"]
    proposer(etat, t, "révolution")
    verifier(etat["points"][k] == 2, "mot long : 2 points")

    for x in ("explose_a", "limite"):
        etat[x] = t + 1
    etat["quitte_a"] = None
    j = etat["joueur"]
    avant = list(etat["points"])
    ev = B.bo_expirer(etat, t + 1.05)
    verifier(etat["phase"] == "explosion" and etat["gorgees"][j] == 3 and etat["points"] == [p + 3 * (i != j) for i, p in enumerate(avant)],
             "explosion : 3 gorgees, 3 points aux autres")
    verifier(proposer(etat, t + 1.1, "station") == [], "trop tard apres l explosion")
    B.bo_expirer(etat, etat["echeance"])
    verifier(etat["phase"] == "meche" and etat["joueur"] == j and etat["bombe"] == 2, "celui qui a explose rallume la suivante")

    # La grace : qui recoit la bombe a l instant de l explosion a le temps d ecrire.
    etat["explose_a"] = t + 200
    etat["limite"] = t + 208
    proposer(etat, t + 199.9)
    verifier(t + 202 < etat["explose_a"] <= t + 205, "la bombe n explose pas dans la main de qui vient de la recevoir")
    for x in (202, 204.9, 207):
        proposer(etat, t + x)
    verifier(etat["explose_a"] <= t + 208, "mais se la passer tres vite ne la retient pas sans fin")

    etat = allumee()
    proposer(etat, etat["explose_a"])
    verifier(etat["phase"] == "explosion" and not etat["dits"], "un mot arrive a l heure de l explosion ne sauve pas")

    etat = allumee(doses={"explosion": 1, "toutes": 2, "fin_dernier": 0})
    j, bu = etat["joueur"], []
    for _ in range(4):
        etat["joueur"] = j
        B.bo_expirer(etat, etat["explose_a"])
        bu.append(etat["resultat"]["boit"])
        B.bo_expirer(etat, etat["echeance"])
    verifier(bu == [0, 1, 0, 1], "dose « une explosion sur deux »")
    for faux in (None, True, "15", 7, [], {}, 10.5):
        assert B.bo_initialiser(noms(3), 0, bombes=faux, deja=["TION", "XXX"], doses=faux)["nb_bombes"] == 15


def essai_absents():
    print("Les absents et les retardataires")
    etat = allumee()
    j = etat["joueur"]
    t = etat["allumee_a"] + 1
    B.bo_joueur_parti(etat, (j + 1) % 4, t)
    proposer(etat, t)
    verifier(etat["joueur"] == (j + 2) % 4, "la bombe saute un absent")
    k = etat["joueur"]
    B.bo_joueur_parti(etat, k, t)
    etat["explose_a"] = t + 3
    B.bo_expirer(etat, t + 3)
    verifier(etat["phase"] == "explosion" and etat["resultat"]["joueur"] == k, "couper son telephone ne sauve pas de l explosion")
    B.bo_expirer(etat, etat["echeance"])
    verifier(etat["joueur"] == (k + 1) % 4, "un absent ne rallume pas la suivante")
    k, t = etat["joueur"], etat["allumee_a"]
    for x in range(20):                      # un wifi qui saute sans arret ne retient rien
        B.bo_joueur_parti(etat, k, t + x * 0.1)
        B.bo_joueur_revenu(etat, k, t + x * 0.1)
    verifier(B.bo_prochaine_echeance(etat) == etat["explose_a"], "un va-et-vient ne change rien a la meche")
    B.bo_joueur_parti(etat, k, t + 2)
    p = etat["passe"]
    B.bo_expirer(etat, t + 2 + B._D["absent"])
    verifier(etat["joueur"] != k and etat["passe"] == p + 1, "parti pour de bon : la bombe passe au suivant")

    etat = allumee()
    for i in range(4):
        B.bo_joueur_parti(etat, i, 10)
    B.bo_joueur_revenu(etat, 0, 5000)
    B.bo_expirer(etat, 5000)
    verifier(etat["phase"] == "meche" and etat["joueur"] == 0 and etat["explose_a"] >= 5003,
             "table deserte : la bombe n explose pas au nez du premier qui revient")

    etat = allumee()
    etat["points"] = [5, 2, 9, 7]
    etat["partis"][1] = True
    B.bo_ajouter_joueur(etat, "Tard")
    verifier(etat["points"][4] == 5, "un retardataire part au niveau du dernier des presents")
    etat["joueur"] = 3
    proposer(etat, 8)
    verifier(etat["joueur"] == 4, "et recoit la bombe a son tour")


def essai_secret():
    print("Le secret de la meche")
    # Deux parties identiques, l une sur le point d exploser : rien de ce qui sort ne doit differer.
    random.seed(4)
    etat = allumee()
    jumeau = json.loads(json.dumps(etat))
    etat["explose_a"], etat["limite"] = 1000, 1008
    jumeau["explose_a"], jumeau["limite"] = 7, 15
    pareil = True
    for t in (6.1, 6.5, 6.9):
        sorties = []
        for e in (etat, jumeau):
            random.seed(t)
            ev = proposer(e, t, "faux") + proposer(e, t)
            sorties.append(json.dumps([ev, B.bo_frappe(e, e["joueur"], "sta"), B.bo_etat_public(e, t)]))
        pareil &= sorties[0] == sorties[1]
    verifier(pareil, "meme etat public et memes messages, qu elle explose dans 1 s ou dans 1000")
    verifier(B.bo_etat_public(etat, 7)["delai"] is None and not {"explose_a", "limite", "quitte_a", "echeance"} & set(B.bo_etat_public(etat, 7)),
             "aucun chrono pendant la meche")


def essai_hasard(nb):
    print("Parties au hasard")
    explosions = passes = 0
    for g in range(nb):
        random.seed(g)
        n = random.randint(3, 12)
        etat, t = B.bo_initialiser(noms(n), 0, bombes=random.choice([10, 15, 20])), 0.0
        while etat["phase"] != "fin":
            t += random.uniform(0.2, 3)
            r, n = random.random(), etat["nb_joueurs"]
            if r < 0.03:
                B.bo_joueur_parti(etat, random.randrange(n), t)
            elif r < 0.09:
                B.bo_joueur_revenu(etat, random.randrange(n), t)
            elif r < 0.095 and n < 12:
                B.bo_ajouter_joueur(etat, f"J{n}")
            elif r < 0.1:
                B.bo_objet(etat, etat["joueur"], random.randrange(n), t)
            elif r < 0.101:
                B.bo_arreter(etat, random.random() < 0.3)
            elif r < 0.6 and etat["phase"] == "meche":
                proposer(etat, t, random.choice([None, None, "zut", etat["syllabe"], "", 3, ["a"], "x" * 500]))
            B.bo_expirer(etat, t)
            json.dumps(B.bo_etat_public(etat, t), allow_nan=False)
            assert etat["phase"] == "fin" or B.bo_prochaine_echeance(etat) > t
            assert all(len(etat[c]) == etat["nb_joueurs"] for c in ("noms", "partis", "points", "mots", "explosions", "gorgees"))
            assert len(set(etat["dits"])) == len(etat["dits"]) == sum(etat["mots"])
            assert t < 3600, "partie sans fin"
        f = etat["final"]
        assert sorted(f["classement"]) == list(range(etat["nb_joueurs"])) and f["gagnants"]
        explosions += sum(etat["explosions"])
        passes += etat["passe"]
    verifier(True, f"{nb} parties, {explosions} explosions, {passes} mains")


# =============================================================
class FauxWS:
    def __init__(self):
        self.query_params, self.recus = {}, []

    async def send_text(self, t):
        self.recus.append(json.loads(t))

    async def close(self, code=1000):
        pass


async def essai_serveur():
    print("Le vrai serveur")
    code = "BOUM"
    salon = serveur.salons[code] = serveur.nouveau_salon()
    async with serveur.verrou(salon):
        for i in range(4):
            await serveur.arrivee(code, salon, FauxWS(), f"J{i}")
        await serveur.lancer_jeu(code, "bombe", {"type": "bo_demarrer", "bombes": 10})
        assert classement.ouvrir(code)
    etat = salon["etat"]
    recu = []

    async def fin(c, r):
        recu.append(r)
    classement.brancher_fin(fin)

    async def agir(i, m):
        async with serveur.verrou(salon):
            await serveur.traiter_message(code, salon["joueurs"][i], m)

    async def avancer():
        etat["echeance"] = 0
        async with serveur.verrou(salon):
            serveur.bo_programmer(code)
        await asyncio.sleep(0.15)
    await avancer()
    verifier(etat["phase"] == "meche", "le minuteur allume la bombe")
    j = etat["joueur"]
    ws = [x["ws"] for x in salon["joueurs"]]
    await agir(j, {"type": "bo_frappe", "texte": "<b>sta"})
    await agir((j + 1) % 4, {"type": "bo_frappe", "texte": "intrus"})
    frappes = [[m for m in w.recus if m["type"] == "bo_frappe"] for w in ws]
    verifier([len(f) for f in frappes] == [int(i != j) for i in range(4)] and frappes[(j + 1) % 4][0]["texte"] == "bsta",
             "la frappe de celui qui tient la bombe part aux autres, nettoyee")
    refus = await objets.jouer(code, (j + 1) % 4, "bombe_patate", j)
    verifier(isinstance(refus, str) and await objets.jouer(code, j, "bombe_patate", j) == "Choisis un autre joueur.",
             "Patate chaude refusee sans la bombe, et sur soi")
    async with serveur.verrou(salon):
        ok = await objets.jouer(code, j, "bombe_patate", f"J{(j + 2) % 4}")
    verifier(ok is None and etat["joueur"] == (j + 2) % 4 and etat["points"][j] == 0, "Patate chaude : la bombe change de mains, sans point")
    await agir(etat["joueur"], {"type": "bo_proposer", "mot": mot_pour(etat), "passe": etat["passe"]})
    async with serveur.verrou(salon):
        await classement.arreter(code)
    verifier(etat["phase"] == "meche" and etat["nb_bombes"] == etat["bombe"] and not recu, "temps ecoule : la bombe en cours va au bout")
    perdant = etat["joueur"]
    import time
    etat["explose_a"] = time.time()
    async with serveur.verrou(salon):
        serveur.bo_programmer(code)
    await asyncio.sleep(0.15)
    verifier(etat["phase"] == "explosion", "elle explose a l heure")
    await avancer()
    lignes = recu[0]["classement"] if recu else []
    verifier(len(recu) == 1 and [x["place"] for x in lignes][0] == 1 and lignes[-1]["index"] == perdant, "classement envoye une fois")
    texte = json.dumps([w.recus for w in ws])
    verifier(not any(c in texte for c in ('"explose_a"', '"limite"', '"quitte_a"', '"echeance"')), "rien de la meche n est parti vers un telephone")
    serveur.arreter_minuteurs(salon)


if __name__ == "__main__":
    essai_dictionnaire()
    essai_regles()
    essai_absents()
    essai_secret()
    essai_hasard(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
    asyncio.run(essai_serveur())
    print(f"\n{len(ECHECS)} echec(s)" if ECHECS else "\nTout est bon.")
    sys.exit(1 if ECHECS else 0)
