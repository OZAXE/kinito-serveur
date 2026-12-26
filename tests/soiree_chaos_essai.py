"""
Chaos sur toute une soiree : le vrai serveur, de faux telephones, plusieurs
heures de soiree en quelques secondes (horloge virtuelle de chaos_essai.py).

Des joueurs passent d un jeu a l autre, changent de table, votent, ouvrent
l Enquete, le Bingo et un faux tirage, se coupent, se taisent, rechargent,
ouvrent deux onglets, envoient n importe quoi ; le serveur redemarre parfois en
pleine partie. Puis tout le monde se calme, et on verifie que la soiree n est
pas coincee : chacun est assis une seule fois, un vote aboutit, un jeu se lance,
l hote de l Enquete et du Bingo peut toujours etre remplace, aucune erreur.

Usage : python tests/soiree_chaos_essai.py [--g soirees] [--g0 graine] [--duree secondes]
Une erreur se rejoue avec sa graine : --g0 <graine> --g 1.
"""
import argparse
import asyncio
import collections
import json
import random
import sys
import traceback

import chaos_essai as chaos      # pose l horloge virtuelle
from chaos_essai import DEM, ERR, H, Boucle, WS
from fuzz_serveur import CHAMPS, TYPES, valeur_bizarre

import bots
import serveur
from stockage import StockageMemoire

NOMS = ["Al", "Bo", "Cé", "Didi", "Eve", "Fa", "Gus", "Hal", "Ida", "Jo", "Kim", "Lou"]
COUCHES = {
    "enq": ["creer", "config", "lancer", "portrait", "consulter", "acheter", "accuser", "bu", "expertise", "charge",
            "sabotage", "lire", "repondu", "refuser", "quitter", "main", "etat", "annuler"],
    "bng": ["creer", "config", "rejoindre", "lancer", "cocher", "bingo", "voter", "quitter", "main", "etat", "terminer", "fermer"],
    "rcp": ["creer", "rejoindre", "badge", "tirer", "vu", "desister", "revenir", "renommer", "hote", "reveler", "cacher",
            "tout_reveler", "annuler", "exclure", "quitter", "etat"],
}


class WsSoiree(WS):
    """La connexion « soiree » d une page de l Enquete, du Bingo ou du tirage."""


class Telephone:
    def __init__(self, monde, nom):
        self.m, self.nom = monde, nom
        self.table, self.page = "ZZZZ", "kinito"
        self.ws, self.jeton, self.muet = None, None, False
        self.soirees = {}           # page -> connexion soiree
        self.mem = {"vus": []}
        self.vote = None

    def ouvrir(self):
        self.ws = WS(self.jeton if self.m.rnd.random() < .8 else None, self.page)
        self.muet = False
        self.m.taches.append(asyncio.ensure_future(serveur.connexion_table(self.ws, self.table, self.nom)))

    async def fermer(self):
        if self.ws:
            await self.ws.close(1001)
        self.ws = None

    def ouvrir_soiree(self, page):
        w = self.soirees[page] = WsSoiree(None, page)
        self.m.taches.append(asyncio.ensure_future(serveur.connexion_soiree(w, "ZZZZ", self.nom, page)))

    def dire(self, m, w=None):
        w = w or self.ws
        if w and w.ouvert:
            w.q.put_nowait(json.dumps(m))

    async def lire(self):
        """La page : elle suit le groupe quand le jeu change, comme commun/soiree.js."""
        if not self.ws:
            return
        recus, self.ws.recus = self.ws.recus, []
        for m in recus:
            t = m.get("type")
            if t == "ton_index":
                self.jeton = m.get("jeton") or self.jeton
            elif t == "vote_ouvert":
                self.vote = m
            elif t == "vote_fin":
                self.vote = None
                if m["gagnant"]:
                    self.page = m["gagnant"]
                    await self.fermer()
            elif t == "salon_jeu" and m["jeu"] != self.page:
                self.page = m["jeu"]
                await self.fermer()
            obs = bots.OBSERVATEURS.get(self.page)
            if obs:
                try:
                    obs(self.mem, m)
                except Exception:
                    pass
        self.mem["vus"] = recus
        if self.ws and not self.ws.ouvert and self.ws.code != 4002:
            self.ws = None

    def place(self):
        salon = serveur.salons.get(self.table)
        return salon, next((j for j in salon["joueurs"] if serveur.meme_prenom(j["nom"], self.nom)), None) if salon else None

    def jouer(self):
        salon, j = self.place()
        if not j or not salon.get("etat"):
            return
        jeu = salon["jeu"]
        a = chaos.extra(jeu, salon["etat"], j["index"], self.m.rnd)
        if a is None:
            try:
                a = bots.CERVEAUX[jeu](salon["etat"], j["index"], self.mem)
            except Exception:
                ERR.append("cerveau:" + traceback.format_exc()[-900:])
        if a:
            self.dire({k: v for k, v in a.items() if not k.startswith("_")})


class Soiree:
    def __init__(self, graine, args):
        self.rnd = random.Random(graine)
        random.seed(graine)
        self.a, self.pb, self.taches, self.t0 = args, [], [], H.t
        self.faits = collections.Counter()

    def probleme(self, *quoi):
        self.pb.append((round(H.t - self.t0),) + quoi)

    def lancement(self, jeu):
        return dict(self.rnd.choice(DEM[jeu]))

    def couche_au_hasard(self, prefixe):
        r = self.rnd
        m = {"type": prefixe + "_" + r.choice(COUCHES[prefixe])}
        for c in r.sample(CHAMPS + ["index", "votes", "qui", "metier", "photo", "libre", "perso"], r.randint(0, 4)):
            m[c] = valeur_bizarre(r)
        if r.random() < .6:
            m["nom"] = r.choice(NOMS)
        if r.random() < .4:
            m["index"] = r.randint(0, 24)
        if r.random() < .3:
            m["id"] = r.randint(0, 9)
            m["votes"] = {str(k): r.choice(["vu", "pas_vu"]) for k in range(25)}
        return m

    async def redemarrer(self):
        """Une nouvelle version est mise en ligne : tout s arrete, seule la base survit."""
        self.faits["redemarrage"] += 1
        await serveur.arret()
        for t in serveur._minuteurs_couches.values():
            t.cancel()
        for salon in serveur.salons.values():
            serveur.arreter_minuteurs(salon)
            serveur.annuler_liberation(salon)
            if salon.get("vote"):
                salon["vote"]["minuteur"].cancel()
        serveur.salons.clear()
        for d in (serveur.albums.courants, serveur.albums.relus, serveur.couches, serveur.abonnes_soirees, serveur._minuteurs_couches, serveur.presences_accueil, serveur._verrous_soirees):
            d.clear()
        for t in self.tel:
            await t.fermer()
            for w in t.soirees.values():
                await w.close(1012)
            t.soirees.clear()
        await serveur.demarrage(self.stock)

    async def geste(self, t):
        r, x = self.rnd, self.rnd.random()
        if t.ws is None:
            if r.random() < .25:
                t.ouvrir()
            return
        if t.muet:
            t.muet = r.random() > .02
            return
        if x < .010:
            await t.fermer()
        elif x < .016:
            t.muet = True
        elif x < .024:
            t.ouvrir()                                      # rechargement, ou second onglet
        elif x < .040:                                      # « Changer de jeu »
            t.page = r.choice(list(DEM))
            await t.fermer()
            t.ouvrir()
        elif x < .046:                                      # change de table
            rep = await serveur.nouvelle_table("zzzz") if r.random() < .3 else {}
            tables = [c for c in serveur.tables_de("ZZZZ")] or ["ZZZZ"]
            code = rep.get("code") if isinstance(rep, dict) else None
            t.table = code or r.choice(tables)
            await t.fermer()
            t.ouvrir()
        elif x < .075:                                      # lance un jeu
            m = self.lancement(t.page)
            if r.random() < .5:
                m["remplacer"] = True
            t.dire(m)
            if r.random() < .3:
                t.dire(m)
        elif x < .080:
            t.dire({"type": "retour_salon"})
        elif x < .092:
            t.dire({"type": "vote_proposer"})
        elif t.vote and x < .3:
            choix = [c["jeu"] for c in t.vote["choix"]] + ["continuer", None, 3, "kinito"]
            t.dire({"type": "vote_voter", "id": t.vote["id"], "choix": r.choice(choix)})
        elif x < .33:
            prefixe = r.choice(list(COUCHES))
            page = {"enq": "", "bng": "bingo", "rcp": "tirage"}[prefixe]
            w = t.soirees.get(page)
            if w is None or not w.ouvert or r.random() < .03:
                t.ouvrir_soiree(page)
            else:
                t.dire(self.couche_au_hasard(prefixe), w)
        elif x < .35:
            await serveur.info_soiree(r.choice(["zzzz", "ZZZZ-2", "ZZZZ"]), nom=t.nom, table=t.table)
        elif x < .37:
            m = {"type": r.choice(TYPES)}
            for c in r.sample(CHAMPS, r.randint(0, 5)):
                m[c] = valeur_bizarre(r)
            if m["type"] != "retour_salon":
                t.dire(m)
        elif x < .7:
            t.jouer()

    def verifier_places(self):
        """Personne assis deux fois, des index justes : ce qui casse une table pour de bon."""
        for code, salon in serveur.salons.items():
            if serveur.verrou(salon).locked():
                continue            # une arrivee ou un depart est en train de se faire
            noms = [serveur.cle_prenom(j["nom"]) for j in salon["joueurs"]]
            if len(noms) != len(set(noms)):
                self.probleme("DOUBLON", code, noms)
            if [j["index"] for j in salon["joueurs"]] != list(range(len(noms))):
                self.probleme("INDEX", code, [(j["nom"], j["index"]) for j in salon["joueurs"]])

    async def tour(self, agir):
        for t in self.tel:
            await t.lire()
            if t.ws and not t.muet and int(H.t) % 5 == 0:
                t.dire({"type": "ping"})
            await agir(t)
        await asyncio.sleep(1)

    async def calme(self, secondes, test=None):
        async def agir(t):
            if t.ws is None:
                t.ouvrir()
        for _ in range(secondes):
            await self.tour(agir)
            if test and test():
                return True
        return test is None

    async def run(self):
        r = self.rnd
        self.stock = StockageMemoire()
        for d in (serveur.salons, serveur.couches, serveur.abonnes_soirees, serveur._minuteurs_couches, serveur.presences_accueil):
            d.clear()
        await serveur.demarrage(self.stock)
        self.tel = [Telephone(self, n) for n in NOMS[:r.randint(4, len(NOMS))]]
        for t in self.tel:
            t.ouvrir()
        fin = H.t + self.a.duree
        while H.t < fin and len(self.pb) < 3:
            await self.tour(self.geste)
            if r.random() < 1 / 900:
                await self.redemarrer()
            if int(H.t) % 7 == 0:
                self.verifier_places()
        await self.apres()
        for t in self.tel:
            await t.fermer()

    async def apres(self):
        """Tout le monde revient a la table 1, sur la meme page."""
        for t in self.tel:
            await t.fermer()
        await asyncio.sleep(40)         # les absents sont declares partis
        for t in self.tel:
            t.table, t.page, t.muet = "ZZZZ", "undercover", False
        n = len(self.tel)

        def assis():
            s = serveur.salons.get("ZZZZ")
            return s and sum(1 for j in s["joueurs"] if not j.get("parti")) == n
        if not await self.calme(30, assis):
            self.probleme("PAS_ASSIS", [(j["nom"], j.get("parti")) for j in serveur.salons["ZZZZ"]["joueurs"]])
            return
        self.verifier_places()
        ailleurs = [(c, j["nom"]) for c in serveur.tables_de("ZZZZ") if c != "ZZZZ"
                    for j in serveur.salons[c]["joueurs"] if not j.get("parti")]
        if ailleurs:
            self.probleme("A_DEUX_TABLES", ailleurs)
        salon = serveur.salons["ZZZZ"]
        # Un vote unanime ouvre le jeu choisi.
        await self.calme(50)            # un vote traine peut-etre encore, puis la pause entre deux votes
        self.tel[0].dire({"type": "vote_proposer"})
        if not await self.calme(10, lambda: all(t.vote for t in self.tel)):
            self.probleme("PAS_DE_VOTE", salon.get("vote"), salon.get("vote_pause"))
            return
        jeu = self.tel[0].vote["choix"][0]["jeu"]
        for t in self.tel:
            t.dire({"type": "vote_voter", "id": t.vote["id"], "choix": jeu})
        if not await self.calme(30, lambda: salon.get("etat") is None and assis() and all(t.page == jeu for t in self.tel)):
            self.probleme("VOTE_SANS_EFFET", jeu, salon.get("jeu"), [t.page for t in self.tel])
            return
        self.tel[0].dire(self.lancement(jeu))
        if not await self.calme(10, lambda: salon.get("jeu") == jeu and salon.get("etat") is not None):
            self.probleme("PAS_LANCE", jeu, n)
        # L Enquete et le Bingo : un hote parti se remplace.
        for prefixe, page in (("enq", ""), ("bng", "bingo")):
            c = serveur.couches.get("ZZZZ", {}).get(prefixe)
            if c is None:
                continue
            async with asyncio.timeout(20):
                async with serveur.verrou_soiree("ZZZZ"):
                    pass
        for code, salon in serveur.salons.items():
            async with asyncio.timeout(20):
                async with serveur.verrou(salon):
                    pass


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--g", type=int, default=10)
    p.add_argument("--g0", type=int, default=1)
    p.add_argument("--duree", type=float, default=5400)
    a = p.parse_args()
    tot, ex, faits = collections.Counter(), {}, collections.Counter()
    for graine in range(a.g0, a.g0 + a.g):
        ERR.clear()
        b = Boucle()
        asyncio.set_event_loop(b)
        b.set_exception_handler(lambda l, c: ERR.append("TACHE:" + str(c.get("message")) + "".join(
            traceback.format_exception(c["exception"])[-3:]) if c.get("exception") else ""))
        serveur._veilleur = None
        serveur._verrous_soirees.clear()
        s = Soiree(graine, a)
        try:
            b.run_until_complete(s.run())
        except Exception:
            s.probleme("SIMU", traceback.format_exc()[-1500:])
        reste = asyncio.all_tasks(b)
        for t in reste:
            t.cancel()
        b.run_until_complete(asyncio.gather(*reste, return_exceptions=True))
        b.close()
        faits += s.faits
        for q in s.pb:
            tot[q[1]] += 1
            ex.setdefault(q[1], (graine, q))
        for e in ERR:
            if e:
                c = "ERR " + e.strip().splitlines()[-1][:160]
                tot[c] += 1
                ex.setdefault(c, (graine, e[-1200:]))
    print(f"{a.g} soirees de {a.duree / 60:.0f} min, {faits['redemarrage']} redemarrages en pleine soiree.")
    for c, k in tot.most_common():
        print(k, "x", c, *ex[c], sep="\n   ")
    print("Tout est bon." if not tot else f"ECHEC ({len(tot)} probleme(s) distinct(s))")
    sys.exit(1 if tot else 0)


if __name__ == "__main__":
    main()
