"""
Chaos sur la Grande Soiree : le vrai serveur, de faux telephones, des soirees
entieres (4 a 8 jeux) en quelques secondes, avec l horloge virtuelle de chaos_essai.py.

Les joueurs jouent avec les cerveaux des bots, misent, volent, defient, achetent,
votent, changent le programme, envoient n importe quoi, se coupent, se taisent,
rechargent, s assoient en cours de route ; l hote s endort, le serveur redemarre.
Puis tout le monde se calme, et la soiree doit arriver au couronnement.
On verifie a chaque seconde que les pieces et les etoiles tiennent debout, que la
table joue bien le jeu annonce, et que rien n attend pour toujours.

Usage : python tests/grande_soiree_chaos_essai.py [--g soirees] [--g0 graine] [--n joueurs]
        [--calme 1] (personne ne fait de betises) [--jeux a,b,c] (seulement ceux-la)
Une erreur se rejoue avec sa graine : --g0 <graine> --g 1.
"""
import argparse
import asyncio
import collections
import random
import sys
import traceback

import soiree_chaos_essai as soirees
from chaos_essai import ERR, H, Boucle
from fuzz_serveur import CHAMPS, valeur_bizarre
from soiree_chaos_essai import Telephone

import grande_soiree as moteur
import serveur
from stockage import StockageMemoire

NOMS = ["Al", "Bo", "Cé", "Didi", "Eve", "Fa", "Gus", "Hal", "Ida", "Jo", "Kim", "Lou", "Max", "Nina"]
CODE = "ZZZZ"
SANS_AVANCER = 1500     # un jeu dure 15 min, et 4 min de plus au pire
GENRES = ["gs_miser", "gs_defier", "gs_acheter_etoile", "gs_voler_etoile", "gs_objet", "gs_choisir", "gs_pret", "gs_cran",
          "gs_etat", "gs_creer", "gs_main", "gs_regler", "gs_programme", "gs_niveau", "gs_lancer", "gs_attendre", "gs_finir_jeu"]


class Joueur(Telephone):
    """Un telephone qui garde le dernier etat de la soiree, comme commun/grande-soiree.js."""
    gs = None

    def ouvrir(self):
        super().ouvrir()

    async def lire(self):
        for m in self.ws.recus if self.ws else []:
            if m.get("type") == "gs_etat":
                self.gs = m
            elif m.get("type") == "gs_refus":
                self.m.refus[m["message"]] += 1
        await super().lire()

    def soiree(self, r):
        """Un geste qu un vrai joueur peut faire sur son ecran."""
        e = self.gs
        moi = e and e.get("moi")
        if not moi:
            return
        phase = e["phase"]
        autres = [j["nom"] for j in e["joueurs"] if j["nom"] != moi["nom"]] or [self.nom]
        if phase == "choix" and moi["vote"] is None:
            self.dire({"type": "gs_choisir", "jeu": r.choice(e["choix"]["jeux"])["jeu"]})
        elif phase == "vols":
            if moi["vol_etoile_possible"] and r.random() < .5:
                self.dire({"type": "gs_voler_etoile", "cible": r.choice(autres)})
            else:
                self.objet(moi, autres, r) or self.dire({"type": "gs_pret"})
        elif phase == "pause":
            x = r.random()
            if x < .3 and e["paris"] and moi["mise_max"]:
                self.dire({"type": "gs_miser", "pari": r.choice(e["paris"])["id"], "montant": r.randint(1, moi["mise_max"])})
            elif x < .4:
                self.dire({"type": "gs_defier", "cible": r.choice(autres)})
            elif x < .5 and moi["etoile_possible"]:
                self.dire({"type": "gs_acheter_etoile"})
            elif x < .6:
                self.objet(moi, autres, r)
            elif x < .8:
                self.dire({"type": "gs_pret"})
        elif phase == "podium" and r.random() < .1:
            self.dire({"type": "gs_pret"})
        elif phase == "jeu" and r.random() < .02:
            self.objet(moi, autres, r)

    def objet(self, moi, autres, r):
        possibles = [o for o in moi["objets"] if o["possible"]]
        if possibles:
            self.dire({"type": "gs_objet", "objet": r.choice(possibles)["id"], "cible": r.choice(autres)})
        return bool(possibles)


class GrandeSoiree(soirees.Soiree):
    def __init__(self, graine, args):
        super().__init__(graine, args)
        self.refus = collections.Counter()

    @property
    def etat(self):
        couche = serveur.couches.get(CODE, {}).get("gs")
        return couche.etat if couche else None

    def absurde(self):
        r = self.rnd
        m = {"type": r.choice(GENRES)}
        for c in r.sample(CHAMPS + ["cible", "montant", "pari", "objet", "jeu", "jeux", "niveau", "cran", "oui", "nb_jeux", "programme"], r.randint(0, 4)):
            m[c] = valeur_bizarre(r)
        if r.random() < .5:
            m["cible"] = r.choice(NOMS)
        if r.random() < .3 and self.etat:
            m["jeux"] = r.sample(list(moteur.CONFIG["jeux"]), max(1, len(self.etat["programme"]) - self.etat["numero"]))
        return m

    async def betise(self, t):
        """Vrai si le telephone est occupe a autre chose."""
        r, x = self.rnd, self.rnd.random()
        if t.ws is None:
            if r.random() < .1:
                t.ouvrir()
            return True
        if t.muet:
            t.muet = r.random() > .02
            return True
        if x < .0015:
            await t.fermer()
        elif x < .0025:
            t.muet = True
        elif x < .005:
            t.ouvrir()                          # rechargement, ou second onglet
        elif x < .006:
            t.page = r.choice(list(soirees.DEM))        # il est alle voir un autre jeu
            await t.fermer()
        elif x < .015:
            t.dire(self.absurde())
        elif x < .016 and len(self.tel) < min(len(NOMS), self.a.max):
            k = Joueur(self, next(n for n in NOMS if n not in [y.nom for y in self.tel]))
            self.tel.append(k)
            k.ouvrir()
        elif x < .0162:                         # tout le monde pose son telephone
            for y in self.tel:
                await y.fermer()
            await asyncio.sleep(r.choice([5, 60, 400]))
        elif x < .0163:
            await self.redemarrer()
        else:
            return False
        return True

    def relancer(self, t):
        """La soiree attend l hote (redemarrage, tout le monde parti) : il relance, un autre prend la main s il dort."""
        e = t.gs
        if not e or not e.get("moi"):
            return
        if e["attente"] and e["moi"]["hote"]:
            t.dire({"type": "gs_attendre", "oui": False})
        elif e["attente"] and self.rnd.random() < .05:
            t.dire({"type": "gs_main"})

    def verifier(self):
        e = self.etat
        if not e:
            return
        for k, p in e["j"].items():
            pas = moteur.CONFIG["pas"]
            if p["pieces"] < 0 or p["pieces"] % pas or p["etoiles"] < 0 or p["mise"] and p["mise"]["montant"] > p["pieces"]:
                self.probleme("BOURSE", e["phase"], k, p)
            if len(p["objets"]) > moteur.CONFIG["objets"]["poche"]:
                self.probleme("POCHE", k, p["objets"])
        salon = serveur.salons.get(CODE)
        if salon is None or serveur.verrou(salon).locked():
            return
        prevu = e["programme"][e["numero"]] if e["programme"] else None
        if e["phase"] == "jeu" and salon.get("jeu") != prevu:
            self.decale += 1
            if self.decale == 60:
                self.probleme("PAS_LE_BON_JEU", prevu, salon.get("jeu"))
        else:
            self.decale = 0
        if e["phase"] == "jeu" and e["arret"] >= 2 and (e["numero"], e["arret"]) not in self.forces:
            self.forces.add((e["numero"], e["arret"]))
            self.probleme("NE_S_ARRETE_PAS", prevu, e["arret"], {k: v for k, v in (salon["etat"] or {}).items() if k in ("phase", "etape", "echeance", "suivi")})
        # Un mort-vivant : l objet d un jeu qui ne reviendra pas prend une place dans la poche.
        if e["phase"] == "pause":
            for k, p in e["j"].items():
                morts = [o for o in p["objets"] if o in moteur.OBJETS_JEUX and moteur.OBJETS_JEUX[o]["jeu"] not in e["programme"][e["numero"]:]]
                if morts:
                    self.probleme("OBJET_MORT", k, morts, e["programme"][e["numero"]:])

    async def verifier_album(self, e):
        """L album raconte la soiree qui vient de finir, redemarrages compris."""
        ident = serveur.albums.lien(CODE)
        v = await serveur.lire_album(ident) if ident else {}
        rangs = [(x["nom"], x["place"]) for x in e["final"]["classement"]]
        if [(x["nom"], x["place"]) for x in v.get("podium", {}).get("lignes", [])] != rangs or not v["buveurs"]:
            self.probleme("ALBUM", ident, v.get("podium"), rangs)
        elif len(v["parties"]) < e["joues"] or any(not p["gagnants"] for p in v["parties"][-1:]):
            self.probleme("ALBUM_PARTIES", v["parties"], e["joues"])

    async def run(self):
        r = self.rnd
        self.stock = StockageMemoire()
        self.decale, self.forces = 0, set()
        for d in (serveur.salons, serveur.albums.courants, serveur.couches, serveur.abonnes_soirees, serveur._minuteurs_couches, serveur.presences_accueil):
            d.clear()
        await serveur.demarrage(self.stock)
        n = self.a.n or r.randint(3, 10)
        self.tel = [Joueur(self, x) for x in NOMS[:n]]
        for t in self.tel:
            t.table = CODE
            t.ouvrir()
            await asyncio.sleep(.1)
        hote = self.tel[0]
        jeux = self.a.jeux.split(",") if self.a.jeux else list(moteur.CONFIG["jeux"])
        hote.dire({"type": "gs_creer", "jeux": jeux})
        hote.dire({"type": "gs_regler", "nb_jeux": r.choice([4, 6, 8]), "niveau": r.choice(moteur.NIVEAUX)})
        hote.dire({"type": "gs_lancer"})
        await asyncio.sleep(1)
        if not self.etat or self.etat["phase"] == "attente":
            self.probleme("PAS_DEMARREE", n, dict(self.refus))
            return
        fin_chaos = H.t + (0 if self.a.calme else self.a.duree)
        cran, t_cran = None, H.t
        while len(self.pb) < 3:
            e = self.etat
            if e is None:
                self.probleme("SOIREE_PERDUE")
                break
            if e["phase"] == "final":
                break
            calme = H.t >= fin_chaos

            async def agir(t):
                if calme:
                    t.muet = False
                    if t.ws is None:
                        t.ouvrir()
                        return
                elif await self.betise(t):
                    return
                self.relancer(t)
                t.soiree(r)
                if r.random() < .6:
                    t.jouer()
            await self.tour(agir)
            self.verifier()
            if int(H.t) % 7 == 0:
                self.verifier_places()
            e = self.etat
            x = e and (e["phase"], e["numero"], e["arret"], len(e["resultats"]))
            if x != cran or not calme:
                if e and x != cran:
                    self.faits[e["programme"][e["numero"]]] += e["phase"] == "jeu"
                cran, t_cran = x, H.t
            elif H.t - t_cran > SANS_AVANCER:
                salon = serveur.salons.get(CODE) or {}
                self.probleme("GEL", x, e["programme"], e["attente"], salon.get("jeu"), [(j["nom"], j.get("parti")) for j in salon.get("joueurs", [])])
                break
        e = self.etat
        if e and e["phase"] == "final":
            self.faits["finies"] += 1
            await self.verifier_album(e)
            # La table est rendue : elle peut lancer un jeu ordinaire.
            await self.calme(45, None)
            salon = serveur.salons[CODE]
            jeu = "loupgarou" if len(self.tel) > 12 else "quidenous"
            for t in self.tel:
                t.page = jeu
                await t.fermer()
            await self.calme(3)
            self.tel[0].dire(self.lancement(jeu))
            if not await self.calme(10, lambda: salon.get("jeu") == jeu and salon.get("etat") is not None):
                self.probleme("TABLE_PAS_RENDUE", salon.get("jeu"))
        for t in self.tel:
            await t.fermer()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--g", type=int, default=10)
    p.add_argument("--g0", type=int, default=1)
    p.add_argument("--n", type=int, default=0)
    p.add_argument("--max", type=int, default=12)
    p.add_argument("--duree", type=float, default=5400)
    p.add_argument("--calme", type=int, default=0)
    p.add_argument("--jeux", default="")
    p.add_argument("--v", type=int, default=0)
    a = p.parse_args()
    tot, ex, faits, refus = collections.Counter(), {}, collections.Counter(), collections.Counter()
    for graine in range(a.g0, a.g0 + a.g):
        ERR.clear()
        b = Boucle()
        asyncio.set_event_loop(b)
        b.set_exception_handler(lambda l, c: ERR.append("TACHE:" + str(c.get("message")) + "".join(
            traceback.format_exception(c["exception"])[-3:]) if c.get("exception") else ""))
        serveur._veilleur = None
        serveur._verrous_soirees.clear()
        s = GrandeSoiree(graine, a)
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
        refus += s.refus
        for q in s.pb:
            c = f"{q[1]} {q[2] if q[1] in ('NE_S_ARRETE_PAS', 'PAS_LE_BON_JEU') else ''}"
            tot[c] += 1
            ex.setdefault(c, (graine, q))
        for e in ERR:
            if e:
                c = "ERR " + e.strip().splitlines()[-1][:160]
                tot[c] += 1
                ex.setdefault(c, (graine, e[-1200:]))
        if a.v:
            print(graine, round((H.t - s.t0) / 60), "min", s.pb[:2], flush=True)
    print(f"{faits.pop('finies', 0)} soirees finies sur {a.g}, {faits.pop('redemarrage', 0)} redemarrages. Jeux : {dict(faits)}")
    if a.v:
        print("Refus :", *refus.most_common(40), sep="\n   ")
    for c, k in tot.most_common():
        print(k, "x", c, *ex[c], sep="\n   ")
    print("Tout est bon." if not tot else f"ECHEC ({len(tot)} probleme(s) distinct(s))")
    sys.exit(1 if tot else 0)


if __name__ == "__main__":
    main()
