"""
Essai du Faussaire, hors ligne : les mots, les regles sur des cas faits a la
main, puis des centaines de parties au hasard (traits absurdes, absents,
retardataires, delais depasses), de 4 a 12 joueurs. A CHAQUE etape, rien de ce
qu un joueur recoit ne doit trahir le mot, le Faussaire ou un vote avant l heure.
Enfin le trait en direct et l objet « La loupe » sur le vrai serveur.
Usage : python tests/faussaire_essai.py [nombre de parties]
"""
import asyncio
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import faussaire as F
from faussaire_mots import FA_MOTS, FA_THEMES

TRAIT = F.encoder([(10, 10), (60, 40), (120, 90)])


# =============================================================
# MOTS ET TRAITS
# =============================================================
def essai_mots():
    assert set(FA_MOTS) == set(FA_THEMES)
    tous = [m for mots in FA_MOTS.values() for m in mots]
    assert len(tous) == len({m.lower() for m in tous}), "un mot en double"
    for theme, mots in FA_MOTS.items():
        assert len(mots) >= 20, theme
        assert all(m and len(m) <= 28 and m[0].isupper() and "—" not in m for m in mots), theme


def essai_traits():
    points = [(0, 0), (400, 300), (63, 64), (399, 1)]
    assert F.decoder(F.encoder(points)) == points
    assert F.lire_trait(TRAIT)[0] == TRAIT and 100 < F.lire_trait(TRAIT)[1] < 150
    for mauvais in (None, 3, "", "AAA", "é" * 4, "    ", [], F.encoder([(401, 0)]), F.encoder([(0, 301)]), "AAAA" * 500):
        assert F.lire_trait(mauvais) is None, mauvais
    # Plus long que l encre : coupe, pas refuse.
    long = [(0 if k % 2 else 400, k) for k in range(20)]
    p, longueur = F.lire_trait(F.encoder(long))
    assert longueur <= F.FA_CONFIG["dessin"]["encre"] and F.decoder(p) == long[:3]


# =============================================================
# CAS A LA MAIN
# =============================================================
def table(n, f=1, **options):
    e = F.fa_initialiser([f"J{i}" for i in range(n)], 0, manches=3, **options)
    e["tirage"][0] = ["animal", "Chat"]
    e.update(ordre=list(range(n)), faussaire=f, fois=[int(i == f) for i in range(n)])
    return e


def tous_prets(e, t=1):
    for i in range(e["nb_joueurs"]):
        F.fa_action(e, i, {"type": "fa_suivant"}, t)


def dessiner(e, t=2):
    while e["phase"] == "dessin":
        F.fa_action(e, F._main(e), {"type": "fa_trait", "p": TRAIT}, t)


def voter(e, cibles, t=3):
    for i, j in enumerate(cibles):
        if j is not None:
            F.fa_action(e, i, {"type": "fa_voter", "cible": j}, t)


def refus(ev, i):
    return len(ev) == 1 and ev[0]["a"] == i and ev[0]["msg"]["type"] == "erreur"


def jusqu_au_vote(n, **options):
    e = table(n, **options)
    tous_prets(e)
    dessiner(e)
    assert e["phase"] == "vote"
    return e


def essai_dessin():
    e = table(5)
    assert F.fa_moi(e, 1)["role"] == "faussaire" and F.fa_moi(e, 1)["mot"] is None and F.fa_moi(e, 0)["mot"] == "Chat"
    for i in range(4):
        F.fa_action(e, i, {"type": "fa_suivant"}, 1)
    assert e["phase"] == "annonce", "on attend que chacun ait vu son role"
    F.fa_action(e, 4, {"type": "fa_suivant"}, 1)
    assert e["phase"] == "dessin" and F._main(e) == 0 and e["nb_tours"] == 3
    assert refus(F.fa_action(e, 1, {"type": "fa_trait", "p": TRAIT}, 2), 1), "chacun son tour"
    assert refus(F.fa_action(e, 0, {"type": "fa_trait", "p": F.encoder([(5, 5), (6, 6)])}, 2), 0), "un point n est pas un trait"
    # Le trait en direct, garde si le chrono tombe.
    assert F.fa_direct(e, 1, {"cle": 0, "p": TRAIT}) is None and F.fa_direct(e, 0, {"cle": 7, "p": TRAIT}) is None
    assert F.fa_direct(e, 0, {"cle": 0, "p": TRAIT}) == TRAIT
    assert F.fa_etat_public(e, 2)["brouillon"] == {"j": 0, "p": TRAIT}
    F.fa_expirer(e, 1000)
    assert e["traits"] == [{"j": 0, "p": TRAIT}] and not e["rates"] and F._main(e) == 1
    # Rien dessine : il boira. Un message en retard ne tombe pas chez le suivant.
    F.fa_direct(e, 1, {"cle": 1, "p": TRAIT})
    assert F.fa_direct(e, 1, {"cle": 1, "p": ""}) == "" and e["brouillon"] is None
    F.fa_expirer(e, 2000)
    assert e["rates"] == [1] and len(e["traits"]) == 1
    assert refus(F.fa_action(e, 2, {"type": "fa_trait", "cle": 1, "p": TRAIT}, 2001), 2)
    # Un absent ne retient pas la table et ne boit pas.
    F.fa_joueur_parti(e, 2, 2001)
    assert e["echeance"] <= 2001 + F._D["trait_absent"]
    F.fa_expirer(e, 3000)
    assert e["rates"] == [1] and F._main(e) == 3
    dessiner(e, 3001)
    assert e["phase"] == "vote" and len(e["traits"]) == 13, "5 joueurs, 3 tours, deux traits manques"
    assert [F.nb_tours(n) for n in (4, 5, 6, 12)] == [3, 3, 2, 2]


def essai_pris():
    e = jusqu_au_vote(5)
    assert refus(F.fa_action(e, 0, {"type": "fa_voter", "cible": 0}, 3), 0) and refus(F.fa_action(e, 0, {"type": "fa_voter", "cible": 9}, 3), 0)
    voter(e, [2, 0, 1, 1, 0])
    voter(e, [1])                       # il change d avis
    assert e["phase"] == "vote", "cinq secondes pour changer d avis"
    F.fa_expirer(e, e["echeance"])
    assert e["phase"] == "devine" and e["accuse"] == 1 and "Chat" in e["propositions"] and len(set(e["propositions"])) == 8
    pub = F.fa_etat_public(e, 9)
    assert pub["faussaire"] == 1 and "mot" not in pub and pub["resultat"] is None, "demasque, mais le mot reste cache"
    assert F.fa_action(e, 0, {"type": "fa_deviner", "choix": 0}, 9) == [], "seul le Faussaire devine"
    assert refus(F.fa_action(e, 1, {"type": "fa_deviner", "choix": 99}, 9), 1)
    faux = next(k for k, m in enumerate(e["propositions"]) if m != "Chat")
    F.fa_action(e, 1, {"type": "fa_deviner", "choix": faux}, 9)
    r = e["resultat"]
    assert r["issue"] == "pris" and e["points"] == [2, 0, 2, 2, 1] and e["gorgees"] == [0, 3, 0, 0, 0] and r["distribution"] is None
    tous_prets(e, 10)
    assert e["phase"] == "annonce" and e["manche"] == 1 and not e["traits"] and not e["votes"]


def essai_vole():
    e = jusqu_au_vote(4)
    voter(e, [1, 0, 1, 1])
    F.fa_expirer(e, e["echeance"])
    F.fa_action(e, 1, {"type": "fa_deviner", "choix": e["propositions"].index("Chat")}, 9)
    assert e["resultat"]["issue"] == "vole" and e["points"] == [1, 2, 1, 1] and e["gorgees"] == [1, 0, 1, 1] and e["voles"] == [0, 1, 0, 0]
    # Pris, mais il ne repond pas : la table gagne.
    e = jusqu_au_vote(4)
    voter(e, [1, 0, 1, 1])
    F.fa_expirer(e, e["echeance"])
    F.fa_expirer(e, e["echeance"])
    assert e["resultat"]["issue"] == "pris"


def essai_echappe():
    # Une egalite profite au Faussaire ; J4 n a pas vote.
    e = jusqu_au_vote(5)
    voter(e, [1, 2, 1, 2, None])
    F.fa_expirer(e, e["echeance"])
    r = e["resultat"]
    assert r["issue"] == "echappe" and r["accuse"] is None and e["points"] == [1, 3, 1, 0, 0]
    assert e["gorgees"] == [0, 0, 0, 1, 1] and r["sans_vote"] == [4], "se tromper de coupable, ou ne pas voter, se boit"
    assert e["blanchis"] == [0] * 5 and r["distribution"] == {"joueur": 1, "nb": 2, "pour": None}
    assert F.fa_action(e, 0, {"type": "fa_distribuer", "pour": [1, 1]}, 6) == []
    assert refus(F.fa_action(e, 1, {"type": "fa_distribuer", "pour": [1, 0]}, 6), 1)
    F.fa_action(e, 1, {"type": "fa_distribuer", "pour": [0, 0]}, 6)
    assert e["gorgees"] == [2, 0, 0, 1, 1]
    e = jusqu_au_vote(5)
    voter(e, [2, 2, 3, 2, 2])
    F.fa_expirer(e, e["echeance"])
    assert e["blanchis"] == [0, 1, 0, 0, 0] and e["resultat"]["accuse"] == 2


def essai_debat():
    e = jusqu_au_vote(4)
    voter(e, [1, 0, 1, 1])
    fin = e["echeance"]
    F.fa_action(e, 0, {"type": "fa_prolonger"}, 4)
    assert e["echeance"] >= fin + 50
    F.fa_action(e, 0, {"type": "fa_prolonger"}, 4)
    assert refus(F.fa_action(e, 0, {"type": "fa_prolonger"}, 4), 0), "deux rallonges au plus"
    # Un vote d apres ne prolonge rien : le compte a rebours reprend.
    F.fa_action(e, 0, {"type": "fa_voter", "cible": 2}, 5)
    assert e["echeance"] <= 5 + 5


def essai_retardataire():
    e = table(4)
    e["points"] = [6, 2, 3, 0]
    F.fa_joueur_parti(e, 3, 0)
    F.fa_ajouter_joueur(e, "Tard", 1)
    assert e["points"] == [6, 2, 3, 0, 2] and F.fa_moi(e, 4)["role"] == "spectateur" and F.fa_moi(e, 4)["mot"] is None
    for i in range(3):
        F.fa_action(e, i, {"type": "fa_suivant"}, 1)
    assert e["phase"] == "dessin", "ni l absent ni le spectateur ne retiennent la table"
    while e["phase"] == "dessin":
        i = F._main(e)
        if e["partis"][i]:
            F.fa_expirer(e, e["echeance"])
        else:
            F.fa_action(e, i, {"type": "fa_trait", "p": TRAIT}, 2)
    assert refus(F.fa_action(e, 4, {"type": "fa_voter", "cible": 0}, 3), 4)
    assert refus(F.fa_action(e, 0, {"type": "fa_voter", "cible": 4}, 3), 0), "on n accuse pas un spectateur"
    F.fa_expirer(e, 5000)
    assert e["phase"] == "revelation" and e["gorgees"] == [1, 1, 1, 0, 0]
    F.fa_expirer(e, 6000)
    assert 4 in e["ordre"] and 3 in e["ordre"], "absent une seule fois : on l attend encore"
    F.fa_expirer(e, 6100)
    while e["phase"] != "revelation":
        F.fa_expirer(e, e["echeance"])
    F.fa_expirer(e, e["echeance"])
    assert 3 not in e["ordre"], "absent deux tableaux de suite : la table joue sans lui"
    F.fa_joueur_revenu(e, 3, 9000)
    assert F.fa_moi(e, 3)["role"] == "spectateur"


def essai_equite():
    """Le role tourne, le Faussaire ouvre rarement, et rien ne permet de le deduire."""
    random.seed(5)
    premiers, total, ecarts = 0, 0, []
    for g in range(300):
        e = F.fa_initialiser([f"J{i}" for i in range(6)], 0, manches=6)
        for _ in range(6):
            premiers += e["ordre"][0] == e["faussaire"]
            total += 1
            while e["phase"] != "revelation":
                F.fa_expirer(e, e["echeance"])
            F.fa_expirer(e, e["echeance"])
        ecarts.append(max(e["fois"]))
    assert 0.01 < premiers / total < 0.09, premiers / total
    assert sum(x <= 2 for x in ecarts) > 250 and any(x > 1 for x in ecarts), "ni toujours le meme, ni chacun son tour"


def essai_soiree():
    noms = ["A", "B", "C", "D"]
    e1 = F.fa_initialiser(noms, 0, manches=10)
    e2 = F.fa_initialiser(noms, 0, manches=10, deja=e1["deja"])
    assert not {tuple(t) for t in e1["tirage"]} & {tuple(t) for t in e2["tirage"]}, "un mot redessine le meme soir"
    assert len({t[0] for t in e1["tirage"]}) == len(FA_THEMES), "les themes tournent"
    deja = None
    for _ in range(20):
        e = F.fa_initialiser(noms, 0, manches=10, themes=["sport"], deja=deja)
        deja = e["deja"]
        assert len({m for _, m in e["tirage"]}) == 10


def essai_loupe():
    e = table(5)
    assert refus(F.fa_objet(e, 0, 1), 0), "pas avant le dessin"
    tous_prets(e)
    for _ in range(100):
        vu = F.fa_objet(e, 0, 2)[0]["msg"]["indice"]["innocent"]
        assert vu not in (0, 1)
    ev = F.fa_objet(e, 1, 2)
    assert [x["a"] for x in ev] == [1] and ev[0]["msg"]["indice"] == {"lettre": "C"}
    assert "indice" not in json.dumps(F.fa_etat_public(e, 2)) and F.fa_moi(e, 2)["indice"] is None
    assert F.fa_action(e, 2, {"type": "fa_objet"}, 3) == [], "impossible sans passer par l objet"


# =============================================================
# PARTIES AU HASARD
# =============================================================
def verifier_secret(e, evenements=()):
    pub = F.fa_etat_public(e, 0)
    texte = json.dumps(pub, ensure_ascii=False)
    if e["phase"] in ("annonce", "dessin", "vote"):
        assert pub["faussaire"] is None and pub["votes"] is None and pub["resultat"] is None and not pub["propositions"]
        assert not {"mot", "fois", "indices", "tirage", "rates", "voix", "deja"} & set(pub)
        assert F._mot(e)[1] not in texte.replace(pub["theme"], ""), "le mot fuit"
    for i in range(e["nb_joueurs"]):
        moi = F.fa_moi(e, i)
        if moi is None:
            assert e["phase"] == "fin"
        elif i == e["faussaire"] or i not in e["ordre"]:
            assert moi["mot"] is None and F._mot(e)[1] not in json.dumps(moi, ensure_ascii=False)
        else:
            assert moi["mot"] == F._mot(e)[1]
    for x in evenements:
        if x["msg"]["type"] == "fa_moi":
            assert x["a"] == x["msg"]["index"], "chacun ne recoit que sa partie"


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    e = F.fa_initialiser([f"Joueur {i}" for i in range(n)], t, manches=random.choice([None, 3, 4, 6, "x", True]),
                         themes=random.choice([None, [], ["bar"], ["inconnu"], [3], ["sport", "lieu"]]))
    revelations, issues = 0, set()
    for _ in range(9000):
        verifier_secret(e)
        if e["phase"] == "fin":
            break
        assert e["echeance"] is not None
        r, i, avant, points = random.random(), random.randrange(n), e["phase"], list(e["points"])
        ev = []
        if r < 0.03:
            if e["partis"][i]:
                F.fa_joueur_revenu(e, i, t)
            elif sum(not p for p in e["partis"]) > 1:
                F.fa_joueur_parti(e, i, t)
        elif r < 0.035 and n < F.FA_JOUEURS_MAX:
            F.fa_ajouter_joueur(e, f"Joueur {n}", t)
            n += 1
        elif r < 0.09:
            t = e["echeance"] + 0.1
            ev = F.fa_expirer(e, t)
        elif r < 0.10:
            ev = F.fa_objet(e, i, t)
        elif avant == "dessin":
            i = random.choice([i, F._main(e), F._main(e)])
            p = random.choice([None, 7, "", "zz", TRAIT, TRAIT, TRAIT, F.encoder([(1, 1)]), "AAAA" * 999])
            if random.random() < 0.3:
                F.fa_direct(e, i, {"cle": F.cle_du_trait(e), "p": p})
            else:
                ev = F.fa_action(e, i, {"type": "fa_trait", "p": p}, t)
        elif avant == "vote":
            cible = random.choice([None, True, "0", 99, -1, e["faussaire"], e["faussaire"], random.randrange(n)])
            ev = F.fa_action(e, i, {"type": random.choice(["fa_voter"] * 9 + ["fa_prolonger"]), "cible": cible}, t)
        elif avant == "devine":
            k = e["propositions"].index(F._mot(e)[1])
            ev = F.fa_action(e, i, {"type": "fa_deviner", "choix": random.choice([None, True, 99, 0, 1, k])}, t)
        else:
            ev = F.fa_action(e, i, {"type": random.choice(["fa_suivant", "fa_suivant", "fa_distribuer", "fa_rien", "fa_voter"]),
                                    "pour": random.choice([None, [i, i], [0], [random.randrange(n), random.randrange(n)]])}, t)
        verifier_secret(e, ev)
        t += random.uniform(0, 2)
        if avant in ("vote", "devine") and e["phase"] == "revelation":
            revelations += 1
            res = e["resultat"]
            issues.add(res["issue"])
            assert [b - a for a, b in zip(points, e["points"])] == res["points"] and min(res["points"]) >= 0
            assert min(e["gorgees"]) >= 0 and res["mot"] == F._mot(e)[1]
            assert not any(int(a) == b for a, b in e["votes"].items()), "vote pour soi"
    else:
        raise AssertionError("partie figee")
    assert revelations == e["nb_manches"]
    f = e["final"]
    assert sorted(f["classement"]) == list(range(n)) and f["gagnants"] == [j for j in range(n) if e["points"][j] == max(e["points"])]
    return issues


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

    def de(self, genre):
        return [m for m in self.recus if m["type"] == genre]


async def essai_serveur():
    """Lancement, roles secrets sur les vraies connexions, trait en direct, retardataire, puis l objet en Grande Soiree."""
    import grande_soiree
    import serveur
    salons = serveur.salons
    grande_soiree.CONFIG["durees"].update(lancement=0.05, fin_jeu=0.05)
    code, joueurs = "FAUX", []

    async def dire(j, genre, **m):
        async with serveur.verrou(salons[code]):
            await serveur.traiter_message(code, j, {"type": genre, **m})

    async def entrer(nom):
        salon = salons.setdefault(code, serveur.nouveau_salon())
        async with serveur.verrou(salon):
            joueurs.append(await serveur.arrivee(code, salon, FauxWS(), nom))

    for nom in ("J0", "J1", "J2", "J3"):
        await entrer(nom)
    await dire(joueurs[0], "gs_creer", jeux=["faussaire"])
    await dire(joueurs[0], "gs_regler", nb_jeux=4, programme=["faussaire"] * 4)
    await dire(joueurs[0], "gs_lancer")
    gs = serveur.couches[code]["gs"].etat
    gs["programme"] = ["faussaire"] * 4
    await dire(joueurs[0], "gs_lancer")
    for _ in range(100):
        if gs["phase"] == "jeu":
            break
        await asyncio.sleep(0.05)
    salon = salons[code]
    etat = salon["etat"]
    assert salon["jeu"] == "faussaire" and etat["nb_manches"] == 10
    mot, f = F._mot(etat)[1], etat["faussaire"]
    for i, j in enumerate(joueurs):
        moi = j["ws"].de("fa_moi")
        assert moi and all(m["index"] == i for m in moi), "chacun son role, a lui seul"
        assert any(mot in json.dumps(m, ensure_ascii=False) for m in j["ws"].recus) == (i != f), "le Faussaire n a jamais le mot"
    await entrer("Tard")
    assert etat["nb_joueurs"] == 5 and joueurs[4]["ws"].de("fa_moi")[-1]["role"] == "spectateur"
    for j in joueurs[:4]:
        await dire(j, "fa_suivant", phase="annonce")
    assert etat["phase"] == "dessin"
    # Le trait en direct arrive chez les autres, pas chez celui qui dessine.
    m = F._main(etat)
    await dire(joueurs[m], "fa_direct", cle=F.cle_du_trait(etat), p=TRAIT)
    await asyncio.sleep(0.4)
    for i, j in enumerate(joueurs):
        vus = j["ws"].de("fa_direct")
        assert (vus == []) if i == m else (vus[-1]["j"] == {str(m): {"o": {"p": TRAIT}}}), i
    # L objet : seulement s il est en poche, et pour lui seul.
    k = (f + 1) % 4
    await dire(joueurs[k], "gs_objet", objet="faussaire_loupe")
    assert not etat["indices"]
    gs["j"][f"j{k}"]["objets"] = ["faussaire_loupe"]
    for _ in range(2):
        await dire(joueurs[k], "gs_objet", objet="faussaire_loupe")
    assert "innocent" in etat["indices"][str(k)] and not gs["j"][f"j{k}"]["objets"]
    assert [sum(bool(x.get("indice")) for x in j["ws"].de("fa_moi")) for j in joueurs] == [int(i == k) for i in range(5)]
    serveur.arreter_minuteurs(salon)
    for t in list(serveur._minuteurs_couches.values()):
        t.cancel()


if __name__ == "__main__":
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    for essai in (essai_mots, essai_traits, essai_dessin, essai_pris, essai_vole, essai_echappe, essai_debat, essai_retardataire,
                  essai_equite, essai_soiree, essai_loupe):
        essai()
        print("  ok  " + essai.__name__)
    vues = set()
    for g in range(nb):
        vues |= partie(random.Random(g).randint(F.FA_JOUEURS_MIN, F.FA_JOUEURS_MAX), g)
    assert vues == {"pris", "vole", "echappe"} or nb < 20, vues
    asyncio.run(essai_serveur())
    print(f"Le Faussaire : {sum(map(len, FA_MOTS.values()))} mots, {nb} parties, serveur et objet OK")
