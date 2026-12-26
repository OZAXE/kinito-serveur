"""
Essais des fondations du serveur (sans reseau, sans navigateur) :
- regle unique de lancement et de changement de jeu, dans un meme salon ;
- retour en salle d attente ;
- couches paralleles : creation, routage des messages, signaux des jeux,
  minuteur, survie a la liberation du salon ;
- sauvegarde et rechargement apres redemarrage (memoire, et Postgres si
  TEST_DATABASE_URL est defini).

Usage : python tests/fondations_essai.py
        TEST_DATABASE_URL=postgresql://... python tests/fondations_essai.py
"""
import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import serveur
import enquete as moteur_enquete
from couches import Couche, enregistrer
from stockage import StockageMemoire, StockagePostgres, Sauvegarde

serveur.DELAI_SALON_VIDE = 0.2
Sauvegarde.INTERVALLE = 0.05


class FauxWS:
    def __init__(self, jeton=None):
        self.query_params = {"jeton": jeton} if jeton else {}
        self.recus = []

    async def send_text(self, t):
        import json
        self.recus.append(json.loads(t))

    async def close(self, code=1000):
        pass

    def types(self):
        return [m.get("type") for m in self.recus]


@enregistrer
class CoucheEssai(Couche):
    prefixe = "tst"

    def __init__(self, code):
        super().__init__(code)
        self.evenements = []
        self.actions = []
        self.reveils = 0
        self.echeance_a = None
        self.fini = False

    @classmethod
    async def creer(cls, code, nom, message):
        return cls(code) if message["type"] == "tst_lancer" else None

    def terminee(self):
        return self.fini

    def exporter(self):
        return {"evenements": self.evenements, "actions": self.actions}

    @classmethod
    def importer(cls, code, d):
        c = cls(code)
        c.evenements, c.actions = d["evenements"], d["actions"]
        return c

    def prochaine_echeance(self):
        return self.echeance_a

    async def echeance(self, ctx):
        self.reveils += 1
        self.echeance_a = None
        await ctx.diffuser({"type": "tst_reveil"})

    async def action(self, ctx, nom, message):
        self.actions.append([nom, message["type"]])
        if message["type"] == "tst_minuteur":
            self.echeance_a = ctx.maintenant() + 0.1
        if message["type"] == "tst_finir":
            self.fini = True
        await ctx.envoyer_nom(nom, {"type": "tst_ok"})

    async def arrivee(self, ctx, nom):
        await ctx.envoyer_nom(nom, {"type": "tst_etat", "n": len(self.actions)})

    async def evenement_jeu(self, ctx, ev):
        self.evenements.append([ev["jeu"], ev["type"]])


ECHECS = []


def verifier(cond, quoi):
    print(("  ok  " if cond else "  ECHEC ") + quoi)
    if not cond:
        ECHECS.append(quoi)


async def entrer(code, nom):
    if code not in serveur.salons:
        serveur.salons[code] = serveur.nouveau_salon()
    salon = serveur.salons[code]
    ws = FauxWS()
    async with serveur.verrou(salon):
        j = await serveur.arrivee(code, salon, ws, nom)
    return j, ws


async def envoyer(code, joueur, message):
    salon = serveur.salons[code]
    async with serveur.verrou(salon):
        await serveur.traiter_message(code, joueur, message)


async def partir(code, joueur):
    salon = serveur.salons[code]
    async with serveur.verrou(salon):
        await serveur.depart(code, joueur, joueur["ws"])


async def essai_changement_de_jeu():
    print("Changement de jeu dans un meme salon")
    await serveur.demarrage(StockageMemoire())
    code = "ABCD"
    joueurs = [await entrer(code, n) for n in ("Lea", "Max", "Zoe")]
    a, wa = joueurs[0]
    salon = serveur.salons[code]

    await envoyer(code, a, {"type": "demarrer"})
    verifier(salon["jeu"] == "kinito", "Kinito demarre depuis la salle d attente")
    etat = salon["etat"]
    await envoyer(code, a, {"type": "demarrer"})
    verifier(salon["etat"] is etat, "un second « demarrer » ne remet pas Kinito a zero")

    # Sans confirmation (« remplacer »), une partie en cours n est pas remplacee :
    # seul le demandeur recoit le refus, et la partie continue.
    _, wb = joueurs[1]
    wa.recus.clear()
    wb.recus.clear()
    await envoyer(code, a, {"type": "pp_demarrer"})
    verifier(salon["jeu"] == "kinito" and salon["etat"] is etat, "Picopoly sans confirmation ne remplace pas Kinito")
    refus = [m for m in wa.recus if m.get("type") == "erreur"]
    verifier(refus and refus[0].get("partie_en_cours") == "kinito" and "Kinito" in refus[0]["message"],
             "  le demandeur est prevenu qu une partie est en cours")
    verifier("erreur" not in wb.types(), "  les autres ne sont pas deranges")
    await envoyer(code, a, {"type": "pp_demarrer", "remplacer": "oui"})
    verifier(salon["jeu"] == "kinito", "  « remplacer » doit valoir true, pas n importe quoi")
    info = await serveur.info_salon(code)
    verifier(info["jeu"] == "kinito" and isinstance(info["depuis"], int) and info["fini"] is False,
             "/salon donne depuis quand le jeu tourne")

    ordre = ["casino", "kinito", "buckshot", "menteur", "undercover", "telephone", "justepinte", "quidenous", "tournee", "loupgarou", "pichenette", "mime", "baratin", "petitbac", "pacte", "beerbattle", "picolopoly", "casino"]
    for nom in ordre:
        if nom == "loupgarou":
            ugo = await entrer(code, "Ugo")      # le Loup-Garou se joue a 4 au moins
        wa.recus.clear()
        await envoyer(code, a, {"type": serveur.JEUX[nom].demarrage, "remplacer": True})
        verifier(salon["jeu"] == nom and salon["etat"] is not None, f"on passe a {nom}")
        verifier({"type": "salon_jeu", "jeu": nom, "titre": serveur.JEUX[nom].titre,
                  "page": serveur.JEUX[nom].page} in wa.recus, f"  annonce salon_jeu pour {nom}")
        verifier(not [k for j in serveur.JEUX.values() for k in j.minuteurs
                      if k not in serveur.JEUX[nom].minuteurs
                      and salon.get(k) is not None and not salon[k].done()],
                 "  aucun minuteur de l ancien jeu ne tourne encore")

    await partir(code, ugo[0])             # Ugo repart : la suite compte sans lui

    # Une action d un autre jeu est ignoree.
    etat = salon["etat"]
    await envoyer(code, a, {"type": "lancer"})
    verifier(salon["etat"] is etat and salon["jeu"] == "casino", "une action Kinito pendant le Casino est ignoree")

    # Trop de monde pour BeerBattle (8 au plus) : la partie en cours n est pas detruite.
    for n in ("Ana", "Bob", "Cyd", "Dan", "Eve", "Fox"):
        await entrer(code, n)
    wa.recus.clear()
    await envoyer(code, a, {"type": "bb_demarrer", "remplacer": True})
    verifier(salon["jeu"] == "casino" and salon["etat"] is etat, "BeerBattle a 9 refuse sans casser le Casino")
    verifier("erreur" in wa.types(), "  avec un message d erreur")

    # Un absent ne recoit pas de place dans le jeu suivant.
    _, wz = joueurs[2]
    await partir(code, joueurs[2][0])
    await envoyer(code, a, {"type": "mt_demarrer", "remplacer": True})
    verifier(salon["jeu"] == "menteur" and salon["etat"]["nb_joueurs"] == 8,
             "Menteur repart des 8 presents (l absente est retiree)")
    verifier([j["index"] for j in salon["joueurs"]] == list(range(8)), "  index renumerotes")

    wa.recus.clear()
    await envoyer(code, a, {"type": "retour_salon"})
    verifier(salon["etat"] is None and salon["jeu"] is None, "retour en salle d attente")
    verifier("salon_retour" in wa.types(), "  annonce salon_retour")
    serveur.salons.clear()


async def essai_couches():
    print("Couches paralleles")
    memoire = StockageMemoire()
    await serveur.demarrage(memoire)
    code = "EFGH"
    (a, _), (b, _), (c, _) = [await entrer(code, n) for n in ("Lea", "Max", "Zoe")]
    # Les couches parlent par la connexion « soiree » de chacun.
    wa, wb, wc = FauxWS(), FauxWS(), FauxWS()
    for nom, w in (("Lea", wa), ("Max", wb), ("Zoe", wc)):
        await serveur.abonner(code, nom, w)

    await envoyer(code, a, {"type": "tst_action"})
    verifier(code not in serveur.couches, "un message ordinaire ne cree pas la couche")
    await envoyer(code, a, {"type": "tst_lancer"})
    couche = serveur.couches[code]["tst"]
    verifier(couche.actions == [["Lea", "tst_lancer"]], "le message de lancement cree la couche")
    verifier("tst_ok" in wa.types() and "tst_ok" not in wb.types(), "  la couche repond au seul joueur vise")

    await envoyer(code, a, {"type": "demarrer"})
    await envoyer(code, b, {"type": "tst_action"})
    verifier(couche.actions[-1] == ["Max", "tst_action"], "la couche recoit ses messages pendant un jeu")
    await envoyer(code, a, {"type": "cs_demarrer", "remplacer": True})
    verifier(["kinito", "fin_jeu"] in couche.evenements, "le remplacement du jeu est signale (fin_jeu)")
    await serveur.signaler(code, "casino", "victoire", gagnants=["Max"])
    verifier(["casino", "victoire"] in couche.evenements, "signaler relaie les victoires")

    await envoyer(code, a, {"type": "tst_minuteur"})
    await asyncio.sleep(0.3)
    verifier(couche.reveils == 1 and "tst_reveil" in wc.types(), "le minuteur de la couche reveille la couche")

    # Tout le monde part : le salon est libere, la couche reste.
    for j in (a, b, c):
        await partir(code, j)
    await asyncio.sleep(0.4)
    verifier(code not in serveur.salons and code in serveur.couches, "salon libere, couche conservee")
    verifier(serveur.generer_code() != code, "le code n est pas redonne")
    info = await serveur.info_salon(code)
    verifier(info["existe"] and info["couches"] == ["tst"], "/salon/<code> le donne toujours comme existant")

    (a2, _) = await entrer(code, "Lea")
    wa2 = FauxWS()
    await serveur.abonner(code, "Lea", wa2)
    verifier({"type": "tst_etat", "n": len(couche.actions)} in wa2.recus, "au retour, la couche renvoie son etat")
    verifier({"type": "remplace"} in wa.recus, "  l ancienne connexion soiree est prevenue")

    # Sauvegarde puis redemarrage du serveur.
    await serveur.sauvegarde.vider()
    sauvee = await memoire.lire(f"couche:{code}:tst")
    verifier(sauvee and sauvee["donnees"]["actions"] == couche.actions, "la couche est sauvegardee")
    serveur.couches.clear()
    serveur.salons.clear()
    await serveur.demarrage(memoire)
    rechargee = serveur.couches.get(code, {}).get("tst")
    verifier(rechargee is not None and rechargee.actions == couche.actions, "rechargee apres redemarrage")

    (a3, _) = await entrer(code, "Lea")
    await envoyer(code, a3, {"type": "tst_finir"})
    await serveur.sauvegarde.vider()
    verifier(code not in serveur.couches, "une couche terminee est oubliee")
    verifier(await memoire.lire(f"couche:{code}:tst") is None, "  et effacee de la base")
    serveur.salons.clear()


async def essai_tables():
    print("Plusieurs tables dans une soiree")
    await serveur.demarrage(StockageMemoire())
    code = (await serveur.creer_salon())["code"]
    (lea, wl), (maxi, wm) = [await entrer(code, n) for n in ("Lea", "Max")]
    t2 = (await serveur.nouvelle_table(code))["code"]
    verifier(t2 == code + "-2", "nouvelle table : " + str(t2))
    (zoe, wz) = await entrer(t2, "Zoe")
    info = await serveur.info_soiree(t2)
    verifier([t["code"] for t in info["tables"]] == [code, t2], "la soiree liste ses deux tables")
    verifier(info["tables"][0]["joueurs"] == ["Lea", "Max"] and info["tables"][1]["joueurs"] == ["Zoe"],
             "  avec leurs joueurs")

    # Chaque table a son propre jeu.
    await envoyer(code, lea, {"type": "demarrer"})
    await envoyer(t2, zoe, {"type": "cs_demarrer"})
    verifier(serveur.salons[code]["jeu"] == "kinito" and serveur.salons[t2]["jeu"] == "casino",
             "Kinito a la table 1, Casino a la table 2")
    verifier(not any(m.get("type") == "salon_jeu" and m["jeu"] == "casino" for m in wl.recus),
             "  le changement de la table 2 n est pas annonce a la table 1")

    # Un prenom n est qu a une table : Max passe a la table 2.
    wm.recus.clear()
    (max2, _) = await entrer(t2, "Max")
    await asyncio.sleep(0.1)
    j1 = [j for j in serveur.salons[code]["joueurs"] if j["nom"] == "Max"]
    verifier(all(j.get("parti") for j in j1), "Max qui s assoit a la table 2 quitte la table 1")
    verifier({"type": "remplace"} in wm.recus, "  son ancienne connexion est prevenue")
    info = await serveur.info_soiree(code)
    verifier(info["tables"][0]["joueurs"] == ["Lea"] and sorted(info["tables"][1]["joueurs"]) == ["Max", "Zoe"],
             "  la soiree le voit a la table 2")

    # Annonce des defaites a la table (animation sur les telephones)
    wz.recus.clear(); wl.recus.clear()
    await serveur.signaler(t2, "beerbattle", "victoire", gagnants=["Zoe"])
    r = [m for m in wz.recus if m.get("type") == "table_resultat"]
    verifier(r and r[-1]["perdants"] == ["Max"] and r[-1]["gagnants"] == ["Zoe"],
             "fin de partie : la table apprend que Max a perdu (Zoe gagne)")
    verifier(not any(m.get("type") == "table_resultat" for m in wl.recus), "  l autre table n en sait rien")
    await serveur.signaler(code, "kinito", "manche", perdants=["Lea"], details={"gorgees": 3})
    r = [m for m in wl.recus if m.get("type") == "table_resultat"]
    verifier(r and r[-1]["perdants"] == ["Lea"] and r[-1]["gorgees"] == {"Lea": 3}, "manche de Kinito perdue : Lea, 3 gorgees")

    # Meilleur dessin du Gribouillophone : un gagnant, aucun perdant.
    wz.recus.clear()
    await serveur.signaler(t2, "telephone", "meilleur", gagnants=["Zoe"])
    verifier("table_resultat" not in wz.types(), "meilleur dessin : pas d animation de defaite")

    # Une partie finie se voit dans les tables (l Enquete n y compte plus le temps de jeu).
    etat = {"phase": "jeu"}
    faux = {"jeu": "tournee", "etat": etat}
    verifier(not serveur._partie_finie(faux), "partie en cours : pas finie")
    etat["phase"] = "fin"
    verifier(serveur._partie_finie(faux) and not serveur._partie_finie({"jeu": None, "etat": None}),
             "  ecran de fin : finie ; salle d attente : non")
    verifier(all(t["fini"] is False for t in serveur._tables(code)), "  Kinito et Casino en cours ne sont pas finis")

    # Un bot a la table, meme parti : la partie ne rapporte rien a l Enquete.
    bot = {"nom": "Bot", "bot": True, "parti": True}
    serveur.salons[t2]["joueurs"].append(bot)
    verifier([t["bots"] for t in serveur._tables(code)] == [False, True], "  la table ou un bot a joue est signalee")
    serveur.salons[t2]["joueurs"].remove(bot)

    # Les couches couvrent toute la soiree.
    await envoyer(t2, zoe, {"type": "tst_lancer"})
    couche = serveur.couches.get(code, {}).get("tst")
    verifier(couche is not None and t2 not in serveur.couches, "une couche lancee depuis la table 2 appartient a la soiree")
    await envoyer(code, lea, {"type": "tst_action"})
    verifier(couche.actions[-1] == ["Lea", "tst_action"], "  elle recoit les messages de la table 1")
    await serveur.signaler(t2, "casino", "victoire", gagnants=["Zoe"])
    verifier(["casino", "victoire"] in couche.evenements, "  et les victoires de la table 2")
    ctx = serveur._contexte(code, couche)
    verifier(sorted(ctx.noms_presents()) == ["Lea", "Max", "Zoe"], "  elle voit les presents de toutes les tables")
    sz = FauxWS()
    await serveur.abonner(code, "Zoe", sz)
    await ctx.envoyer_nom("Zoe", {"type": "tst_prive"})
    verifier({"type": "tst_prive"} in sz.recus, "  et joint un joueur par sa connexion soiree")

    # Qui est dans la soiree : tables, Enquete (connexion soiree) et accueil
    info = await serveur.info_soiree(code, nom="Ana")
    p = {x["nom"]: x["ou"] for x in info["presents"]}
    verifier(p.get("Ana") == "Accueil" and p.get("Lea", "").startswith("Table 1") and p.get("Zoe", "").startswith("Table 2"),
             "presents : Ana sur l accueil, Lea a la table 1, Zoe a la table 2 (" + str(p) + ")")
    verifier("Kinito" in p.get("Lea", ""), "  avec le jeu de la table")
    tab = {x["nom"]: x["table"] for x in (await serveur.info_soiree(code, nom="Ana", table=t2))["presents"]}
    verifier(tab.get("Lea") == code and tab.get("Zoe") == t2 and tab.get("Ana") == t2,
             "  et la table de chacun, pour la rejoindre d un toucher (Ana, sur l accueil, est a la table 2)")
    noe = FauxWS()
    await serveur.abonner(code, "Noe", noe)
    verifier({x["nom"]: x["ou"] for x in (await serveur.info_soiree(code))["presents"]}.get("Noe") == "Enquête",
             "  Noe, qui n a que l Enquete ouverte, compte aussi")
    serveur.presences_accueil[code]["ana"]["vu"] -= serveur.PRESENCE_ACCUEIL + 1
    verifier("Ana" not in [x["nom"] for x in (await serveur.info_soiree(code))["presents"]],
             "  Ana, sans nouvelles depuis 30 s, n est plus comptee")

    # La table 1 liberee, le code reste pris tant que la table 2 vit.
    del serveur.salons[code]
    verifier(serveur.soiree_existe(code) and (await serveur.info_salon(code))["existe"],
             "table 1 liberee : la soiree existe toujours")
    serveur.salons.clear()
    serveur.couches.clear()
    # Redemarrage du serveur : la soiree inconnue est rouverte sous le meme code.
    verifier(not (await serveur.info_soiree(code))["existe"], "apres redemarrage, la soiree est inconnue")
    r = await serveur.rouvrir_soiree(code)
    verifier(r["rouverte"] and (await serveur.info_soiree(code))["existe"], "  /rouvrir la rouvre sous le meme code")
    verifier(not (await serveur.rouvrir_soiree("ab1"))["existe"], "  un code invalide n est pas ouvert")
    serveur.salons.clear()


async def essai_postgres(url):
    print("Stockage Postgres")
    s = StockagePostgres(url)
    await s.ouvrir()
    await s.supprimer("essai:a")
    await s.supprimer("essai:b_x")
    await s.ecrire("essai:a", {"n": 1, "liste": [1, 2], "texte": "é"})
    verifier(await s.lire("essai:a") == {"n": 1, "liste": [1, 2], "texte": "é"}, "ecriture et relecture JSON")
    await s.ecrire("essai:a", {"n": 2})
    verifier(await s.lire("essai:a") == {"n": 2}, "mise a jour d une cle")
    await s.ecrire("essai:b_x", {"n": 3})
    verifier([c for c, _ in await s.lister("essai:")] == ["essai:a", "essai:b_x"], "liste par prefixe")
    verifier([c for c, _ in await s.lister("essai:b_")] == ["essai:b_x"], "  le _ du prefixe n est pas un joker")
    await s._cnx.close()        # Neon coupe les connexions inactives
    verifier(await s.lire("essai:a") == {"n": 2}, "reconnexion automatique apres coupure")
    await s.supprimer("essai:a")
    await s.supprimer("essai:b_x")
    verifier(await s.lire("essai:a") is None, "suppression")
    await s.fermer()


class BaseCapricieuse(StockageMemoire):
    """Une base durable dont les lectures echouent un moment (Neon qui se reveille)."""
    durable = True

    def __init__(self, contenu, pannes):
        super().__init__()
        self._d = contenu
        self.pannes = pannes

    async def lister(self, prefixe):
        if self.pannes:
            self.pannes -= 1
            raise OSError("base injoignable")
        return await super().lister(prefixe)


async def essai_base_en_panne_au_demarrage():
    print("Base injoignable au demarrage : le tirage deja fait n est ni perdu ni refait")
    base = StockageMemoire()
    serveur.couches.clear()
    await serveur.demarrage(base)
    code, noms = "RCPT", ("Lea", "Max", "Zoe")
    for nom in noms:
        await serveur.couche_action(code, nom, {"type": "rcp_creer"})
        await serveur.couche_action(code, nom, {"type": "rcp_rejoindre"})
    await serveur.couche_action(code, "Lea", {"type": "rcp_tirer"})
    chaine = list(serveur.couches[code]["rcp"].etat["chaine"])
    await serveur.sauvegarde.vider()

    serveur.couches.clear()
    delai, serveur.REESSAI_BASE = serveur.REESSAI_BASE, 0.05
    muette = BaseCapricieuse(base._d, pannes=3)
    await serveur.demarrage(muette)
    ws = FauxWS()
    await serveur.abonner(code, "Lea", ws)
    await serveur.couche_action(code, "Lea", {"type": "rcp_creer"})
    verifier(code not in serveur.couches and "rcp_erreur" in ws.types(), "aucun tirage cree par-dessus pendant la panne")
    await asyncio.sleep(0.4)
    rcp = serveur.couches.get(code, {}).get("rcp")
    verifier(rcp is not None and rcp.etat["chaine"] == chaine, "base revenue : le meme tirage reapparait")
    verifier("rcp_moi" in ws.types() and not serveur.base_muette, "  et la page deja ouverte le recoit")

    # Pas de base du tout au demarrage (repli en memoire), puis elle repond.
    serveur.couches.clear()
    vrai, os.environ["DATABASE_URL"] = serveur.creer_stockage, "postgresql://essai"
    essais = [StockageMemoire(), StockageMemoire(), BaseCapricieuse(base._d, pannes=0)]

    async def creer():
        return essais.pop(0)
    serveur.creer_stockage = creer
    try:
        await serveur.demarrage()
        verifier(serveur.base_muette, "repli en memoire : le serveur sait que des soirees manquent")
        await asyncio.sleep(0.4)
        rcp = serveur.couches.get(code, {}).get("rcp")
        verifier(rcp is not None and rcp.etat["chaine"] == chaine and serveur.stock.durable, "la base est reprise toute seule")
    finally:
        serveur.creer_stockage = vrai
        del os.environ["DATABASE_URL"]
        serveur.REESSAI_BASE = delai
        serveur.couches.clear()
        serveur.abonnes_soirees.clear()


async def essai_reprendre_la_main():
    print("Bingo et Enquete : creation annoncee a tous, et un inscrit remplace l hote absent")
    for prefixe in ("bng", "enq"):
        serveur.couches.clear()
        serveur.abonnes_soirees.clear()
        code, pages = "MAIN", {n: FauxWS() for n in ("Lea", "Max", "Zoe")}
        for nom, ws in pages.items():
            await serveur.abonner(code, nom, ws)
        await serveur.couche_action(code, "Lea", {"type": prefixe + "_creer"})
        verifier(all(prefixe + "_etat" in ws.types() for ws in pages.values()), f"{prefixe} : les pages deja ouvertes voient la creation")
        etat = serveur.couches[code][prefixe].etat
        # A l Enquete, on s inscrit en choisissant son portrait.
        inscription = {"type": "bng_rejoindre"} if prefixe == "bng" else {"type": "enq_portrait", "portrait": moteur_enquete.PACKS[etat["univers"]]["portraits"][1]["id"]}
        await serveur.couche_action(code, "Max", inscription)
        await serveur.couche_action(code, "Max", {"type": prefixe + "_main"})
        verifier(etat["hote"] == "Lea" and prefixe + "_erreur" in pages["Max"].types(), "  refuse tant que l hote est la")
        serveur.desabonner(code, next(e for e in serveur.abonnes_soirees[code].values() if e["nom"] == "Lea"))
        await serveur.couche_action(code, "Paul", {"type": prefixe + "_main"})
        verifier(etat["hote"] == "Lea", "  refuse a qui n est pas inscrit")
        await serveur.couche_action(code, "Max", {"type": prefixe + "_main"})
        verifier(etat["hote"] == "Max", "  accorde a un inscrit une fois l hote parti")
        verifier([m for m in pages["Zoe"].recus if m["type"] == prefixe + "_etat"][-1]["hote"] == "Max", "  et annonce a tous")
    serveur.couches.clear()
    serveur.abonnes_soirees.clear()


async def essai_changer_de_jeu_apres_abandon():
    print("Changer de jeu quand tout le monde a quitte la partie")
    await serveur.demarrage(StockageMemoire())
    code = (await serveur.creer_salon())["code"]
    (lea, wl), (maxi, wm) = [await entrer(code, n) for n in ("Lea", "Max")]
    await envoyer(code, lea, {"type": "demarrer"})
    salon = serveur.salons[code]
    verifier(salon["jeu"] == "kinito", "Lea et Max jouent a Kinito")
    # Max reste, Lea ouvre le Menteur : la partie de Max n est pas cassee
    ws = FauxWS(); ws.query_params = {"page": "menteur"}
    async with serveur.verrou(salon):
        await serveur.depart(code, lea, wl)
        await serveur.arrivee(code, salon, ws, "Lea")
    verifier(salon["jeu"] == "kinito", "  Max joue encore : la partie de Kinito continue")
    # Tout le monde quitte, puis Lea ouvre le Menteur
    lea2 = next(j for j in salon["joueurs"] if j["nom"] == "Lea")
    async with serveur.verrou(salon):
        await serveur.depart(code, lea2, ws)
        await serveur.depart(code, maxi, wm)
    verifier(all(j.get("parti") for j in salon["joueurs"]), "tous deux quittent la partie")
    ws2 = FauxWS(); ws2.query_params = {"page": "menteur"}
    async with serveur.verrou(salon):
        await serveur.arrivee(code, salon, ws2, "Lea")
    verifier(salon["jeu"] is None and salon["etat"] is None, "  Lea ouvre le Menteur : la partie abandonnee est close, salle d attente")
    verifier([j["nom"] for j in salon["joueurs"]] == ["Lea"], "  elle y est seule, sans fantome")
    info = await serveur.info_soiree(code)
    verifier(info["tables"][0]["attente"] == "menteur", "  l accueil sait que la table attend au Menteur")
    serveur.salons.clear()


async def essai_places_et_retours():
    print("Places des spectateurs et retours en pleine partie (Casino, Picopoly, La Tournee)")
    # Table pleine, deux spectateurs dont un repart : le suivant prend la place qui se libere.
    for jeu, attend in (("casino", False), ("picolopoly", True)):
        await serveur.demarrage(StockageMemoire())
        code = (await serveur.creer_salon())["code"]
        assis = [await entrer(code, "P%d" % k) for k in range(8)]
        await envoyer(code, assis[0][0], {"type": "cs_demarrer" if jeu == "casino" else "pp_demarrer"})
        salon = serveur.salons[code]
        verifier(salon["jeu"] == jeu, jeu + " demarre a 8")
        (neuf, w9), (dix, wd) = [await entrer(code, n) for n in ("Neuf", "Dix")]
        verifier(salon["etat"]["nb_joueurs"] == 8, "  a 8 presents, les suivants regardent")
        async with serveur.verrou(salon):
            await serveur.depart(code, neuf, w9)
            await serveur.depart(code, assis[3][0], assis[3][1])
        if attend:      # Picopoly : la place se prend a l arrivee suivante
            await entrer(code, "Onze")
        verifier(salon["etat"]["noms"][8:] == ["Dix"] and dix["index"] == 8, "  une place se libere : le premier qui attend s assoit")
        serveur.salons.clear()
    # Picopoly : les huit assis partent, seul un spectateur reste. Il prend la suite.
    await serveur.demarrage(StockageMemoire())
    code = (await serveur.creer_salon())["code"]
    assis = [await entrer(code, "P%d" % k) for k in range(8)]
    await envoyer(code, assis[0][0], {"type": "pp_demarrer"})
    salon = serveur.salons[code]
    await entrer(code, "Neuf")
    async with serveur.verrou(salon):
        for j, w in assis[:7]:
            await serveur.depart(code, j, w)
        verifier(salon["etat"]["nb_joueurs"] == 8, "picolopoly : tant qu un assis reste, le spectateur attend")
        await serveur.depart(code, *assis[7])
    verifier(salon["etat"]["noms"][8:] == ["Neuf"] and not salon["pp_minuteur"].done(),
             "  toute la table partie : il s assoit et la partie continue")
    serveur.arreter_minuteurs(salon)
    serveur.salons.clear()
    # Un retour (page rechargee) se voit chez les autres, sinon « Rejouer » et le poker restaient bloques a deux.
    for jeu, debut, etat in (("casino", "cs_demarrer", "cs_etat"), ("tournee", "tr_demarrer", "tr_etat")):
        await serveur.demarrage(StockageMemoire())
        code = (await serveur.creer_salon())["code"]
        (lea, wl), (maxi, wm) = [await entrer(code, n) for n in ("Lea", "Max")]
        await envoyer(code, lea, {"type": debut})
        salon = serveur.salons[code]
        async with serveur.verrou(salon):
            await serveur.depart(code, maxi, wm)
        vus = [m["partis"] for m in wl.recus if m.get("type") == etat]
        verifier(vus[-1][1], jeu + " : Lea voit Max partir")
        await entrer(code, "Max")
        vus = [m["partis"] for m in wl.recus if m.get("type") == etat]
        verifier(not vus[-1][1], "  Max revient : Lea le revoit a table")
        serveur.salons.clear()


async def essai_rejouer_a_trop_peu():
    print("« Rejouer » refusé faute de joueurs : la table garde ses numéros")
    # Avant, le refus arrivait après le retrait des absents : au retour, deux joueurs avaient le même numéro.
    for jeu, debut in (("undercover", "uc_demarrer"), ("justepinte", "jp_demarrer")):
        await serveur.demarrage(StockageMemoire())
        code = (await serveur.creer_salon())["code"]
        nb = 3
        assis = [await entrer(code, "P%d" % k) for k in range(nb)]
        await envoyer(code, assis[0][0], {"type": debut})
        salon = serveur.salons[code]
        verifier(salon["jeu"] == jeu, f"  {jeu} démarre à {nb}")
        serveur.arreter_minuteurs(salon)
        salon["etat"].update(phase="fin", termine=True, partie_terminee=True)
        verifier(serveur.JEUX[jeu].peut_relancer(salon["etat"]), "    la partie est finie, « Rejouer » est permis")
        async with serveur.verrou(salon):
            for j, ws in assis[:-1]:
                await serveur.depart(code, j, ws)
        await envoyer(code, assis[-1][0], {"type": debut, "remplacer": True})
        for k in range(nb - 1):
            await entrer(code, "P%d" % k)
        index = [j["index"] for j in salon["joueurs"]]
        verifier(sorted(index) == list(range(nb)), f"    tout le monde revient : numéros {index}")
        serveur.arreter_minuteurs(salon)
        serveur.salons.clear()


async def essai_retardataires():
    print("Retardataires : ils s assoient en pleine partie (Juste Pinte, Qui de nous ?)")
    for jeu, p, action in (("justepinte", "jp", {"type": "jp_repondre", "valeur": 3}),
                           ("quidenous", "qn", {"type": "qn_voter", "cible": 0, "pari": 0})):
        await serveur.demarrage(StockageMemoire())
        code = (await serveur.creer_salon())["code"]
        places = serveur.JEUX[jeu].max_joueurs
        assis = [await entrer(code, "P%d" % k) for k in range(places - 1)]
        await envoyer(code, assis[0][0], {"type": p + "_demarrer"})
        salon = serveur.salons[code]
        assis[0][1].recus.clear()
        huit, wh = await entrer(code, "Huit")
        vus = [m for m in assis[0][1].recus if m["type"] == p + "_etat"]
        verifier(vus and vus[-1]["joueurs"][-1] == "Huit", f"  {jeu} : toute la table voit l arrivant s asseoir")
        await envoyer(code, huit, action)
        verifier(str(places - 1) in salon["etat"]["reponses" if p == "jp" else "votes"], "  il joue tout de suite")
        await entrer(code, "Neuf")
        verifier(salon["etat"]["nb_joueurs"] == places, f"  a {places} presents, le suivant regarde")
        await partir(code, assis[3][0])
        verifier(salon["etat"]["noms"][places:] == ["Neuf"], "  une place se libere : il s assoit")
        serveur.arreter_minuteurs(salon)
        serveur.salons.clear()


async def essai_retardataires_au_tour_suivant():
    print("Retardataires : assis au bon moment (La Tournee, Cal 12, Undercover, Loup-Garou)")

    async def table(demarrage, **options):
        await serveur.demarrage(StockageMemoire())
        serveur.salons.clear()
        code = (await serveur.creer_salon())["code"]
        assis = [await entrer(code, "P%d" % k) for k in range(5)]
        await envoyer(code, assis[0][0], dict(options, type=demarrage))
        return code, serveur.salons[code], assis

    async def attendre_echeance(salon, cle, module):
        """Le vrai minuteur, dont on avance l echeance."""
        salon["etat"]["echeance"] = 0
        module(next(c for c, s in serveur.salons.items() if s is salon))
        await asyncio.wait_for(asyncio.shield(salon[cle]), 5)

    code, salon, assis = await table("tr_demarrer")
    await entrer(code, "Leo")
    verifier(salon["etat"]["noms"][-1] == "Leo", "  La Tournee, pendant les des : assis tout de suite")
    salon["etat"].update(phase="resultats", resultat_minijeu=None)
    zoe, wz = await entrer(code, "Zoe")
    verifier(salon["etat"]["nb_joueurs"] == 6, "  pendant les resultats : elle regarde")
    await attendre_echeance(salon, "tr_minuteur", serveur.tr_programmer)
    verifier(salon["etat"]["phase"] == "des" and salon["etat"]["noms"][-1] == "Zoe", "  au tour suivant : elle est assise")
    await envoyer(code, zoe, {"type": "tr_lancer"})
    verifier("6" in salon["etat"]["des"], "  et lance son de")
    serveur.arreter_minuteurs(salon)

    code, salon, assis = await table("mt_demarrer")
    zoe, wz = await entrer(code, "Zoe")
    verifier(salon["etat"]["nb_joueurs"] == 5, "  Cal 12, en pleine manche : elle regarde")
    salon["etat"]["phase"] = "revelation"
    await attendre_echeance(salon, "mt_minuteur", serveur.mt_programmer)
    mains = [m for m in wz.recus if m["type"] == "mt_main"]
    verifier(mains and mains[-1]["index"] == 5 and mains[-1]["main"], "  a la donne suivante : elle a ses cartes")
    serveur.arreter_minuteurs(salon)

    code, salon, assis = await table("uc_demarrer")
    leo, wl = await entrer(code, "Leo")
    verifier(any(m["type"] == "uc_mot" for m in wl.recus), "  Undercover, pendant la lecture : il recoit son mot")
    salon["etat"]["phase"] = "indices"
    zoe, wz = await entrer(code, "Zoe")
    verifier(not any(m["type"] == "uc_mot" for m in wz.recus), "  en plein tour : pas de mot")
    salon["etat"]["phase"] = "revelation"
    await attendre_echeance(salon, "uc_minuteur", serveur.uc_programmer)
    verifier(any(m["type"] == "uc_mot" for m in wz.recus) and 6 in salon["etat"]["ordre"], "  au tour suivant : un mot, et la parole")
    verifier(not any("role" in m for m in wz.recus) and salon["etat"]["roles"][6] is not None, "  son role reste secret, meme pour elle")
    serveur.arreter_minuteurs(salon)

    code, salon, assis = await table("lg_demarrer", loups=1)
    leo, wl = await entrer(code, "Leo")
    verifier(salon["etat"]["nb_joueurs"] == 6 and wl.recus[-1]["role"], "  Loup-Garou, avant la premiere nuit : roles redistribues avec lui")
    salon["etat"]["phase"] = "aube"
    zoe, wz = await entrer(code, "Zoe")
    verifier(salon["etat"]["nb_joueurs"] == 6 and wz.recus[-1].get("tous_roles") == salon["etat"]["roles"], "  ensuite : elle suit en fantome")
    verifier(not any(m.get("tous_roles") for _, w in assis for m in w.recus), "  et les joueurs ne voient rien de plus")
    serveur.arreter_minuteurs(salon)
    serveur.salons.clear()


async def essai_retours_en_partie():
    print("Retour en partie : les autres le voient, et le minuteur repart toujours")
    await serveur.demarrage(StockageMemoire())
    for jeu, depart in (("undercover", "uc_demarrer"), ("justepinte", "jp_demarrer"), ("quidenous", "qn_demarrer"),
                        ("telephone", "td_demarrer"), ("mime", "mm_demarrer"), ("loupgarou", "lg_demarrer"), ("petitbac", "pb_demarrer"), ("pacte", "pa_demarrer")):
        code = (await serveur.creer_salon())["code"]
        assis = [await entrer(code, n) for n in ("Lea", "Max", "Zoe", "Tom")]
        await envoyer(code, assis[0][0], {"type": depart})
        salon = serveur.salons[code]
        cle = serveur.JEUX[jeu].minuteurs[0]
        async with serveur.verrou(salon):
            await serveur.depart(code, *assis[1])
        assis[0][1].recus.clear()
        assis[1] = await entrer(code, "Max")
        etats = [m for m in assis[0][1].recus if m["type"].endswith("_etat")]
        verifier(etats and etats[-1]["partis"] == [False] * 4, f"  {jeu} : Lea voit Max revenu")
        # Tout le monde part, le minuteur s arrete ; un nouveau venu entre et regarde.
        async with serveur.verrou(salon):
            for j, ws in assis:
                await serveur.depart(code, j, ws)
        salon[cle].cancel()
        salon[cle] = None
        await entrer(code, "Nina")
        verifier(salon[cle] is not None and not salon[cle].done(), f"  {jeu} : une spectatrice arrive, la partie repart")
        serveur.arreter_minuteurs(salon)
    serveur.salons.clear()


async def essai_cartes_ecrites():
    print("Qui de nous ? : les cartes écrites en salle d'attente restent secrètes, puis s'effacent")
    await serveur.demarrage(StockageMemoire())
    code = (await serveur.creer_salon())["code"]
    assis = [await entrer(code, n) for n in ("Lea", "Max", "Zoe")]
    salon = serveur.salons[code]
    lea, max_ = assis[0], assis[1]
    await envoyer(code, lea[0], {"type": "qn_cartes", "cartes": ["Ronfle le plus fort ?", " ", "trop"]})
    verifier(salon["qn_cartes"] == {"Lea": ["ronfle le plus fort"]}, "  deux lignes lues au plus, les vides ignorées")
    verifier("ronfle" not in repr(max_[1].recus) and any(m == {"type": "qn_nb_cartes", "nb": 1} for m in max_[1].recus),
             "  Max sait qu'il y a une carte, pas laquelle")
    await envoyer(code, lea[0], {"type": "qn_cartes", "cartes": ["x"]})
    verifier(lea[1].recus[-1].get("refus") and salon["qn_cartes"]["Lea"], "  une carte trop courte est refusée, l'ancienne reste")
    await envoyer(code, lea[0], {"type": "qn_demarrer", "manches": 5})
    verifier("qn_cartes" not in salon and any(c[0] == "perso" for c in salon["etat"]["tirage"]),
             "  au lancement, la carte entre dans la partie et quitte le salon")
    serveur.arreter_minuteurs(salon)
    serveur.salons.clear()


async def principal():
    await essai_changement_de_jeu()
    await essai_cartes_ecrites()
    await essai_couches()
    await essai_base_en_panne_au_demarrage()
    await essai_reprendre_la_main()
    await essai_tables()
    await essai_changer_de_jeu_apres_abandon()
    await essai_places_et_retours()
    await essai_rejouer_a_trop_peu()
    await essai_retardataires()
    await essai_retardataires_au_tour_suivant()
    await essai_retours_en_partie()
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        await essai_postgres(url)
    else:
        print("(Postgres non teste : TEST_DATABASE_URL absent)")
    await serveur.arret()


asyncio.run(principal())
print("OK" if not ECHECS else f"{len(ECHECS)} ECHEC(S)")
sys.exit(1 if ECHECS else 0)
