"""
Essais de l album de la soiree (album.py) : gorgees, trahisons et dessins lus dans de
vraies parties jouees par les bots, podium, sauvegarde relue apres un redemarrage,
base endormie, soiree du lendemain, et rien de secret dans la page.

Usage : python tests/album_essai.py
"""
import asyncio
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import bots
import casse
import faussaire
import pacte
import serveur
import telephone
from album import SOIREE, Albums, gorgees_de, vue
from stockage import Sauvegarde, StockageMemoire

Sauvegarde.INTERVALLE = 0.01
serveur.REESSAI_BASE = 0.02
ECHECS = []
NOMS = ["Enzo", "Tom", "Léa", "Zoé", "Max"]
titre = str.upper


class Horloge:
    t = 1_800_000_000.0

    def __call__(self):
        return self.t


class FauxWS:
    query_params = {}

    async def send_text(self, t):
        pass

    async def close(self, code=1000):
        pass


def verifier(cond, quoi):
    print(("  ok  " if cond else "  ECHEC ") + quoi)
    if not cond:
        ECHECS.append(quoi)


def jouer(jeu, etat, action, expirer):
    """Une partie entiere jouee par les bots, sans reseau."""
    t, mems = 1000.0, [{"vus": []} for _ in etat["noms"]]
    for _ in range(20000):
        if etat["phase"] == "fin":
            return etat
        t += 1
        for i in range(etat["nb_joueurs"]):
            a = bots.CERVEAUX[jeu](etat, i, mems[i])
            if a:
                action(etat, i, {k: v for k, v in a.items() if not k.startswith("_")}, t)
        if jeu == "telephone" and etat["phase"] in ("pret", "revelation", "resultat_album"):
            action(etat, etat["hote"], {"type": "td_reveler" if etat["phase"] == "pret" else "td_suivant"}, t)
        if etat["echeance"] is not None and t >= etat["echeance"]:
            expirer(etat, t)
    raise AssertionError(jeu + " : partie figée")


def salon(h, etat=None, noms=NOMS, duree=600, bots_=()):
    return {"joueurs": [{"nom": n, "index": i, "bot": n in bots_} for i, n in enumerate(noms)],
            "etat": {"nb_joueurs": len(noms), "gorgees": [0] * len(noms), **(etat or {})}, "debut_jeu": h.t - duree}


async def neuf(stock=None, h=None):
    h, stock = h or Horloge(), stock or StockageMemoire()
    a = Albums(h)
    s = Sauvegarde(stock)
    await a.charger(stock, s)
    return a, h, stock, s


async def essai_jeux():
    print("Ce qu on lit dans les parties")
    random.seed(4)
    a, h, _, _ = await neuf()
    td = jouer("telephone", telephone.td_initialiser(NOMS, 1000.0, source="banque"), telephone.td_action, telephone.td_expirer)
    # Les bots ne reagissent pas : on pose les reactions de la revelation.
    td["resultats"] = [{"album": 0, "votes": {"1": 3, "2": 4}, "gagnants": [2]}, {"album": 1, "votes": {"1": 2}, "gagnants": [1]}]
    a.evenement("ABCD", salon(h, td), "telephone", "meilleur", ["Tom"])
    pa = jouer("pacte", pacte.pa_initialiser(NOMS, 1000.0), pacte.pa_action, pacte.pa_expirer)
    h.t += 1000
    a.evenement("ABCD-2", salon(h, pa), "pacte", "victoire", ["Léa"])
    ca = jouer("casse", casse.ca_initialiser(NOMS, 1000.0), casse.ca_action, casse.ca_expirer)
    h.t += 1000
    a.evenement("ABCD", salon(h, ca), "casse", "victoire", ["Zoé"])
    fa = jouer("faussaire", faussaire.fa_initialiser(NOMS, 1000.0), faussaire.fa_action, faussaire.fa_expirer)
    h.t += 1000
    a.evenement("ABCD", salon(h, fa), "faussaire", "victoire", ["Max"])
    v = vue(a.courants["ABCD"], titre)
    voix = [d["voix"] for d in v["dessins"] if d["genre"] == "telephone"]
    verifier(voix[:2] == [3, 2] and 4 not in voix, f"dessins les plus applaudis, jamais une phrase ({voix})")
    verifier(all(d["traits"] and d["auteur"] in NOMS and d["legende"] for d in v["dessins"] if d["genre"] == "telephone"),
             "dessins : traits, auteur et phrase de départ")
    verifier([d["genre"] for d in v["dessins"]].count("faussaire") == 1, "un tableau du Faussaire")
    pire = next(t for t in v["trahisons"] if t["genre"] == "pacte")
    verifier(pire["grave"] == max(pa["plus_gros"]) and pire["de"] == NOMS[pa["pire"]["traitre"]] and pire["a"] != pire["de"],
             f"la plus grosse rafle du Pacte ({pire})")
    attendu = {n: pa["gorgees"][i] + ca["gorgees"][i] + fa["gorgees"][i] + gorgees_de("telephone", td).get(i, 0) for i, n in enumerate(NOMS)}
    verifier({b["nom"]: b["gorgees"] for b in v["buveurs"]} == {n: g for n, g in attendu.items() if g}, "gorgées additionnées sur toutes les tables")
    verifier([p["titre"] for p in v["parties"]] == ["TELEPHONE", "PACTE", "CASSE", "FAUSSAIRE"], "la liste des parties")
    verifier(v["podium"]["source"] == "victoires" and len(v["podium"]["lignes"]) == 4, "sans points ni Grande Soirée : les victoires")
    verifier(gorgees_de("buckshot", {"doses": {"coups": 2, "gorgees": 3}, "gorgees": [5, 1]}) == {0: 6, 1: 0}, "Buckshot : des coups aux gorgées")
    verifier(gorgees_de("menteur", {"doses": {"balle": 0}, "gorgees": [1, 1], "vivants": [False, True]}) == {0: 11, 1: 1}, "Cal 12 : cul sec")


async def essai_vie():
    print("Kinito, bots, lendemain")
    a, h, stock, s = await neuf()
    sal = salon(h, {"doses": {"pari": 1}})
    del sal["etat"]["gorgees"]
    for perdant, g, paris in (("Tom", 5, []), ("Tom", None, [{"nom": "Léa", "gagne": False}, {"nom": "Max", "gagne": True}])):
        a.evenement("KINI", sal, "kinito", "manche", perdants=[perdant], details={"gorgees": g, "paris": paris})
    a.evenement("KINI", sal, "kinito", "fin_jeu")
    v = vue(a.courants["KINI"], titre)
    verifier(v["buveurs"] == [{"nom": "Tom", "gorgees": 15, "place": 1}, {"nom": "Léa", "gorgees": 1, "place": 2}] and len(v["parties"]) == 1,
             "Kinito : une seule partie, les manches et les paris s'ajoutent")
    a.evenement("VIDE", salon(h), "tournee", "fin_jeu")
    verifier(a.lien("VIDE") is None, "un jeu lancé puis quitté n'ouvre pas d'album")
    h.t += 1000
    a.evenement("KINI", salon(h, {"gorgees": [9] * 5}, ["Bot Al", "tom", "Léa", "Zoé", "Max"], bots_=["Bot Al"]), "tournee", "victoire", ["Bot Al"])
    v = vue(a.courants["KINI"], titre)
    verifier(len(v["parties"]) == 1 and "Bot Al" not in v["joueurs"] and not v["essai"], "une partie avec des bots ne compte pas")
    h.t += 1
    a.evenement("KINI", salon(h, {"gorgees": [0, 2, 0, 0, 0]}, ["Enzo", " tom", "Léa", "Zoé", "Max"]), "tournee", "victoire", ["Enzo"])
    v = vue(a.courants["KINI"], titre)
    verifier(v["buveurs"][0]["gorgees"] == 17 and len(v["joueurs"]) == 5, "« tom » et « Tom » : la même personne")
    a.classer("KINI", [{"nom": "Enzo", "points": 6, "rang": 1, "victoires": 1, "moi": False}])
    verifier(vue(a.courants["KINI"], titre)["podium"] == {"source": "points", "lignes": [{"nom": "Enzo", "points": 6, "place": 1}]}, "podium aux points")

    ident = a.lien("KINI")
    await s.vider()
    b, _, _, _ = await neuf(stock, h)
    verifier(b.lien("KINI") == ident, "serveur redémarré : l'album continue")
    h.t += SOIREE + 1
    b.ranger()
    await b.sauvegarde.vider()
    verifier(not b.courants and b.lien("KINI") is None and vue(await b.lire(ident), titre)["buveurs"][0]["nom"] == "Tom", "le lendemain : toujours lisible")
    c, _, _, _ = await neuf(stock, h)
    verifier(vue(await c.lire(ident), titre)["podium"]["lignes"][0]["nom"] == "Enzo", "après un autre redémarrage aussi")
    c.evenement("KINI", salon(h, {"gorgees": [1] * 5}), "tournee", "victoire", ["Tom"])
    verifier(c.lien("KINI") not in (None, ident), "même code, autre soirée : nouvel album")
    verifier(await c.lire("0" * 24) is None and await c.lire("../KINI") is None, "identifiant inconnu ou de travers")


async def essai_dessins_lourds():
    a, h, _, _ = await neuf()
    for k in range(20):
        a.evenement("ABCD", salon(h), "tournee", "victoire", ["Tom"])
        a.courants["ABCD"]["parties"][-1]["dessins"] = [{"voix": k, "traits": []}]
        h.t += 5000
        a.evenement("ABCD", salon(h), "tournee", "victoire", ["Tom"])
    gardes = [d["voix"] for p in a.courants["ABCD"]["parties"] for d in p["dessins"]]
    verifier(len(gardes) <= 12 and max(gardes) == 19 and min(gardes) == 8, f"seuls les meilleurs dessins sont gardés ({len(gardes)})")


async def essai_base():
    print("Base endormie")

    class Capricieuse(StockageMemoire):
        durable, muette = True, False

        async def lister(self, prefixe):
            if self.muette:
                raise OSError("base endormie")
            return await super().lister(prefixe)

    stock = Capricieuse()
    a, h, _, s = await neuf(stock)
    a.evenement("ABCD", salon(h, {"gorgees": [1] * 5}), "tournee", "victoire", ["Tom"])
    ident = a.lien("ABCD")
    await s.vider()
    stock.muette = True
    b, _, _, s2 = await neuf(stock, h)
    h.t += 1000
    b.evenement("ABCD", salon(h, {"gorgees": [2] * 5}), "tournee", "victoire", ["Léa"])
    verifier(b.lien("ABCD") is None, "pas de lien tant que la base se tait")
    try:
        await b.lire(ident)
        verifier(False, "lecture refusée")
    except ConnectionError:
        verifier(True, "la page est priée d'attendre, pas « album introuvable »")
    stock.muette = False
    await b.charger(stock, s2, True)
    verifier(b.lien("ABCD") == ident and vue(b.courants["ABCD"], titre)["buveurs"][0]["gorgees"] == 3, "base réveillée : tout rejoint le premier album")


async def essai_serveur():
    print("Avec le vrai serveur")
    stock = StockageMemoire()
    serveur.albums.courants.clear()
    await serveur.demarrage(stock)
    serveur.profils.creer("Secret26", "Enzo")
    code = "ALBU"
    sal = serveur.salons[code] = serveur.nouveau_salon()
    joueurs = []
    for n in ("Enzo", "Tom", "Léa"):
        async with serveur.verrou(sal):
            joueurs.append(await serveur.arrivee(code, sal, FauxWS(), n))
    serveur.profils.signe("secret26", "Enzo", code)
    verifier((await serveur.info_soiree(code))["album"] is None, "soirée neuve : pas encore d'album")
    async with serveur.verrou(sal):
        await serveur.traiter_message(code, joueurs[0], {"type": "bb_demarrer"})
        sal["debut_jeu"] -= 700
        sal["etat"]["bues"] = [4, 9, 2]
        await serveur.signaler(code, "beerbattle", "victoire", gagnants=["Enzo"])
    ident = (await serveur.info_soiree(code))["album"]
    v = await serveur.lire_album(ident)
    verifier(v["existe"] and v["buveurs"][0] == {"nom": "Tom", "gorgees": 9, "place": 1} and v["podium"]["lignes"][0]["nom"] == "Enzo"
             and v["podium"]["source"] == "points", "partie finie : l'album est là")
    brut = json.dumps(v).casefold()
    verifier("secret26" not in brut and code.casefold() not in brut, "ni identifiant de profil, ni code de soirée dans la page")
    verifier(await serveur.lire_album("nimporte") == {"existe": False}, "lien inconnu")
    serveur.arreter_minuteurs(sal)
    await serveur.arret()
    serveur.salons.clear()
    serveur.albums.courants.clear()
    await serveur.demarrage(stock)
    verifier((await serveur.lire_album(ident)).get("existe") is True, "mise en ligne : l'album survit")


async def principal():
    await essai_jeux()
    await essai_vie()
    await essai_dessins_lourds()
    await essai_base()
    await essai_serveur()
    print("Tout est bon." if not ECHECS else f"{len(ECHECS)} ECHEC(S)")
    sys.exit(1 if ECHECS else 0)


if __name__ == "__main__":
    asyncio.run(principal())
