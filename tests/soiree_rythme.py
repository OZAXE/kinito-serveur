"""
Gorgees de la Grande Soiree : combien chacun boit dans chacun des huit jeux.

Le vrai serveur, des bots et une horloge virtuelle (celle de chaos_essai.py) :
une partie d un quart d heure se joue en une seconde. Les bots jouent plus vite
que des gens : LENTEUR allonge leurs temps de reflexion, jeu par jeu. C est une
ESTIMATION, calee sur les durees deja retenues (BeerBattle 18 min et Cal 12
11 min a 8 joueurs), jamais mesuree avec des humains.

Au bout de DUREE la partie s arrete a la fin de la manche en cours, comme dans la
Grande Soiree.

Usage : python tests/soiree_rythme.py [--jeux a,b] [--niveaux x,y] [--n 4,6,8] [--parties 20]
Sort en erreur si, tous jeux confondus, un niveau s ecarte de son rythme (gorgees_heure,
pauses comprises) de plus de 25 % et de 5 gorgees, en tout ou pour une taille de table,
ou un jeu du simple au double. En dessous d une gorgee, on ne sait plus reduire : la petite table
des niveaux doux (Juste Pinte, Qui de nous) boit un peu plus que vise.
"""
import argparse
import asyncio
import json
import os
import random
import statistics
import sys

import chaos_essai as chaos       # pose l horloge virtuelle

import bots
import serveur
from doses import pour_la_table

LENTEUR = {"kinito": 3.5, "buckshot": 4.0, "beerbattle": 5.0, "menteur": 2.8,
           "justepinte": 2.4, "quidenous": 2.6, "undercover": 2.5, "mime": 1.2,
           "baratin": 2.6,
           "bombe": 1.0,
           "encheres": 1.0,
           "petitbac": 1.1,
           "pacte": 2.2,
           "eclair": 1.0,
           "bourse": 2.4,
           "poste": 1.5,
           "casse": 2.0,
           "blackout": 2.4,
           "patrons": 3.5,
           "comptoirs": 3.0,
           "faussaire": 1.4,
           "curseur": 2.4,
           "coupdefeu": 1.5}
PAUSE = 150           # entre deux jeux : podium, mises, et le temps de se resservir
ECART_JEU = 2.0       # un jeu seul peut s ecarter de ce facteur, la soiree entiere de 25 %
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "grande_soiree_config.json"), encoding="utf-8") as _f:
    CONFIG = json.load(_f)
NIVEAUX = CONFIG["niveaux"]
DUREE = CONFIG["durees"]["jeu"]
CUL_SEC = 10          # un cul sec compte pour dix gorgees (la moitie d un verre de BeerBattle)
APRES_MANCHE = 14     # Kinito : les des, le verdict, et on boit avant de relancer
PREFIXE = {"kinito": "demarrer", "buckshot": "bt_demarrer", "beerbattle": "bb_demarrer", "menteur": "mt_demarrer",
           "justepinte": "jp_demarrer", "quidenous": "qn_demarrer", "undercover": "uc_demarrer", "mime": "mm_demarrer",
           "baratin": "ba_demarrer",
           "bombe": "bo_demarrer",
           "encheres": "en_demarrer",
           "petitbac": "pb_demarrer",
           "pacte": "pa_demarrer",
           "eclair": "ec_demarrer",
           "bourse": "br_demarrer",
           "poste": "po_demarrer",
           "casse": "ca_demarrer",
           "blackout": "bl_demarrer",
           "patrons": "lp_demarrer",
           "comptoirs": "gc_demarrer",
           "faussaire": "fa_demarrer",
           "curseur": "cu_demarrer",
           "coupdefeu": "cf_demarrer"}


def fin_de_manche(jeu, e):
    """Le temps est ecoule : la manche en cours est-elle finie ?"""
    return {"kinito": e["phase"] in ("resultat", "lancer") and e.get("premiere_annonce"),
            "buckshot": e["phase"] == "composition", "menteur": e["phase"] == "revelation",
            "beerbattle": True, "justepinte": e["phase"] == "revelation", "quidenous": e["phase"] == "revelation",
            "undercover": e["phase"] == "revelation", "mime": e["phase"] in ("manche", "pret"),
            "baratin": e["phase"] == "revelation",
            "bombe": e["phase"] == "explosion",
            "encheres": e["phase"] == "resultat",
            "petitbac": e["phase"] in ("resultat", "lettre"),
            "pacte": e["phase"] == "bilan",
            "eclair": e["phase"] == "resultats",
            "bourse": e["phase"] == "bilan",
            "poste": e["phase"] == "bilan",
            "casse": e["phase"] == "bilan",
            "blackout": e["phase"] == "bilan",
            "patrons": e["phase"] == "bilan",
            "comptoirs": e["phase"] == "bilan",
            "faussaire": e["phase"] == "revelation",
            "curseur": e["phase"] == "revelation",
            "coupdefeu": e["phase"] == "bilan"}[jeu]


_voter = bots.CERVEAUX["quidenous"]


def voter_comme_des_potes(etat, i, mem):
    """Les bots designent au hasard, d ou beaucoup d ex aequo ; des potes sont souvent d accord."""
    a = _voter(etat, i, mem)
    if a and a["type"] == "qn_voter":
        favori = etat["manche"] % etat["nb_joueurs"]
        if favori != i and random.random() < 0.6:
            a["cible"] = favori
        if random.random() < 0.6:
            a["pari"] = favori
    return a


bots.CERVEAUX["quidenous"] = voter_comme_des_potes


class Compteur:
    """Ce que chacun boit vraiment, lu dans les messages et dans l etat."""

    def __init__(self, n):
        self.bu = [0.0] * n
        self.vu = 0

    def message(self, jeu, m):
        n = len(self.bu)
        t = m.get("type")
        donnees = 0        # gorgees donnees a l oral : a n importe qui
        if jeu == "kinito" and t == "fin_manche":
            self.bu[m["index_perdant"]] += CUL_SEC if m["gorgees"] is None else m["gorgees"]
            for p in m["paris"]:
                if p["gagne"]:
                    donnees += m["dose_pari"]
                else:
                    self.bu[p["index"]] += m["dose_pari"]
        elif jeu == "kinito" and t == "effet_special" and m["effet"] == "51":
            self.bu = [x + m["etat"]["doses"]["cinquante_et_un"] for x in self.bu]
        elif jeu == "buckshot" and t == "bt_tir":
            self.bu[m["cible"]] += m["a_boire"]
        elif jeu == "beerbattle" and t == "bb_paris_resultat":
            donnees += len(m["gagnants"])
            for i in m["perdants"]:
                self.bu[i] += 1
        for i in range(n):
            self.bu[i] += donnees / n


async def un_creneau(jeu, n, niveau, graine):
    """Un quart d heure de ce jeu : rejoue s il finit tot et que la config le demande."""
    bu, duree = await une_partie(jeu, n, niveau, graine, DUREE)
    while CONFIG["jeux"][jeu].get("rejouer") and DUREE - duree >= CONFIG["durees"]["rejouer_min"]:
        graine += 1000
        encore, d = await une_partie(jeu, n, niveau, graine, DUREE - duree)
        bu, duree = [a + b for a, b in zip(bu, encore)], duree + d
    return bu, duree


async def une_partie(jeu, n, niveau, graine, reste):
    random.seed(graine)
    bots.VITESSE = LENTEUR[jeu]
    serveur.salons.clear()
    code = "RYTM"
    salon = serveur.salons[code] = serveur.nouveau_salon()
    async with serveur.verrou(salon):
        for _ in range(n):
            (await serveur.ajouter_bot(code))["bot"] = False     # sinon la table passe pour deserte
        message = {"type": PREFIXE[jeu], **options(niveau, jeu, n)}
        await serveur.traiter_message(code, salon["joueurs"][0], message)
    assert salon.get("jeu") == jeu, (jeu, n)
    c = Compteur(n)
    ws = salon["joueurs"][0]["ws"]
    envoi = ws.send_text

    async def espion(texte):
        c.message(jeu, json.loads(texte))
        await envoi(texte)
    ws.send_text = espion
    debut = chaos.H.t
    resultat_a = None
    while True:
        e = salon["etat"]
        if serveur.JEUX[jeu].peut_relancer(e):
            break
        if chaos.H.t - debut > reste and fin_de_manche(jeu, e):
            break
        if chaos.H.t - debut > 3 * DUREE:
            break
        if jeu == "kinito":
            if e["phase"] != "resultat":
                resultat_a = None
            elif resultat_a is None:
                resultat_a = chaos.H.t
            elif chaos.H.t - resultat_a > APRES_MANCHE:
                async with serveur.verrou(salon):
                    await serveur.traiter_message(code, salon["joueurs"][0], {"type": "nouvelle_manche"})
        await asyncio.sleep(0.2)
    if jeu == "beerbattle":
        c.bu = [a + b for a, b in zip(c.bu, e["bues"])]
    if jeu in ("menteur", "justepinte", "quidenous", "undercover", "mime", "baratin", "bombe", "encheres", "petitbac", "pacte", "eclair", "bourse", "poste", "casse", "blackout", "patrons", "comptoirs", "faussaire", "curseur", "coupdefeu"):
        c.bu = [a + b for a, b in zip(c.bu, e["gorgees"])]
    if jeu == "menteur" and not e["doses"]["balle"]:
        c.bu = [b + (0 if v else CUL_SEC) for b, v in zip(c.bu, e["vivants"])]
    return c.bu, chaos.H.t - debut


def options(niveau, jeu, n):
    return pour_la_table(NIVEAUX[niveau]["jeux"].get(jeu, {}), n) if niveau else {}


def jouer(jeu, n, niveau, graine):
    boucle = chaos.Boucle()
    asyncio.set_event_loop(boucle)
    serveur._veilleur = None
    serveur._verrous_soirees.clear()
    try:
        return boucle.run_until_complete(un_creneau(jeu, n, niveau, graine))
    finally:
        taches = asyncio.all_tasks(boucle)
        for t in taches:
            t.cancel()
        boucle.run_until_complete(asyncio.gather(*taches, return_exceptions=True))
        boucle.close()


def principal():
    p = argparse.ArgumentParser()
    p.add_argument("--jeux", default=",".join(LENTEUR))
    p.add_argument("--niveaux", default=",".join(NIVEAUX))
    p.add_argument("--n", default="4,6,8")
    p.add_argument("--parties", type=int, default=20)
    a = p.parse_args()
    rates = []
    for niveau in a.niveaux.split(","):
        cible = NIVEAUX[niveau]["gorgees_heure"]
        extra = NIVEAUX[niveau]["gorgees_pari_rate"] * 0.55       # un peu plus d un pari sur deux rate
        print(f"\n{niveau} : {cible} gorgees par personne et par heure visees")
        bues, heures, tables = [], [], {}
        for jeu in a.jeux.split(","):
            ligne, du_jeu = [], []
            for n in map(int, a.n.split(",")):
                r = [jouer(jeu, n, niveau, g) for g in range(a.parties)]
                bu = statistics.mean(x for b, _ in r for x in b) + extra
                h = (statistics.mean(d for _, d in r) + PAUSE) / 3600
                bues.append(bu)
                heures.append(h)
                du_jeu.append(bu / h)
                tables.setdefault(n, []).append((bu, h))
                ligne.append(f"a {n} : {bu:4.1f} (le plus {statistics.mean(max(b) for b, _ in r):4.1f}) en {h * 60 - PAUSE / 60:4.1f} min = {bu / h:3.0f}/h")
            print(f"  {jeu:11s}" + "  |  ".join(ligne), flush=True)
            m = statistics.mean(du_jeu)
            if not cible / ECART_JEU <= m <= cible * ECART_JEU:
                rates.append(f"{niveau}, {jeu} : {m:.0f}/h pour {cible} visees")
        total = sum(bues) / sum(heures)
        print(f"  soiree     {total:.1f}/h")
        for n, t in tables.items():
            a_n = sum(b for b, _ in t) / sum(h for _, h in t)
            print(f"    a {n} joueurs : {a_n:.1f}/h")
            if abs(a_n - cible) > max(0.25 * cible, 5):
                rates.append(f"{niveau} a {n} joueurs : {a_n:.1f}/h pour {cible} visees")
        if abs(total - cible) > max(0.25 * cible, 5):
            rates.append(f"{niveau} : {total:.1f}/h sur la soiree pour {cible} visees")
    for r in rates:
        print("HORS CIBLE " + r)
    sys.exit(1 if rates else 0)


if __name__ == "__main__":
    principal()
