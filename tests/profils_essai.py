"""
Essais des profils (sans navigateur) : identifiant unique, un seul telephone a
la fois, points selon la duree, jeux sans fin, classements, invites, amis,
sauvegarde, routes HTTP, et vraies parties signalees par le serveur.

Usage : python tests/profils_essai.py
"""
import asyncio
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import serveur
from profils import CONFIG, Profils, Refus, heure_paris, points_partie, saison_de
from stockage import Sauvegarde, StockageMemoire

Sauvegarde.INTERVALLE = 0.01
ECHECS = []


def verifier(cond, quoi):
    print(("  ok  " if cond else "  ECHEC ") + quoi)
    if not cond:
        ECHECS.append(quoi)


def refuse(raison, fonction, *args, **kw):
    try:
        fonction(*args, **kw)
    except Refus as r:
        return r.raison == raison
    return False


class Horloge:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


async def neuf(stock=None):
    h = Horloge()
    p = Profils(h)
    stock = stock or StockageMemoire()
    s = Sauvegarde(stock)
    await p.charger(stock, s)
    return p, h, stock, s


def salon(h, noms, duree=0, etat=None, bots=(), partis=()):
    return {"joueurs": [{"nom": n, "index": i, "parti": n in partis, "bot": n in bots} for i, n in enumerate(noms)],
            "etat": {"nb_joueurs": len(noms), **(etat or {})}, "debut_jeu": h.t - duree}


def points(lignes):
    return {x["nom"]: x["points"] for x in lignes}


async def essai_compte():
    print("Identifiant et connexion")
    p, h, _, _ = await neuf()
    cle, j1 = p.creer("#Enzo26", "Enzo")
    verifier(p.comptes[cle]["identifiant"] == "Enzo26", "le # est facultatif, la casse est gardée")
    verifier(refuse("pris", p.creer, "enzo26", "Autre"), "identifiant unique, majuscules indifférentes")
    for mauvais in ("ab", "a" * 17, "Enzo 26", "Zoé26", "a/b", "", None, 12, ["x"]):
        verifier(refuse("forme", p.creer, mauvais, "X"), f"identifiant refusé : {mauvais!r}")
    verifier(j1 not in json.dumps(p.comptes), "la base ne contient pas le jeton")

    verifier(refuse("occupe", p.entrer, "Enzo26"), "deuxième téléphone refusé, le premier garde la place")
    verifier(p.entrer("Enzo26", j1) == (cle, j1), "page rechargée : même téléphone accepté")
    h.t += CONFIG["session"] - 5
    verifier(refuse("occupe", p.entrer, "Enzo26"), "téléphone verrouillé un instant : place gardée")
    h.t += 10
    _, j2 = p.entrer("Enzo26")
    verifier(j2 != j1, "téléphone éteint : un autre peut entrer après le délai")
    verifier(p.entrer("Enzo26", j1) == (cle, j1), "le téléphone d'origine reprend son compte tout de suite")
    verifier(refuse("occupe", p.entrer, "Enzo26", j2), "et l'autre est refusé")

    p.quitter("Enzo26", j1)
    _, j3 = p.entrer("Enzo26")
    verifier(refuse("occupe", p.entrer, "Enzo26", j1), "après « Se déconnecter », l'ancien téléphone n'a plus de droit")
    h.t += CONFIG["session"] + 1
    _, j4 = p.entrer("Enzo26")
    verifier(p.entrer("Enzo26", j3) == (cle, j3), "le nouveau téléphone est devenu celui d'origine")
    h.t += CONFIG["origine"] + 1
    _, j5 = p.entrer("Enzo26")
    verifier(refuse("occupe", p.entrer, "Enzo26", j3), "origine absente une semaine (Safari vidé) : le nouveau la remplace")
    verifier(refuse("inconnu", p.entrer, "Personne"), "identifiant inconnu")


async def essai_points():
    print("Barème")
    verifier(points_partie(30, 4, 1) == (0, 0), "moins d'une minute : rien")
    verifier([points_partie(m * 60, 4, 1) for m in (5, 10, 25, 50, 90)] == [(1, 3), (2, 6), (4, 10), (6, 16), (6, 16)],
             "5, 10, 25, 50 et 90 min")
    verifier(points_partie(1200, 6, 4) == (2, 3), "plus de la moitié gagne : victoire deux fois moindre")
    verifier(points_partie(1200, 4, 2) == (2, 6), "2 contre 2 : victoire entière")
    verifier(all(g > a for d in (60, 600, 1500, 3000) for a, g in [points_partie(d, 3, 3)]), "gagner vaut toujours plus")

    p, h, _, _ = await neuf()
    p.creer("Enzo26", "Enzo")
    p.signe("enzo26", "Enzo", "ABCD")
    s = salon(h, ["Enzo", "Léa", "Tom"], 1200)
    p.resultat("ABCD", s, "tournee", "victoire", ["Enzo"], ["Léa", "Tom"], {})
    p.resultat("ABCD-2", salon(h, ["Léa", "Tom"], 300), "menteur", "victoire", ["Léa"], [], {})
    verifier(points(p.classement_soiree("ABCD")) == {"Enzo": 6, "Léa": 5, "Tom": 3}, "soirée : toutes les tables, invités compris")
    verifier(points(p.classement_general("enzo26")) == {"Enzo": 6}, "général : les profils seulement")
    p.resultat("ABCD", salon(h, ["Enzo", "Bot Léa"], 1200, bots=["Bot Léa"]), "menteur", "victoire", ["Enzo"], [], {})
    p.resultat("ABCD", salon(h, ["Enzo", "Léa"], 1200, partis=["Léa"]), "menteur", "victoire", ["Enzo"], [], {})
    verifier(p.comptes["enzo26"]["bilan"]["points"] == 6, "rien contre des bots, ni seul à table")
    s = salon(h, ["Enzo", "Tom", "Léa"], 700, {"spectateurs": [2]})
    p.resultat("ABCD", s, "pichenette", "victoire", ["Tom"], ["Enzo"], {})
    verifier(points(p.classement_soiree("ABCD")) == {"Enzo": 8, "Tom": 9, "Léa": 5}, "un spectateur ne marque pas")

    p.creer("Lea99", "Léa")
    verifier(p.signe("lea99", "léa", "ABCD") is False and p.comptes["lea99"]["bilan"]["points"] == 5, "profil créé en soirée : ses points le suivent")
    verifier(len(p.classement_soiree("ABCD")) == 3, "sans ligne en double")
    p.creer("Autre1", "Enzo")
    verifier(p.signe("autre1", "Enzo", "ABCD") is True, "prénom déjà pris dans la soirée : signalé")
    p.signe("enzo26", "Zozo", "ABCD")
    p.resultat("ABCD", salon(h, ["Zozo", "Tom"], 300), "menteur", "victoire", ["Zozo"], [], {})
    verifier(points(p.classement_soiree("ABCD", "enzo26"))["Zozo"] == 11, "nom changé : même profil, même ligne")

    h.t += CONFIG["soiree"] + 1
    verifier(p.classement_soiree("ABCD") == [], "le lendemain, le classement de la soirée est vide")
    p.resultat("ABCD", salon(h, ["Zozo", "Tom"], 300), "menteur", "victoire", ["Tom"], [], {})
    verifier(points(p.classement_soiree("ABCD")) == {"Tom": 3, "Zozo": 1}, "même code, nouvelle soirée à zéro")
    v = p.vue("enzo26", lambda s, n: None)
    verifier([x["points"] for x in v["soirees"]] == [1, 11] and v["points"] == 12 and v["parties"] == 4 and v["victoires"] == 2,
             "historique : deux soirées, total gardé")


async def essai_saisons():
    print("Saisons")
    t = lambda *a: datetime(*a, tzinfo=timezone.utc).timestamp()
    attendu = {(2026, 12, 20, 22, 59): "2026-automne", (2026, 12, 20, 23, 0): "2026-hiver", (2027, 1, 1, 0, 0): "2026-hiver",
               (2027, 3, 20, 22, 59): "2026-hiver", (2027, 3, 20, 23, 0): "2027-printemps",
               (2027, 6, 20, 21, 59): "2027-printemps", (2027, 6, 20, 22, 0): "2027-ete", (2027, 9, 20, 22, 0): "2027-automne"}
    for quand, nom in attendu.items():
        verifier(saison_de(t(*quand)) == nom, f"{quand} UTC : {nom}")
    verifier([heure_paris(t(2026, *q)).hour for q in ((3, 29, 0, 59), (3, 29, 1, 0), (10, 25, 0, 59), (10, 25, 1, 0))] == [1, 3, 2, 2],
             "changements d'heure de 2026")

    p, h, stock, s = await neuf()
    for i, n in (("Enzo26", "Enzo"), ("Lea99", "Léa")):
        p.creer(i, n)
        p.signe(i.lower(), n, "ABCD")
    h.t = t(2027, 3, 20, 22, 0)
    p.resultat("ABCD", salon(h, ["Enzo", "Léa"], 1200), "tournee", "victoire", ["Enzo"], [], {})
    h.t += 7200
    verifier(p.classement_general("enzo26") == [], "nouvelle saison : classement à zéro")
    p.resultat("ABCD", salon(h, ["Enzo", "Léa"], 300), "menteur", "victoire", ["Léa"], [], {})
    verifier(points(p.classement_general()) == {"Léa": 3, "Enzo": 1}, "printemps compté à part")
    verifier(points(p.classement_general(None, "2026-hiver")) == {"Enzo": 6, "Léa": 2}, "l'hiver reste consultable")
    verifier(points(p.classement_soiree("ABCD")) == {"Enzo": 7, "Léa": 5}, "une soirée à cheval reste entière")
    verifier(p.saisons() == ["2027-printemps", "2026-hiver"], "liste des saisons, la plus récente d'abord")
    verifier(p.vue("enzo26", lambda s, n: None)["points"] == 7, "le total du profil n'est pas remis à zéro")
    verifier(p.classement_general(None, "n'importe quoi") == [], "saison inconnue : vide")


async def essai_sans_fin():
    print("Jeux sans fin")
    p, h, _, _ = await neuf()
    noms = ["A", "B", "C"]
    s = salon(h, noms)
    for perdant in ("A", "B", "A", "B", "A", "C"):
        h.t += 60
        p.resultat("KINI", s, "kinito", "manche", [], [perdant], {"gorgees": 2})
    verifier(p.classement_soiree("KINI") == [], "Kinito : rien avant la fin des comptes")
    p.resultat("KINI", s, "kinito", "fin_jeu", [], [], {})
    verifier(points(p.classement_soiree("KINI")) == {"C": 3, "A": 1, "B": 1}, "changement de jeu : le moins de défaites gagne")
    s = salon(h, noms)
    for _ in range(16):
        h.t += 60
        p.resultat("KINI", s, "kinito", "manche", [], ["C"], {})
    verifier(points(p.classement_soiree("KINI")) == {"A": 4, "B": 4, "C": 5}, "quart d'heure : comptes faits, A et B ex aequo")
    p.resultat("KINI", s, "kinito", "fin_jeu", [], [], {})
    verifier(points(p.classement_soiree("KINI"))["A"] in (4, 6), "la fin d'un bloc à peine entamé ne casse rien")

    s = salon(h, noms)
    h.t += 120
    p.resultat("BUCK", s, "buckshot", "manche", [], [], {"gorgees": {"A": 3, "B": 0, "C": 1}})
    p.verifier_tables(lambda t, j: False)
    verifier(points(p.classement_soiree("BUCK")) == {"B": 3, "A": 1, "C": 1}, "Buckshot, table désertée : le moins de gorgées gagne")

    s = salon(h, noms)
    h.t += 120
    p.resultat("CASI", s, "casino", "coup", [], [], {"jetons": {"A": -50, "B": -10}})
    p.verifier_tables(lambda t, j: True)
    verifier(p.classement_soiree("CASI") == [], "Casino : la table joue encore")
    p.tout_solder()
    verifier(points(p.classement_soiree("CASI")) == {"B": 3, "A": 1}, "Casino : le plus gros gain, sans ceux qui n'ont pas misé")

    s = salon(h, noms)
    h.t += 1260
    p.resultat("TOUR", s, "casino", "victoire", ["B"], [], {"tournoi": True})
    verifier(points(p.classement_soiree("TOUR")) == {"B": 6, "A": 2, "C": 2}, "Casino, tournoi : compté comme une partie, B gagne")


async def essai_amis():
    print("Amis")
    p, h, _, _ = await neuf()
    for i, n in (("Enzo26", "Enzo"), ("Lea99", "Léa"), ("Tom01", "Tom")):
        p.creer(i, n)
        p.signe(i.lower(), n, "ABCD")
    ou = lambda s, n: {"table": s + "-2", "jeu": "tournee"}
    pub = {c: p.comptes[c]["pub"] for c in p.comptes}
    verifier(p.demander_ami("enzo26", pub["lea99"]) is False, "demande à quelqu'un de la soirée")
    v = p.vue("lea99", ou)
    verifier(v["demandes"] == [{"pub": pub["enzo26"], "nom": "Enzo"}] and v["amis"] == [], "Léa voit la demande, pas encore amis")
    p.repondre_ami("lea99", pub["enzo26"], True)
    a = p.vue("enzo26", ou)["amis"][0]
    verifier((a["nom"], a["en_ligne"], a["soiree"], a["table"], a["jeu"]) == ("Léa", True, "ABCD", "ABCD-2", "tournee"), "amis : où elle joue")
    verifier([x["nom"] for x in p.vue("enzo26", ou)["proches"]] == ["Tom"], "à ajouter : ceux de la même soirée")
    verifier(p.demander_ami("enzo26", pub["tom01"]) is False and p.demander_ami("tom01", pub["enzo26"]) is True, "demandes croisées : amis")
    verifier(refuse("soi", p.demander_ami, "enzo26", pub["enzo26"]), "pas ami avec soi-même")
    verifier(refuse("deja", p.demander_ami, "enzo26", pub["tom01"]), "déjà ami")
    verifier(refuse("absent", p.demander_ami, "enzo26", "tom01"), "pas d'ajout par identifiant")
    verifier(refuse("absente", p.repondre_ami, "enzo26", "xxx", True), "accepter une demande qui n'existe pas")
    h.t += 100
    a = p.vue("enzo26", ou)["amis"][0]
    verifier(not a["en_ligne"] and a["soiree"] is None, "téléphone rangé : plus en ligne, soirée non montrée")
    texte = json.dumps([p.vue("enzo26", ou), p.classement_general("enzo26")]).lower()
    verifier("lea99" not in texte and "tom01" not in texte, "l'identifiant des autres n'est jamais envoyé")
    p.retirer_ami("enzo26", pub["lea99"])
    verifier(p.vue("lea99", ou)["amis"] == [], "retiré des deux côtés")


async def essai_sauvegarde():
    print("Sauvegarde")
    p, h, stock, s = await neuf()
    _, jeton = p.creer("Enzo26", "Enzo")
    p.signe("enzo26", "Enzo", "ABCD")
    p.resultat("ABCD", salon(h, ["Enzo", "Tom"], 700), "tournee", "victoire", ["Tom"], [], {})
    await s.vider()
    q, _, _, _ = await neuf(stock)
    verifier(q.comptes == p.comptes and q.scores == p.scores, "tout revient après un redémarrage")
    verifier(refuse("occupe", q.entrer, "Enzo26"), "juste après un redémarrage, le téléphone connecté garde la place")
    verifier(q.entrer("Enzo26", jeton)[1] == jeton, "et il se reconnecte sans rien faire")

    class Muette(StockageMemoire):
        async def lister(self, prefixe):
            raise OSError("base en panne")

    r, _, _, _ = await neuf(Muette())
    verifier(refuse("indisponible", r.creer, "Enzo26", "Enzo"), "base en panne : aucun compte recréé par-dessus")
    verifier(r.resultat("ABCD", salon(h, ["A", "B"], 700), "tournee", "victoire", ["A"], [], {}) == {} and not r.scores,
             "base en panne : aucun classement écrasé")
    os.environ["DATABASE_URL"] = "postgresql://absente"
    try:
        r, _, _, _ = await neuf()
        verifier(not r.disponible, "base prévue mais repli en mémoire : profils fermés")
    finally:
        del os.environ["DATABASE_URL"]


async def essai_base_retrouvee():
    print("Base retrouvée après le démarrage")

    class Capricieuse(StockageMemoire):
        durable = True
        muette = True

        async def lister(self, prefixe):
            if self.muette:
                raise OSError("base endormie")
            return await super().lister(prefixe)

    stock = Capricieuse()
    p, _, _, s = await neuf(StockageMemoire())
    p.creer("Enzo26", "Enzo")
    await stock.ecrire("compte:enzo26", p.comptes["enzo26"])
    serveur.REESSAI_BASE = 0.02
    await serveur.demarrage(stock)
    verifier(refuse("indisponible", serveur.profils.creer, "Enzo26", "Autre"), "base endormie : profils fermés")
    stock.muette = False
    await asyncio.sleep(0.2)
    verifier(serveur.profils.disponible and refuse("pris", serveur.profils.creer, "Enzo26", "Autre"),
             "base réveillée : les profils reviennent tout seuls")


class FauxWS:
    query_params = {}

    async def send_text(self, t):
        pass

    async def close(self, code=1000):
        pass


async def essai_serveur():
    """De vraies parties : le serveur signale, les points arrivent."""
    print("Avec le vrai serveur")
    await serveur.demarrage(StockageMemoire())
    p = serveur.profils
    p.creer("Enzo26", "Enzo")
    code = "PROF"
    sal = serveur.salons[code] = serveur.nouveau_salon()
    joueurs = []
    for n in ("Enzo", "Tom", "Léa"):
        async with serveur.verrou(sal):
            joueurs.append(await serveur.arrivee(code, sal, FauxWS(), n))
    p.signe("enzo26", "Enzo", serveur._soiree_ouverte("prof-2"))

    async def dire(i, m):
        async with serveur.verrou(sal):
            await serveur.traiter_message(code, joueurs[i], m)

    await dire(0, {"type": "bb_demarrer"})
    sal["debut_jeu"] -= 700
    async with serveur.verrou(sal):
        await serveur.signaler(code, "beerbattle", "victoire", gagnants=["Enzo"])
    verifier(points(p.classement_soiree(code)) == {"Enzo": 6, "Tom": 2, "Léa": 2}, "BeerBattle : le survivant marque 6")
    await dire(0, {"type": "cs_demarrer", "remplacer": True})
    verifier(sal["jeu"] == "casino", "casino ouvert")
    await dire(0, {"type": "cs_choisir", "jeu": "roulette"})
    etat = sal["etat"]
    etat["bilan"] = {"num": 7, "lignes": [{"joueur": 0, "delta": -20}, {"joueur": 1, "delta": 40}]}
    sal["debut_jeu"] -= 700
    from jeux.casino import cs_publier
    async with serveur.verrou(sal):
        await cs_publier(code, [])
        await cs_publier(code, [])
    verifier(p.sans_fin.get(code, {}).get("manches") == 1, "Casino : un coup compté une seule fois")
    await dire(0, {"type": "retour_salon"})
    verifier(points(p.classement_soiree(code)) == {"Enzo": 8, "Tom": 8, "Léa": 2}, "retour en salle d'attente : comptes faits")
    ou = serveur._ou_est(code, "enzo")
    verifier(ou == {"table": code, "jeu": None} and serveur._ou_est("ZZZZ", "Enzo") is None, "où est un joueur")
    serveur.arreter_minuteurs(sal)
    serveur.salons.pop(code)


async def essai_routes():
    """Les routes, en appelant l application directement (ASGI), sans dependance de plus."""
    print("Routes HTTP")

    async def appel(methode, chemin, corps=None, profil=None, brut=None, ip=None):
        adresse, _, requete = chemin.partition("?")
        contenu = brut if brut is not None else json.dumps(corps).encode() if corps is not None else b""
        entetes = [(b"x-profil", profil.encode())] if profil else []
        if ip:
            entetes.append((b"x-forwarded-for", ip.encode()))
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
                           "headers": entetes, "client": ("127.0.0.1", 1), "server": ("x", 80), "scheme": "http",
                           "root_path": ""}, recevoir, envoyer)
        texte = b"".join(m.get("body", b"") for m in recus if m["type"] == "http.response.body")
        return recus[0]["status"], json.loads(texte)

    st, r = await appel("POST", "/profil/creer", {"identifiant": "#Zoe_7", "nom": " Zoé "})
    verifier(st == 200 and r["profil"]["nom"] == "Zoé", "créer")
    moi = "Zoe_7:" + r["jeton"]
    verifier((await appel("POST", "/profil/creer", {"identifiant": "ZOE_7", "nom": "X"}))[1]["raison"] == "pris", "déjà pris")
    st, r = await appel("GET", "/profil", profil="Zoe_7:faux")
    verifier(st == 409 and r["raison"] == "occupe" and r["attente"] > 0, "deuxième téléphone : refus et délai annoncé")
    serveur.salons["ROUT"] = serveur.nouveau_salon()
    st, r = await appel("POST", "/profil/signe", {"nom": "Zoé", "soiree": "ROUT"}, moi)
    verifier(st == 200 and r["demandes"] == 0 and not r["nom_pris"], "signe de vie")
    for corps in ({"nom": 3, "soiree": ["x"]}, {"nom": None, "soiree": "nimporte"}):
        verifier((await appel("POST", "/profil/signe", corps, moi))[0] == 200, f"signe de travers : {corps}")
    verifier((await appel("GET", "/profil", profil=moi))[1]["profil"]["nom"] == "Zoé", "le nom n'est pas effacé")
    for corps in ({}, {"action": "demander"}, {"action": "retirer", "pub": ["x"]}, {"action": "accepter", "pub": "x"}, {"action": 4}):
        st, _ = await appel("POST", "/profil/amis", corps, moi)
        verifier(st in (400, 404), f"amis de travers refusé : {corps} ({st})")
    verifier((await appel("POST", "/profil/creer", brut=b"[[["))[0] == 400, "corps illisible")
    verifier((await appel("POST", "/profil/creer", brut=b"x" * 5000))[0] == 413, "corps trop gros")
    verifier((await appel("GET", "/profil"))[0] == 404, "sans identifiant")
    st, r = await appel("GET", "/classement?soiree=ROUT")
    verifier(st == 200 and r["soiree"] == [] and r["general"] is None and r["saison"] in r["saisons"], "classement sans profil : la soirée seulement")
    codes = [(await appel("GET", "/profil", profil=f"inconnu{i}:x", ip="9.9.9.9"))[0] for i in range(40)]
    verifier(codes[0] == 404 and codes[-1] == 429, "deviner les identifiants est freiné")
    verifier((await appel("GET", "/profil", profil=moi, ip="9.9.9.9"))[0] == 200, "sans bloquer les vrais profils du même wifi")
    verifier((await appel("POST", "/profil/quitter", {}, moi))[0] == 200 and
             (await appel("GET", "/profil", profil="Zoe_7:"))[0] == 200, "se déconnecter, puis revenir ailleurs")
    serveur.salons.pop("ROUT")


async def principal():
    await essai_compte()
    await essai_points()
    await essai_saisons()
    await essai_sans_fin()
    await essai_amis()
    await essai_sauvegarde()
    await essai_base_retrouvee()
    await essai_serveur()
    await essai_routes()
    print()
    if ECHECS:
        print(f"{len(ECHECS)} ECHEC(S) :", *ECHECS, sep="\n - ")
        sys.exit(1)
    print("Tous les essais des profils passent.")


asyncio.run(principal())
