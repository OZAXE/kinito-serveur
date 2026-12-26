"""
Essai du moteur du Casse, hors ligne : des parties au hasard (3 a 12 joueurs,
actions valides et absurdes, absents, retardataires, delais depasses), des cas a la
main, la non-fuite des objectifs, et l equilibre : la cooperation est possible,
ni l honnete ni le voleur ne gagne d avance, et un braquage rate ne fausse rien.
Usage : python tests/casse_essai.py [nombre de parties]
"""
import json
import os
import random
import statistics as st
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import casse as C

K = C.CA_CONFIG
COMPTES = ("noms", "partis", "dedans", "roles", "objectifs", "indices", "postes", "choix", "poches", "larcins", "boulots",
           "montres", "suspects", "sacs", "bagarres", "suivants", "points", "travail", "gorgees", "discrets", "reussis", "meilleur")
SECRETS = {"objectifs", "indices", "choix", "poches", "larcins", "boulots", "montres", "suspects", "discrets", "travail"}


def agir(e, i, type_, t=1, **champs):
    return C.ca_action(e, i, {"type": type_, **champs}, t)


def avancer(e, phase=None):
    """Laisse passer les delais jusqu a cette phase (ou une seule echeance)."""
    while True:
        C.ca_expirer(e, e["echeance"] + 0.1)
        if phase is None or e["phase"] in (phase, "fin"):
            return


def verifier(e):
    n = e["nb_joueurs"]
    pub = C.ca_etat_public(e, 0)
    texte = json.dumps(pub, ensure_ascii=False)
    json.dumps(e)
    for c in COMPTES:
        assert len(e[c]) == n, c
    assert not SECRETS & set(pub)
    if e["phase"] == "salle":
        assert all("besoin" not in o and "force" not in o for o in pub["obstacles"]), "la force demandee est secrete"
    if e["phase"] != "bilan":        # un objectif ne se lit chez les autres qu une fois juge
        for o in filter(None, e["objectifs"]):
            assert o["texte"] not in texte
    for i in range(n):
        p = C.ca_prive(e, i)
        assert (p is None) == (e["phase"] == "fin")
        assert p is None or (p["index"] == i and p["objectif"] == e["objectifs"][i] and p["poche"] == e["poches"][i])
    assert (e["echeance"] is None) == (e["phase"] == "fin")
    assert 0 <= e["jauge"] <= max(e["jauge_max"] + 3, 0) and min(e["points"]) >= 0


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    e = C.ca_initialiser([f"J{i}" for i in range(n)], t, coups=random.choice([None, 3, 4, "x", True, 9]))
    assert e["nb_coups"] in K["coups"]["choix"]
    for _ in range(20000):
        verifier(e)
        if e["phase"] == "fin":
            break
        r, i = random.random(), random.randrange(e["nb_joueurs"])
        if r < 0.03:
            (C.ca_joueur_revenu if e["partis"][i] else C.ca_joueur_parti)(e, i, t)
        elif r < 0.035 and e["nb_joueurs"] < C.CA_JOUEURS_MAX:
            C.ca_ajouter_joueur(e, "Neuf", t)
        elif r < 0.12:
            t = max(t, e["echeance"] + 0.1)
            C.ca_expirer(e, t)
        elif r < 0.13:
            C.ca_objet(e, i, t)
        else:
            C.ca_action(e, i, random.choice([
                {"type": "ca_placer", "obstacle": random.choice([0, 1, 2, 3, -1, None, True, "0", 1.5, []])},
                {"type": "ca_choisir", "choix": random.choice(["bosser", "servir", "servir", None, 3, []])},
                {"type": "ca_montrer", "cible": random.choice([*range(-1, 9), 99, None, True, "1", [], 0.5])},
                {"type": "ca_suivant"}, {"type": "ca_rien"}]), t)
        t += random.uniform(0, 3)
    else:
        raise AssertionError("partie figee")
    f = e["final"]
    assert sorted(f["classement"]) == list(range(e["nb_joueurs"]))
    assert all(e["points"][g] == max(e["points"]) for g in f["gagnants"])


# =============================================================
# CAS A LA MAIN
# =============================================================
def _salle(e, besoins, valeurs=None):
    for k, o in enumerate(e["obstacles"]):
        o["besoin"] = besoins[k]
        if valeurs:
            o["valeur"] = valeurs[k]


def _role(ident):
    return next(k for k, r in enumerate(K["roles"]) if r["id"] == ident)


def scenario():
    """Quatre joueurs : une salle, un voleur, la fouille, le partage et le bilan."""
    random.seed(1)
    e = C.ca_initialiser(list("ABCD"), 0, coups=3)
    g = e["doses"]
    assert len(e["obstacles"]) == 2 and e["cible"]["id"] == "banque" and e["jauge_max"] == 5
    e["roles"] = [_role("guetteur")] * 4
    assert agir(e, 0, "ca_choisir", choix="bosser")[0]["msg"]["type"] == "erreur", "il faut un obstacle d abord"
    for i, k in enumerate((0, 0, 1, 1)):
        agir(e, i, "ca_placer", obstacle=k)
    _salle(e, [2, 1], [5, 3])
    agir(e, 0, "ca_choisir", choix="servir")
    version = e["version"]
    assert [x["a"] for x in agir(e, 0, "ca_choisir", choix="bosser")] == [0] and e["version"] == version, "changer d avis ne se voit pas"
    agir(e, 0, "ca_choisir", choix="servir")
    for i in (1, 2):
        agir(e, i, "ca_choisir", choix="bosser")
    assert e["echeance"] == e["fin_phase"]
    agir(e, 3, "ca_choisir", 10, choix="bosser")
    assert e["echeance"] == 10 + C._D["scelle"]
    agir(e, 3, "ca_placer", 11, obstacle=0)
    assert e["choix"][3] is None and e["echeance"] == e["fin_phase"], "changer d obstacle : a rechoisir"
    agir(e, 3, "ca_placer", 11, obstacle=1)
    agir(e, 3, "ca_choisir", 11, choix="bosser")
    avancer(e)
    a, b = e["obstacles"]
    assert (a["force"], a["passe"], b["force"], b["passe"]) == (1, False, 2, True)
    assert e["traces"][0]["obstacles"][0]["voleurs"] == 1 and e["poches"] == [K["larcin"], 0, 0, 0] and e["boulots"] == [0, 1, 1, 1]
    assert e["jauge"] == 1 and e["gorgees"] == [g["obstacle"], g["obstacle"], 0, 0]
    assert [x["valeur"] for x in e["table"]] == [3]
    # Les deux autres salles passent, sans voleur.
    for _ in range(2):
        avancer(e, "salle")
        _salle(e, [1, 1], [4, 6])
        for i, k in enumerate((0, 0, 1, 1)):
            agir(e, i, "ca_placer", obstacle=k)
        avancer(e)                   # pas de choix : il bosse
    assert e["boulots"] == [2, 3, 3, 3] and len(e["table"]) == 5
    avancer(e)
    assert e["phase"] == "fouille"
    assert agir(e, 1, "ca_montrer", cible=1)[0]["msg"]["type"] == "erreur", "pas soi-meme"
    for i, s in enumerate((1, 0, 0, C.RIEN)):
        agir(e, i, "ca_montrer", cible=s)
    avancer(e)
    v = e["verdict"]
    assert v["fouilles"] == [{"joueur": 0, "coupable": True, "magot": K["larcin"]}] and v["boit"] == [g["pince"], 0, 0, 0]
    assert e["poches"][0] == 0 and e["table"][-1]["genre"] == "magot"
    # Partage : A, pince, regarde le premier tour. B et D se battent pour le lot 0, C prend le 1.
    avancer(e)
    assert agir(e, 0, "ca_montrer", cible=0)[0]["msg"]["type"] == "erreur" and C.ca_etat_public(e, 0)["punis"] == [0]
    for i, x in ((1, 0), (2, 1), (3, 0)):
        agir(e, i, "ca_montrer", cible=x)
    avancer(e)
    m = e["mains"]
    assert m["bagarre"] and e["jauge"] == 2 and e["bagarres"] == [0, 1, 0, 1] and [len(s) for s in e["sacs"]] == [0, 0, 1, 0]
    # C veut encore, mais A a moins que lui : A l emporte, sans bagarre.
    avancer(e)
    assert 0 in C._attendus(e), "au deuxieme tour, le pince joue"
    agir(e, 0, "ca_montrer", cible=2), agir(e, 2, "ca_montrer", cible=2)
    avancer(e)
    assert not e["mains"]["bagarre"] and [len(s) for s in e["sacs"]] == [1, 0, 1, 0] and e["jauge"] == 2
    e["objectifs"] = [dict(id="rival", joueur=2, genre=None, points=3, texte="x"), dict(id="calme", joueur=None, genre=None, points=3, texte="y"),
                      dict(id="jaloux", joueur=3, genre=None, points=5, texte="z"), None]
    avancer(e, "partage")
    avancer(e, "bilan")              # personne ne montre rien : on file, le reste est perdu
    assert len(e["bilan"]["perdus"]) == 4
    sacs = [C._sac(e, i) for i in range(4)]
    assert [x["rempli"] for x in e["bilan"]["lignes"]] == [sacs[0] > sacs[2], False, True, False]
    assert e["points"] == [2 + sacs[0] + 3 * (sacs[0] > sacs[2]), 3, 3 + sacs[2] + 5, 3], "chaque salle bossee est payee"
    for i in range(4):
        agir(e, i, "ca_suivant", 900)
    assert e["phase"] == "salle" and e["coup"] == 1 and e["cible"]["id"] != "banque" and e["sacs"] == [[]] * 4


def innocent():
    """Un innocent fouille est dedommage, ses accusateurs boivent ; egalite de trop : personne."""
    random.seed(2)
    e = C.ca_initialiser(list("ABCDE"), 0)
    e.update(phase="fouille", poches=[2, 0, 0, 0, 0], larcins=[1, 0, 0, 0, 0])
    e["montres"] = [1, 0, 1, 1, 0]
    avancer(e)
    assert e["verdict"]["fouilles"] == [{"joueur": 1, "coupable": False, "magot": 0}]
    assert e["poches"] == [2, K["dedommagement"], 0, 0, 0] and e["verdict"]["boit"] == [1, 0, 1, 1, 0]
    e = C.ca_initialiser(list("ABCDE"), 0)
    e.update(phase="fouille", montres=[1, 0, 1, 0, None])
    avancer(e)
    assert e["verdict"]["fouilles"] == []


def rate():
    """La police arrive avant le partage : poches et objectifs perdus, seul le boulot est paye."""
    random.seed(3)
    e = C.ca_initialiser(list("ABCDEF"), 0, coups=3)
    while e["phase"] != "bilan":
        if e["phase"] == "salle":
            _salle(e, [99] * 3)
            for i in range(6):
                agir(e, i, "ca_placer", obstacle=i % 3)
                agir(e, i, "ca_choisir", choix="servir" if i == 0 else "bosser")
        avancer(e)
    n = len(e["traces"])
    assert e["bilan"]["rate"] and n == 2 and e["points"] == [0] + [n * K["salaire"]] * 5
    assert not any(x["rempli"] for x in e["bilan"]["lignes"]) and all(b == e["doses"]["prison"] for b in e["bilan"]["boit"])


def plans():
    """A toutes les tailles, un plan parfait existe, et chaque force est connue d au moins un joueur."""
    from itertools import product
    for n in range(3, 8):
        for g in range(60):
            random.seed(g)
            e = C.ca_initialiser([str(i) for i in range(n)], 0)
            obs = e["obstacles"]
            assert {k for x in e["indices"] for k in x} == set(range(len(obs)))
            assert any(all(sum(C._force(e, i, o["type"]) for i in range(n) if p[i] == k) >= o["besoin"] for k, o in enumerate(obs))
                       for p in product(range(len(obs)), repeat=n)), (n, g)


def objet():
    random.seed(4)
    e = C.ca_initialiser(list("ABCDEF"), 0)
    assert C.ca_objet(e, 0, 1)[0]["a"] == 0 and len(C.ca_prive(e, 0)["indices"]) == 3
    assert C.ca_objet(e, 0, 1)[0]["msg"]["type"] == "erreur", "deja tout vu : l objet reste en poche"
    avancer(e)
    assert C.ca_objet(e, 1, 1)[0]["msg"]["type"] == "erreur"


def presence():
    """Arrivees, departs, table deserte, temps ecoule."""
    e = C.ca_initialiser(list("ABC"), 0)
    e["points"] = [9, 4, 12]
    C.ca_ajouter_joueur(e, "D", 5)
    assert e["points"][3] == 4 and e["dedans"][3] and e["indices"][3]
    for i in (1, 2, 3):
        C.ca_joueur_parti(e, i, 6)
    avancer(e, "attente")
    assert e["phase"] == "attente"
    C.ca_joueur_revenu(e, 2, 900)
    assert e["phase"] == "salle"
    for k in range(50):              # un telephone qui part et revient sans arret ne fige pas la table
        C.ca_joueur_parti(e, 2, 900 + 2 * k), C.ca_joueur_revenu(e, 2, 901 + 2 * k)
    assert e["fin_phase"] <= 900 + C._D["salle"] + C._D["retour"]
    # Revenu dans une salle ouverte sans lui, il a lui aussi une force a annoncer.
    e["dedans"][1], e["indices"][1] = False, []
    C.ca_joueur_revenu(e, 1, 1090)
    assert e["dedans"][1] and len(e["indices"][1]) == 1
    C.ca_joueur_parti(e, 1, 1095)
    C.ca_joueur_parti(e, 2, 1100)
    avancer(e, "attente")
    avancer(e)
    assert e["phase"] == "fin", "personne ne revient : on classe"
    for phase in ("salle", "obstacles", "fouille", "verdict", "partage", "mains", "bilan"):
        for force in (False, True):
            random.seed(5)
            e = C.ca_initialiser(list("ABCDE"), 0)
            while e["phase"] != phase:
                if e["phase"] == "salle":
                    _salle(e, [1] * 3)
                    for i in range(5):
                        agir(e, i, "ca_placer", obstacle=i % 3), agir(e, i, "ca_choisir", choix="servir" if i > 2 else "bosser")
                if e["phase"] == "partage":
                    for i in range(3):
                        agir(e, i, "ca_montrer", cible=e["table"][i]["id"])
                avancer(e)
            C.ca_ajouter_joueur(e, "F", 1)
            verifier(e)
            assert e["dedans"][5] == (phase == "salle")
            C.ca_arreter(e, force)
            assert (e["phase"] == "fin") == force
            if force and phase == "mains":
                assert sum(e["points"]) > 0, "ce qui est deja pris compte"
            while e["phase"] != "fin":
                avancer(e)
            assert e["coup"] <= 1 and e["final"] and len(e["traces"]) <= 3


# =============================================================
# EQUILIBRE
# =============================================================
def _se_placer(e, malin):
    """Une table qui se parle (malin) : une bonne repartition ; sinon chacun va au hasard."""
    obs, joueurs = e["obstacles"], C._joueurs(e)
    if not malin:
        return {i: random.randrange(len(obs)) for i in joueurs}
    mieux, meilleur = None, -1
    for _ in range(12):              # la table essaie une douzaine d idees, pas toutes
        p = {}
        for i in joueurs:
            siens = [k for k, o in enumerate(obs) if C._force(e, i, o["type"]) == 2]
            p[i] = siens[0] if siens and random.random() < 0.7 else random.randrange(len(obs))
        f = [sum(C._force(e, i, o["type"]) for i in p if p[i] == k) for k, o in enumerate(obs)]
        note = sum(o["valeur"] * min(1, f[k] / o["besoin"]) ** 3 for k, o in enumerate(obs))
        if note > meilleur:
            mieux, meilleur = p, note
    return mieux


def _veut(e, i, vise):
    """Le lot qu il montre : il vise haut, mais evite ceux ou il perdrait et suit son objectif."""
    o, sacs = e["objectifs"][i], [C._sac(e, j) for j in range(e["nb_joueurs"])]
    if not vise:
        return random.choice([C.RIEN] + [x["id"] for x in e["table"]])
    if o and o["id"] == "calme" and e["sacs"][i]:
        return C.RIEN
    notes = {}
    for x in e["table"]:
        notes[x["id"]] = x["valeur"] * random.uniform(0.5, 1.5) + (4 if o and o["id"] == "lot" and o["genre"] == x["genre"] and
                                                                   not C._rempli(e, i) else 0)
    # Avec un sac deja plein, viser le plus gros, c est se le faire prendre.
    if sacs[i] > min(sacs):
        notes = {k: v + random.uniform(0, 4) for k, v in notes.items()}
    return max(notes, key=notes.get)


def _suspect(e, i):
    """Il recoupe les salles : qui etait la quand ca volait ? Il sait aussi ce qu il a fait lui-meme."""
    doute = {j: random.uniform(0, 0.15) for j in C._joueurs(e) if j != i}
    for t in e["traces"]:
        for o in t["obstacles"]:
            for j in o["qui"]:
                if j in doute:
                    doute[j] += o["voleurs"] / len(o["qui"]) if o["voleurs"] else -0.25
    return max(doute, key=doute.get)


def jouer(profils, coups, malins=True, vise=True):
    """profils : la part des salles ou chacun se sert. Rend l etat final, les coups rates et les points a mi-partie."""
    n = len(profils)
    e = C.ca_initialiser([str(i) for i in range(n)], 0, coups)
    e["mesures"], rates, milieu = {}, 0, None
    while e["phase"] != "fin":
        if e["phase"] == "salle":
            if e["salle"] == 0 and e["coup"] == coups // 2:
                milieu = list(e["points"])
            for i, k in _se_placer(e, malins).items():
                agir(e, i, "ca_placer", obstacle=k)
                o = e["objectifs"][i]
                p = 0.8 if vise and o and o["id"] == "klepto" else 0 if vise and o and o["id"] == "martyr" else profils[i]
                agir(e, i, "ca_choisir", choix="servir" if random.random() < p else "bosser")
        elif e["phase"] == "fouille":
            for i in range(n):
                agir(e, i, "ca_montrer", cible=_suspect(e, i))
        elif e["phase"] == "partage":
            for i in range(n):
                agir(e, i, "ca_montrer", cible=_veut(e, i, vise))
        elif e["phase"] == "bilan":
            rates += e["bilan"]["rate"]
            for i, x in enumerate(e["bilan"]["lignes"]):
                if not e["bilan"]["rate"]:
                    e["mesures"].setdefault(e["objectifs"][i]["id"], []).append(x["rempli"])
        avancer(e)
    return e, rates, milieu


def _rang(valeurs, i):
    """0 : premier, 1 : dernier ; les ex aequo partagent."""
    return (sum(v > valeurs[i] for v in valeurs) + (valeurs.count(valeurs[i]) - 1) / 2) / (len(valeurs) - 1)


def _table(n):
    """Des parties ou chacun se sert une salle sur quatre."""
    random.seed(n)
    m, remplis = {x: [] for x in ("passes", "rates", "tours", "points", "bu", "tenus")}, {}
    for _ in range(100):
        e, r, milieu = jouer([0.25] * n, 6)
        m["rates"].append(r / 6)
        m["tenus"].append(e["points"][milieu.index(max(milieu))] == max(e["points"]))
        m["bu"].append(st.mean(e["gorgees"]))
        m["points"].append(st.mean(e["points"]) / 6)
        m["tours"].append(e["tour"])
        m["passes"] += [o["passe"] for t in e["traces"] for o in t["obstacles"]]
        for k, v in e["mesures"].items():
            remplis.setdefault(k, []).extend(v)
    return n, {k: st.mean(v) for k, v in m.items()}, remplis


def _dosage(cas):
    """Le rang moyen de qui se sert dans p des salles, les autres dans un quart."""
    n, p = cas
    random.seed(n * 100 + p * 10)
    return cas, st.mean(_rang(jouer([p] + [0.25] * (n - 1), 6)[0]["points"], 0) for _ in range(220))


def _parler(malins):
    random.seed(9)
    return st.mean(st.mean(jouer([0.1] * 6, 3, malins=malins)[0]["points"]) for _ in range(80))


def equilibre():
    tailles, parts = (3, 4, 6, 8, 12), (0, 0.25, 0.5, 1)
    with Pool() as pool:             # un processus par coeur : sinon, plus d une demi-minute
        tables = pool.map_async(_table, (3, 4, 5, 6, 8, 10, 12), chunksize=1)
        dosages = pool.map_async(_dosage, [(n, p) for n in reversed(tailles) for p in parts], chunksize=1)
        bon, mal = pool.map(_parler, (True, False))
        tables, dosages = tables.get(), dict(dosages.get())
    print("Tables ou chacun se sert une salle sur quatre :")
    remplis = {}
    for n, m, r in tables:
        print(f"  a {n:2} : {m['passes']:.0%} des obstacles passent, {m['rates']:.0%} des coups rates, {m['tours']:.1f} tours de partage, "
              f"{m['points']:.1f} briques par coup, {m['bu']:.1f} gorgees, le premier a mi-partie gagne {m['tenus']:.0%}")
        for k, v in r.items():
            remplis.setdefault(k, []).extend(v)
    valeurs = {k: st.mean(v) * K["objectifs"][k]["points"] for k, v in remplis.items()}
    print("  objectifs remplis, et ce qu ils rapportent en moyenne : " + ", ".join(
        f"{k} {st.mean(remplis[k]):.0%} ({v:.1f})" for k, v in sorted(valeurs.items(), key=lambda x: -x[1])))
    print("  rang moyen selon la part des salles ou l on se sert (0 = toujours premier), les autres a 25 % :")
    for n in tailles:
        print(f"    a {n:2} : " + ", ".join(f"{p:.0%} -> {dosages[n, p]:.2f}" for p in parts))
    print(f"  se parler : {bon:.1f} briques chacun, aller au hasard : {mal:.1f}")
    for n, m, _r in tables:
        assert 0.6 < m["passes"] < 0.95 and m["rates"] < 0.25 and m["tenus"] < 0.75, n
    assert max(valeurs.values()) < 2.6 and min(valeurs.values()) > 0.4, valeurs
    for n in tailles:
        dose = [dosages[n, p] for p in parts[:3]]
        assert max(dose) - min(dose) < 0.2, "un dosage raisonnable ne gagne pas d avance"
        assert dosages[n, 1] > min(dose) - 0.02, "se servir a chaque fois ne doit pas payer"
    assert bon > 1.3 * mal, "cooperer doit payer"


def main():
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    scenario()
    innocent()
    rate()
    plans()
    objet()
    presence()
    equilibre()
    for k in range(nb):
        partie(random.Random(k).randint(C.CA_JOUEURS_MIN, C.CA_JOUEURS_MAX), k)
    print(f"Le Casse : {nb} parties au hasard OK.")


if __name__ == "__main__":
    main()
