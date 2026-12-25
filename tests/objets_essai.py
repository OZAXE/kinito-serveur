"""
Objets joues pendant un jeu (jeux/objets.py) : ce que chacun fait, quand il est
refuse, et que la table n apprend rien d un objet secret. Exploits compris.

Usage : python tests/objets_essai.py
"""
import asyncio
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import serveur
from jeux import buckshot, classement, kinito, objets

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


async def lancer(code, jeu, message, noms=("Lea", "Tom", "Zoe")):
    salon = serveur.salons.setdefault(code, serveur.nouveau_salon())
    async with serveur.verrou(salon):
        for nom in noms:
            await serveur.arrivee(code, salon, FauxWS(), nom)
        await serveur.lancer_jeu(code, jeu, message)
        assert classement.ouvrir(code)
    return salon, salon["etat"]


async def agir(code, i, message):
    salon = serveur.salons[code]
    async with serveur.verrou(salon):
        await serveur.traiter_message(code, salon["joueurs"][i], message)


async def jouer(code, i, ident, cible=None):
    """Joue l objet. Rend (refus, ce que chacun a recu)."""
    salon = serveur.salons[code]
    for j in salon["joueurs"]:
        j["ws"].recus.clear()
    async with serveur.verrou(salon):
        refus = await objets.jouer(code, i, ident, cible)
    return refus, [list(j["ws"].recus) for j in salon["joueurs"]]


def exploit(etat, rangs, i):
    return rangs(etat)[i]["exploit"]


async def essai_commun():
    print("Regles communes")
    salon, etat = await lancer("OBJA", "kinito", {"type": "demarrer"})
    vises = []

    async def effet(code, joueur, cible):
        vises.append(cible)

    objets.declarer("essai_autre", "kinito", "Essai", "", effet, cible=True)
    objets.declarer("essai_soi", "kinito", "Essai", "", effet, cible=True, soi=True)
    try:
        verifier((await jouer("OBJA", 0, "essai_autre", "Tom"))[0] is None and vises == [1], "un joueur se vise par son prenom")
        verifier((await jouer("OBJA", 0, "essai_autre", 0))[0] is not None, "se viser soi-meme : refuse")
        verifier((await jouer("OBJA", 0, "essai_soi", 0))[0] is None, "sauf si l objet le permet")
        for mauvais in (None, 9, -1, True, "Personne", [1], {"a": 1}):
            assert (await jouer("OBJA", 0, "essai_autre", mauvais))[0] is not None, mauvais
        async with serveur.verrou(salon):
            await serveur.depart("OBJA", salon["joueurs"][2], salon["joueurs"][2]["ws"])
        verifier((await jouer("OBJA", 0, "essai_autre", 2))[0] is not None, "ni une cible absurde, ni un joueur parti")
        verifier(vises == [1, 0], "  un refus n applique rien")
    finally:
        for x in ("essai_autre", "essai_soi"):
            objets.CATALOGUE.pop(x), objets._EFFETS.pop(x)
    for ident in ("buckshot_oeil", "inconnu", None, ["x"]):
        assert (await jouer("OBJA", 0, ident))[0] is not None
    verifier((await jouer("OBJA", 7, "kinito_relance"))[0] is not None, "objet d un autre jeu, inconnu, ou joueur hors table : refuse")


async def essai_kinito():
    print("Kinito : Des pipes")
    salon, etat = await lancer("OBJK", "kinito", {"type": "demarrer"})
    i = etat["joueur_courant"]
    verifier((await jouer("OBJK", i, "kinito_relance"))[0] is not None, "avant le lancer : refuse")
    for _ in range(300):
        etat.update(phase="annonce", score_reel=random.choice([32, 66, 21]))
        avant = etat["score_reel"]
        refus, recus = await jouer("OBJK", i, "kinito_relance")
        assert refus is None and etat["phase"] == "annonce"
        assert etat["score_reel"] in kinito.SCORES_ANNONCABLES and etat["score_reel"] not in (avant, 51)
        assert [m["type"] for m in recus[i]] == ["ton_score"] and recus[i][0]["score"] == etat["score_reel"]
        assert not any(r for k, r in enumerate(recus) if k != i), "les autres ne savent rien"
    verifier(True, "300 relances : un nouveau score, jamais 31 ni 51, vu du seul lanceur")
    verifier((await jouer("OBJK", (i + 1) % 3, "kinito_relance"))[0] is not None, "pas a son tour : refuse")
    await agir("OBJK", i, {"type": "annoncer", "score": 66})
    verifier((await jouer("OBJK", i, "kinito_relance"))[0] is not None, "apres l annonce : refuse")

    # A chaque fois que c est a Tom de repondre, on lui sert un mensonge.
    for k in range(3):
        verifier(exploit(etat, kinito.kinito_rangs, 1) is None, f"{k} menteur demasque : pas encore d exploit")
        etat.update(phase="reaction", joueur_courant=0, reacteur=1, score_reel=32, score_annonce=66)
        await agir("OBJK", 1, {"type": "reaction", "choix": "menteur"})
    verifier(exploit(etat, kinito.kinito_rangs, 1) == "3 menteurs démasqués", "au troisieme, exploit")


async def essai_buckshot():
    print("Buckshot : OEil de lynx")
    salon, etat = await lancer("OBJB", "buckshot", {"type": "bt_demarrer"})
    verifier((await jouer("OBJB", etat["chargeur"], "buckshot_oeil"))[0] is not None, "pendant le chargement : refuse")
    etat.update(phase="objets", courant=1, pile=["blanc", "reel", "reel"])
    verifier((await jouer("OBJB", 0, "buckshot_oeil"))[0] is not None, "pas a son tour : refuse")
    refus, recus = await jouer("OBJB", 1, "buckshot_oeil")
    verifier(refus is None and recus == [[], [{"type": "bt_regard", "position": 0, "nature": "blanc"}], []],
             "le tireur voit la prochaine cartouche, les autres ne savent rien")
    verifier(etat["pile"] == ["blanc", "reel", "reel"], "la pile n a pas bouge")
    etat["pile"] = ["blanc"] * 5 + ["reel"]
    for k in range(4):
        assert exploit(etat, buckshot.bt_rangs, 1) is None
        await agir("OBJB", 1, {"type": "bt_tirer", "cible": 1})
    verifier(exploit(etat, buckshot.bt_rangs, 1) == "S'est visé 4 fois sans rien prendre", "se viser quatre fois a blanc : exploit")


async def essai_beerbattle():
    print("BeerBattle : Nouvelle donne")
    salon, etat = await lancer("OBJE", "beerbattle", {"type": "bb_demarrer"})
    verifier((await jouer("OBJE", 0, "beerbattle_main"))[0] is not None, "pendant le placement : refuse")
    for i in range(3):
        await agir("OBJE", i, {"type": "bb_placer", "ligne": i, "colonne": 0})
    i = etat["joueur_courant"]
    avant, autre = etat["mains"][i], list(etat["mains"][(i + 1) % 3])
    refus, recus = await jouer("OBJE", i, "beerbattle_main")
    verifier(refus is None and etat["mains"][i] is not avant and len(etat["mains"][i]) == len(avant),
             "toutes ses cartes changent, autant qu avant")
    verifier(etat["mains"][(i + 1) % 3] == autre and not etat["action_faite"], "les autres gardent les leurs, et son action lui reste")
    mains = [[m["main"] for m in r if m["type"] == "bb_ta_main"] for r in recus]
    verifier(all(m == [etat["mains"][k]] for k, m in enumerate(mains)), "chacun ne recoit que sa main")
    etat["mains"][i] = []
    await jouer("OBJE", i, "beerbattle_main")
    verifier(len(etat["mains"][i]) == 2, "main vide : deux cartes")
    await agir("OBJE", i, {"type": "bb_ne_rien_faire"})
    verifier((await jouer("OBJE", i, "beerbattle_main"))[0] is not None, "apres son action : refuse")


async def essai_menteur():
    print("Cal 12 : Oreille fine")
    salon, etat = await lancer("OBJM", "menteur", {"type": "mt_demarrer"})
    textes = {}
    for balle in (0, 5):
        etat["balles"][0], etat["tirs"][0] = balle, 0
        refus, recus = await jouer("OBJM", 0, "menteur_oreille")
        assert refus is None and [m["type"] for m in recus[0]] == ["gs_objet_effet"] and not recus[1] and not recus[2]
        textes[balle] = recus[0][0]["texte"]
    verifier("est la balle" in textes[0] and "à vide" in textes[5], "il sait si son prochain tir est la balle, les autres ne savent rien")
    # Ce qu il entend est ce qui arrive vraiment, jusqu au dernier coup du barillet.
    juste = True
    for balle in range(6):
        for tirs in range(balle + 1):
            etat["balles"][0], etat["tirs"][0], etat["vivants"][0] = balle, tirs, True
            entendu = "est la balle" in (await jouer("OBJM", 0, "menteur_oreille"))[1][0][0]["texte"]
            juste = juste and entendu == (serveur_tir(etat) == "balle")
    verifier(juste, "ce qu il entend est toujours ce qui arrive")
    etat["vivants"][0] = False
    verifier((await jouer("OBJM", 0, "menteur_oreille"))[0] is not None, "elimine : refuse")


def serveur_tir(etat):
    import menteur
    return menteur._tirer(etat, 0)["resultat"]


async def principal():
    for essai in (essai_commun, essai_kinito, essai_buckshot, essai_beerbattle, essai_menteur):
        await essai()
    for code in list(serveur.salons):
        serveur.arreter_minuteurs(serveur.salons.pop(code))
    print("\n" + (f"{len(echecs)} ECHEC(S)" if echecs else "Tout est bon."))


asyncio.run(principal())
sys.exit(1 if echecs else 0)
