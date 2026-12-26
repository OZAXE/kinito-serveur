"""
Fin et classement des huit jeux de la Grande Soiree (jeux/classement.py), sans
reseau ni navigateur.

1. Regles dirigees, jeu par jeu : egalites, absents, retardataires, equipes.
2. Parties entieres au hasard, jouees par les cerveaux des bots : on demande
   l arret a un moment quelconque, des joueurs partent, reviennent ou arrivent.
   Chaque partie doit s arreter toute seule et rendre UN classement coherent.
3. Sans ouvrir(), une partie ne garde aucune trace du suivi.

Usage : python tests/classement_essai.py [parties par jeu]
"""
import asyncio
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import serveur
import baratin
import bots
import encheres
import eclair
import bourse
import poste
import casse
import blackout
import patrons
import comptoirs
import faussaire
import curseur
import coupdefeu
import justepinte
import menteur
import mime
import bombe
import petitbac
import pacte
import quidenous
import scrutin
import suivi
import undercover
from jeux import beerbattle, buckshot, classement, kinito

menteur.MT_DELAI_REVELATION = 0.05
menteur.MT_DELAI_PAR_TIR = 0.02
menteur.MT_DELAI_ABSENT = 0.05
undercover.UC_DELAI_REVELATION = 0.05
undercover.UC_DELAI_ABSENT = undercover.UC_DELAI_PAROLE_ABSENT = 0.05
scrutin.DELAI_CLOTURE = scrutin.DELAI_ABSENT = 0.05
mime._D.update(equipes=0.05, absent=0.05, pret=0.5, tour=0.3, manche=0.1)
justepinte._D.update(revelation=0.1, absent=0.05)
quidenous._D.update(revelation=0.1, absent=0.05)
baratin._D.update(revelation=0.1, revelation_par_reponse=0, absent=0.05)
bombe._D.update(depart=0.05, explosion=0.05, absent=0.05)
bombe._M.update(min=0.2, mode=0.4, max=0.8, grace=[0.02, 0.05], rab=0.1, reprise=[0.1, 0.3])
encheres._D.update({c: 0.1 for c in encheres._D})
petitbac._D.update(lettre=0.05, ecriture=0.4, bac=0.1, reseau=0.05, controle=0.1, controle_joueur=0, vote=0.1, resultat=0.1, absent=0.05,
                   retour=0.1, arrivee=0.2, apres_distribution=0.1)
pacte._D.update(scelle=0.05, suspense=0.05, decouverte=0.05, bilan=0.1, absent=0.05)
poste._D.update({c: 0.05 for c in poste._D})
casse._D.update({c: 0.05 for c in casse._D}, salle=0.4, premier=0.1, fouille=0.2, partage=0.2, scelle=0.02)
eclair._D.update(presentation=0.1, resultats=0.05, manche=0.05, absent=0.02, consignes=0.02)
bourse._D.update(marche=0.6, premier=0.2, scelle=0.02, cloture=0.05, bilan=0.1, absent=0.05)
blackout._D.update(marche=0.6, premier=0.2, scelle=0.02, cloture=0.05, bilan=0.1, absent=0.05)
patrons._D.update(journee=0.6, premier=0.2, scelle=0.02, soiree=0.05, bilan=0.1, absent=0.05)
comptoirs._D.update(compo=0.3, compo_suite=0.3, scelle=0.02, tour=0.3, tour_fin=0.3, reponse=0.1, pas=0.01, film=0.05, verdict=0.05, bilan=0.1, bilan_absent=0.05)
faussaire._D.update(annonce=0.2, trait=0.2, trait_absent=0.03, vote=0.3, devine=0.2, revelation=0.1, absent=0.05, retour=0.1, apres_distribution=0.1)
curseur._D.update(equipes=0.05, indice=0.3, reglage=0.3, contre=0.2, cloture=0.02, revelation=0.1, absent=0.05, retour=0.1)
coupdefeu._D.update(briefing=0.2, premier=0.2, service=0.8, tournee=0.2, bilan=0.1, scelle=0.02, absent=0.05)

ECHECS = []
RESULTATS = {}      # code -> [resultats recus]

DEMARRAGES = {
    "kinito": ({"type": "demarrer"}, 2, 9),
    "buckshot": ({"type": "bt_demarrer"}, 2, 8),
    "beerbattle": ({"type": "bb_demarrer"}, 3, 8),
    "menteur": ({"type": "mt_demarrer"}, 2, 8),
    "justepinte": ({"type": "jp_demarrer", "manches": 15}, 2, 12),
    "quidenous": ({"type": "qn_demarrer", "manches": 15}, 3, 12),
    "undercover": ({"type": "uc_demarrer"}, 3, 12),
    "mime": ({"type": "mm_demarrer", "mots": 30}, 4, 12),
    "baratin": ({"type": "ba_demarrer", "manches": 15}, 3, 12),
    "bombe": ({"type": "bo_demarrer", "bombes": 10}, 3, 12),
    "encheres": ({"type": "en_demarrer", "lots": 15}, 3, 12),
    "petitbac": ({"type": "pb_demarrer", "manches": 10}, 3, 12),
    "pacte": ({"type": "pa_demarrer", "manches": 14}, 3, 12),
    "eclair": ({"type": "ec_demarrer"}, 2, 8),
    "bourse": ({"type": "br_demarrer", "seances": 20}, 3, 12),
    "poste": ({"type": "po_demarrer"}, 4, 10),
    "casse": ({"type": "ca_demarrer"}, 3, 12),
    "blackout": ({"type": "bl_demarrer", "annees": 7}, 3, 12),
    "patrons": ({"type": "lp_demarrer", "semaines": 3}, 3, 12),
    "comptoirs": ({"type": "gc_demarrer", "duels": 2}, 2, 12),
    "faussaire": ({"type": "fa_demarrer", "manches": 10}, 4, 12),
    "curseur": ({"type": "cu_demarrer", "manches": 10}, 4, 12),
    "coupdefeu": ({"type": "cf_demarrer"}, 2, 12),
}


def verifier(condition, texte):
    print(("  ok  " if condition else "  ECHEC  ") + texte)
    if not condition:
        ECHECS.append(texte)


async def recevoir(code, resultat):
    assert serveur.verrou(serveur.salons[code]).locked(), "le resultat part sous le verrou"
    json.dumps(resultat)
    RESULTATS.setdefault(code, []).append(resultat)


classement.brancher_fin(recevoir)


class FauxWS:
    def __init__(self):
        self.query_params = {}
        self.recus = []

    async def send_text(self, t):
        self.recus.append(json.loads(t))

    async def close(self, code=1000):
        pass


async def arriver(code, nom):
    salon = serveur.salons.setdefault(code, serveur.nouveau_salon())
    async with serveur.verrou(salon):
        return await serveur.arrivee(code, salon, FauxWS(), nom)


async def lancer(code, jeu, nb, suivie=True):
    for i in range(nb):
        await arriver(code, "J" + str(i))
    salon = serveur.salons[code]
    async with serveur.verrou(salon):
        await serveur.lancer_jeu(code, jeu, DEMARRAGES[jeu][0])
        if suivie:
            assert classement.ouvrir(code)
    return salon


async def agir(code, i, message):
    salon = serveur.salons[code]
    async with serveur.verrou(salon):
        await serveur.traiter_message(code, salon["joueurs"][i], message)


async def partir(code, i):
    salon = serveur.salons[code]
    j = salon["joueurs"][i]
    async with serveur.verrou(salon):
        await serveur.depart(code, j, j["ws"])


async def arreter(code, force=False):
    async with serveur.verrou(serveur.salons[code]):
        await (classement.forcer if force else classement.arreter)(code)


def places(resultat):
    return {x["nom"]: x["place"] for x in resultat["classement"]}


def ranger(code):
    salon = serveur.salons.pop(code, None)
    if salon:
        serveur.arreter_minuteurs(salon)


# =============================================================
# 1. REGLES DIRIGEES
# =============================================================
async def kinito_manche(code, perdant_ment=True):
    """Une manche au plus court : le lanceur annonce, le suivant crie « Menteur ! ». Rend (lanceur, suivant)."""
    etat = serveur.salons[code]["etat"]
    a = etat["joueur_courant"]
    b = kinito.joueur_suivant(etat, a)
    etat.update(phase="reaction", score_reel=32, score_annonce=66 if perdant_ment else 32, reacteur=b)
    await agir(code, b, {"type": "reaction", "choix": "menteur"})
    return a, b


async def essai_kinito():
    print("Kinito")
    salon = await lancer("KIN1", "kinito", 4)
    etat = salon["etat"]
    a, b = await kinito_manche("KIN1")              # J0 perd, J1 gagne le duel
    await agir("KIN1", 0, {"type": "nouvelle_manche"})
    verifier(etat["phase"] == "lancer", "avant l arret, une nouvelle manche se lance")
    await arreter("KIN1")
    verifier("KIN1" not in RESULTATS, "l arret attend la fin de la manche")
    await kinito_manche("KIN1", perdant_ment=False)         # J1 disait vrai : J2 perd, J1 gagne encore
    verifier(len(RESULTATS.get("KIN1", [])) == 1, "fin de la manche : le classement part")
    verifier(places(RESULTATS["KIN1"][0]) == {"J1": 1, "J3": 2, "J0": 3, "J2": 3},
             "le moins de manches perdues, les duels departagent, vraie egalite = meme place")
    await agir("KIN1", 0, {"type": "nouvelle_manche"})
    verifier(etat["phase"] == "resultat", "apres l arret, plus de nouvelle manche")
    await arreter("KIN1")
    verifier(len(RESULTATS["KIN1"]) == 1, "un second arret est sans effet")

    salon = await lancer("KIN2", "kinito", 4)
    for _ in range(4):
        await kinito_manche("KIN2")
        await agir("KIN2", 0, {"type": "nouvelle_manche"})
    await arriver("KIN2", "Tard")
    verifier(suivi.perdu(salon["etat"], 4) == 1, "un retardataire part avec la moyenne de la table, pas avec zero")
    await partir("KIN2", 3)
    for _ in range(6):
        await kinito_manche("KIN2")
        await agir("KIN2", 0, {"type": "nouvelle_manche"})
    await kinito_manche("KIN2")
    await arreter("KIN2")
    r = RESULTATS["KIN2"][0]
    dernier = r["classement"][-1]
    verifier(dernier["nom"] == "J3" and dernier["statut"] == "parti", "parti plus de la moitie du jeu : derriere tous les autres")
    await partir("KIN1", 0)

    await lancer("KIN3", "kinito", 2)
    await kinito_manche("KIN3")
    await agir("KIN3", 0, {"type": "nouvelle_manche"})
    await arreter("KIN3")
    await partir("KIN3", 1)
    verifier(len(RESULTATS.get("KIN3", [])) == 1, "plus assez de joueurs pendant la derniere manche : on classe")


async def essai_buckshot():
    print("Buckshot")
    salon = await lancer("BUC1", "buckshot", 3)
    etat = salon["etat"]

    async def manche(tirs):
        etat.update(phase="objets", pile=["reel"] * len(tirs), courant=tirs[0][0], menottes=[False] * etat["nb_joueurs"])
        for tireur, cible in tirs:
            etat["courant"] = tireur
            await agir("BUC1", tireur, {"type": "bt_tirer", "cible": cible})

    await manche([(0, 1), (0, 1)])
    await arriver("BUC1", "Tard")
    verifier(etat["nb_joueurs"] == 4 and round(suivi.perdu(etat, 3), 3) == 0.667,
             "un retardataire a un verre vide mais compte la moyenne")
    await manche([(1, 0), (2, 2)])
    verifier(etat["phase"] == "composition", "la partie continue tant que le temps court")
    await arreter("BUC1")
    verifier(etat["phase"] == "fin" and places(RESULTATS["BUC1"][0]) == {"Tard": 1, "J0": 2, "J2": 3, "J1": 4},
             "entre deux manches : arret immediat ; a egalite, celui qui a servi les autres passe devant")
    await lancer("BUC2", "buckshot", 2)
    await arreter("BUC2")
    verifier("BUC2" not in RESULTATS, "arret avant la premiere manche : on la joue quand meme")
    await arreter("BUC2", force=True)
    verifier(places(RESULTATS["BUC2"][0]) == {"J0": 1, "J1": 1}, "arret force sans rien avoir joue : ex aequo")


async def essai_beerbattle():
    print("BeerBattle")
    salon = await lancer("BEE1", "beerbattle", 4)
    etat = salon["etat"]
    for i in range(4):
        await agir("BEE1", i, {"type": "bb_placer", "ligne": i, "colonne": 0})

    async def tour(frapper=None):
        i = etat["joueur_courant"]
        if frapper is None:
            await agir("BEE1", i, {"type": "bb_ne_rien_faire"})
        else:
            await agir("BEE1", i, {"type": "bb_attaquer", "cible": frapper, "type_attaque": "cc_mains_nues"})
        await agir("BEE1", i, {"type": "bb_ramasser", "decision": "rien"})

    etat["verres"] = [3, 19, 3, 0]
    await tour(frapper=1)               # J0 sort J1
    await arreter("BEE1")
    verifier("BEE1" not in RESULTATS, "l arret attend la fin du tour de table")
    await tour()                        # J2
    await tour()                        # J3 : fin du tour de table
    r = RESULTATS["BEE1"][0]
    verifier(places(r) == {"J3": 1, "J0": 2, "J2": 3, "J1": 4},
             "le verre le moins rempli gagne, les gorgees servies departagent, l elimine est dernier")
    verifier(etat["phase"] == "fini" and etat["gagnant_nom"] == "J3" and beerbattle.bb_etat_public(salon)["temps_ecoule"],
             "la page sait que le temps est ecoule")


async def essai_menteur():
    print("Cal 12")
    salon = await lancer("CAL1", "menteur", 5)
    etat = salon["etat"]

    async def manche(poseur, crieur, meurt):
        etat.update(phase="jeu", courant=crieur, pose={"joueur": poseur, "cartes": ["X_faux"]})
        etat["tirs"][poseur] = 0
        etat["balles"][poseur] = 0 if meurt else 5
        await agir("CAL1", crieur, {"type": "mt_menteur"})

    await manche(4, 0, True)
    await arriver("CAL1", "Tard")
    etat["echeance"] = 0
    serveur.JEUX["menteur"].programmer("CAL1")
    await asyncio.sleep(0.15)
    verifier(etat["nb_joueurs"] == 5, "apres une elimination, un retardataire regarde")
    await manche(3, 1, True)
    await arreter("CAL1")           # pendant la revelation : tout de suite
    r = RESULTATS["CAL1"][0]
    verifier(places(r) == {"J0": 1, "J1": 1, "J2": 3, "J3": 4, "J4": 5, "Tard": None},
             "en vie, moins de tirs, duels, puis l ordre de sortie ; le spectateur n a pas de place")
    verifier(etat["gagnant"] is None and etat["phase"] == "fin", "deux ex aequo : pas de gagnant unique")

    etat = menteur.mt_initialiser(["A", "B", "C"], 0)
    etat["suivi"] = suivi.creer(3)
    suivi.sortir(etat, [0, 2])
    verifier(menteur.mt_cle(etat, 0) == menteur.mt_cle(etat, 2), "tombes ensemble (Diable, Chaos) : ex aequo")


async def essai_parole():
    print("Le Juste Pinte, Qui de nous")
    salon = await lancer("JUS1", "justepinte", 3)
    etat = salon["etat"]
    bonne = etat["tirage"][0][2]
    await arreter("JUS1")
    verifier("JUS1" not in RESULTATS and etat["nb_manches"] == 1, "la question en cours devient la derniere")
    for i, v in enumerate((bonne, bonne, bonne * 3 + 50)):
        await agir("JUS1", i, {"type": "jp_repondre", "valeur": v})
    for i in range(3):
        await agir("JUS1", i, {"type": "jp_suivant"})
    verifier(places(RESULTATS["JUS1"][0]) == {"J0": 1, "J1": 1, "J2": 3}, "memes points : meme place, puis 3e")

    salon = await lancer("QUI1", "quidenous", 5)
    etat = salon["etat"]

    async def carte(cibles, paris):
        for i in range(5):
            await agir("QUI1", i, {"type": "qn_voter", "cible": cibles[i], "pari": paris[i]})

    await carte([1, 0, 1, 1, 1], [1, 0, 0, 0, 0])       # J1 designe : J0 seul a le deviner
    for i in range(5):
        await agir("QUI1", i, {"type": "qn_suivant"})
    await arreter("QUI1")
    await carte([1, 2, 1, 1, 1], [0, 1, 1, 0, 0])       # J1 et J2 devinent a deux
    for i in range(5):
        await agir("QUI1", i, {"type": "qn_suivant"})
    r = RESULTATS["QUI1"][0]
    verifier(places(r) == {"J0": 1, "J1": 2, "J2": 2, "J3": 4, "J4": 4}, "a egalite de points, le pari le plus rare passe devant")
    verifier(r["classement"][0]["exploit"] == "Seul à avoir deviné", "exploit : seul a avoir devine")


async def essai_undercover():
    print("Undercover")

    def fin(roles, morts):
        etat = undercover.uc_initialiser(["J" + str(i) for i in range(len(roles))], 0)
        etat.update(roles=roles, vivants=[i not in morts for i in range(len(roles))], suivi=suivi.creer(len(roles)))
        etat["phase"] = "revelation"
        undercover.uc_arreter(etat)
        return etat["resultat"]["vainqueur"]

    c, u = "civil", "undercover"
    verifier(fin([c, c, c, c, c, u, u, u], {5}) == "civils", "un infiltre sur trois sorti, aucun Civil : les Civils gagnent")
    verifier(fin([c, c, c, c, c, u, u, u], {0, 1, 5}) == "infiltres", "deux Civils sur cinq contre un infiltre sur trois : les infiltres")
    verifier(fin([c, c, c, c, u, u], {0, 1, 4}) == "infiltres", "egalite des parts : les infiltres")

    salon = await lancer("UND1", "undercover", 4)
    etat = salon["etat"]
    etat["roles"] = [c, c, c, u]
    etat.update(phase="vote", tour=1, echeance=time.time() + 100)
    scrutin.ouvrir(etat, time.time(), 100)
    await arreter("UND1")
    verifier("dernier tour" in etat["message"], "la table est prevenue : dernier tour")
    for i, v in enumerate((1, 0, 0, 0)):
        await agir("UND1", i, {"type": "uc_voter", "cible": v})
    await asyncio.sleep(0.3)
    r = RESULTATS["UND1"][0]
    verifier(r["en_equipes"] and places(r) == {"J3": 1, "J0": 2, "J1": 2, "J2": 2}, "tout le camp gagnant devant, a egalite")


async def essai_mime():
    print("Le Mime du comptoir")
    noms = ["J" + str(i) for i in range(5)]
    etat = mime.mm_initialiser(noms, 0)
    etat["suivi"] = suivi.creer(5)
    etat.update(equipes=[0, 1, 0, 1, 0], equipe=0)
    mime._commencer_manche(etat, 0, 0)

    def jouer(trouves, t):
        i = etat["joueur"]
        mime.mm_action(etat, i, {"type": "mm_commencer"}, t)
        for _ in range(trouves):
            mime.mm_action(etat, i, {"type": "mm_trouve", "numero": etat["numero"]}, t)
        mime.mm_expirer(etat, etat["echeance"] + 1)

    jouer(2, 0)
    etat["suivi"]["arret"] = True
    mime.mm_arreter(etat)
    verifier(etat["phase"] == "pret" and etat["equipe"] == 1, "les Brunes ont droit au meme nombre de tours")
    jouer(3, 100)
    verifier(etat["phase"] == "fin" and etat["final"]["gagnante"] == 1, "puis la partie s arrete, sans finir la pile")
    r = classement.classer({"jeu": "mime", "etat": etat, "joueurs": [{"index": i, "nom": n} for i, n in enumerate(noms)]})
    verifier(places(r) == {"J1": 1, "J3": 1, "J0": 3, "J2": 3, "J4": 3}, "toute l equipe gagnante est premiere")


async def essai_curseur():
    print("Le Curseur")
    noms = ["J" + str(i) for i in range(5)]
    etat = curseur.cu_initialiser(noms, 0, manches=10)
    etat["suivi"] = suivi.creer(5)
    etat.update(equipes=[0, 1, 0, 1, 0], equipe=0, premiere=0)
    curseur._preparer_tour(etat, 0)

    def tour(ecart, t):
        i = etat["joueur"]
        curseur.cu_action(etat, i, {"type": "cu_choisir", "carte": 0}, t)
        etat.update(cible=40, aiguille=40 + ecart)
        for _ in range(3):
            curseur.cu_expirer(etat, etat["echeance"] + 1)
        assert etat["phase"] == "revelation"
        curseur.cu_expirer(etat, etat["echeance"] + 1)

    tour(10, 0)
    etat["suivi"]["arret"] = True
    curseur.cu_arreter(etat)
    verifier(etat["phase"] == "indice" and etat["equipe"] == 1, "le Houblon a droit au meme nombre de tours")
    tour(0, 100)
    verifier(etat["phase"] == "fin" and etat["final"]["gagnante"] == 1, "puis la partie s arrete")
    r = classement.classer({"jeu": "curseur", "etat": etat, "joueurs": [{"index": i, "nom": n} for i, n in enumerate(noms)]})
    verifier(places(r) == {"J1": 1, "J3": 1, "J0": 3, "J2": 3, "J4": 3}, "toute l equipe gagnante est premiere")


def essai_cumul():
    print("Plusieurs parties dans un creneau")

    def res(**p):
        return {"jeu": "menteur", "en_equipes": False, "classement": [
            {"index": 0, "nom": n, "place": x, "equipe": None, "statut": "joue" if x else "spectateur",
             "detail": "", "gorgees": 2, "exploit": None} for n, x in p.items()]}
    r = classement.cumuler([res(A=1, B=2, C=3), res(A=3, B=2, C=1, D=None), res(A=2, B=1, C=3, D=4)])
    verifier(places(r) == {"B": 1, "A": 2, "C": 3, "D": 4}, "places additionnees, une partie manquee compte comme derniere")
    verifier(r["classement"][0]["gorgees"] == 6, "gorgees additionnees")


# =============================================================
# 2. PARTIES AU HASARD
# =============================================================
def controler(jeu, salon, r):
    """Le classement tient debout, quoi qu il se soit passe."""
    lignes = r["classement"]
    assis = [x for x in lignes if x["statut"] != "spectateur"]
    assert r["jeu"] == jeu and len(assis) == salon["etat"]["nb_joueurs"], (len(assis), salon["etat"]["nb_joueurs"])
    assert len({x["index"] for x in lignes}) == len(lignes)
    p = [x["place"] for x in assis]
    assert p[0] == 1 and p == sorted(p) and all(q == p.index(q) + 1 for q in p), p
    assert all(x["place"] is None for x in lignes if x["statut"] == "spectateur")
    statuts = [x["statut"] for x in assis]
    assert statuts == sorted(statuts), "les partis sont derriere"      # joue < parti
    assert all(x["detail"] and "—" not in x["detail"] and x["gorgees"] >= 0 for x in lignes)


async def partie(code, jeu, graine):
    rng = random.Random(graine)
    _, mini, maxi = DEMARRAGES[jeu]
    salon = await lancer(code, jeu, rng.randint(mini, maxi))
    memoires = {}
    debut = time.time()
    arret = debut + rng.choice((0, 0.5, 1.5, 3, 1000))
    demande = None
    tardifs = 0
    while code not in RESULTATS:
        await asyncio.sleep(0.005)
        maintenant = time.time()
        if maintenant > arret and demande is None:
            await arreter(code)
            demande = maintenant
        if maintenant - debut > 60:
            raise AssertionError(f"{jeu} graine {graine} : figee, phase {salon['etat']['phase']}, arret {demande}")
        # Un depart, un retour ou une arrivee de temps en temps.
        h = rng.random()
        presents = [k for k, j in enumerate(salon["joueurs"]) if not j.get("parti")]
        if h < 0.004 and len(presents) > mini:
            await partir(code, rng.choice(presents))
        elif h < 0.012:
            absents = [j["nom"] for j in salon["joueurs"] if j.get("parti")]
            if absents:
                await arriver(code, rng.choice(absents))
        elif h < 0.014 and tardifs < 2:
            tardifs += 1
            await arriver(code, "Tard" + str(tardifs))
        for j in list(salon["joueurs"]):
            if j.get("parti") or code in RESULTATS or j["index"] >= salon["etat"]["nb_joueurs"]:
                continue
            action = bots.CERVEAUX[jeu](salon["etat"], j["index"], memoires.setdefault(j["nom"], {"vus": []}))
            if action is None and jeu == "kinito" and salon["etat"]["phase"] == "resultat":
                action = {"type": "nouvelle_manche"}
            if action:
                async with serveur.verrou(salon):
                    await serveur.traiter_message(
                        code, j, {k: v for k, v in action.items() if not k.startswith("_")})
        if jeu == "kinito" and arret > debut + 100:
            arret = maintenant + 1              # sans fin naturelle
    await asyncio.sleep(0.1)
    assert len(RESULTATS[code]) == 1, f"{jeu} : {len(RESULTATS[code])} resultats"
    controler(jeu, salon, RESULTATS[code][0])
    ranger(code)
    return demande is not None


async def essai_hasard(nb):
    print(f"Parties au hasard, {nb} par jeu")
    for jeu in DEMARRAGES:
        issues = await asyncio.gather(*(partie(f"H{jeu[:3]}{g}".upper(), jeu, g) for g in range(nb)), return_exceptions=True)
        rates = [repr(x) for x in issues if isinstance(x, BaseException)]
        verifier(not rates, f"{jeu} : {sum(1 for x in issues if x is True)} arretees par le temps, "
                 f"{sum(1 for x in issues if x is False)} finies seules" + (f" ; {rates[:3]}" if rates else ""))


async def essai_force():
    print("Arret force, en pleine manche")
    for jeu, (_, mini, _m) in DEMARRAGES.items():
        code = "F" + jeu[:3].upper()
        salon = await lancer(code, jeu, max(4, mini))
        await arreter(code)
        await arreter(code, force=True)
        ok = len(RESULTATS.get(code, [])) == 1
        if ok:
            controler(jeu, salon, RESULTATS[code][0])
        verifier(ok, f"{jeu} : s arrete aussitot")
        ranger(code)


async def essai_encheres():
    print("Les Encheres")
    salon = await lancer("ENC1", "encheres", 4)
    etat = salon["etat"]
    etat.update(points=[4, 4, -1, 4], reussis=[1, 2, 0, 1], rates=[0, 1, 1, 0], defi_max=[0, 12, 0, 0])
    etat["echeance"] = time.time() + 100
    await arreter("ENC1")
    verifier("ENC1" not in RESULTATS and etat["nb_lots"] == 1, "le lot en cours devient le dernier")
    etat.update(phase="resultat", suivants=[False] * 4)
    for i in range(4):
        await agir("ENC1", i, {"type": "en_suivant"})
    r = RESULTATS["ENC1"][0]
    verifier(places(r) == {"J1": 1, "J0": 2, "J3": 2, "J2": 4}, "a egalite de points, le plus d encheres reussies devant")
    verifier(r["classement"][0]["exploit"] == "Mis au défi, 12 réponses en 30 secondes", "exploit : un gros defi tenu")
    verifier(r["classement"][3]["detail"] == "-1 point, 0 enchère réussie", "un score negatif se lit bien")


async def essai_poste():
    print("Le Poste-frontiere")
    salon = await lancer("POS1", "poste", 7)
    etat = salon["etat"]
    etat.update(points=[4, 4, -1, 4, 0, 0, 0], passages=[1, 2, 0, 1, 0, 0, 0], parfaits=[0, 0, 0, 1, 0, 0, 0], phase="bilan",
                suivants=[False] * 7, echeance=time.time() + 100)
    await arreter("POS1")
    verifier("POS1" not in RESULTATS and len(etat["ordre"]) == 1, "le service en cours devient le dernier")
    for i in range(7):
        await agir("POS1", i, {"type": "po_suivant", "service": 1})
    lignes = {x["nom"]: x for x in RESULTATS["POS1"][0]["classement"]}
    verifier([lignes[f"J{i}"]["place"] for i in range(4)] == [2, 1, 7, 2], "a egalite de points, le plus de coups reussis devant")
    verifier(lignes["J1"]["exploit"] == "Passé 2 fois en contrebande" and "sans une erreur" in lignes["J3"]["exploit"]
             and lignes["J0"]["exploit"] is None, "exploits : passer deux fois, ou un service sans erreur")
    verifier(lignes["J2"]["detail"] == "-1 point" and lignes["J1"]["comptes"] == {"poste": 2}, "detail et critere bonus")


async def essai_casse():
    print("Le Casse")
    salon = await lancer("CAS1", "casse", 5)
    etat = salon["etat"]
    etat.update(points=[20, 20, 1, 0, 0], travail=[3, 5, 0, 1, 1], discrets=[2, 0, 0, 0, 0], meilleur=[16, 9, 0, 0, 0],
                reussis=[0, 3, 0, 0, 0], phase="bilan", suivants=[False] * 5, echeance=time.time() + 100)
    await arreter("CAS1")
    verifier("CAS1" not in RESULTATS and etat["nb_coups"] == 1, "le coup en cours devient le dernier")
    for i in range(5):
        await agir("CAS1", i, {"type": "ca_suivant"})
    lignes = {x["nom"]: x for x in RESULTATS["CAS1"][0]["classement"]}
    verifier([lignes[f"J{i}"]["place"] for i in range(3)] == [2, 1, 3], "a egalite de briques, celui qui a le plus bosse devant")
    verifier("16 briques en un seul coup" in lignes["J0"]["exploit"] and "3 objectifs" in lignes["J1"]["exploit"]
             and lignes["J2"]["exploit"] is None, "exploits : un tres gros coup, ou trois objectifs")
    verifier(lignes["J2"]["detail"] == "1 brique" and lignes["J0"]["comptes"] == {"casse": 2}, "detail et critere bonus")


async def essai_coupdefeu():
    print("Le Coup de feu")
    salon = await lancer("COU1", "coupdefeu", 4)
    etat = salon["etat"]
    etat.update(points=[70, 80, 70, 3], casses=[0, 2, 1, 0], servies=[9, 4, 0, 0], service=1, phase="service", echeance=time.time() + 100)
    await arreter("COU1")
    verifier("COU1" not in RESULTATS and etat["nb_services"] == 2, "le service en cours devient le dernier")
    await arreter("COU1", force=True)
    lignes = {x["nom"]: x for x in RESULTATS["COU1"][0]["classement"]}
    verifier([lignes[f"J{i}"]["place"] for i in range(4)] == [2, 1, 3, 4], "au service rendu ; a egalite, le moins d erreurs devant")
    verifier("sans une seule erreur" in lignes["J0"]["exploit"] and lignes["J1"]["exploit"] is None and lignes["J3"]["exploit"] is None,
             "exploit : beaucoup de points, aucune erreur")
    verifier(lignes["J3"]["detail"] == "3 points, le bar a tenu" and lignes["J0"]["comptes"] == {"coupdefeu": 9}, "detail et critere bonus")


async def essai_sans_suivi():
    print("Hors Grande Soiree")
    for jeu in DEMARRAGES:
        code = "S" + jeu[:3].upper()
        salon = await lancer(code, jeu, 4, suivie=False)
        await arreter(code)
        await arreter(code, force=True)
        verifier("suivi" not in salon["etat"] and code not in RESULTATS, f"{jeu} : aucun suivi, aucun arret")
        ranger(code)


async def principal():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 12
    for essai in (essai_kinito, essai_buckshot, essai_beerbattle, essai_menteur, essai_parole, essai_undercover, essai_mime, essai_encheres, essai_poste, essai_casse, essai_curseur, essai_coupdefeu):
        await essai()
    essai_cumul()
    await essai_force()
    await essai_sans_suivi()
    await essai_hasard(nb)
    print(f"\n{len(ECHECS)} echec(s)" if ECHECS else "\nTout est bon.")
    sys.exit(1 if ECHECS else 0)


asyncio.run(principal())
