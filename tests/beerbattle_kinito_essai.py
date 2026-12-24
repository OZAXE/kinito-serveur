"""
Essais cibles : retour au Kinito en attente, BeerBattle avec un seul present,
validation des cartes de BeerBattle. Hors reseau (fausses connexions).

Usage : python tests/beerbattle_kinito_essai.py
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import serveur
from jeux import beerbattle, inactif

echecs = []


def verifier(condition, texte):
    print(("  ok  " if condition else "  ECHEC  ") + texte)
    if not condition:
        echecs.append(texte)


class FauxWS:
    def __init__(self):
        self.query_params = {}
        self.recus = []

    async def send_text(self, t):
        self.recus.append(json.loads(t))

    async def close(self, code=1000):
        pass

    def de_type(self, t):
        return [m for m in self.recus if m.get("type") == t]


async def asseoir(code, noms):
    salon = serveur.salons.setdefault(code, serveur.nouveau_salon())
    ws, joueurs = {}, {}
    for nom in noms:
        ws[nom] = FauxWS()
        joueurs[nom] = await serveur.arrivee(code, salon, ws[nom], nom)
    return salon, ws, joueurs


async def partir(code, salon, joueur):
    async with serveur.verrou(salon):
        await serveur.depart(code, joueur, joueur["ws"])


async def revenir(code, salon, nom):
    w = FauxWS()
    async with serveur.verrou(salon):
        j = await serveur.arrivee(code, salon, w, nom)
    return w, j


async def essai_kinito():
    print("Kinito : retour pendant une partie en attente")
    code = "KINI"
    salon, ws, j = await asseoir(code, ["Lea", "Tom"])
    await serveur.traiter_message(code, j["Lea"], {"type": "demarrer"})
    await partir(code, salon, j["Tom"])
    verifier(salon["etat"]["phase"] == "attente", "Tom part : la partie se met en attente")
    ws["Lea"].recus.clear()
    _, _ = await revenir(code, salon, "Tom")
    etats = ws["Lea"].de_type("etat")
    verifier(salon["etat"]["phase"] == "lancer", "Tom revient : la partie reprend")
    verifier(bool(etats) and etats[-1]["phase"] == "lancer",
             "  Lea (restee a table) recoit l etat de reprise")


def bb_preparer(salon):
    """Partie en phase de jeu, positions fixees, a Lea (0) de jouer."""
    e = salon["etat"]
    e["phase"] = "jeu"
    e["joueur_courant"] = 0
    e["action_faite"] = False
    for i in range(e["nb_joueurs"]):
        e["positions"][i] = {"ligne": 0, "colonne": i}
    return e


def carte(t, v=0):
    return {"type": t, "valeur": v, "rouge": True, "libelle": t, "symbole": "?"}


async def essai_cartes():
    print("BeerBattle : validation des cartes")
    code = "BEER"
    salon, ws, j = await asseoir(code, ["Lea", "Tom", "Zoe"])
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
    lea = j["Lea"]

    async def essai(message, main, armes=(), attendu_fait=False, texte=""):
        e = bb_preparer(salon)
        e["mains"][0] = list(main)
        e["armes"][0] = list(armes)
        e["verres"] = [0] * e["nb_joueurs"]
        e["elimine"] = [False] * e["nb_joueurs"]
        avant = json.dumps(e["mains"][0])
        await serveur.traiter_message(code, lea, message)
        fait = e["action_faite"]
        verifier(fait == attendu_fait and (fait or json.dumps(e["mains"][0]) == avant), texte)

    dep = carte("deplacement", 3)
    gor = carte("gorgee", 6)
    await essai({"type": "bb_attaquer", "cible": 1, "type_attaque": "cc_gorgee"}, [gor],
                texte="cc_gorgee sans index_carte : refuse, sans exception")
    await essai({"type": "bb_attaquer", "cible": 1, "type_attaque": "cc_gorgee", "index_carte": 5}, [gor],
                texte="index_carte hors bornes : refuse")
    await essai({"type": "bb_attaquer", "cible": 1, "type_attaque": "cc_gorgee", "index_carte": True}, [gor],
                texte="index_carte booleen : refuse")
    await essai({"type": "bb_attaquer", "cible": 1, "type_attaque": "cc_gorgee", "index_carte": 0}, [dep],
                texte="une carte Depl. 3 ne passe pas pour des gorgees")
    await essai({"type": "bb_attaquer", "cible": 1, "type_attaque": "cc_gorgee", "index_carte": 0}, [gor],
                attendu_fait=True, texte="  une vraie carte de gorgees passe")
    await essai({"type": "bb_attaquer", "cible": 1, "type_attaque": "as", "index_carte": 0}, [carte("roi")],
                texte="un Roi ne passe pas pour un As")
    await essai({"type": "bb_attaquer", "cible": 1, "type_attaque": "arme", "index_carte": 0}, [gor],
                texte="arme sans arme posee : refuse")
    await essai({"type": "bb_attaquer", "cible": 1, "type_attaque": "arme"}, [gor], [carte("roi")],
                texte="arme sans index_carte : refuse")
    await essai({"type": "bb_attaquer", "cible": 1, "type_attaque": "joker", "index_carte": 0}, [carte("joker")],
                texte="Joker sans arme posee : refuse")
    await essai({"type": "bb_attaquer", "cible": 2, "type_attaque": "joker", "index_carte": 0}, [carte("joker")],
                [carte("valet")], attendu_fait=True, texte="  Joker avec un Valet a portee (2 cases) : accepte")
    salon["etat"]["positions"][2] = {"ligne": 5, "colonne": 5}
    e = bb_preparer(salon)
    e["positions"][2] = {"ligne": 5, "colonne": 5}
    e["mains"][0], e["armes"][0] = [carte("joker")], [carte("valet")]
    await serveur.traiter_message(code, lea, {"type": "bb_attaquer", "cible": 2, "type_attaque": "joker",
                                              "index_carte": 0})
    verifier(not e["action_faite"], "  Joker avec une cible hors de portee : refuse")
    await essai({"type": "bb_attaquer", "cible": 1, "type_attaque": "inconnu"}, [gor],
                texte="type d attaque inconnu : rien ne se passe")
    await essai({"type": "bb_dame", "cible": 1, "index_carte": 0}, [gor],
                texte="une carte de gorgees ne passe pas pour une Dame")
    await essai({"type": "bb_dame", "cible": 1}, [carte("dame")], texte="Dame sans index_carte : refuse")
    await essai({"type": "bb_dame", "cible": 1, "index_carte": 0}, [carte("dame")],
                attendu_fait=True, texte="  une vraie Dame passe")
    await essai({"type": "bb_poser_arme", "index_carte": 3}, [carte("roi")], texte="poser une arme hors bornes : refuse")
    await essai({"type": "bb_poser_arme"}, [carte("roi")], texte="poser une arme sans index : refuse")
    await essai({"type": "bb_as_deplacer", "ligne": 0, "colonne": 1, "cible": 1, "index_carte": 0}, [carte("dame")],
                texte="As-deplacement avec une Dame : refuse (et pas de deplacement)")
    verifier(salon["etat"]["positions"][0] == {"ligne": 0, "colonne": 0}, "  la position n a pas bouge")
    await essai({"type": "bb_as_deplacer", "ligne": 0, "colonne": 1, "cible": 1, "index_carte": 0}, [carte("as")],
                attendu_fait=True, texte="  avec un As : accepte")

    # Ramassage : index_echange valide
    e = bb_preparer(salon)
    e["action_faite"] = True
    e["plateau"][0][0] = carte("dame")
    e["mains"][0] = [gor]
    await serveur.traiter_message(code, lea, {"type": "bb_ramasser", "decision": "echanger", "index_echange": 7})
    verifier(e["joueur_courant"] == 0 and e["mains"][0] == [gor], "echange avec un index hors bornes : refuse")
    await serveur.traiter_message(code, lea, {"type": "bb_ramasser", "decision": "echanger"})
    verifier(e["joueur_courant"] == 0, "echange sans index : refuse, sans exception")
    await serveur.traiter_message(code, lea, {"type": "bb_ramasser", "decision": "echanger", "index_echange": 0})
    verifier(e["joueur_courant"] != 0 and e["mains"][0][0]["type"] == "dame", "  echange valide : accepte, tour suivant")
    serveur.arreter_minuteurs(salon)


async def essai_tournee():
    print("BeerBattle : derniere tournee, victime nommee, gros coups annonces")
    code = "TOUR"
    salon, ws, j = await asseoir(code, ["Lea", "Tom", "Zoe"])
    noms = ["Lea", "Tom", "Zoe"]
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
    e = bb_preparer(salon)
    seuil, dose = beerbattle.BB_TOURS_AVANT_TOURNEE, beerbattle.BB_GORGEES_TOURNEE

    async def tour(i):
        await serveur.traiter_message(code, j[noms[i]], {"type": "bb_ne_rien_faire"})
        await serveur.traiter_message(code, j[noms[i]], {"type": "bb_ramasser", "decision": "rien"})

    for k in range(seuil):
        verifier(ws["Tom"].de_type("bb_etat")[-1]["tour"] == k + 1, f"tour de table {k + 1} annonce")
        for i in range(3):
            verifier(not e["derniere_tournee"] and e["verres"] == [0, 0, 0], "  personne ne boit encore")
            await tour(i)
    pub = ws["Tom"].de_type("bb_etat")[-1]
    verifier(pub["derniere_tournee"] and pub["verres"] == [0, 0, 0], f"apres {seuil} tours chacun : derniere tournee")
    await tour(0)
    verifier(e["verres"] == [dose, 0, 0] and "Lea prend 2 gorgées" in e["message"], "Lea finit son tour : elle boit, elle seule")
    e["verres"][1] = 19
    await tour(1)
    coup = ws["Lea"].de_type("bb_coup")[-1]
    verifier(e["elimine"][1] and e["joueur_courant"] == 2 and coup["nature"] == "tournee" and coup["ko"]
             and coup["cible"] == 1 and coup["auteur"] is None, "Tom tombe a la fin de son tour : annonce, au suivant")

    # Seul present face a un absent : la tournee ne l elimine pas pendant qu il attend.
    await partir(code, salon, j["Lea"])
    e["verres"][2] = 19
    await tour(2)
    verifier(not e["elimine"][2] and e["verres"][2] == 19, "Zoe attend seule : elle ne boit pas")
    ws["Lea"], j["Lea"] = await revenir(code, salon, "Lea")
    e["joueur_courant"], e["action_faite"] = 2, False
    await tour(2)
    verifier(e["phase"] == "fini" and e["gagnant_nom"] == "Lea", "Lea revient, Zoe tombe a la fin de son tour : Lea gagne")
    serveur.arreter_minuteurs(salon)

    code = "COUP"
    salon, ws, j = await asseoir(code, noms)
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
    for v, gros in ((6, False), (9, True)):
        e = bb_preparer(salon)
        e["mains"][0], e["verres"][1] = [carte("gorgee", v)], 0
        await serveur.traiter_message(code, j["Lea"], {"type": "bb_attaquer", "cible": 1, "type_attaque": "cc_gorgee", "index_carte": 0})
        coup = ws["Zoe"].de_type("bb_coup")[-1]
        verifier(coup["auteur"] == 0 and coup["cible"] == 1 and coup["gorgees"] == v and coup["gros"] == gros and not coup["ko"],
                 f"attaque a {v} : " + ("annoncee en grand" if gros else "sans grande annonce"))
        verifier(e["message"] == f"Lea attaque Tom ({v} gorgées)", "  la victime est nommee")
    serveur.arreter_minuteurs(salon)


async def essai_paris():
    print("BeerBattle : paris des elimines")
    code, noms = "PARI", ["Lea", "Tom", "Zoe", "Max", "Ines"]
    salon, ws, j = await asseoir(code, noms)
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
    e = bb_preparer(salon)
    e["elimine"][3] = e["elimine"][4] = True

    async def miser(nom, cible):
        await serveur.traiter_message(code, j[nom], {"type": "bb_parier", "cible": cible})

    for nom, cible in (("Tom", 0), ("Max", 4), ("Max", None), ("Max", True), ("Max", 12)):
        await miser(nom, cible)
    verifier(e["paris"] == {}, "un vivant ne parie pas, et on ne mise ni sur un sorti ni sur n importe quoi")
    await miser("Max", 1)
    await miser("Max", 2)
    await miser("Ines", 2)
    verifier(ws["Lea"].de_type("bb_paris")[-1]["paris"] == {"3": 1, "4": 2}, "un pari pose ne change plus, tout le monde le voit")
    e["mains"][0], e["verres"][1] = [carte("gorgee", 6)], 15
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_attaquer", "cible": 1, "type_attaque": "cc_gorgee", "index_carte": 0})
    r = ws["Zoe"].de_type("bb_paris_resultat")
    verifier(len(r) == 1 and r[0]["gagnants"] == [3] and r[0]["perdants"] == [4], "Tom sort : Max donne, Ines boit")
    await miser("Tom", 2)
    verifier(e["paris"] == {"1": 2}, "  les paris rouvrent, le nouveau sorti mise a son tour")
    serveur.arreter_minuteurs(salon)


async def essai_seul():
    print("BeerBattle : dernier joueur present")
    beerbattle.BB_DELAI_SEUL = 0.2
    code = "SEUL"
    salon, ws, j = await asseoir(code, ["Lea", "Tom", "Zoe"])
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
    bb_preparer(salon)
    await partir(code, salon, j["Tom"])
    verifier(salon.get("bb_seul") is None, "un depart sur trois : pas de delai")
    await partir(code, salon, j["Zoe"])
    verifier(salon.get("bb_seul") is not None, "Lea reste seule en lice : delai arme")
    verifier(salon["etat"]["phase"] != "fini", "  pas de victoire immediate")
    await revenir(code, salon, "Zoe")
    verifier(salon.get("bb_seul") is None, "Zoe revient : delai annule")
    await asyncio.sleep(0.4)
    verifier(salon["etat"]["phase"] != "fini", "  et pas de victoire a l echeance")
    await partir(code, salon, salon["joueurs"][2])
    await asyncio.sleep(0.4)
    verifier(salon["etat"]["phase"] == "fini" and salon["etat"]["gagnant_nom"] == "Lea",
             "personne n est revenu a l echeance : Lea gagne")
    verifier(bool(ws["Lea"].de_type("bb_victoire")), "  bb_victoire envoye")

    # Un elimine absent ne compte pas ; le dernier present lui-meme part : rien.
    code = "SEUM"
    salon, ws, j = await asseoir(code, ["Lea", "Tom", "Zoe"])
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
    bb_preparer(salon)
    salon["etat"]["elimine"][1] = True
    await partir(code, salon, j["Tom"])
    verifier(salon.get("bb_seul") is None, "un elimine qui part : pas de delai (deux en lice presents)")
    await partir(code, salon, j["Zoe"])
    await partir(code, salon, j["Lea"])
    await asyncio.sleep(0.4)
    verifier(salon["etat"]["phase"] != "fini", "plus personne a table : pas de vainqueur designe")
    serveur.arreter_minuteurs(salon)


async def essai_tous_partis():
    print("Toute la table se coupe, le joueur attendu ne revient pas")
    noms = ["Lea", "Tom", "Zoe"]

    async def couper_et_revenir(code, salon, j, dernier, reviennent):
        for nom in [n for n in noms if n != dernier] + [dernier]:
            await partir(code, salon, j[nom])
        ws = {}
        for nom in reviennent:
            ws[nom], _ = await revenir(code, salon, nom)
        return ws

    for phase in ("placement", "jeu"):
        code = "BB" + phase[:2].upper()
        salon, _, j = await asseoir(code, noms)
        await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
        e = salon["etat"]
        if phase == "jeu":
            bb_preparer(salon)
        ws = await couper_et_revenir(code, salon, j, "Lea", ["Tom", "Zoe"])
        attendu = e["joueur_en_placement"] if e["phase"] == "placement" else e["joueur_courant"]
        verifier(attendu in (1, 2), f"BeerBattle ({phase}) : la main passe a un present")
        verifier(ws["Tom"].de_type("bb_etat")[-1]["partis"] == [True, False, False],
                 "  celui deja revenu voit l autre revenir")
        serveur.arreter_minuteurs(salon)

    for phase in ("composition", "objets"):
        code = "BT" + phase[:2].upper()
        salon, _, j = await asseoir(code, noms)
        await serveur.traiter_message(code, j["Lea"], {"type": "bt_demarrer"})
        e = salon["etat"]
        chargeur = noms[e["chargeur"]]
        if phase == "objets":
            await serveur.traiter_message(code, j[chargeur], {"type": "bt_composer", "total": 6, "reel": 3})
        verifier(e["phase"] == phase, f"Buckshot : phase {phase}")
        await couper_et_revenir(code, salon, j, chargeur, [n for n in noms if n != chargeur])
        attendu = e["chargeur"] if phase == "composition" else e["courant"]
        verifier(noms[attendu] != chargeur, f"Buckshot ({phase}) : la main passe a un present")

    # Tous menottes : la main ne s arrete pas sur la place vide.
    e["menottes"] = [True, True, True]
    e["courant"] = 1
    from jeux import buckshot
    buckshot.bt_prochain(e, {2})
    verifier(e["courant"] in (0, 1), "Buckshot : tous menottes, un absent : la main va a un present")

    # Il ne reste qu un elimine a table : la partie s arrete, on peut en relancer une.
    code = "ELIM"
    salon, ws, j = await asseoir(code, noms)
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
    bb_preparer(salon)["elimine"][1] = True
    await partir(code, salon, j["Zoe"])
    await partir(code, salon, j["Lea"])
    await asyncio.sleep(0.4)
    verifier(salon["etat"]["phase"] == "fini" and salon["etat"]["gagnant_nom"] == "Personne",
             "BeerBattle : seul un elimine reste a table, la partie s arrete sans vainqueur")


async def essai_inactif():
    print("Un joueur present ne fait rien : son tour passe")
    delais = inactif.DELAI_INACTIF, inactif.PREAVIS_INACTIF
    inactif.DELAI_INACTIF, inactif.PREAVIS_INACTIF = 0.4, 0.2
    noms = ["Lea", "Tom", "Zoe"]

    async def lancer(code, demarrage):
        salon, ws, j = await asseoir(code, noms)
        await serveur.traiter_message(code, j["Lea"], {"type": demarrage})
        return salon, ws, j, salon["etat"]

    try:
        salon, ws, j, e = await lancer("INKI", "demarrer")
        await asyncio.sleep(0.3)
        verifier(bool(ws["Lea"].de_type("tour_bientot_passe")) and not ws["Tom"].de_type("tour_bientot_passe"),
                 "Kinito : Lea est prevenue, elle seule")
        await asyncio.sleep(0.2)
        verifier(e["joueur_courant"] == 1 and e["phase"] == "lancer", "  puis la main passe a Tom")
        verifier(ws["Zoe"].de_type("tour_passe")[-1]["nom"] == "Lea", "  tout le monde sait pourquoi")
        e.update(phase="reaction", joueur_courant=0, score_reel=41, score_annonce=42)
        inactif.suivre_inactif("INKI")
        await asyncio.sleep(0.5)
        verifier(e["phase"] == "lancer" and e["joueur_courant"] == 2, "  Tom ne reagit pas : la manche repart de Zoe")
        e["phase"] = "resultat"
        inactif.suivre_inactif("INKI")
        verifier(salon["inactif"] is None, "  au resultat, la table n attend personne en particulier")
        serveur.arreter_minuteurs(salon)

        salon, ws, j, e = await lancer("INBT", "bt_demarrer")
        premier = e["chargeur"]
        await asyncio.sleep(0.5)
        verifier(e["phase"] == "composition" and e["chargeur"] == (premier + 1) % 3, "Buckshot : un autre charge")
        await asyncio.sleep(0.4)
        verifier(e["chargeur"] == (premier + 2) % 3, "  deux inactifs : le troisieme a son tour")
        ch = e["chargeur"]
        await serveur.traiter_message("INBT", j[noms[ch]], {"type": "bt_composer", "total": 6, "reel": 3})
        await asyncio.sleep(0.25)
        # Un geste d un autre ne donne pas de temps en plus au joueur attendu.
        await serveur.traiter_message("INBT", j[noms[premier]], {"type": "bt_jouer_objet", "cible": premier})
        await asyncio.sleep(0.25)
        verifier(e["courant"] != ch, "  il ne tire pas : la main passe")
        serveur.arreter_minuteurs(salon)

        salon, ws, j, e = await lancer("INBB", "bb_demarrer")
        await asyncio.sleep(0.5)
        verifier(e["positions"][0] is not None and e["joueur_en_placement"] == 1,
                 "BeerBattle : pion place au hasard, au suivant")
        bb_preparer(salon)
        inactif.suivre_inactif("INBB")
        await asyncio.sleep(0.25)
        await serveur.traiter_message("INBB", j["Lea"], {"type": "bb_ne_rien_faire"})
        await asyncio.sleep(0.25)
        verifier(e["joueur_courant"] == 0 and e["action_faite"], "  Lea agit : elle retrouve tout son temps")
        await asyncio.sleep(0.25)
        verifier(e["joueur_courant"] == 1 and not e["action_faite"], "  elle ne finit pas : son tour passe")
        for nom in noms:
            await partir("INBB", salon, j[nom])
        await asyncio.sleep(0.5)
        fige = json.dumps(e)
        await asyncio.sleep(0.5)
        verifier(json.dumps(e) == fige, "  plus personne a table : rien ne se joue")
        await revenir("INBB", salon, "Tom")
        verifier(salon["inactif"] is not None and not salon["inactif"].done(), "  un retour : le delai repart")
        serveur.arreter_minuteurs(salon)
    finally:
        inactif.DELAI_INACTIF, inactif.PREAVIS_INACTIF = delais


async def essai_kinito_revelation():
    print("Kinito : apres « Menteur ! », les pages ont de quoi montrer les des")
    code = "KIRE"
    salon, ws, j = await asseoir(code, ["Lea", "Tom", "Zoe"])
    await serveur.traiter_message(code, j["Lea"], {"type": "demarrer"})
    e = salon["etat"]
    e.update(phase="annonce", score_reel=44, joueur_courant=1)
    await serveur.traiter_message(code, j["Tom"], {"type": "annoncer", "score": 66})
    await serveur.traiter_message(code, j["Zoe"], {"type": "reaction", "choix": "menteur"})
    fin = ws["Lea"].de_type("fin_manche")[-1]
    verifier((fin["index_annonceur"], fin["index_accusateur"], fin["score_reel"]) == (1, 2, 44), "qui annonce, qui accuse, le vrai score")
    verifier(ws["Lea"].de_type("table_resultat")[-1].get("delai", 0) >= 3000, "  l ecran de resultat attend la revelation")
    await serveur.traiter_message(code, j["Lea"], {"type": "nouvelle_manche"})
    e.update(phase="annonce", premiere_annonce=False, annonce_precedente=66, joueur_courant=0)
    await serveur.traiter_message(code, j["Lea"], {"type": "abandonner"})
    verifier("delai" not in ws["Lea"].de_type("table_resultat")[-1], "  sans des a montrer, il n attend pas")
    serveur.arreter_minuteurs(salon)


async def essai_kinito_paris():
    print("Kinito : le pari de ceux qui ne jouent pas")
    code = "KIPA"
    salon, ws, j = await asseoir(code, ["Lea", "Tom", "Zoe", "Max"])
    await serveur.traiter_message(code, j["Lea"], {"type": "demarrer", "difficulte": "normal"})
    e = salon["etat"]

    async def annonce(reel, dit):
        e.update(phase="annonce", score_reel=reel, joueur_courant=0)
        await serveur.traiter_message(code, j["Lea"], {"type": "annoncer", "score": dit})

    async def pari(nom, choix):
        await serveur.traiter_message(code, j[nom], {"type": "pari", "choix": choix})

    await annonce(44, 66)
    for w in ws.values():
        w.recus.clear()
    await pari("Zoe", "ment")
    await pari("Zoe", "vrai")
    await pari("Max", "n importe quoi")
    await pari("Max", "vrai")
    await pari("Lea", "ment")
    await pari("Tom", "ment")
    verifier(e["paris"] == {2: "ment", 3: "vrai"}, "Zoe et Max parient une fois ; ni l annonceur, ni celui qui repond")
    verifier([len(ws[n].recus) for n in ("Lea", "Tom", "Zoe", "Max")] == [0, 0, 1, 1], "  les paris restent secrets")
    await serveur.traiter_message(code, j["Tom"], {"type": "reaction", "choix": "menteur"})
    fin = ws["Lea"].de_type("fin_manche")[-1]
    verifier([(p["nom"], p["gagne"]) for p in fin["paris"]] == [("Zoe", True), ("Max", False)], "  « Menteur ! » : Zoe gagne, Max perd")
    r = ws["Lea"].de_type("table_resultat")[-1]
    verifier(r["gorgees"].get("Max") == 1 and "Zoe" not in r["gorgees"] and "Zoe" in r["notes"] and r["perdants"] == ["Lea"],
             "  Max boit une gorgee, Zoe en donne une, seule Lea perd la manche")
    await serveur.traiter_message(code, j["Lea"], {"type": "nouvelle_manche"})
    await annonce(44, 44)
    await pari("Zoe", "ment")
    await serveur.traiter_message(code, j["Tom"], {"type": "reaction", "choix": "prends"})
    await pari("Max", "ment")
    verifier(e["phase"] == "lancer" and "Max" not in [salon["joueurs"][i]["nom"] for i in e["paris"]], "  annonce acceptee : trop tard pour parier")
    e.update(phase="annonce", score_reel=66)
    await serveur.traiter_message(code, j["Tom"], {"type": "annoncer", "score": 66})
    verifier(e["paris"] == {}, "  et les anciens paris sont oublies")
    serveur.arreter_minuteurs(salon)


async def essai_buckshot_fin():
    print("Buckshot : cinq manches, la derniere double, un perdant")
    code = "BTFI"
    salon, ws, j = await asseoir(code, ["Lea", "Tom", "Zoe"])
    noms = ["Lea", "Tom", "Zoe"]
    await serveur.traiter_message(code, j["Lea"], {"type": "bt_demarrer"})
    e = salon["etat"]
    for manche in range(1, 6):
        verifier(e["phase"] == "composition" and e["manche"] == manche, f"manche {manche}")
        await serveur.traiter_message(code, j[noms[e["chargeur"]]], {"type": "bt_composer", "total": 7, "reel": 0})
        verifier(e["annonce_reel"] == 3, "  zero reelle demandee : trois sur sept imposees")
        bues = sum(e["gorgees"])
        while e["phase"] == "objets":
            await serveur.traiter_message(code, j[noms[e["courant"]]], {"type": "bt_tirer", "cible": 1})
        verifier(sum(e["gorgees"]) - bues == (6 if manche == 5 else 3), "  gorgees " + ("doublees" if manche == 5 else "simples"))
    dernier = ws["Lea"].de_type("bt_etat")[-1]
    verifier(dernier["phase"] == "fin" and dernier["perdants"] == [1], "partie finie : Tom, qui a tout bu, perd")
    verifier(ws["Lea"].de_type("bt_manche_fin")[-1]["fini"] is True, "  annoncee dans le bilan de la manche")
    await partir(code, salon, j["Tom"])
    await serveur.traiter_message(code, j["Lea"], {"type": "bt_demarrer"})
    e = salon["etat"]
    verifier(e["phase"] == "composition" and e["manche"] == 1 and e["nb_joueurs"] == 2, "Rejouer : partie neuve, sans la place vide")
    await serveur.traiter_message(code, j["Lea"], {"type": "bt_demarrer"})
    verifier(salon["etat"] is e, "  mais pas en pleine partie")
    serveur.arreter_minuteurs(salon)


async def essai_retardataires():
    print("BeerBattle : un retardataire entre tant que personne n est elimine")
    code = "TARD"
    salon, ws, j = await asseoir(code, ["Lea", "Max", "Zoe"])
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
    e = salon["etat"]
    ws["Ana"] = FauxWS()
    await serveur.arrivee(code, salon, ws["Ana"], "Ana")
    await serveur.envoyer_instantane(code, salon["joueurs"][3], nouveau=True)
    verifier(e["nb_joueurs"] == 4 and e["positions"][3] is None, "  pendant le placement : elle choisira sa case")
    verifier(len(ws["Ana"].de_type("bb_ta_main")[-1]["main"]) == 4, "  elle a sa main")
    verifier(ws["Lea"].de_type("bb_etat")[-1]["joueurs"][-1] == "Ana", "  toute la table la voit")
    bb_preparer(salon)
    e["verres"] = [4, 8, 12, 9]
    await serveur.arrivee(code, salon, FauxWS(), "Bob")
    verifier(e["nb_joueurs"] == 5 and e["verres"][4] == 8, "  en jeu : le verre moyen de la table (8)")
    p = e["positions"][4]
    verifier(p and p not in e["positions"][:4], "  sur une case libre")
    e["elimine"][0] = True
    await serveur.arrivee(code, salon, FauxWS(), "Tim")
    verifier(e["nb_joueurs"] == 5, "  apres une elimination : il regarde")
    serveur.arreter_minuteurs(salon)
    serveur.salons.clear()


async def essai_arrivees_et_departs():
    print("Arrivees et departs au pire moment (chasse aux blocages du 24/12)")
    # Kinito : la place inseree apres l annonceur ne doit pas voler la reponse.
    code = "KIAR"
    salon, ws, j = await asseoir(code, ["Lea", "Tom", "Zoe"])
    await serveur.traiter_message(code, j["Lea"], {"type": "demarrer"})
    e = salon["etat"]

    async def annonce(nom, reel, dit):
        e.update(phase="annonce", score_reel=reel, joueur_courant=j[nom]["index"], sens=1)
        await serveur.traiter_message(code, j[nom], {"type": "annoncer", "score": dit})

    await annonce("Zoe", 44, 66)
    ws["Ana"] = FauxWS()
    j["Ana"] = await serveur.arrivee(code, salon, ws["Ana"], "Ana")
    verifier(not ws["Ana"].de_type("a_toi_de_reagir"), "Kinito : une arrivee pendant la reponse ne prend pas la main")
    await serveur.traiter_message(code, j["Lea"], {"type": "reaction", "choix": "menteur"})
    fin = (ws["Lea"].de_type("fin_manche") or [{}])[-1]
    verifier(e["phase"] == "resultat" and fin.get("index_accusateur") == 0, "  celle a qui on a annonce repond toujours")

    # Pareil quand un absent, assis entre les deux, revient.
    await serveur.traiter_message(code, j["Lea"], {"type": "nouvelle_manche"})
    await partir(code, salon, j["Tom"])
    await annonce("Lea", 44, 66)
    ws["Tom"], j["Tom"] = await revenir(code, salon, "Tom")
    verifier(not ws["Tom"].de_type("a_toi_de_reagir"), "Kinito : un retour pendant la reponse ne prend pas la main")
    await serveur.traiter_message(code, j["Zoe"], {"type": "reaction", "choix": "prends"})
    verifier(e["phase"] == "lancer" and e["joueur_courant"] == 2, "  Zoe repond, et c est a elle de lancer")

    # Le prochain a lancer part pendant l ecran de resultat : le resultat reste.
    await annonce("Zoe", 44, 66)
    await serveur.traiter_message(code, j["Ana"], {"type": "reaction", "choix": "menteur"})
    suivant = salon["joueurs"][e["joueur_courant"]]["nom"]
    await partir(code, salon, j[suivant])
    verifier(e["phase"] == "resultat" and not e["partis"][e["joueur_courant"]],
             "Kinito : le prochain lanceur part, le resultat reste affiche et un present lancera")
    serveur.arreter_minuteurs(salon)

    # Des spectateurs partis ne comptent pas comme des places vides.
    huit = ["Al", "Bo", "Cy", "Di", "Eve", "Fa", "Gus", "Hal"]
    trois = ["Ida", "Jo", "Kim"]
    for jeu, prefixe in (("Buckshot", "bt"), ("BeerBattle", "bb")):
        code = "SP" + prefixe.upper()
        salon, ws, j = await asseoir(code, huit)
        await serveur.traiter_message(code, j["Al"], {"type": prefixe + "_demarrer"})
        e = salon["etat"]
        if prefixe == "bb":
            bb_preparer(salon)
        else:
            await serveur.traiter_message(code, salon["joueurs"][e["chargeur"]], {"type": "bt_composer", "total": 8, "reel": 4})
            e["courant"] = 0
        for nom in trois:
            j[nom] = await serveur.arrivee(code, salon, FauxWS(), nom)
        for nom in trois + huit[3:]:
            await partir(code, salon, j[nom])
        await partir(code, salon, j["Al"])
        verifier(e["joueur_courant" if prefixe == "bb" else "courant"] in (1, 2),
                 f"{jeu} : trois spectateurs et six joueurs partis, la main passe a un present")
        serveur.arreter_minuteurs(salon)

    # Buckshot : une place se libere, celui qui attendait debout s assoit.
    code = "BTAS"
    salon, ws, j = await asseoir(code, huit)
    await serveur.traiter_message(code, j["Al"], {"type": "bt_demarrer"})
    e = salon["etat"]
    ws["Ida"] = FauxWS()
    j["Ida"] = await serveur.arrivee(code, salon, ws["Ida"], "Ida")
    verifier(e["nb_joueurs"] == 8, "Buckshot : table pleine, Ida regarde")
    await partir(code, salon, j["Hal"])
    await serveur.traiter_message(code, salon["joueurs"][e["chargeur"]], {"type": "bt_composer", "total": 8, "reel": 8})
    while e["phase"] == "objets":
        await serveur.traiter_message(code, salon["joueurs"][e["courant"]], {"type": "bt_tirer", "cible": 0})
    verifier(e["nb_joueurs"] == 9 and len(e["gorgees"]) == 9, "  Hal est parti : Ida s assoit a la manche suivante")
    verifier(ws["Ida"].de_type("bt_etat")[-1]["chargeur"] == e["chargeur"], "  et recoit l etat")
    for nom in huit[:7]:
        await partir(code, salon, j[nom])
    verifier(e["chargeur"] == 8, "  tous les autres partis : c est a elle de charger")
    serveur.arreter_minuteurs(salon)

    # Il ne reste que des spectateurs : ils prennent la partie au lieu de la regarder figee.
    code = "BTSP"
    salon, ws, j = await asseoir(code, huit)
    await serveur.traiter_message(code, j["Al"], {"type": "bt_demarrer"})
    e = salon["etat"]
    j["Ida"] = await serveur.arrivee(code, salon, FauxWS(), "Ida")
    for nom in huit:
        await partir(code, salon, j[nom])
    verifier(e["nb_joueurs"] == 9 and e["chargeur"] == 8, "Buckshot : seule une spectatrice reste, elle s assoit et charge")
    serveur.arreter_minuteurs(salon)

    # Rejouer refuse (trop peu de monde) : la partie finie reste entiere.
    noms = ["Lea", "Tom", "Zoe"]
    for jeu, prefixe, fin in (("Buckshot", "bt", "fin"), ("BeerBattle", "bb", "fini"), ("Cal 12", "mt", "fin")):
        code = "RE" + prefixe.upper()
        salon, ws, j = await asseoir(code, noms)
        await serveur.traiter_message(code, j["Lea"], {"type": prefixe + "_demarrer"})
        salon["etat"]["phase"] = fin
        await partir(code, salon, j["Lea"])
        await partir(code, salon, j["Tom"])
        await serveur.traiter_message(code, j["Zoe"], {"type": prefixe + "_demarrer"})
        verifier([x["nom"] for x in salon["joueurs"]] == noms and [x["index"] for x in salon["joueurs"]] == [0, 1, 2],
                 f"{jeu} : Rejouer refuse a une seule, personne ne change de place")
        verifier(bool(ws["Zoe"].de_type("erreur")), "  elle lit pourquoi")
        serveur.arreter_minuteurs(salon)

    # BeerBattle : une elimination laisse un seul present face a des absents, ou personne.
    for victime, gagnant, quoi in ((1, "Lea", "le dernier present gagne"), (0, "Personne", "plus personne en lice a table, la partie s arrete")):
        code = "SEU" + str(victime)
        salon, ws, j = await asseoir(code, noms + ["Max"])
        await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
        e = bb_preparer(salon)
        await partir(code, salon, j["Zoe"])
        await partir(code, salon, j["Max"])
        e["verres"][victime] = 19
        if victime == 0:
            e["elimine"][1] = True
            e["verres"][1] = 20
        await serveur.traiter_message(code, j["Lea"], {"type": "bb_attaquer", "cible": victime, "type_attaque": "cc_mains_nues"})
        await asyncio.sleep(beerbattle.BB_DELAI_SEUL + 0.2)
        verifier(e["phase"] == "fini" and e["gagnant_nom"] == gagnant, "BeerBattle : elimination face a des absents, " + quoi)
        serveur.arreter_minuteurs(salon)

    # Un elimine ne peut plus etre frappe : ca faussait les paris.
    code = "BBEL"
    salon, ws, j = await asseoir(code, noms + ["Max"])
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_demarrer"})
    e = bb_preparer(salon)
    e["elimine"][1], e["verres"][1], e["paris"] = True, 20, {"1": 2}
    await serveur.traiter_message(code, j["Lea"], {"type": "bb_attaquer", "cible": 1, "type_attaque": "cc_mains_nues"})
    verifier(e["paris"] == {"1": 2} and not e["action_faite"], "BeerBattle : frapper un elimine est refuse, les paris tiennent")
    serveur.arreter_minuteurs(salon)
    serveur.salons.clear()


async def principal():
    await serveur.demarrage(__import__("stockage").StockageMemoire())
    await essai_kinito()
    await essai_kinito_revelation()
    await essai_kinito_paris()
    await essai_buckshot_fin()
    await essai_cartes()
    await essai_tournee()
    await essai_paris()
    await essai_seul()
    await essai_tous_partis()
    await essai_inactif()
    await essai_retardataires()
    await essai_arrivees_et_departs()


if __name__ == "__main__":
    asyncio.run(principal())
    print("OK" if not echecs else f"ECHEC ({len(echecs)})")
    sys.exit(1 if echecs else 0)
