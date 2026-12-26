"""
Essai du Curseur, hors ligne : la banque de paires, les regles sur des cas
faits a la main, puis des centaines de parties au hasard (messages absurdes,
absents, retardataires, delais depasses), de 4 a 20 joueurs. A CHAQUE etape, ni
la position de la zone ni les paires proposees ne sortent vers un autre que le
Brasseur. Enfin les vraies connexions et l objet « Le manometre ».
Usage : python tests/curseur_essai.py [nombre de parties]
"""
import asyncio
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import curseur as C
from curseur_paires import CU_LONGUEUR_MAX, CU_PAIRES


def refus(ev, i):
    return len(ev) == 1 and ev[0]["a"] == i and ev[0]["msg"]["type"] == "erreur"


# =============================================================
# CAS A LA MAIN
# =============================================================
def essai_paires():
    assert len(CU_PAIRES) >= 120 and len(set(CU_PAIRES)) == len(CU_PAIRES)
    for g, d in CU_PAIRES:
        assert g and d and g != d and max(len(g), len(d)) <= CU_LONGUEUR_MAX, (g, d)
        assert "—" not in g + d and "|" not in g + d, (g, d)


def table(n=5, equipes=None, cible=40, **options):
    e = C.cu_initialiser([f"J{i}" for i in range(n)], 0, **options)
    e.update(equipes=equipes or [i % 2 for i in range(n)], premiere=0)
    C._preparer_tour(e, 0)
    e["cible"] = cible
    return e


def agir(e, i, genre, t=1, **m):
    return C.cu_action(e, i, {"type": "cu_" + genre, **m}, t)


def bouger(e, i, pos, t=1):
    return agir(e, i, "bouger", t, tour=e["tour"], pos=pos)


def jusqu_au_reglage(e):
    agir(e, e["joueur"], "choisir", carte=1)
    agir(e, e["joueur"], "donner")
    assert e["phase"] == "reglage"


def essai_tour():
    e = table(7)          # Malt : 0 2 4 6 ; Houblon : 1 3 5
    assert e["joueur"] == 0 and len(e["cartes"]) == 2 and e["cartes"][0] != e["cartes"][1]
    assert agir(e, 2, "choisir", carte=0) == [] and agir(e, 0, "donner") == [], "pas d indice sans paire"
    voulue = e["cartes"][1]
    jusqu_au_reglage(e)
    assert e["paire"] == voulue
    assert bouger(e, 0, 70) == [] and bouger(e, 1, 70) == [], "ni le Brasseur ni l autre equipe"
    v = e["version"]
    ev = bouger(e, 2, 71.26)
    assert ev[0]["a"] is None and ev[0]["msg"]["pos"] == 71.3 and e["version"] == v, "l aiguille glisse sans renvoyer l etat"
    vieux = e["coup"]
    bouger(e, 4, 44)
    assert refus(agir(e, 2, "valider", coup=vieux), 2), "on ne valide pas une position qu on n a pas vue"
    agir(e, 2, "valider", coup=e["coup"])
    assert e["accords"] == [2] and C.cu_etat_public(e, 1)["a_valider"] == 2
    bouger(e, 6, 47)
    assert e["accords"] == [] and e["version"] == v + 2, "bouger efface les validations, et tout le monde le voit"
    agir(e, 2, "valider", coup=e["coup"])
    agir(e, 6, "valider", coup=e["coup"])
    assert e["phase"] == "contre", "deux sur trois suffisent"
    assert agir(e, 2, "parier", cote="droite") == [] and agir(e, 1, "parier", cote="haut") == []
    agir(e, 1, "parier", cote="droite")
    agir(e, 3, "parier", cote="gauche")
    loin = e["echeance"]
    agir(e, 5, "parier", cote="gauche", t=5)
    assert e["echeance"] == 5 + C._D["cloture"] < loin
    agir(e, 5, "parier", cote="centre", t=6)
    assert e["echeance"] == loin, "egalite des voix : on leur laisse le temps"
    agir(e, 5, "parier", cote="gauche", t=7)
    C.cu_expirer(e, 100)
    r = e["resultat"]
    assert r["points"] == 3 and r["cote"] == r["pari"] == "gauche" and r["juste"]
    assert e["scores"] == [3, 1] and e["apports"][0] == 3 and e["gorgees"] == [0] * 7
    for i in range(7):
        agir(e, i, "suivant", 101)
    assert e["phase"] == "indice" and e["equipe"] == 1 and e["joueur"] == 1 and e["aiguille"] == 50 and not e["paris"]


def finir(e, pos, paris=()):
    """Un tour joue jusqu au bilan. paris : [(joueur, cote)]."""
    jusqu_au_reglage(e)
    e["aiguille"] = pos
    C.cu_expirer(e, e["echeance"] + 1)
    for i, cote in paris:
        agir(e, i, "parier", e["echeance"] - 10, cote=cote)
    C.cu_expirer(e, e["echeance"] + 1)
    return e["resultat"]


def essai_points():
    attendus = {40: 4, 43: 4, 43.1: 3, 48: 3, 48.1: 2, 53: 2, 53.1: 0, 27: 2, 26.9: 0, 0: 0, 100: 0}
    for pos, points in attendus.items():
        assert finir(table(), pos)["points"] == points, pos
    # A cote : l equipe boit, Brasseur compris ; mauvais pari en face : 1 chacun.
    e = table()
    r = finir(e, 80, [(1, "droite"), (3, "droite")])
    assert e["gorgees"] == [2, 1, 2, 1, 2] == r["boit"] and e["scores"] == [0, 0]
    # En plein dedans : 2 en face, sauf s ils l avaient vu venir.
    e = table()
    finir(e, 41, [(1, "gauche"), (3, "gauche")])
    assert e["gorgees"] == [0, 2, 0, 2, 0] and e["scores"] == [4, 0]
    e = table()
    finir(e, 41, [(1, "centre"), (3, "centre")])
    assert e["gorgees"] == [0] * 5 and e["scores"] == [4, 1]
    # Personne ne parie, ou egalite : pari rate.
    e = table()
    assert finir(e, 45)["pari"] is None and e["gorgees"] == [0, 1, 0, 1, 0]
    e = table()
    assert finir(e, 45, [(1, "gauche"), (3, "droite")])["juste"] is False


def essai_absents():
    # Brasseur absent : un coequipier prend la main, avec une autre zone et d autres paires.
    e = table(6)
    cartes = e["cartes"]
    C.cu_joueur_parti(e, 0, 1)
    assert e["echeance"] == 1 + C._D["absent"]
    C.cu_expirer(e, 50)
    assert e["phase"] == "indice" and e["joueur"] == 2 and e["equipe"] == 0 and e["cartes"] != cartes
    # Il parle sans toucher au bouton : on passe au reglage.
    C.cu_expirer(e, 1000)
    assert e["phase"] == "reglage" and e["paire"] == e["cartes"][0]
    # Un devineur part : ceux qui restent suffisent.
    e = table(8)
    jusqu_au_reglage(e)
    agir(e, 2, "valider", coup=e["coup"])
    C.cu_joueur_parti(e, 4, 2)
    assert e["phase"] == "reglage"
    C.cu_joueur_parti(e, 6, 2)
    assert e["phase"] == "contre"
    # Toute une equipe part : elle passe ses tours, l autre finit la partie.
    e = table(4)
    for i in (1, 3):
        C.cu_joueur_parti(e, i, 0)
    t = 0
    while e["phase"] != "fin":
        if e["phase"] == "indice" and not e["partis"][e["joueur"]]:
            agir(e, e["joueur"], "choisir", t, carte=0)
        t = e["echeance"] + 1
        C.cu_expirer(e, t)
    assert e["tour"] == 8 and e["passages"][0] + e["passages"][2] == 4 and e["gorgees"][1] == 0
    # Le dernier devineur revient : on lui laisse le temps.
    e = table(4)
    jusqu_au_reglage(e)
    C.cu_joueur_parti(e, 2, 2)
    C.cu_joueur_revenu(e, 2, 10)
    assert e["echeance"] >= 10 + C._D["retour"]


def essai_telephones_poses():
    e = table(4, manches=6)
    tours = 0
    while e["phase"] != "fin":
        tours = e["tour"]
        C.cu_expirer(e, e["echeance"] + 1)
    assert tours == C.CU_CONFIG["tours_vides"] - 1, "personne ne joue : la partie s arrete"


def essai_retardataire():
    e = table(5)
    jusqu_au_reglage(e)
    e["passages"] = [3, 2, 2, 2, 2]
    C.cu_ajouter_joueur(e, "Tard")
    assert e["equipes"][5] == 1 and e["passages"][5] == 2, "l equipe la moins nombreuse, sans rattraper les tours"
    C.cu_ajouter_joueur(e, "Plus tard")
    assert e["equipes"][6] == 0 and bouger(e, 6, 12), "il aide des le tour en cours"
    C.cu_expirer(e, 1000)
    C.cu_expirer(e, 2000)
    C.cu_ajouter_joueur(e, "Encore")
    assert e["phase"] == "revelation" and len(e["resultat"]["boit"]) == 8
    for i in range(7):
        agir(e, i, "suivant", 2001)
    assert e["phase"] == "indice", "un arrivant ne retient pas la table"


def essai_soiree():
    deja, vues = [], []
    for _ in range(8):
        e = C.cu_initialiser(list("ABCD"), 0, manches=6, deja=deja)
        C._preparer_tour(e, 0)
        for _ in range(11):
            e["tour"] += 1
            C._preparer_tour(e, 0)
        vues += e["deja"][len(deja):] if len(e["deja"]) > len(deja) else []
        deja = e["deja"]
    assert len(set(vues[:120])) == 120, "pas deux fois la meme paire dans la soiree"


def essai_manometre():
    e = table()
    assert refus(C.cu_objet(e, 2, 1), 2), "pas avant le reglage"
    jusqu_au_reglage(e)
    assert refus(C.cu_objet(e, 0, 1), 0) and refus(C.cu_objet(e, 1, 1), 1)
    for pos, mot in ((60, "gauche"), (20, "droite"), (42, "en plein dedans")):
        e["aiguille"] = pos
        ev = C.cu_objet(e, 2, 1)
        assert ev[0]["a"] == 2 and len(ev) == 1 and mot in ev[0]["msg"]["texte"]
        assert "40" not in ev[0]["msg"]["texte"]
    assert agir(e, 2, "objet") == [], "impossible sans passer par l objet"


# =============================================================
# PARTIES AU HASARD
# =============================================================
def verifier_secret(e, evenements=()):
    pub = C.cu_etat_public(e, 0)
    json.dumps(pub)
    json.dumps(e)
    assert not {"cible", "cartes", "deja"} & set(pub)
    if e["phase"] != "revelation":
        assert pub["resultat"] is None
    if e["phase"] == "indice" and e["paire"] is None:
        assert pub["paire"] is None
    for i in range(e["nb_joueurs"]):
        moi = C.cu_moi(e, i)
        assert (moi is not None) == (i == e["joueur"] and e["phase"] in ("indice", "reglage", "contre"))
    for x in evenements:
        assert not {"cible", "cartes"} & set(x["msg"]), "aucun evenement ne porte la zone"
    n = e["nb_joueurs"]
    for cle in ("noms", "partis", "equipes", "passages", "manques", "apports", "gorgees", "suivants"):
        assert len(e[cle]) == n, cle


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    e = C.cu_initialiser([f"J{i}" for i in range(n)], t, manches=random.choice([None, 3, 4, 6, 10, "x", True, 99]),
                         doses=random.choice([None, {"rate": 5, "mille": 0}, "x"]))
    absurde = [None, True, -1, 1e9, "0", [], {}, float("nan")]
    for _ in range(6000):
        verifier_secret(e)
        if e["phase"] == "fin":
            break
        assert e["echeance"] is not None
        r, i, ev = random.random(), random.randrange(n), []
        scores, avant = list(e["scores"]), e["phase"]
        if r < 0.04:
            if e["partis"][i]:
                C.cu_joueur_revenu(e, i, t)
            elif sum(not p for p in e["partis"]) > 1:
                C.cu_joueur_parti(e, i, t)
        elif r < 0.05 and n < C.CU_JOUEURS_MAX:
            C.cu_ajouter_joueur(e, f"J{n}")
            n += 1
        elif r < 0.10:
            t = e["echeance"] + 0.1
            ev = C.cu_expirer(e, t)
        elif r < 0.11:
            C.cu_objet(e, i, t)
        else:
            genre = random.choice(list(C.CU_ACTIONS))
            m = {"type": genre, "equipe": random.choice(absurde + [0, 1]), "carte": random.choice(absurde + [0, 1] * 4),
                 "tour": random.choice([e["tour"]] * 6 + absurde), "pos": random.choice([random.uniform(0, 100)] * 8 + absurde),
                 "coup": random.choice([e["coup"]] * 6 + absurde), "cote": random.choice(C.COTES + ("haut", None, 3))}
            ev = C.cu_action(e, i, m, t)
        verifier_secret(e, ev)
        t += random.uniform(0, 2)
        assert 0 <= e["aiguille"] <= 100
        if avant == "contre" and e["phase"] == "revelation":
            res = e["resultat"]
            gain = [0, 0]
            gain[res["equipe"]] += res["points"]
            gain[1 - res["equipe"]] += res["bonus"]
            assert [b - a for a, b in zip(scores, e["scores"])] == gain and min(res["boit"]) >= 0
        else:
            assert scores == e["scores"]
    else:
        raise AssertionError("partie figee")
    f = e["final"]
    assert sum(e["apports"]) <= sum(e["scores"]) and (f["gagnante"] is None) == (e["scores"][0] == e["scores"][1])


# =============================================================
# SUR LE VRAI SERVEUR
# =============================================================
class FauxWS:
    def __init__(self):
        self.query_params = {}
        self.recus = []

    async def send_text(self, t):
        self.recus.append(json.loads(t))

    async def close(self, code=1000):
        pass


async def essai_serveur():
    """La zone ne part qu au Brasseur, meme apres une page rechargee ; l aiguille part a tous ; l objet reste secret."""
    import serveur
    from jeux import objets
    salons, code = serveur.salons, "CURS"
    joueurs = []

    async def dire(i, genre, **m):
        async with serveur.verrou(salons[code]):
            await serveur.traiter_message(code, joueurs[i], {"type": genre, **m})

    async def entrer(nom):
        salon = salons.setdefault(code, serveur.nouveau_salon())
        async with serveur.verrou(salon):
            return await serveur.arrivee(code, salon, FauxWS(), nom)

    for k in range(5):
        joueurs.append(await entrer(f"J{k}"))
    await dire(0, "cu_demarrer", manches=3)
    e = salons[code]["etat"]
    e["equipes"], e["premiere"] = [0, 1, 0, 1, 0], 0
    await dire(3, "cu_lancer")
    b = e["joueur"]
    recus = [[m for m in j["ws"].recus if m["type"] == "cu_moi"] for j in joueurs]
    assert [bool(r) for r in recus] == [i == b for i in range(5)] and recus[b][-1]["cible"] == e["cible"]
    await dire(b, "cu_choisir", carte=0)
    await dire(b, "cu_donner")
    d = next(i for i in (0, 2, 4) if i != b)
    avant = [len(j["ws"].recus) for j in joueurs]
    await dire(d, "cu_bouger", tour=0, pos=12.5)
    assert [[m["type"] for m in j["ws"].recus[k:]] for j, k in zip(joueurs, avant)] == [["cu_aiguille"]] * 5
    async with serveur.verrou(salons[code]):
        assert await objets.jouer(code, 1, "curseur_manometre") and await objets.jouer(code, d, "curseur_manometre") is None
    assert [sum(m["type"] == "gs_objet_effet" for m in j["ws"].recus) for j in joueurs] == [i == d for i in range(5)]
    # Une page rechargee : le Brasseur retrouve sa zone.
    async with serveur.verrou(salons[code]):
        await serveur.JEUX["curseur"].instantane(code, joueurs[b], True, False)
        await serveur.JEUX["curseur"].instantane(code, joueurs[1], True, False)
    assert any(m["type"] == "cu_moi" for m in joueurs[b]["ws"].recus[-2:]) and not any(m["type"] == "cu_moi" for m in joueurs[1]["ws"].recus)
    tard = await entrer("Tard")
    assert e["nb_joueurs"] == 6 and tard["ws"].recus[-1]["type"] == "cu_etat"
    serveur.arreter_minuteurs(salons[code])


if __name__ == "__main__":
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    for essai in (essai_paires, essai_tour, essai_points, essai_absents, essai_telephones_poses, essai_retardataire, essai_soiree,
                  essai_manometre):
        essai()
        print("  ok  " + essai.__name__)
    for k in range(nb):
        partie(random.Random(k).randint(C.CU_JOUEURS_MIN, C.CU_JOUEURS_MAX), k)
    asyncio.run(essai_serveur())
    print(f"Le Curseur : {len(CU_PAIRES)} paires, {nb} parties, serveur et objet OK")
