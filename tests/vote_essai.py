"""
Essais du vote pour le jeu suivant (vote.py) : tirage des jeux, depouillement, et
le vrai serveur sans reseau (vote gagne, partie gardee, depart, fin du temps, lancement).

Usage : python tests/vote_essai.py
"""
import asyncio
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import serveur
import vote

echecs = 0


def verifier(ok, quoi):
    global echecs
    print(("   OK    " if ok else "   ECHEC ") + quoi)
    echecs += not ok


class FauxWS:
    def __init__(self, page="kinito"):
        self.query_params = {"page": page}
        self.recus = []

    async def send_text(self, t):
        self.recus.append(json.loads(t))

    async def close(self, code=1000):
        pass

    def dernier(self, genre):
        return next((m for m in reversed(self.recus) if m["type"] == genre), None)


def essai_regles():
    for n in range(2, 15):
        for graine in range(30):
            c = vote.tirer_jeux(serveur.JEUX, n, "kinito", ["casino", "tournee"], random.Random(graine))
            if "kinito" in c or len(set(c)) != len(c) or any(
                    not serveur.JEUX[j].min_joueurs <= n <= serveur.JEUX[j].max_joueurs for j in c):
                verifier(False, f"tirage à {n} : {c}")
                return
    verifier(True, "jeux tirés : jamais celui en cours, toujours au bon nombre de joueurs")
    c = [vote.tirer_jeux(serveur.JEUX, 4, None, ["casino", "tournee"], random.Random(g)) for g in range(50)]
    verifier(not any({"casino", "tournee"} & set(x) for x in c), "les derniers joués ne reviennent pas tant qu'il y en a d'autres")
    d = vote.depouiller
    jeux = ["a", "b", "c"]
    verifier(d({}, 4, jeux, False)[1] == "personne", "personne ne vote : rien ne change")
    verifier(d({"x": "a", "y": "a"}, 4, jeux, True) == (None, "participation"), "partie en cours, 2 voix sur 4 : on continue")
    verifier(d({"x": "a", "y": "a", "z": "b"}, 4, jeux, True) == ("a", "gagne"), "3 votants sur 4 : le premier gagne")
    verifier(d({"x": "a", "y": "continuer"}, 2, jeux, True) == (None, "continuer"), "égalité avec « on continue » : on continue")
    verifier(d({"x": "b"}, 4, jeux, False) == ("b", "gagne"), "hors partie : une seule voix suffit")


async def table(code, noms):
    serveur.salons[code] = {"joueurs": [], "etat": None}
    out = {}
    for n in noms:
        ws = FauxWS()
        out[n] = (await serveur.arrivee(code, serveur.salons[code], ws, n), ws)
    return out


async def essai_serveur():
    vote.PAUSE = 0
    t = await table("VOTE", ["Max", "Lea", "Zoe"])
    salon = serveur.salons["VOTE"]
    dire = lambda n, m: serveur.traiter_message("VOTE", t[n][0], m)
    await dire("Max", {"type": "demarrer"})
    await dire("Max", {"type": "vote_proposer"})
    v = t["Lea"][1].dernier("vote_ouvert")
    verifier(v and len(v["choix"]) == 3 and v["continuer"] and v["votants"] == 3, "vote ouvert chez tout le monde, avec « on continue »")
    await dire("Lea", {"type": "vote_voter", "id": v["id"], "choix": "n'importe quoi"})
    await dire("Lea", {"type": "vote_voter", "id": v["id"], "choix": ["liste"]})
    await dire("Lea", {"type": "vote_voter", "id": v["id"] + 1, "choix": "continuer"})
    verifier(not salon["vote"]["voix"], "voix de travers ignorées")
    a, b = v["choix"][0]["jeu"], v["choix"][1]["jeu"]
    await dire("Lea", {"type": "vote_voter", "id": v["id"], "choix": b})
    await dire("Lea", {"type": "vote_voter", "id": v["id"], "choix": a})
    e = t["Max"][1].dernier("vote_etat")
    verifier(e["voix"] == 1 and "choix" not in e, "on peut changer d'avis, et on ne voit que le nombre de votes")
    await dire("Max", {"type": "vote_voter", "id": v["id"], "choix": a})
    await serveur.depart("VOTE", t["Zoe"][0], t["Zoe"][1])
    f = t["Max"][1].dernier("vote_fin")
    verifier(f and f["gagnant"] == a and salon["etat"] is None and salon["choix"] == a, "Zoé s'en va, tous les autres ont voté : le gagnant attend, la partie est arrêtée")
    # Hors partie : pas de « on continue » ; fin du temps
    vote.DUREE = 0.2
    await dire("Max", {"type": "vote_proposer"})
    v = t["Lea"][1].dernier("vote_ouvert")
    verifier(not v["continuer"], "en salle d'attente, pas de « on continue »")
    await dire("Lea", {"type": "vote_voter", "id": v["id"], "choix": v["choix"][1]["jeu"]})
    await asyncio.sleep(0.5)
    verifier(t["Max"][1].dernier("vote_fin")["gagnant"] == v["choix"][1]["jeu"] and "vote" not in salon, "fin du temps : la seule voix gagne")
    # Un jeu lance pendant un vote
    await dire("Max", {"type": "vote_proposer"})
    await dire("Lea", {"type": "demarrer"})
    verifier(t["Max"][1].dernier("vote_fin")["raison"] == "annule" and salon["jeu"] == "kinito", "un jeu lancé pendant le vote l'annule")
    await asyncio.sleep(0.4)
    verifier(salon["jeu"] == "kinito" and salon["joues"][0] == "kinito", "  et l'ancien chrono n'arrête pas la partie")


essai_regles()
asyncio.run(essai_serveur())
print("Tout est bon." if not echecs else f"{echecs} echec(s)")
sys.exit(1 if echecs else 0)
