"""
Essais de la Grande Soiree : regles chiffrees, soirees entieres jouees au hasard
(moteur seul), mises secretes, puis le vrai serveur sans reseau (lancement des
jeux, arret, podium, gardes de la table, redemarrage).

Usage : python tests/grande_soiree_essai.py [nombre de soirees au hasard, 300 par defaut]
"""
import asyncio
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import grande_soiree as gs
import grande_soiree_couche as couche_gs
import serveur
from jeux.table import salons

echecs = 0
NOMS = ["Al", "Bea", "Cyr", "Dan", "Eve", "Fay", "Gus", "Hal", "Ida", "Jo", "Kim", "Lou"]


def verifier(ok, quoi):
    global echecs
    print(("   OK    " if ok else "   ECHEC ") + quoi)
    echecs += not ok


def soiree(noms, rng, nb=4, niveau="moyenne"):
    e = gs.nouvelle("ABCD", "ABCD", noms[0], 0)
    gs.recevoir_presents(e, [(n, False) for n in noms], 0, rng)
    gs.action(e, noms[0], {"type": "gs_regler", "nb_jeux": nb, "niveau": niveau}, 0, rng)
    gs.action(e, noms[0], {"type": "gs_lancer"}, 0, rng)
    return e


def resultat(places, jeu="kinito", **plus):
    """places : {prenom: place}."""
    return {"jeu": jeu, "en_equipes": False, "classement": [
        {"index": i, "nom": n, "place": p, "equipe": None, "statut": "joue", "detail": "", **plus.get(n, {})}
        for i, (n, p) in enumerate(places.items())]}


def jouer(e, res, t=0, rng=random):
    """De la pause au podium, avec ce resultat."""
    gs._vers_lancement(e, t, rng)
    gs.jeu_lance(e, t)
    gs.jeu_fini(e, res, t)
    return gs.expirer(e, e["echeance"], rng)


def fixer(e, jeu="kinito"):
    """Le meme jeu partout, sans evenement ni choix : un essai qui ne depend pas du tirage."""
    e["programme"] = [jeu] * len(e["programme"])
    e["evenements"] = []
    e["pauses_choix"] = {}
    return e


def essai_chiffres():
    bareme = gs.CONFIG["gains"]
    verifier([gs.gains_places({i: i + 1 for i in range(8)})[i] for i in range(8)] == bareme, "à 8 : le barème de la configuration")
    for n in range(2, 21):
        g = gs.gains_places({i: i + 1 for i in range(n)})
        if [g[i] for i in range(n)] != sorted(g.values(), reverse=True) or g[0] != bareme[0] or g[n - 1] != bareme[-1]:
            verifier(False, f"gains à {n} : {g}")
    g = gs.gains_places({"a": 1, "b": 1, "c": 3, "d": 4})
    b = gs.gains(4)
    verifier(g["a"] == g["b"] == gs._rond((b[0] + b[1]) / 2), "deux premiers ex aequo : la moyenne des deux places")
    verifier(not any(x % gs.CONFIG["pas"] for n in range(1, 21) for x in gs.gains_places({i: i // 3 for i in range(n)}, True).values()),
             "que des gains ronds, ex aequo et dernier jeu compris")
    for n in range(2, 21):
        o = gs.options_paris(n, False)
        if o[-1]["id"] != "top1" or [x["place"] for x in o] != sorted({x["place"] for x in o}, reverse=True) \
                or any(x["place"] >= n for x in o) or [x["mult"] for x in o] != sorted(x["mult"] for x in o):
            verifier(False, f"paris à {n} : {o}")
    verifier([(x["id"], x["mult"]) for x in gs.options_paris(8, False)] == [("top4", 2), ("top2", 3), ("top1", 6)],
             "paris à 8 : top 4 x2, top 2 x3, premier x6")
    for n in range(2, 21):
        for nb in gs.CONFIG["nb_jeux"]:
            p = gs.programme_conseille(n, nb, random.Random(n * nb))
            possibles = gs.jouables(n)
            if possibles and (len(p) != nb or set(p) - set(possibles) or (len(possibles) >= nb and len(set(p)) != nb)):
                verifier(False, f"programme à {n}, {nb} jeux : {p}")
    verifier(True, "programmes de 2 à 20 joueurs : que des jeux possibles, sans doublon quand il y a le choix")


def essai_hardcore():
    e = gs.nouvelle("ABCD", "ABCD", "Al", 0)
    gs.recevoir_presents(e, [(n, False) for n in NOMS[:4]], 0)
    gs.action(e, "Al", {"type": "gs_regler", "niveau": "hardcore"}, 0)
    verifier(e["nb_jeux"] == len(e["programme"]) == 4 and not gs.vue_publique(e, 0)["avertissement"], "hardcore : quatre jeux par défaut")
    gs.action(e, "Al", {"type": "gs_regler", "nb_jeux": 8}, 0)
    verifier(e["nb_jeux"] == len(e["programme"]) == 8 and gs.vue_publique(e, 0)["avertissement"], "huit si l'hôte y tient, avec un avertissement")


def essai_podium():
    rng = random.Random(1)
    e = fixer(soiree(NOMS[:4], rng))
    j = e["j"]
    for p in j.values():
        p["pieces"] = 100
    gs.action(e, "Al", {"type": "gs_miser", "pari": "top1", "montant": 25}, 0)
    gs.action(e, "Bea", {"type": "gs_miser", "pari": "top2", "montant": 20}, 0)
    gs.action(e, "Dan", {"type": "gs_miser", "pari": "top1", "montant": 50}, 0)
    gs.action(e, "Cyr", {"type": "gs_defier", "cible": "Al"}, 0)
    refus = gs.action(e, "Al", {"type": "gs_defier", "cible": "Cyr"}, 0)
    verifier(refus and refus[0]["msg"]["type"] == "gs_refus", "on ne défie pas celui qui nous a déjà défié")
    verifier(gs.action(e, "Cyr", {"type": "gs_miser", "pari": "top1", "montant": 55}, 0)[0]["msg"]["type"] == "gs_refus",
             "mise au-dessus de la moitié : refusée")
    gs.action(e, "Cyr", {"type": "gs_miser", "pari": "top1", "montant": 27}, 0)
    verifier(j["cyr"]["mise"]["montant"] == 25, "une mise qui n'est pas ronde est arrondie en dessous")
    gs.action(e, "Cyr", {"type": "gs_miser", "pari": None}, 0)
    b = gs.gains_places({"al": 1, "bea": 2, "cyr": 3, "dan": 4})
    top1 = next(o["mult"] for o in gs.options_paris(4, False) if o["id"] == "top1")
    top2 = next(o["mult"] for o in gs.options_paris(4, False) if o["id"] == "top2")
    ordres = jouer(e, resultat({"Al": 1, "Bea": 2, "Cyr": 3, "Dan": 4}))
    defi = gs.CONFIG["niveaux"]["moyenne"]["defi"]
    verifier(ordres == [{"faire": "fermer_jeu"}] and e["phase"] == "podium", "le podium ferme le jeu")
    verifier(j["al"]["pieces"] == 100 + b["al"] + 25 * (top1 - 1) + defi, "premier : gain, pari et défi gagnés")
    verifier(j["bea"]["pieces"] == 100 + b["bea"] + 20 * (top2 - 1), "deuxième : gain et « top 2 » gagné")
    verifier(j["cyr"]["pieces"] == 100 + b["cyr"] - defi, "troisième : il a perdu son défi")
    verifier(j["dan"]["pieces"] == 100 + b["dan"] - 50, "dernier : gain, moins sa mise")
    verifier(sum(len(p["objets"]) for p in j.values()) == 1 and len(j["dan"]["objets"]) == 1, "un objet, pour le dernier")

    # Prime sur le leader, assurance, double, absent.
    gs.expirer(e, e["echeance"], rng)
    if e["phase"] == "vols":        # le dernier a gagne de quoi voler
        gs.expirer(e, e["echeance"], rng)
    for k in j:
        j[k].update(pieces=100, etoiles=0, objets=[])
    j["al"]["etoiles"] = 1
    j["bea"]["objets"], j["cyr"]["objets"] = ["assurance"], ["double"]
    gs.action(e, "Bea", {"type": "gs_objet", "objet": "assurance"}, 0)
    gs.action(e, "Cyr", {"type": "gs_objet", "objet": "double"}, 0)
    for n in ("Bea", "Cyr", "Dan"):
        gs.action(e, n, {"type": "gs_miser", "pari": "top1", "montant": 25}, 0)
    b = gs.gains_places({"cyr": 1, "al": 2, "bea": 3})
    jouer(e, resultat({"Cyr": 1, "Al": 2, "Bea": 3}))
    verifier(j["bea"]["pieces"] == 100 + b["bea"], "assurance : mise rendue")
    verifier(j["cyr"]["pieces"] == 100 + b["cyr"] + 2 * 25 * (top1 - 1) + gs.CONFIG["prime_leader"], "double mise, et prime pour avoir battu le leader")
    verifier(j["dan"]["pieces"] == 100, "absent du classement : ni gain ni perte, mise rendue")


def essai_vols():
    rng = random.Random(2)
    e = fixer(soiree(NOMS[:4], rng))
    j = e["j"]

    def refuse(nom, **m):
        r = gs.action(e, nom, m, 0, rng)
        return bool(r) and r[0]["msg"]["type"] == "gs_refus"
    verifier(e["phase"] == "pause", "personne n'a de quoi voler : on mise tout de suite")
    j["al"].update(pieces=200, objets=["vol_pieces", "espion"])
    j["bea"].update(pieces=50, etoiles=1)
    verifier(refuse("Al", type="gs_objet", objet="vol_pieces", cible="Bea"), "aucun vol une fois les mises ouvertes")
    e["evenement"] = "pickpockets"
    e["phase"] = "podium"
    gs._apres_podium(e, 0, rng)
    e["evenements"] = []
    verifier(e["phase"] == "vols" and not j["al"]["pret"] and j["bea"]["pret"], "Al a un objet : les vols passent avant les mises, on n'attend que Al")
    verifier(not any(x["pret"] for x in gs.vue_publique(e, 0)["joueurs"]), "la table ne sait pas qui peut voler")
    verifier(refuse("Bea", type="gs_miser", pari="top1", montant=1), "personne ne mise pendant les vols")
    verifier(refuse("Al", type="gs_objet", objet="espion", cible="Bea"), "les autres objets attendent la pause")
    verifier(refuse("Al", type="gs_voler_etoile", cible="Bea"), "pas de vol d'étoile hors événement")
    e["evenement"] = "pickpockets"
    n = gs.CONFIG["vol_pieces"]
    gs.action(e, "Al", {"type": "gs_objet", "objet": "vol_pieces", "cible": "Bea"}, 0, rng)
    verifier(j["bea"]["pieces"] == 50 - n and j["al"]["pieces"] == 200 + n, "vol de pièces")
    verifier(e["phase"] == "vols", "Al peut encore voler une étoile : on l'attend")
    gs.action(e, "Al", {"type": "gs_voler_etoile", "cible": "Bea"}, 0, rng)
    verifier(j["al"]["etoiles"] == 1 and not j["bea"]["etoiles"] and j["al"]["pieces"] == 200 + n - gs.CONFIG["vol_etoile"]["prix"],
             "pendant l'événement, l'étoile se vole et le vol se paie")
    verifier(e["phase"] == "pause" and e["evenement"] is None and not j["bea"]["pret"], "plus rien à voler : les mises s'ouvrent")
    verifier(refuse("Al", type="gs_objet", objet="espion", cible="Bea"), "un seul objet par jeu, le vol compte")
    j["al"]["pieces"] = 120
    gs.action(e, "Al", {"type": "gs_miser", "pari": "top1", "montant": 60}, 0)
    verifier(refuse("Al", type="gs_acheter_etoile") and j["al"]["pieces"] == 120, "une étoile ne se paie pas avec les pièces misées")


def essai_fin():
    rng = random.Random(4)
    e = fixer(soiree(NOMS[:4], rng))
    e["numero"] = len(e["programme"]) - 1
    e["j"]["bea"].update(pieces=90)
    bonus, gs.CONFIG["bonus_fin"]["nombre"] = gs.CONFIG["bonus_fin"]["nombre"], 0
    jouer(e, resultat({"Al": 1, "Bea": 2, "Cyr": 3, "Dan": 4}))
    ligne = e["podium"]["lignes"][0]
    verifier(ligne["nom"] == "Al" and ligne["etoile"] == e["j"]["al"]["etoiles"] == gs.CONFIG["etoile_dernier_jeu"], "le premier du dernier jeu gagne une étoile")
    gs.expirer(e, e["echeance"], rng)
    f = e["final"]
    verifier([x["nom"] for x in f["classement"]][:2] == ["Al", "Bea"] and e["j"]["bea"]["etoiles"] == 0 and e["j"]["bea"]["pieces"] > 90,
             "classement aux étoiles, puis aux pièces, sans conversion")
    gs.CONFIG["bonus_fin"]["nombre"] = bonus


def essai_bonus():
    types = gs.CONFIG["bonus_fin"]["types"]
    comptes = set(types) & set(gs.CONFIG["jeux"])
    verifier(len(types) >= 22 and len(comptes) >= 7, f"{len(types)} critères, dont {len(comptes)} propres à un jeu")
    vus = set()
    for graine in range(200):
        e = fixer(soiree(NOMS[:4], random.Random(graine)))
        al, bea, cyr, dan = (e["j"][k] for k in ("al", "bea", "cyr", "dan"))
        al["stats"]["parieur"] = bea["stats"]["parieur"] = 3        # deux ex aequo : une etoile chacun
        for p in (al, bea, cyr):
            p["stats"]["duelliste"] = 2                             # trois : ce critere ne sort pas
        dan["pire_rang"], dan["pieces"] = 4, 99                     # de dernier a premier
        cyr["stats"]["vole"] = 5
        gs._finir(e, 0, random.Random(graine))
        b = e["final"]["bonus"]
        vus |= {x["id"] for x in b}
        if len(b) != 2 or sum(p["etoiles"] for p in e["j"].values()) != sum(len(x["noms"]) for x in b):
            verifier(False, f"bonus : {b}")
    verifier(vus == {"parieur", "vole", "remontee"}, "deux critères au hasard, jamais à trois ex aequo ni sans vainqueur")

    # Ce que la soiree compte vraiment.
    rng = random.Random(5)
    e = fixer(soiree(NOMS[:4], rng))
    j = e["j"]
    for p in j.values():
        p["pieces"] = 100
    j["dan"]["objets"] = ["assurance"]
    gs.action(e, "Dan", {"type": "gs_objet", "objet": "assurance"}, 0)
    gs.action(e, "Al", {"type": "gs_miser", "pari": "top1", "montant": 5}, 0)
    gs.action(e, "Cyr", {"type": "gs_miser", "pari": "top1", "montant": 35}, 0)
    gs.action(e, "Al", {"type": "gs_defier", "cible": "Cyr"}, 0)
    jouer(e, resultat({"Al": 1, "Bea": 2, "Cyr": 3, "Dan": 4}, Bea={"exploit": "ouf", "comptes": {"kinito": 4}}))
    gain = next(x["pari"]["delta"] for x in e["podium"]["lignes"] if x["nom"] == "Al")
    s = {k: p["stats"] for k, p in j.items()}
    verifier((s["al"]["parieur"], s["al"]["flambeur"], s["al"]["duelliste"], s["cyr"]["perdant"], s["bea"]["exploits"], s["dan"]["outille"])
             == (1, gain, 1, 35, 1, 1), "paris, défis, pertes, exploits et objets sont comptés")
    verifier((s["bea"]["kinito"], s["cyr"]["cible"], s["dan"]["poisse"], s["al"]["ambitieux"], s["al"]["fortune"]) == (4, 1, 1, 1, j["al"]["pieces"]),
             "ce que le jeu a compté, défis reçus, dernières places, paris « Premier » et fortune aussi")


OBJET_ESSAI = {"jeu": "kinito", "titre": "Essai", "texte": "", "cible": True, "secret": True}


def essai_choix():
    print("--- Choisir le prochain jeu ---")
    rng = random.Random(5)
    noms = ["Al", "Bea", "Cyr", "Dan"]
    for nb in gs.CONFIG["nb_jeux"]:
        plans = [soiree(noms, random.Random(g), nb)["pauses_choix"] for g in range(60)]
        verifier(all(p[str(nb - 1)] == "vote" and "0" not in p and len(p) == 1 + gs.CONFIG["choix"]["nombre"][str(nb)] for p in plans)
                 and len({g for p in plans for g in p.values()}) == 3, f"{nb} jeux : jamais la première pause, toujours la dernière par vote, les trois sortes sortent")

    def ouvrir(genre, objets=()):
        e = soiree(noms, rng, 4)
        e.update(evenements=[], pauses_choix={"1": genre})
        e["programme"] = ["kinito", "buckshot", "mime", "menteur"]
        jouer(e, resultat({"Al": 1, "Bea": 2, "Cyr": 3, "Dan": 4}))
        for p in e["j"].values():
            p["objets"] = []
        e["j"]["al"]["objets"] = list(objets)
        gs.expirer(e, e["echeance"], rng)
        return e

    def choisir(e, nom, jeu):
        return gs.action(e, nom, {"type": "gs_choisir", "jeu": jeu}, 100, rng)

    e = ouvrir("vote")
    pub = gs.vue_publique(e, e["echeance"] - 15)
    jeux = [j["jeu"] for j in pub["choix"]["jeux"]]
    verifier(e["phase"] == "choix" and len(set(jeux)) == 3 and "buckshot" in jeux and "kinito" not in jeux and pub["choix"]["par"] is None and pub["secondes"] == 15,
             "vote : le jeu prévu et deux autres, aucun déjà joué, 15 secondes")
    verifier(gs.action(e, "Al", {"type": "gs_miser", "pari": "top1", "montant": 1}, 0, rng) and not e["j"]["al"]["mise"],
             "on ne mise pas avant de connaître le jeu")
    autre = next(j for j in jeux if j != "buckshot")
    choisir(e, "Al", "buckshot")
    choisir(e, "Al", autre)
    choisir(e, "Bea", autre)
    choisir(e, "Cyr", "buckshot")
    verifier(gs.vue_privee(e, "Al")["vote"] == autre and e["phase"] == "choix" and {j["jeu"]: j["voix"] for j in gs.vue_publique(e, 0)["choix"]["jeux"]}[autre] == 2, "on peut changer d'avis, les voix se comptent")
    choisir(e, "Dan", "pas un jeu")
    verifier(e["phase"] == "choix", "un jeu hors du choix est refusé")
    choisir(e, "Dan", autre)
    verifier(e["phase"] == "pause" and e["programme"][1] == autre and e["choix"] is None, "tous ont voté : la majorité l'emporte et les mises ouvrent")

    e = ouvrir("dernier")
    c = e["choix"]
    verifier(gs.vue_publique(e, 0)["choix"]["par"] == "Dan" and gs.vue_privee(e, "Al")["pret"], "le dernier choisit, on n'attend que lui")
    choisir(e, "Al", c["jeux"][0])
    verifier(e["phase"] == "choix", "les autres ne choisissent pas à sa place")
    c["jeux"] = ["buckshot", "mime", "quidenous"]
    choisir(e, "Dan", "mime")
    verifier(e["programme"] == ["kinito", "mime", "buckshot", "menteur"], "un jeu avancé échange sa place avec le jeu écarté")

    objet = next(o for o, x in gs.OBJETS_JEUX.items() if x["jeu"] == "buckshot")
    e = ouvrir("premier", [objet])
    verifier(gs.vue_publique(e, 0)["choix"]["par"] == "Al", "le premier choisit")
    e["choix"]["jeux"] = ["buckshot", "quidenous", "justepinte"]
    choisir(e, "Al", "quidenous")
    verifier("buckshot" not in e["programme"] and len(e["j"]["al"]["objets"]) == 1 and e["j"]["al"]["objets"][0] in gs.CONFIG["objets"]["types"],
             "l'objet d'un jeu écarté devient un objet qui sert partout")

    # La page renvoie les jeux « a_venir » qu elle a recus : pendant la pause, le suivant en fait partie.
    e = ouvrir("vote", [objet])
    gs.expirer(e, e["echeance"], rng)
    e["programme"][1:] = ["buckshot", "mime", "menteur"]
    e["j"]["al"]["objets"] = [objet]
    reste = [j["jeu"] for j in gs.vue_publique(e, 0)["programme"] if j["etat"] == "a_venir"]
    refus = gs.action(e, "Al", {"type": "gs_programme", "jeux": ["justepinte"] + reste[1:]}, 100, rng)
    verifier(e["programme"] == ["kinito", "justepinte", "mime", "menteur"] and all(x["msg"]["type"] != "gs_refus" for x in refus),
             "pendant la pause, l'hôte change le jeu suivant")
    verifier(e["j"]["al"]["objets"][0] in gs.CONFIG["objets"]["types"], "l'objet du jeu retiré du programme est échangé aussi")
    e = ouvrir("vote")
    gs.expirer(e, e["echeance"], rng)
    e["programme"][1:] = ["buckshot", "mime", "menteur"]
    e["pauses_choix"] = {}
    e["j"]["al"]["objets"] = [objet]
    jouer(e, resultat({"Al": 1, "Bea": 2, "Cyr": 3, "Dan": 4}, "buckshot"))
    gs.expirer(e, e["echeance"], rng)
    verifier(objet not in e["j"]["al"]["objets"], "un objet pas joué à son jeu ne reste pas coincé en poche")

    e = ouvrir("vote")
    gs.expirer(e, e["echeance"], rng)
    verifier(e["phase"] == "pause" and "hasard" in e["journal"][-1]["texte"], "personne ne vote : le hasard choisit")
    e = ouvrir("dernier")
    gs.recevoir_presents(e, [(n, False) for n in noms[:3]], 0, rng)
    verifier(e["phase"] == "pause", "celui qui devait choisir est parti : la soirée continue")


def essai_objets_jeux():
    avant, gs.OBJETS_JEUX = gs.OBJETS_JEUX, {"kinito_essai": OBJET_ESSAI}
    rng = random.Random(3)
    e = fixer(soiree(NOMS[:4], rng), "buckshot")
    verifier("kinito_essai" not in {gs._tirer_objet(e, rng) for _ in range(300)}, "un objet du Kinito ne se gagne pas si le Kinito n'est plus au programme")
    fixer(e)
    verifier("kinito_essai" in {gs._tirer_objet(e, rng) for _ in range(300)}, "sinon, oui")
    p = e["j"]["al"]
    p["objets"] = ["kinito_essai"]
    verifier(gs.action(e, "Al", {"type": "gs_objet", "objet": "kinito_essai", "cible": "Bea"}, 0)[0]["msg"]["type"] == "gs_refus" and p["objets"],
             "pas pendant la pause")
    gs._vers_lancement(e, 0, rng)
    gs.jeu_lance(e, 0)
    verifier(gs.vue_privee(e, "Al")["objets"][0]["possible"], "jouable pendant son jeu")
    gs.objet_servi(e, "Al", "kinito_essai", 0)
    pub = {j["nom"]: j["objets"] for j in gs.vue_publique(e, 0)["joueurs"]}
    verifier(not p["objets"] and pub["Al"] == 1 and not e["journal"], "secret : la table ne voit pas qu'il a servi")
    p["objets"] = ["kinito_essai"]
    verifier(gs.objet_jouable(e, "Al", "kinito_essai") == "Un seul objet par jeu.", "un seul par jeu")
    gs.OBJETS_JEUX = avant


def verifier_etat(e):
    json.dumps(e)
    assert (e["phase"] == "choix") <= bool(e["choix"]), e
    for k, p in e["j"].items():
        assert p["pieces"] >= 0 and not p["pieces"] % gs.CONFIG["pas"] and p["etoiles"] >= 0, (k, p)
        assert len(p["objets"]) <= gs.CONFIG["objets"]["poche"], p
        assert not (p["mise"] and e["phase"] in ("vols", "choix")), p
        if p["mise"]:
            assert 1 <= p["mise"]["montant"] <= p["pieces"], (k, p)


def verifier_secrets(e, t):
    """Le pari d un autre ne se voit jamais, sauf par un espion."""
    pub = gs.vue_publique(e, t)
    assert "mise" not in json.dumps(pub["joueurs"]).replace("a_mise", ""), pub["joueurs"]
    for p in e["j"].values():
        moi = gs.vue_privee(e, p["nom"])
        assert (moi["espion"] is not None) == (p["espion"] is not None)
    if e["phase"] in ("pause", "lancement", "jeu", "fin_jeu"):
        assert pub["podium"] is None and pub["final"] is None


def essai_hasard(nb):
    """Des soirees entieres, avec des actions absurdes, des departs, des retardataires et des redemarrages."""
    genres = list(gs._ACTIONS_PAUSE) + ["gs_pret", "gs_cran", "gs_niveau", "gs_programme", "gs_attendre", "gs_lancer", "gs_finir_jeu", "gs_regler", "gs_bidon", "gs_choisir"]
    finies = 0
    for graine in range(nb):
        rng = random.Random(graine)
        noms = NOMS[:rng.randint(2, 10)]
        t = 0
        e = soiree(noms, rng, rng.choice(gs.CONFIG["nb_jeux"]), rng.choice(gs.NIVEAUX))
        ici = set(noms)
        for _ in range(3000):
            if e["phase"] in ("final", "fermee"):
                break
            t += rng.choice([1, 3, 10])
            x = rng.random()
            if x < 0.6 and e["phase"] in ("vols", "choix", "pause"):
                p = rng.choice(list(e["j"].values()))
                absurde = rng.choice([None, -3, 10 ** 9, "x", [], True, {}, 2.5])
                m = {"type": rng.choice(genres), "pari": rng.choice(["top1", "top2", "top4", "camp", absurde]),
                     "montant": rng.choice([1, 5, 7, 25, 50, absurde]), "cible": rng.choice(NOMS + [absurde]),
                     "objet": rng.choice(p["objets"] + ["double", absurde]), "cran": rng.choice([0, 1, "sans", absurde]),
                     "niveau": rng.choice(gs.NIVEAUX + [absurde]), "jeux": rng.choice([absurde, e["programme"][e["numero"]:]]),
                     "nb_jeux": absurde, "jeu": rng.choice([absurde] + (e["choix"] or {"jeux": []})["jeux"]), "oui": rng.choice([True, False])}
                gs.action(e, p["nom"], m, t, rng)
            elif x < 0.63:
                ici ^= {rng.choice(NOMS)}
                gs.recevoir_presents(e, [(n, False) for n in NOMS if n in ici], t, rng)
            elif x < 0.632:
                e = json.loads(json.dumps(e))
                gs.reprise(e, t)
                gs.recevoir_presents(e, [(n, False) for n in NOMS if n in ici], t, rng)
            elif e["phase"] == "jeu" and rng.random() < 0.2:
                qui = [p["nom"] for p in e["j"].values() if p["present"]]
                gs.jeu_fini(e, resultat({n: rng.randint(1, len(qui)) for n in qui},
                                        **{n: {"gorgees": rng.randint(0, 12), "exploit": rng.choice([None, "ouf"])} for n in qui}), t)
            for ordre in gs.expirer(e, max(t, e["echeance"] if rng.random() < 0.3 and not e["attente"] else t), rng):
                if ordre.get("faire") == "lancer":
                    (gs.jeu_lance if rng.random() < 0.9 else gs.lancement_rate)(e, t)
            if e["attente"] and rng.random() < 0.3:
                gs.action(e, e["hote"], {"type": "gs_attendre", "oui": False}, t, rng)
            verifier_etat(e)
            verifier_secrets(e, t)
        if e["phase"] == "final":
            finies += 1
            f = e["final"]
            assert f["vainqueurs"] and len(f["classement"]) == len(e["j"])
    verifier(finies > nb * 0.8, f"{finies} soirées sur {nb} vont au classement final, sans pièce négative ni mise révélée")


# =============================================================
# LE VRAI SERVEUR, SANS RESEAU
# =============================================================
class FauxWS:
    def __init__(self):
        self.query_params = {}
        self.headers = {}
        self.recus = []

    async def send_text(self, t):
        self.recus.append(json.loads(t))

    async def close(self, code=1000):
        pass

    def dernier(self, genre):
        return next((m for m in reversed(self.recus) if m["type"] == genre), None)


async def attendre(condition, quoi, delai=8):
    fin = time.time() + delai
    while time.time() < fin:
        if condition():
            return True
        await asyncio.sleep(0.02)
    verifier(False, "attendu : " + quoi)
    return False


async def asseoir(code, noms):
    j = {}
    for n in noms:
        salon = salons.setdefault(code, serveur.nouveau_salon())
        async with serveur.verrou(salon):
            j[n] = await serveur.arrivee(code, salon, FauxWS(), n)
    return j


async def dire(code, joueur, genre, **m):
    async with serveur.verrou(salons[code]):
        await serveur.traiter_message(code, joueur, {"type": genre, **m})


def essai_connus():
    """La page dit quels jeux elle sait ouvrir : jamais un autre, ni au programme, ni au choix, ni en remplacement."""
    connus = gs.jeux_connus(["kinito", "bombe", "pacte", "mime", "inconnu", 3])
    verifier(connus == ["kinito", "mime", "bombe", "pacte"], "les jeux annoncés sont gardés, les inconnus écartés")
    verifier(gs.jeux_connus(None) == gs.jeux_connus([]) == list(gs.PREMIERS_JEUX), "rien d'annoncé : les huit premiers")
    vus = set()
    for graine in range(60):
        rng = random.Random(graine)
        e = gs.nouvelle("ABCD", "ABCD", "Al", 0, connus)
        gs.recevoir_presents(e, [(n, False) for n in NOMS[:5]], 0, rng)
        vus |= set(e["programme"])
        for e["numero"] in range(len(e["programme"])):
            vus |= set(gs._jeux_au_choix(e, rng))
        e["numero"] = 0
        gs.recevoir_presents(e, [(n, False) for n in NOMS[:3]], 1, rng)
        e["programme"][0] = "mime"      # il faut etre quatre
        gs._verifier_jeu(e, 1, rng)
        vus |= set(e["programme"])
    verifier(vus == set(connus), f"soixante soirées : seulement des jeux connus de la page ({sorted(vus)})")


async def essai_serveur():
    durees = gs.CONFIG["durees"]
    avant = dict(durees)
    durees.update(lancement=0.1, fin_jeu=0.1, podium=60, vols=0.1, choix=0.1, pause=60, rejouer_min=10 ** 6)     # une seule partie par jeu
    code = "GSOI"
    j = await asseoir(code, NOMS[:4])
    al = j["Al"]
    await dire(code, al, "gs_creer")
    etat = al["ws"].dernier("gs_etat")
    verifier(etat and etat["phase"] == "attente" and etat["moi"]["hote"] and len(etat["joueurs"]) == 4, "création : les quatre assis sont inscrits")
    # Cette page n'a pas dit ce qu'elle sait ouvrir : c'est une ancienne page, elle n'aura que les premiers jeux.
    verifier({x["jeu"] for x in etat["reglages"]["jeux"]} == set(gs.PREMIERS_JEUX), "une ancienne page ne se voit proposer que les huit premiers jeux")
    await dire(code, al, "gs_regler", nb_jeux=4, programme=["kinito", "justepinte", "quidenous", "bombe"])
    verifier(al["ws"].dernier("gs_refus") is not None, "et un jeu qu'elle ne connaît pas est refusé")
    await dire(code, j["Bea"], "gs_lancer")
    verifier(j["Bea"]["ws"].dernier("gs_refus") is not None, "seul l'hôte lance")
    await dire(code, al, "gs_regler", nb_jeux=4, programme=["kinito", "justepinte", "quidenous", "buckshot"])
    await dire(code, al, "gs_lancer")
    couche = serveur.couches[code]["gs"]
    recu = []

    class Objets:
        @staticmethod
        async def jouer(c, index, ident, cible):
            recu.append((index, ident, cible))
            return "Attends ton tour." if len(recu) == 1 else None
    avant_objets = couche_gs.objets, gs.OBJETS_JEUX
    couche_gs.objets, gs.OBJETS_JEUX = Objets, {"kinito_essai": OBJET_ESSAI}
    e = couche.etat
    e["evenements"] = []
    verifier(e["phase"] == "pause", "la soirée commence par une pause")
    await dire(code, al, "gs_miser", pari="top2", montant=15)
    verifier(al["ws"].dernier("gs_etat")["moi"]["mise"]["montant"] == 15 and j["Bea"]["ws"].dernier("gs_etat")["moi"]["mise"] is None,
             "chacun ne reçoit que sa mise")
    await dire(code, al, "demarrer", remplacer=True)
    verifier(salons[code]["etat"] is None and al["ws"].dernier("erreur") is not None, "aucun jeu ne se lance à la main pendant la soirée")
    await dire(code, al, "vote_proposer")
    verifier(salons[code].get("vote") is None, "aucun vote non plus")
    for n in j:
        await dire(code, j[n], "gs_pret")
    await attendre(lambda: e["phase"] == "jeu", "le premier jeu démarre")
    verifier(salons[code]["jeu"] == "kinito" and salons[code]["gs"]["niveau"] == "moyenne", "tout le monde est prêt : le Kinito démarre seul, avec les réglages")
    e["j"]["al"]["objets"] = ["kinito_essai"]
    await dire(code, al, "gs_objet", objet="kinito_essai", cible="Bea")
    verifier(al["ws"].dernier("gs_refus")["message"] == "Attends ton tour." and e["j"]["al"]["objets"], "objet refusé par le jeu : il reste en poche")
    await dire(code, al, "gs_objet", objet="kinito_essai", cible="Bea")
    await dire(code, al, "gs_objet", objet="kinito_essai", cible="Bea")
    verifier(recu == [(0, "kinito_essai", "Bea")] * 2 and e["j"]["al"]["objet"] == "kinito_essai", "accepté : il sert une seule fois, sur la bonne cible")
    couche_gs.objets, gs.OBJETS_JEUX = avant_objets
    await dire(code, al, "retour_salon")
    verifier(salons[code]["etat"] is not None, "« Quitter le jeu » ne ferme pas la partie")

    async def finir(noms):
        async with serveur.verrou(salons[code]):
            await serveur.regie.jeu_fini(code, resultat({n: i + 1 for i, n in enumerate(noms)}, salons[code]["jeu"]))
    await finir(NOMS[:4])
    await attendre(lambda: e["phase"] == "podium" and salons[code]["etat"] is None, "le podium")
    recus = al["ws"].recus
    podium = next(i for i, m in enumerate(recus) if m["type"] == "gs_etat" and m["phase"] == "podium")
    ferme = max(i for i, m in enumerate(recus) if m["type"] == "ton_index")
    verifier(podium < ferme, "le podium arrive avant la fermeture du jeu")

    # Un depart, puis un retour, puis un retardataire.
    async with serveur.verrou(salons[code]):
        await serveur.depart(code, j["Dan"], j["Dan"]["ws"])
    verifier(e["j"]["dan"]["present"] is False, "un départ se voit")
    j.update(await asseoir(code, ["Dan", "Eve"]))
    verifier(e["j"]["dan"]["present"] and e["j"]["dan"]["pieces"] > 0, "il revient avec ses pièces")
    verifier((e["j"]["eve"]["etoiles"], e["j"]["eve"]["pieces"]) == min((p["etoiles"], p["pieces"]) for p in e["j"].values()),
             "une retardataire entre au niveau du dernier")
    verifier(j["Dan"]["ws"].dernier("gs_etat")["phase"] == "podium", "celui qui revient reçoit l'état complet")

    # Redemarrage du serveur au milieu du deuxieme jeu.
    durees["podium"] = 0.1
    e["pauses_choix"] = {}      # la suite attend un jeu precis
    for n in j:
        await dire(code, j[n], "gs_pret")
    await attendre(lambda: e["phase"] == "pause", "la pause suivante")
    await dire(code, al, "gs_miser", pari="top2", montant=10)
    await dire(code, al, "gs_lancer")
    await attendre(lambda: e["phase"] == "jeu", "le deuxième jeu")
    await serveur.sauvegarde.vider()
    stock = serveur.stock
    for t in serveur._minuteurs_couches.values():
        t.cancel()
    serveur.arreter_minuteurs(salons[code])
    serveur.couches.clear()
    salons.clear()
    await serveur.demarrage(stock)
    e = serveur.couches[code]["gs"].etat
    verifier(e["phase"] == "pause" and e["attente"] and e["numero"] == 1 and e["j"]["al"]["mise"]["montant"] == 10,
             "après un redémarrage : retour à la pause du même jeu, mises gardées, sans chrono")
    j = await asseoir(code, NOMS[:4])
    verifier(j["Al"]["ws"].dernier("gs_etat")["attente"], "les téléphones retrouvent la soirée")
    await dire(code, j["Al"], "gs_lancer")
    await attendre(lambda: e["phase"] == "jeu", "le jeu relancé")
    verifier(salons[code]["jeu"] == "justepinte", "l'hôte relance le jeu interrompu")

    # Jusqu au bout.
    while e["phase"] != "final":
        await finir(random.sample(NOMS[:4], 4))
        if not await attendre(lambda: e["phase"] in ("pause", "final"), "la suite"):
            break
        if e["phase"] == "pause":
            await dire(code, j["Al"], "gs_lancer")
            if not await attendre(lambda: e["phase"] == "jeu", "le jeu suivant"):
                break
    f = j["Bea"]["ws"].dernier("gs_etat")["final"]
    verifier(e["phase"] == "final" and f and f["vainqueurs"], "la soirée va à son vainqueur")
    await dire(code, j["Al"], "demarrer")
    verifier(salons[code]["jeu"] == "kinito", "la soirée finie, la table est de nouveau libre")
    await dire(code, j["Al"], "gs_fermer")
    verifier("gs" not in serveur.couches.get(code, {}), "fermée, elle disparaît")
    durees.clear()
    durees.update(avant)


async def essai_bots():
    """Tous les vrais jeux, par soirees de huit, joues par des bots, arretes par le temps et classes pour de vrai."""
    durees, graine = gs.CONFIG["durees"], random.getstate()
    avant, tick = dict(durees), serveur.BOT_TICK
    durees.update(jeu=2, arret_max=2, fin_jeu=0.1, podium=0.3, vols=0.1, choix=0.1, pause=0.3, lancement=0.1)
    serveur.BOT_TICK = 0.1
    jeux = list(gs.CONFIG["jeux"])
    # La derniere soiree reprend des jeux deja vus, pour faire huit.
    soirees = [(jeux[i:i + 8] + jeux)[:8] for i in range(0, len(jeux), 8)]
    vus = {}
    await asyncio.gather(*(_soiree_bots(f"GSB{chr(65 + i)}", programme, vus) for i, programme in enumerate(soirees)))
    for jeu in jeux:
        lignes = vus.get(jeu, {}).get("lignes", [])
        verifier(len(lignes) == 6 and all(x["place"] and x["gain"] for x in lignes), f"{jeu} : les six joueurs sont classés et payés")
    durees.clear()
    durees.update(avant)
    serveur.BOT_TICK = tick
    random.setstate(graine)


async def _soiree_bots(code, programme, vus):
    chef = (await asseoir(code, ["Admin01"]))["Admin01"]
    async with serveur.verrou(salons[code]):
        for _ in range(5):
            await serveur.ajouter_bot(code)
    await dire(code, chef, "gs_creer", jeux=list(gs.CONFIG["jeux"]))
    await dire(code, chef, "gs_regler", nb_jeux=8, niveau="hardcore", programme=programme)
    await dire(code, chef, "gs_lancer")
    e = serveur.couches[code]["gs"].etat
    e["pauses_choix"] = {}      # le programme se joue tel quel
    fin = time.time() + 120
    while e["phase"] not in ("final", "fermee") and time.time() < fin:
        await asyncio.sleep(0.05)
        if e["phase"] == "podium":
            vus[e["podium"]["jeu"]] = e["podium"]
    verifier(e["phase"] == "final", f"huit vrais jeux d'affilée, jusqu'au vainqueur (phase : {e['phase']})")


async def principal():
    await serveur.demarrage()
    await essai_serveur()
    await essai_bots()


if __name__ == "__main__":
    essai_chiffres()
    essai_hardcore()
    essai_podium()
    essai_vols()
    essai_fin()
    essai_bonus()
    essai_objets_jeux()
    essai_choix()
    essai_connus()
    essai_hasard(int(sys.argv[1]) if len(sys.argv) > 1 else 300)
    asyncio.run(principal())
    print("Tout est bon." if not echecs else f"{echecs} échec(s).")
    sys.exit(1 if echecs else 0)
