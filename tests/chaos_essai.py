"""
Chaos : le vrai serveur, de faux telephones, des heures de jeu en quelques secondes.

L horloge est virtuelle : quand il n y a rien a faire, elle saute a la prochaine
echeance. Les joueurs jouent avec les cerveaux des bots (bots.py), et pendant le
chaos ils envoient des messages absurdes, appuient deux fois, se coupent, se
taisent, rechargent la page, ne font plus rien, partent tous en meme temps, ou
s assoient en pleine partie. Ensuite, selon le scenario :
  A tout le monde revient ; B tout le monde part et une partie revient ;
  C une partie ne revient jamais ; D un seul reste.
On signale : une partie qui n avance plus (GEL), un minuteur eteint alors qu il y
a du monde (SANS_MINUTEUR), une partie jamais finie, toute exception du serveur.

Usage : python tests/chaos_essai.py [jeux separes par des virgules, ou tous] [--g parties] [--g0 graine]
        [--chaos 0 a 1] [--n joueurs] [--passif 0, 0.5 (un joueur inactif) ou 1 (tous)] [--scen A|B|C|D]
        [--foule 0.01] (des retardataires en nombre, jusqu a 6 de plus que la table)
Une erreur se rejoue avec sa graine : --g0 <graine> --g 1.
"""
import argparse
import asyncio
import collections
import copy
import json
import logging
import os
import random
import selectors
import sys
import time
import traceback

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bots  # noqa: E402
import loupgarou  # noqa: E402
import serveur  # noqa: E402
from jeux import inactif  # noqa: E402
from fuzz_serveur import CHAMPS, TYPES, valeur_bizarre  # noqa: E402


class Horloge:
    t = 1_800_000_000.0


H = Horloge()
time.time = lambda: H.t


class Sel(selectors.DefaultSelector):
    def select(self, timeout=None):
        r = super().select(0)
        if r:
            return r
        if timeout is None:
            raise RuntimeError("boucle vide : plus aucun evenement")
        if timeout > 0:
            H.t += timeout + 1e-6
        return []


class Boucle(asyncio.SelectorEventLoop):
    def __init__(self): super().__init__(Sel()); self._clock_resolution = 1e-6
    def time(self): return H.t


# Un element par joueur, a allonger quand un retardataire s assoit.
PAR_JOUEUR = ("partis", "gorgees", "objets", "menottes", "dernier_reel", "mains", "armes", "verres", "elimine", "positions", "tours")

serveur.DEBIT_MESSAGES = 1000
serveur.RAFALE_MESSAGES = 5000
ERR = []


class Att(logging.Handler):
    def emit(self, r):
        s = r.getMessage()
        if r.exc_info:
            s += "\n" + "".join(traceback.format_exception(*r.exc_info)[-3:])
        ERR.append(s)


logging.getLogger().handlers = []
logging.getLogger().addHandler(Att(logging.ERROR))
logging.getLogger("serveur").setLevel(logging.ERROR)

DEM = {
    "kinito": [{"type": "demarrer", "difficulte": "normal"}], "beerbattle": [{"type": "bb_demarrer"}], "buckshot": [{"type": "bt_demarrer"}],
    "picolopoly": [{"type": "pp_demarrer", "difficulte": d} for d in ("facile", "normal", "difficile")],
    "menteur": [{"type": "mt_demarrer", "mode": m} for m in ("classique", "diable", "chaos")], "casino": [{"type": "cs_demarrer"}, {"type": "cs_demarrer", "mode": "tournoi", "intensite": "corse"}],
    "undercover": [{"type": "uc_demarrer", "famille": "melange"}, {"type": "uc_demarrer", "white": 1, "undercover": 1}, {"type": "uc_demarrer", "white": 2, "undercover": 0}],
    "telephone": [{"type": "td_demarrer", "vitesse": v, "mode": m} for v in ("flash", "rapide") for m in ("normal", "knockoff", "speedrun")],
    "conquete": [{"type": "sw_demarrer", "vitesse": v} for v in ("flash", "normale")],
    "justepinte": [{"type": "jp_demarrer", "manches": 5}], "quidenous": [{"type": "qn_demarrer", "manches": 5}],
    "mime": [{"type": "mm_demarrer", "mots": 20}],
    "baratin": [{"type": "ba_demarrer", "manches": 5}],
    "pacte": [{"type": "pa_demarrer", "manches": 6}],
    "tournee": [{"type": "tr_demarrer", "tours": 5}],
    "loupgarou": [{"type": "lg_demarrer"}, {"type": "lg_demarrer", "capitaine": True, "speciaux": "TOUS"}, {"type": "lg_demarrer", "capitaine": True, "speciaux": "HASARD"}],
    "pichenette": [{"type": "pf_demarrer", "buts": 3, "mode": m} for m in ("classique", "objets")],
    "bombe": [{"type": "bo_demarrer", "bombes": 10}],
    "encheres": [{"type": "en_demarrer", "lots": 6}],
    "petitbac": [{"type": "pb_demarrer", "manches": 4}],
    "eclair": [{"type": "ec_demarrer", "epreuves": 5}],
    "bourse": [{"type": "br_demarrer", "seances": 8}],
    "poste": [{"type": "po_demarrer", "mode": m} for m in ("court", "tous")],
    "casse": [{"type": "ca_demarrer", "coups": 3}],
    "blackout": [{"type": "bl_demarrer", "annees": 3}],
    "patrons": [{"type": "lp_demarrer", "semaines": 1}],
    "comptoirs": [{"type": "gc_demarrer", "duels": 2}],
    "faussaire": [{"type": "fa_demarrer", "manches": 3}],
    "curseur": [{"type": "cu_demarrer", "manches": 3}],
    "coupdefeu": [{"type": "cf_demarrer", "difficulte": d} for d in ("tranquille", "enfer")],
}
PREFIXE = {"beerbattle": "bb_", "buckshot": "bt_", "picolopoly": "pp_", "menteur": "mt_", "casino": "cs_", "undercover": "uc_", "telephone": "td_",
           "conquete": "sw_", "justepinte": "jp_", "quidenous": "qn_", "tournee": "tr_", "loupgarou": "lg_", "pichenette": "pf_", "mime": "mm_",
           "baratin": "ba_",
           "bombe": "bo_",
           "encheres": "en_",
           "petitbac": "pb_",
           "pacte": "pa_",
           "eclair": "ec_",
           "bourse": "br_",
           "poste": "po_",
           "casse": "ca_",
           "blackout": "bl_",
           "patrons": "lp_",
           "comptoirs": "gc_",
           "faussaire": "fa_",
           "curseur": "cu_",
           "coupdefeu": "cf_"}
EXTRA = {"tournee": ["tr_objet", "tr_acheter", "tr_distribuer", "tr_duel"], "pichenette": ["pf_objet"]}


class WS:
    headers = {}
    client = None

    def __init__(s, jeton, page):
        s.query_params = {"bat": "1", "page": page}
        if jeton:
            s.query_params["jeton"] = jeton
        s.q = asyncio.Queue()
        s.ouvert = True
        s.recus = []
        s.code = None

    async def accept(s): pass

    async def send_text(s, t):
        if not s.ouvert:
            raise RuntimeError("ferme")
        s.recus.append(json.loads(t, parse_constant=lambda c: ERR.append("JSON invalide pour un navigateur: " + c)))

    async def close(s, code=1000):
        if s.ouvert:
            s.ouvert = False
            s.code = code
            s.q.put_nowait(None)

    async def iter_text(s):
        while True:
            m = await s.q.get()
            if m is None:
                return
            yield m


def echange(e, i, rnd):
    """Picopoly : des echanges au hasard, a tout moment, qui se croisent (les bots n en proposent jamais)."""
    x = rnd.random()
    offre = next((o for o in e["offres"] if o["cible"] == i), None)
    if offre and x < .5:
        return {"type": "pp_repondre_echange", "id": offre["id"], "valeur": rnd.random() < .7}
    if x < .02:
        return {"type": "pp_annuler_echange"}
    if x > .15:
        return None
    c = rnd.choice([k for k in range(e["nb_joueurs"]) if k != i])
    m = {"type": "pp_proposer_echange", "cible": c}
    for qui, titres, argent in ((i, "donne", "argent_donne"), (c, "recoit", "argent_recu")):
        a_lui = [k for k, q in enumerate(e["proprietes"]) if q and q["proprietaire"] == qui]
        m[titres] = rnd.sample(a_lui, min(len(a_lui), rnd.randint(0, 3)))
        m[argent] = rnd.randint(0, e["argent"][qui]) if rnd.random() < .5 else 0
    return m


def extra(jeu, e, i, rnd):
    if e is None:
        return None
    p = e.get("phase")
    if jeu == "kinito" and p == "resultat":
        return {"type": "nouvelle_manche"}
    if jeu == "picolopoly" and p != "fin" and i < e["nb_joueurs"] and not e["faillite"][i]:
        return echange(e, i, rnd)
    if jeu == "telephone":
        # L hote et le meneur peuvent dormir (scenario passif) : le relais doit suffire.
        if p == "pret":
            return {"type": "td_reveler"}
        if p in ("revelation", "resultat_album"):
            return {"type": "td_suivant"}
    if jeu == "casino":
        if p == "hall":
            return {"type": "cs_choisir", "jeu": rnd.choice(["roulette", "blackjack", "poker"])}
        if p in ("mises", "resultat") and rnd.random() < .02:
            return {"type": "cs_hall"}
        if p == "jeu" and e["jeu"] == "blackjack" and e["t"]["courantes"][i] is not None and rnd.random() < .3:
            return {"type": "cs_bj_splitter"}
    return None


class Joueur:
    def __init__(s, monde, nom, page):
        s.m = monde
        s.nom = nom
        s.jeton = None
        s.ws = None
        s.page = page
        s.mem = {"vus": []}
        s.muet = False
        s.passif = False
        s.tache = None
        s.dernier = 0

    def salon(s): return serveur.salons.get(s.m.code)

    def moi(s):
        sl = s.salon()
        return next((j for j in sl["joueurs"] if serveur.meme_prenom(j["nom"], s.nom)), None) if sl else None

    def ouvrir(s):
        s.ws = WS(s.jeton if s.m.rnd.random() < .7 else None, s.page)
        s.tache = asyncio.ensure_future(serveur.connexion_table(s.ws, s.m.code, s.nom))

    async def fermer(s):
        if s.ws:
            await s.ws.close(1001)
        s.ws = None

    def envoyer(s, m):
        if s.ws and s.ws.ouvert:
            s.m.trace.append((round(H.t - s.m.t0, 1), s.nom, m))
            s.ws.q.put_nowait(m if isinstance(m, str) else json.dumps(m))

    def lire(s):
        if not s.ws:
            return
        obs = bots.OBSERVATEURS.get(s.m.jeu)
        for m in s.ws.recus:
            s.m.types[m.get("type")] += 1
            if m.get("type") == "ton_index":
                s.jeton = m.get("jeton") or s.jeton
            if m.get("type") == "erreur":
                s.dernier = H.t
                s.m.refus[m.get("message")] += 1
            if obs:
                try:
                    obs(s.mem, m)
                except Exception:
                    pass
        s.mem["vus"] = s.ws.recus
        s.ws.recus = []
        if not s.ws.ouvert and s.ws.code not in (4002,):
            s.ws = None

    def jouer(s):
        sl = s.salon()
        j = s.moi()
        if not sl or not j or not sl.get("etat") or sl.get("jeu") != s.m.jeu:
            return None
        a = extra(s.m.jeu, sl["etat"], j["index"], s.m.rnd)
        if a is None:
            try:
                a = bots.CERVEAUX[s.m.jeu](sl["etat"], j["index"], s.mem)
            except Exception:
                ERR.append("cerveau:" + traceback.format_exc()[-900:])
                return None
        if a:
            return {k: v for k, v in a.items() if not k.startswith("_")}


class Monde:
    def __init__(s, jeu, graine, args):
        s.jeu = jeu
        s.graine = graine
        s.a = args
        s.rnd = random.Random(graine)
        random.seed(graine)
        s.code = "ZZZZ"
        s.trace = []
        s.types = collections.Counter()
        s.refus = collections.Counter()
        s.t0 = H.t
        s.pb = []

    def fuzz(s, valide):
        r = s.rnd
        if valide and r.random() < .35:      # mutation d un message valide
            m = dict(valide)
            k = r.choice(list(m))
            if k != "type":
                m[k] = valeur_bizarre(r)
            return m
        p = PREFIXE.get(s.jeu)
        T = [t for t in TYPES if isinstance(t, str) and (t.startswith(
            p) if p else t in serveur.ACTIONS_KINITO)] + EXTRA.get(s.jeu, [])
        T = [t for t in T if t not in serveur_dem]
        m = {"type": r.choice(T)}
        for c in r.sample(CHAMPS + ["cible", "index_carte", "montant", "case",
                          "region", "choix", "objet", "des"], r.randint(0, 6)):
            m[c] = r.choice([valeur_bizarre(r), r.randint(0, 9)])
        return m

    def signature(s):
        sl = serveur.salons.get(s.code)
        e = sl and sl.get("etat")
        if not e:
            return None
        return json.dumps({k: v for k, v in e.items() if k not in ("version", "message")}, default=str, sort_keys=True)

    def minuteur(s):
        sl = serveur.salons.get(s.code)
        return any(sl.get(c) is not None and not sl[c].done() for g in serveur.JEUX.values() for c in g.minuteurs)

    def fini(s):
        sl = serveur.salons.get(s.code)
        e = sl and sl.get("etat")
        return e is None or serveur.JEUX[s.jeu].peut_relancer(e)

    def resume(s):
        sl = serveur.salons.get(s.code) or {}
        e = sl.get("etat") or {}
        return {k: e.get(k) for k in ("phase", "etape", "joueur", "courant", "joueur_courant", "joueur_en_placement", "chargeur", "echeance", "partis", "jeu", "attente", "dette", "tour", "elimine",
                                      "vivants", "tireur") if k in e} | {"t": round(H.t, 1), "presents": [(j["nom"], j["index"], not j["parti"]) for j in sl.get("joueurs", [])], "minuteur": s.minuteur() if sl else None}

    async def run(s):
        r = s.rnd
        g = serveur.JEUX[s.jeu]
        serveur.salons.clear()
        n = r.randint(g.min_joueurs, min(g.max_joueurs, s.a.max)) if not s.a.n else s.a.n
        noms = ["Al", "Bo", "Cé", "Didi", "Eve", "Fa", "Gus", "Hal", "Ida", "Jo",
                "Kim", "Lou", "Max", "Nina", "Oz", "Pam", "Quo", "Ré", "Sam", "Tim"]
        J = [Joueur(s, x, s.jeu) for x in noms[:n]]
        for j in J:
            j.ouvrir()
            await asyncio.sleep(.1)
        d = dict(s.a.dem or r.choice(DEM[s.jeu]))
        if d.get("speciaux") == "TOUS":
            d["speciaux"] = list(loupgarou.LG_SPECIAUX)
            d["loups"] = r.randint(1, 4)
        if d.get("speciaux") == "HASARD":
            L = list(loupgarou.LG_SPECIAUX)
            d["speciaux"] = r.sample(L, r.randint(0, len(L)))
            d["loups"] = r.randint(1, 4)
        J[0].envoyer(d)
        await asyncio.sleep(.2)
        sl = serveur.salons[s.code]
        if sl.get("jeu") != s.jeu:
            for j in J:
                j.lire()
            s.pb.append(("PAS_DEMARRE", d, n, dict(s.refus)))
            return
        chaos = s.a.chaos
        fin_chaos = H.t + s.a.duree
        retour = {}
        sig = s.signature()
        t_sig = H.t
        pire = 0
        fin = H.t + s.a.duree + s.a.fin
        scen = s.a.scen or r.choice("ABBBCCCD")
        fait = False
        s.scen = scen
        while H.t < fin and not (s.fini()):
            if H.t >= fin_chaos and not fait and chaos:
                fait = True
                for j in J:
                    j.muet = j.passif = False
                    retour.pop(j.nom, None)
                ordre = J[:]
                r.shuffle(ordre)
                garde = {"A": len(J), "B": r.randint(min(2, len(J)), len(J)),
                         "C": r.randint(min(2, len(J)), len(J)), "D": 1}[scen]
                if scen == "B":
                    for j in ordre:
                        await j.fermer()
                        await asyncio.sleep(r.choice([0, 0, .5]))
                    await asyncio.sleep(r.choice([1, 40, 300]))
                for j in ordre[garde:]:
                    await j.fermer()
                J = ordre[:garde]
                for j in J:
                    if j.ws is None or not j.ws.ouvert:
                        j.ouvrir()
                    await asyncio.sleep(r.choice([0, .2, 3]))
                t_sig = H.t
            en_chaos = H.t < fin_chaos and chaos
            for j in list(J):
                j.lire()
                if j.nom in retour:
                    if H.t >= retour[j.nom] or not en_chaos:
                        del retour[j.nom]
                        j.muet = False
                        j.ouvrir()
                    continue
                if j.ws is None and not j.nom in retour:
                    j.ouvrir()
                    continue
                if not j.muet and int(H.t) % 5 == 0:
                    j.envoyer_ping()
                if not en_chaos:
                    j.muet = False
                    j.passif = False
                if s.a.passif:
                    j.passif = s.a.passif >= 1 or J.index(j) == 0
                if j.muet:
                    continue
                a = None if j.passif or H.t - j.dernier < 2 else j.jouer()
                if en_chaos and r.random() < chaos * .5:
                    j.envoyer(s.fuzz(a))
                if a and r.random() < .5:
                    j.envoyer(a)
                    if en_chaos and r.random() < .15:
                        j.envoyer(a)      # double appui
                if en_chaos:
                    x = r.random()
                    if x < chaos * .03:
                        await j.fermer()
                        retour[j.nom] = H.t + r.choice([1, 3, 20, 60, 300])
                    elif x < chaos * .045:
                        j.muet = True
                        retour[j.nom] = H.t + r.choice([30, 60, 200])
                    elif x < chaos * .06:
                        j.ouvrir()                       # rechargement
                    elif x < chaos * .075:
                        j.passif = not j.passif
                    elif x < chaos * .08:
                        j.envoyer({"type": "resync"})
                    elif x < chaos * (.081 + s.a.foule) and len(J) < g.max_joueurs + (6 if s.a.foule else 1) and len(J) < 20:
                        k = Joueur(s, noms[len(J)], s.jeu)
                        J.append(k)
                        k.ouvrir()
                    elif x < chaos * (.083 + s.a.foule):                                  # tout le monde part d un coup
                        for k in J:
                            await k.fermer()
                            retour[k.nom] = H.t + r.choice([2, 30, 100, 400])
            await asyncio.sleep(1)
            if serveur.salons.get(s.code) is None:
                return
            x = s.signature()
            e = serveur.salons[s.code].get("etat")
            if x != sig:
                sig = x
                t_sig = H.t
            presents = sum(1 for j in serveur.salons[s.code]["joueurs"] if not j["parti"])
            if g.minuteurs and s.jeu not in ("kinito", "buckshot", "beerbattle") and e and presents and not s.fini():
                if not s.minuteur():
                    s.sansm = getattr(s, "sansm", 0) + 1
                    ok = (s.jeu == "casino" and e["phase"] == "hall") or s.a.ok_sans(e)
                    if s.sansm >= 3 and not ok:
                        s.pb.append(("SANS_MINUTEUR", e.get("phase"), e.get("etape"), s.resume()))
                        return
                else:
                    s.sansm = 0
            # Sans chrono, la table doit toujours attendre quelqu un de present.
            if s.jeu in inactif.JEUX_SUIVIS and e and presents and not s.fini():
                n = e["nb_joueurs"]
                courts = [k for k, v in e.items() if isinstance(v, list) and k in PAR_JOUEUR and len(v) != n]
                if courts:
                    s.pb.append(("TABLEAU_TROP_COURT", courts, None, s.resume()))
                    return
                en_lice = [j for j in serveur.salons[s.code]["joueurs"]
                           if not j["parti"] and j["index"] < n and not (e.get("elimine") or [False] * n)[j["index"]]]
                if en_lice and e["phase"] not in ("resultat", "attente") and inactif.JEUX_SUIVIS[s.jeu][0](serveur.salons[s.code]) is None:
                    s.pb.append(("ATTEND_UN_ABSENT", e["phase"], None, s.resume()))
                    return
            # Seul a une table de Kinito : on attend du monde, c est normal.
            seul = s.jeu == "kinito" and e and e["phase"] == "attente" and presents < 2
            if not en_chaos and H.t - max(t_sig, fin_chaos) > s.a.gel and not s.fini() and not seul:
                s.pb.append(("GEL " + scen, e.get("phase"), e.get("etape"), s.resume()))
                return
        if not s.fini() and s.a.exige_fin:
            s.pb.append(("PAS_FINI", s.resume()))
        # fermeture
        for j in J:
            await j.fermer()


def _ping(s):
    if s.ws and s.ws.ouvert:
        s.ws.q.put_nowait('{"type":"ping"}')


Joueur.envoyer_ping = _ping
serveur_dem = {x["type"] for v in DEM.values() for x in v}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("jeux", nargs="?", default="kinito,buckshot,beerbattle,menteur,conquete,pichenette")
    p.add_argument("--g", type=int, default=20)
    p.add_argument("--g0", type=int, default=1)
    p.add_argument("--chaos", type=float, default=.3)
    p.add_argument("--duree", type=float, default=900)
    p.add_argument("--fin", type=float, default=5400)
    p.add_argument("--gel", type=float, default=400)
    p.add_argument("--max", type=int, default=8)
    p.add_argument("--n", type=int, default=0)
    p.add_argument("--exige_fin", type=int, default=1)
    p.add_argument("--dem", type=json.loads, default=None)
    p.add_argument("--passif", type=float, default=0)
    p.add_argument("--scen", default="")
    p.add_argument("--foule", type=float, default=0, help="arrivees en plus pendant le chaos (0.01 : beaucoup)")
    p.add_argument("--v", type=int, default=0)
    a = p.parse_args()
    total = 0
    # Gribouillophone : une revelation a l arret attend que n importe qui la relance.
    a.ok_sans = lambda e: bool(e.get("relais"))
    for jeu in (DEM if a.jeux == "tous" else a.jeux.split(",")):
        tot = collections.Counter()
        ex = {}
        a2 = copy.copy(a)
        if jeu in ("kinito", "buckshot", "casino"):
            a2.exige_fin = 0
            a2.fin = min(a.fin, 2400)
        for gr in range(a.g0, a.g0 + a.g):
            ERR.clear()
            b = Boucle()
            asyncio.set_event_loop(b)
            b.set_exception_handler(lambda l, c: ERR.append("TACHE:" + str(c.get("message")) +
                                    "".join(traceback.format_exception(c["exception"])[-3:]) if c.get("exception") else ""))
            serveur._veilleur = None
            serveur._verrous_soirees.clear()
            m = Monde(jeu, gr, a2)
            try:
                b.run_until_complete(m.run())
            except Exception:
                m.pb.append(("SIMU", traceback.format_exc()[-1200:]))
            tt = [t for t in asyncio.all_tasks(b)]
            for t in tt:
                t.cancel()
            b.run_until_complete(asyncio.gather(*tt, return_exceptions=True))
            b.close()
            for q in m.pb:
                c = str(q[:3] if q[0] != "PAS_FINI" else q[0])[:200]
                tot[c] += 1
                ex.setdefault(c, (gr, q, m.trace[-6:]))
            for e in ERR:
                if e:
                    c = "ERR " + e.strip().splitlines()[-1][:160]
                    tot[c] += 1
                    ex.setdefault(c, (gr, e[-900:], m.trace[-3:]))
            if a.v:
                print(gr, round(H.t - m.t0), m.fini(), dict(m.types), dict(m.refus))
        print("=====", jeu, a.g, "parties", "OK" if not tot else "")
        for c, k in tot.most_common():
            print(k, "x", c)
            print("     ", *ex[c], sep="\n      ")
        sys.stdout.flush()
        total += len(tot)
    print("Tout est bon." if not total else f"ECHEC ({total} probleme(s) distinct(s))")
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
