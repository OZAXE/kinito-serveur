"""
Objets de Grande Soiree des jeux de parole : Juste Pinte, Qui de nous,
Undercover, Le Mime du comptoir. Les regles seules, puis le vrai serveur sans
reseau : l objet part de la poche, sert dans le jeu, et n arrive qu a qui il faut.

Usage : python tests/objets_parole_essai.py
"""
import asyncio
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import grande_soiree
import justepinte
import mime
import quidenous
import serveur
import suivi
import undercover
from jeux import objets
from jeux.table import salons

T = 1_800_000_000
ECHECS = []


def verifier(condition, texte):
    print(("  ok  " if condition else "  ECHEC  ") + texte)
    if not condition:
        ECHECS.append(texte)


def refuse(evenements, i):
    """Un refus : un seul message d erreur, pour lui."""
    return len(evenements) == 1 and evenements[0]["a"] == i and evenements[0]["msg"]["type"] == "erreur"


def noms(n):
    return ["J" + str(i) for i in range(n)]


def essai_justepinte():
    print("Le Juste Pinte : La fourchette")
    toutes = justepinte.questions(list(justepinte.JP_CATEGORIES))
    fausses = [q[1] for q in toutes for _ in range(50)
               for b, h in [justepinte.jp_fourchette(q, T)] if not (b <= q[2] <= h and b < h)]
    verifier(not fausses, f"la reponse est toujours entre les bornes ({len(toutes)} questions)")
    milieux = [abs((b + h) / 2 - q[2]) <= justepinte.tolerance(q) for q in toutes for _ in range(50)
               for b, h in [justepinte.jp_fourchette(q, T)]]
    part = sum(milieux) / len(milieux)
    verifier(part < 0.35, f"le milieu des bornes est rarement dans le mille ({part:.0%})")

    etat = justepinte.jp_initialiser(noms(3), T)
    version = etat["version"]
    ev = justepinte.jp_objet(etat, 1, T)
    verifier([e["a"] for e in ev] == [1] and etat["version"] == version + 1, "les bornes ne partent qu a lui")
    verifier("bas" not in json.dumps(justepinte.jp_etat_public(etat, T)), "rien dans l etat public")
    for i in range(3):
        justepinte.jp_action(etat, i, {"type": "jp_repondre", "valeur": 10 + i}, T)
    verifier(etat["phase"] == "revelation" and refuse(justepinte.jp_objet(etat, 1, T), 1), "refusee pendant la revelation")
    verifier(justepinte.jp_action(etat, 1, {"type": "jp_objet"}, T) == [], "impossible sans passer par l objet")


def essai_quidenous():
    print("Qui de nous : Roue de secours")
    etat = quidenous.qn_initialiser(noms(5), T)
    etat["suivi"] = suivi.creer(5)

    def voter(i, cible, pari):
        return quidenous.qn_action(etat, i, {"type": "qn_voter", "cible": cible, "pari": pari}, T)

    voter(0, 1, 2)
    verifier(refuse(quidenous.qn_objet(etat, 0, 2, T), 0), "refusee sur le joueur deja parie")
    verifier(refuse(quidenous.qn_objet(etat, 0, "x", T), 0), "refusee sans joueur")
    ev = quidenous.qn_objet(etat, 0, 1, T)
    verifier([e["a"] for e in ev] == [0] and ev[0]["msg"]["secours"] == 1, "second pari note, pour lui seul")
    verifier(refuse(quidenous.qn_objet(etat, 0, 3, T), 0), "un seul par carte")
    verifier("secours" not in json.dumps(quidenous.qn_etat_public(etat, T)), "secret pendant le vote")
    verifier(quidenous.qn_vote(etat, 0)["secours"] == 1, "retrouve apres une page rechargee")
    voter(1, 0, 3), voter(2, 1, 3), voter(3, 1, 3), voter(4, 1, 3)
    p = etat["resultat"]["paris"][0]
    verifier(etat["phase"] == "revelation" and p["bon"] and p["secours"] == 1, "le second pari fait gagner")
    verifier(etat["points"] == [1, 0, 0, 0, 0] and etat["resultat"]["boit"][0] == 0, "un point, pas deux, et rien a boire")
    verifier(suivi.lire(etat, "seul", 0) == 0, "pas d exploit « seul a avoir devine » avec deux paris")
    verifier(refuse(quidenous.qn_objet(etat, 0, 3, T), 0), "refusee pendant la revelation")
    for i in range(5):
        quidenous.qn_action(etat, i, {"type": "qn_suivant"}, T)
    verifier(etat["phase"] == "vote" and etat["secours"] == {}, "elle ne vaut que pour une carte")


def essai_undercover():
    print("Undercover : Encore un mot")
    etat = undercover.uc_initialiser(noms(5), T)
    verifier(refuse(undercover.uc_objet(etat, 0, 1, T), 0), "refusee pendant la lecture des mots")
    for i in range(5):
        undercover.uc_action(etat, i, {"type": "uc_pret"}, T)
    cible = etat["ordre"][0]
    moi = etat["ordre"][1]
    verifier(refuse(undercover.uc_objet(etat, moi, moi, T), moi), "pas sur soi-meme")
    ev = undercover.uc_objet(etat, moi, cible, T)
    texte = json.dumps(ev)
    verifier(ev[0]["a"] is None and not any(r in texte for r in ("civil", "white", "undercover")),
             "annonce a tous, sans un mot sur les roles")
    verifier(refuse(undercover.uc_objet(etat, etat["ordre"][2], cible, T), etat["ordre"][2]), "pas deux fois la meme cible")
    parles = []
    while etat["phase"] == "indices":
        j = etat["ordre"][etat["parole"]]
        parles.append(j)
        undercover.uc_action(etat, j, {"type": "uc_fini"}, T)
    verifier(len(parles) == 6 and parles[-1] == cible and etat["phase"] == "vote", "la cible reparle en dernier, puis on vote")
    verifier(refuse(undercover.uc_objet(etat, moi, cible, T), moi), "refusee pendant le vote")

    # Une cible partie avant de reparler : la partie avance quand meme.
    etat = undercover.uc_initialiser(noms(4), T)
    for i in range(4):
        undercover.uc_action(etat, i, {"type": "uc_pret"}, T)
    cible, moi = etat["ordre"][3], etat["ordre"][0]
    undercover.uc_objet(etat, moi, cible, T)
    undercover.uc_joueur_parti(etat, cible, T)
    verifier(refuse(undercover.uc_objet(etat, etat["ordre"][1], cible, T), etat["ordre"][1]), "pas sur un joueur parti")
    t = T
    for _ in range(12):
        if etat["phase"] != "indices":
            break
        t = etat["echeance"] + 1
        undercover.uc_expirer(etat, t)
    verifier(etat["phase"] == "vote", "la cible partie ne bloque pas la table")


def essai_mime():
    print("Le Mime du comptoir : Rallonge")
    etat = mime.mm_initialiser(noms(6), T)
    etat["equipes"] = [0, 1, 0, 1, 0, 1]
    mime.mm_action(etat, 0, {"type": "mm_lancer"}, T)
    joueur, equipe = etat["joueur"], etat["equipe"]
    ami = next(i for i in range(6) if i != joueur and etat["equipes"][i] == equipe)
    rival = next(i for i in range(6) if etat["equipes"][i] != equipe)
    verifier(refuse(mime.mm_objet(etat, ami, T), ami), "refusee avant le depart du chrono")
    mime.mm_action(etat, joueur, {"type": "mm_commencer"}, T)
    verifier(refuse(mime.mm_objet(etat, rival, T), rival), "refusee a l equipe d en face")
    avant = etat["echeance"]
    ev = mime.mm_objet(etat, ami, T + 5)
    verifier(ev[0]["a"] is None and etat["echeance"] == avant + mime._D["rallonge"], "un coequipier rallonge le chrono")
    verifier(refuse(mime.mm_objet(etat, joueur, T + 6), joueur), "une seule rallonge par tour")
    mime.mm_expirer(etat, avant + 1)
    verifier(etat["phase"] == "tour", "le tour continue apres l heure prevue")
    mime.mm_expirer(etat, etat["echeance"] + 1)
    mime.mm_action(etat, etat["joueur"], {"type": "mm_commencer"}, T + 100)
    verifier(etat["phase"] == "tour" and mime.mm_objet(etat, rival, T + 101)[0]["a"] is None, "l equipe suivante a droit a la sienne")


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
    """De la poche au jeu, pour les quatre jeux."""
    durees = grande_soiree.CONFIG["durees"]
    durees.update(lancement=0.05, fin_jeu=0.05)
    for jeu, ident, effet, secret in (
            ("justepinte", "justepinte_fourchette", "jp_fourchette", True),
            ("quidenous", "quidenous_secours", "qn_secours", True),
            ("undercover", "undercover_encore", "uc_encore", False),
            ("mime", "mime_rallonge", "mm_rallonge", False)):
        print("Serveur : " + objets.CATALOGUE[ident]["titre"])
        code = "OB" + jeu[:2].upper()
        table = []

        async def dire(j, genre, **m):
            async with serveur.verrou(salons[code]):
                await serveur.traiter_message(code, j, {"type": genre, **m})

        for n in noms(5):
            salon = salons.setdefault(code, serveur.nouveau_salon())
            async with serveur.verrou(salon):
                table.append(await serveur.arrivee(code, salon, FauxWS(), n))
        await dire(table[0], "gs_creer")
        await dire(table[0], "gs_regler", nb_jeux=4, programme=[jeu] * 4)
        await dire(table[0], "gs_lancer")
        e = serveur.couches[code]["gs"].etat
        e["programme"] = [jeu] * 4
        await dire(table[0], "gs_lancer")
        for _ in range(100):
            if e["phase"] == "jeu":
                break
            await asyncio.sleep(0.05)
        etat = salon["etat"]
        verifier(salon["jeu"] == jeu and suivi.actif(etat), "le jeu tourne, lance par la soiree")

        moi = 1
        await dire(table[moi], "gs_objet", objet=ident, cible="J2")
        verifier(effet not in table[moi]["ws"].types(), "sans l objet en poche : rien")
        e["j"]["j1"]["objets"] = [ident]
        if jeu == "undercover":
            await dire(table[moi], "gs_objet", objet=ident, cible="J2")
            verifier("gs_refus" in table[moi]["ws"].types() and e["j"]["j1"]["objets"] == [ident], "trop tot : refuse, et garde en poche")
            for j in table:
                await dire(j, "uc_pret")
        if jeu == "mime":
            await dire(table[0], "mm_lancer")
            if etat["equipes"][moi] != etat["equipe"]:
                etat["equipes"][moi] = etat["equipe"]
            await dire(table[etat["joueur"]], "mm_commencer")
        for _ in range(2):          # le second appui n a plus d objet a jouer
            await dire(table[moi], "gs_objet", objet=ident, cible="J2")
        vus = [t["ws"].types().count(effet) for t in table]
        verifier(vus == ([0, 1, 0, 0, 0] if secret else [1] * 5), "arrive a " + ("lui seul" if secret else "toute la table") + ", une fois")
        verifier(not e["j"]["j1"]["objets"], "la poche est vide")
        serveur.arreter_minuteurs(salon)
        for t in list(serveur._minuteurs_couches.values()):
            t.cancel()


if __name__ == "__main__":
    random.seed(int(sys.argv[1]) if len(sys.argv) > 1 else time.time())
    essai_justepinte()
    essai_quidenous()
    essai_undercover()
    essai_mime()
    asyncio.run(essai_serveur())
    print("TOUT EST BON" if not ECHECS else f"{len(ECHECS)} ECHEC(S)")
    sys.exit(1 if ECHECS else 0)
