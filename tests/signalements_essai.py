"""
Essais des signalements « Ça bugue » et « Trop long » (sans navigateur) :
contexte de la partie, secrets, redemarrage, base muette, doublons, limites.

Usage : python tests/signalements_essai.py
"""
import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import serveur
import signalements
from stockage import Sauvegarde, StockageMemoire

Sauvegarde.INTERVALLE = 0.01
ECHECS = []


def verifier(cond, quoi):
    print(("  ok  " if cond else "  ECHEC ") + quoi)
    if not cond:
        ECHECS.append(quoi)


async def appel(methode, chemin, corps=None, brut=None, ip=None):
    """L application appelee directement (ASGI), sans dependance de plus."""
    adresse, _, requete = chemin.partition("?")
    contenu = brut if brut is not None else json.dumps(corps).encode() if corps is not None else b""
    recus, envoye = [], []

    async def recevoir():
        if envoye:
            await asyncio.sleep(3600)
        envoye.append(1)
        return {"type": "http.request", "body": contenu, "more_body": False}

    async def envoyer(m):
        recus.append(m)

    await serveur.app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": methode,
                       "path": adresse, "raw_path": adresse.encode(), "query_string": requete.encode(),
                       "headers": [(b"x-forwarded-for", ip.encode())] if ip else [], "client": ("127.0.0.1", 1),
                       "server": ("x", 80), "scheme": "http", "root_path": ""}, recevoir, envoyer)
    statut = next(m["status"] for m in recus if m["type"] == "http.response.start")
    return statut, json.loads(b"".join(m.get("body", b"") for m in recus if m["type"] == "http.response.body"))


def signal(k, **plus):
    return {"id": f"{k:016x}", "genre": "bug", "jeu": "undercover", "table": "ABCD", "nom": "Léa", "age": 0,
            "ecran": "Au tour de Léa", "appareil": "iPhone 390x844", "erreurs": ["x is null"], **plus}


async def lire(codes="ABCD"):
    _, rep = await appel("GET", "/signalements?soirees=" + codes)
    return {s["code"]: s["signalements"] for s in rep["soirees"]}


async def redemarrer(stock):
    """Un nouveau processus : plus rien en memoire, meme base."""
    await serveur.sauvegarde.vider()
    serveur.signalements.recents.clear()
    serveur.salons.clear()
    await serveur.demarrage(stock)


async def essai_contexte_et_redemarrage(stock):
    print("Pendant une partie, puis le lendemain")
    serveur.salons["ABCD"] = {
        "joueurs": [{"nom": n, "index": i, "parti": n == "Tom"} for i, n in enumerate(["Léa", "Max", "Zoé", "Tom"])],
        "jeu": "undercover", "etat": {"phase": "vote"}, "debut_jeu": time.time() - 600, "cree": time.time()}
    verifier((await appel("POST", "/signaler", signal(1)))[0] == 200, "« Ça bugue » est note")
    await appel("POST", "/signaler", signal(2, genre="long", nom="Max"))
    s = (await lire())["ABCD"]
    verifier([x["genre"] for x in s] == ["bug", "long"] and s[0]["titre"] == "Undercover", "les deux genres, avec le titre du jeu")
    verifier(595 <= s[0]["depuis"] <= 605 and s[0]["joueurs"] == 3, "duree de la partie et presents")
    verifier(s[0]["en_cours"] and s[0]["ecran"] == "" and s[0]["phase"] is None and s[0]["erreurs"] == [],
             "partie en cours : ce qui etait a l ecran reste cache")
    verifier("partie" not in s[0], "le repere interne de la partie n est pas envoye")

    await redemarrer(stock)
    s = (await lire())["ABCD"]
    verifier(len(s) == 2, "apres un redemarrage, la liste est toujours la")
    verifier(s[0]["ecran"] == "Au tour de Léa" and s[0]["phase"] == "vote" and s[0]["erreurs"] == ["x is null"],
             "et la partie finie, tout se lit")
    await appel("POST", "/signaler", signal(3))
    verifier(len((await lire())["ABCD"]) == 3, "un signalement de plus s ajoute aux anciens")
    verifier(await lire("ZZZZ") == {} and list(await lire("zzzz,abcd,ABCD-2")) == ["ABCD"], "chaque soiree separement")


async def essai_differe():
    print("Envoi differe (telephone sans reseau)")
    await appel("POST", "/signaler", signal(10, table="EFGH-2", age=3600))
    await appel("POST", "/signaler", signal(10, table="EFGH-2", age=3700))
    s = (await lire("EFGH"))["EFGH"]
    verifier(len(s) == 1, "le meme envoi recu deux fois ne compte qu une fois")
    verifier(abs(time.time() - 3600 - s[0]["quand"]) < 5 and s[0]["table"] == "EFGH-2", "il garde l heure de l appui")
    verifier("depuis" not in s[0], "sans deviner ou en etait la partie")
    await appel("POST", "/signaler", signal(11, table="EFGH", jeu="bingo"))
    verifier((await lire("EFGH"))["EFGH"][1]["titre"] == "Le Bingo", "le Bingo et l Enquete se signalent aussi")


async def essai_base_muette():
    print("Base muette au demarrage")

    class Muette(StockageMemoire):
        durable = True
        muette = True

        async def lister(self, prefixe):
            if self.muette:
                raise OSError("base endormie")
            return await super().lister(prefixe)

        async def ecrire(self, cle, valeur):
            if self.muette:
                raise OSError("base endormie")
            await super().ecrire(cle, valeur)

    base = Muette()
    base._d["signal:IJKL:" + "a" * 16] = json.dumps({"quand": 1.0, "genre": "long", "jeu": "kinito", "table": "IJKL"})
    serveur.REESSAI_BASE = 0.02
    await redemarrer(base)
    verifier((await appel("POST", "/signaler", signal(20, table="IJKL")))[0] == 200, "le signalement est accepte quand meme")
    verifier((await appel("GET", "/signalements?soirees=IJKL"))[0] == 503, "la liste dit qu elle est indisponible, pas qu elle est vide")
    base.muette = False
    await asyncio.sleep(0.2)
    verifier(len([c for c in base._d if c.startswith("signal:IJKL:")]) == 2, "base revenue : ecrit, sans effacer l ancien")
    verifier(len((await lire("IJKL"))["IJKL"]) == 2, "et la liste est complete")


async def essai_repli_memoire():
    print("Repli en memoire, puis la base revient")
    memoire, base = StockageMemoire(), StockageMemoire()
    base.durable = True
    os.environ["DATABASE_URL"] = "essai"
    vrai = serveur.creer_stockage
    reponses = [memoire]

    async def creer():
        return reponses.pop(0) if reponses else base
    serveur.creer_stockage = creer
    try:
        await serveur.sauvegarde.vider()
        serveur.signalements.recents.clear()
        await serveur.demarrage()
        await appel("POST", "/signaler", signal(30, table="MNOP"))
        await asyncio.sleep(0.2)
        verifier(any(c.startswith("signal:MNOP:") for c in base._d), "ce qui n etait qu en memoire arrive dans la base")
    finally:
        serveur.creer_stockage = vrai
        del os.environ["DATABASE_URL"]


async def essai_refus():
    print("Messages de travers et limites")
    for quoi, plus in (("genre inconnu", {"genre": "x"}), ("jeu inconnu", {"jeu": "x"}), ("jeu qui n est pas un texte", {"jeu": []}),
                       ("table de travers", {"table": "AB"}), ("identifiant de travers", {"id": "abc:def"}),
                       ("age negatif", {"age": -5}), ("age impossible", {"age": float("nan")})):
        verifier((await appel("POST", "/signaler", signal(40, **plus)))[0] == 400, quoi + " : refuse")
    for brut in (b"[1]", b"{", b"[" * 3000, b"x" * 5000):
        verifier((await appel("POST", "/signaler", brut=brut))[0] == 400, f"corps illisible ({brut[:3]!r}) : refuse")
    await appel("POST", "/signaler", signal(41, table="QRST", ecran="a\0b\ud83d" + "é" * 500, erreurs=[1, None, "e" * 900], nom=7))
    s = (await lire("QRST"))["QRST"][0]
    verifier(s["ecran"].startswith("a bé") and len(s["ecran"]) == 160 and s["nom"] == "", "textes nettoyes et coupes")
    statuts = [(await appel("POST", "/signaler", signal(100 + k, table="UVWX"), ip="9.9.9.9"))[0] for k in range(61)]
    verifier(statuts.count(200) == 60 and statuts[-1] == 429, "60 par minute et par adresse")
    signalements.PAR_SOIREE = 60
    verifier((await appel("POST", "/signaler", signal(300, table="UVWX")))[0] == 503, "une soiree ne remplit pas la base")
    codes = [f"/signalements?soirees={','.join('AA' + chr(65 + k) + chr(65 + j) for j in range(8))}" for k in range(16)]
    verifier([(await appel("GET", c, ip="8.8.8.8"))[0] for c in codes][-1] == 429, "essayer les codes au hasard est limite")


async def principal():
    stock = StockageMemoire()
    await serveur.demarrage(stock)
    await essai_contexte_et_redemarrage(stock)
    await essai_differe()
    await essai_base_muette()
    await essai_repli_memoire()
    await essai_refus()
    await serveur.arret()
    print(f"\n{len(ECHECS)} echec(s)" if ECHECS else "\nTout est bon.")
    sys.exit(1 if ECHECS else 0)


asyncio.run(principal())
