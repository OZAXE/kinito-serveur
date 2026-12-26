"""
Essais du Poste-frontiere : parties au hasard (departs, retours, retardataires,
messages absurdes), secrets, chaque regle une par une, puis l equilibre des roles.
Usage : python tests/poste_essai.py [nombre de parties]
"""
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import poste as P
from poste_passeports import CHAMPS, VALEURS, tirer_passeports

PAR_JOUEUR = ("noms", "partis", "suivants", "points", "gorgees", "contrebandes", "passages", "captures", "parfaits")
OUVERTES = ("papiers", "guichet", "courrier", "verdict", "vengeance")      # phases ou tout est encore secret


def verifier(etat):
    json.dumps(etat)
    n, phase, s = etat["nb_joueurs"], etat["phase"], etat["s"]
    for cle in PAR_JOUEUR:
        assert len(etat[cle]) == n, cle
    assert (etat["echeance"] is None) == (phase == "fin"), "une phase sans chrono fige la table"
    assert 1 <= etat["service"] + 1 <= len(etat["ordre"])
    pub = P.po_etat_public(etat, 0)
    if etat["resultat"]:
        assert len(etat["resultat"]["points"]) == len(etat["resultat"]["boit"]) == n
    if s is None or phase not in OUVERTES:
        return
    assert s["douanier"] not in s["file"] and len(s["roles"]) == len(s["file"]) >= 3
    non_fuite(etat, pub)


def non_fuite(etat, pub):
    """Ce que recoit un telephone ne contient que ce que son joueur a le droit de savoir."""
    s, phase = etat["s"], etat["phase"]
    # L etat commun : ni role (sauf les arretes), ni ligne de passeport non verifiee, ni auteur de lettre, ni coche.
    montres = {str(i): s["roles"][str(i)] for i in s["arretes"]} if phase == "vengeance" else {}
    assert pub["roles"] == montres and pub["resultat"] is None
    assert (pub["lettres"] is None) == (phase not in ("verdict", "vengeance"))
    assert not {"trous", "indique", "marquees", "coches", "passeports", "soupcons"} & set(pub)
    brut = json.dumps(pub, ensure_ascii=False)
    vus = {(v["joueur"], v["champ"]) for v in s["verifiees"]}
    for i, p in s["passeports"].items():
        for champ, valeur in p["champs"].items():
            if (int(i), champ) not in vus:
                assert json.dumps(valeur, ensure_ascii=False) not in brut, "une ligne de passeport a fui"
    # Le message prive : son role, son passeport avec ses trous, et les seuls noms permis.
    for i in range(-1, etat["nb_joueurs"] + 1):
        prive = P.po_prive(etat, i)
        role = s["roles"].get(str(i))
        if role is None:
            assert "champs" not in prive and "sait" not in prive
            assert ("coches" in prive) == (i == s["douanier"])
            continue
        assert prive["role"] == role
        vrais = {j for j in s["file"] if s["roles"][str(j)] == "contrebandier"}
        assert set(prive["sait"]) == (vrais if role == "complice" else {s["indique"]} if role == "indic" else set())
        vides = [c["cle"] for c in prive["champs"] if c["valeur"] is None]
        assert sorted(vides) == sorted(s["trous"].get(str(i), [])) and len(vides) == (3 if role == "contrebandier" else 0)
        for c in vides:
            assert json.dumps(s["passeports"][str(i)]["champs"][c]) not in json.dumps(prive)


def partie(n, graine):
    random.seed(graine)
    t = 1000.0
    etat = P.po_initialiser([f"J{i}" for i in range(n)], t, mode=random.choice([None, "court", "tous", "double", "soiree", 3, []]))
    bilans = 0
    for _ in range(9000):
        verifier(etat)
        if etat["phase"] == "fin":
            break
        r, i = random.random(), random.randrange(-1, n + 1)
        avant, version, s = etat["phase"], etat["version"], etat["s"]
        if r < 0.06 and 0 <= i < n:
            if etat["partis"][i]:
                P.po_joueur_revenu(etat, i, t)
            elif random.random() < 0.6:
                P.po_joueur_parti(etat, i, t)
        elif r < 0.065 and n < P.PO_JOUEURS_MAX:
            presents = [etat["points"][j] for j in range(n) if not etat["partis"][j]] or etat["points"]
            P.po_ajouter_joueur(etat, f"J{n}", t)
            n += 1
            assert etat["points"][-1] == min(presents)
        elif r < 0.16:
            t = etat["echeance"] + 0.1
            P.po_expirer(etat, t)
            assert etat["version"] > version
        elif r < 0.17:
            P.po_objet(etat, i)
        elif s:
            file = s["file"]
            m = {"type": random.choice(list(P.PO_ACTIONS) + ["po_rien"]),
                 "service": random.choice([etat["service"] + 1] * 8 + [etat["service"], None]),
                 "joueur": random.choice([s["au_guichet"], s["au_guichet"], 0, None, "x"]),
                 "champ": random.choice(list(CHAMPS) + [None, "nom", 3, []]),
                 "cible": random.choice(file + [None, i, "1", 99, True]),
                 "cibles": random.choice([[], random.sample(file, 1), random.sample(file, 2), [file[0]] * 2, [99], "x", None, [None], file])}
            P.po_action(etat, i, m, t)
        t += random.uniform(0, 2)
        if etat["phase"] == "bilan" and avant != "bilan":
            bilans += 1
    else:
        raise AssertionError("partie figee")
    f = etat["final"]
    assert sorted(f["classement"]) == list(range(n)) and f["gagnants"]
    return bilans


# --- Regles, une par une ---
ROLES = {4: "ckv", 5: "ckvv", 6: "cckvv", 7: "cckivv", 8: "cckivvv", 9: "ccckivvv", 10: "ccckivvvv"}
NOMS_ROLES = {"c": "contrebandier", "k": "complice", "i": "indic", "v": "voyageur"}


def table(n=8, **o):
    """J0 est le Douanier ; la file est J1, J2... avec les roles de ROLES, dans l ordre."""
    e = P.po_initialiser(list("ABCDEFGHIJ"[:n]), 0, **o)
    e["ordre"] = sorted(e["ordre"]) if o.get("mode") not in ("court", "soiree") else [0] + e["ordre"][1:]
    P._ouvrir_service(e, 0)
    s = e["s"]
    s["file"] = s["a_voir"] = list(range(1, n))
    s["a_voir"] = list(s["file"])
    s["roles"] = {str(i + 1): NOMS_ROLES[r] for i, r in enumerate(ROLES[n])}
    s["passeports"] = {str(i): p for i, p in zip(s["file"], tirer_passeports(n - 1))}
    s["trous"] = {str(i): ["metier", "patron", "valise"] for i in s["file"] if s["roles"][str(i)] == "contrebandier"}
    s["indique"] = 1 if "i" in ROLES[n] else None
    verifier(e)
    return e


def dire(e, i, quoi, t=10.0, **m):
    return P.po_action(e, i, {"type": "po_" + quoi, "service": e["service"] + 1, **m}, t)


def refuse(ev):
    return bool(ev) and ev[0]["msg"]["type"] == "erreur"


def jusqu_a(e, phase):
    for _ in range(40):
        if e["phase"] == phase:
            return e
        P.po_expirer(e, e["echeance"])
        verifier(e)
    raise AssertionError(phase)


def essai_roles():
    for n in range(4, 11):
        for g in range(30):
            random.seed(g)
            e = P.po_initialiser([f"J{i}" for i in range(n)], 0)
            compte = sorted(e["s"]["roles"].values())
            assert compte == sorted(NOMS_ROLES[r] for r in ROLES[n])
            assert e["s"]["arrestations"] == compte.count("contrebandier"), "autant d arrestations que de contrebandiers"
            assert compte.count("voyageur") >= 1
    # Chacun est Douanier une fois, et contrebandier a peu pres autant que les autres, sans que ce soit devinable.
    ecarts, premiers = [], 0
    for g in range(300):
        random.seed(g)
        e = P.po_initialiser([f"J{i}" for i in range(8)], 0)
        assert sorted(e["ordre"]) == list(range(8))
        while e["phase"] != "fin":
            P.po_expirer(e, e["echeance"])
        ecarts.append(max(e["contrebandes"]) - min(e["contrebandes"]))
        premiers += max(e["contrebandes"]) >= 5
    assert max(ecarts) <= 5 and premiers < 15, (max(ecarts), premiers)


def essai_passeports():
    for g in range(200):
        random.seed(g)
        ps = tirer_passeports(9)
        for cle in CHAMPS:
            assert len({p["champs"][cle] for p in ps}) == 9, "deux passeports ne partagent rien"
        assert len({p["nom"] for p in ps}) == 9
    for cle, valeurs in VALEURS.items():
        assert len(set(valeurs)) == len(valeurs) >= 18, cle
        assert all(len(v) <= 30 and "—" not in v for v in valeurs), cle


def essai_guichet():
    e = table()
    for i in range(8):
        assert e["phase"] == "papiers"
        dire(e, i, "pret")
    assert e["phase"] == "guichet" and e["s"]["au_guichet"] == 1, "tout le monde pret : on ouvre"
    assert dire(e, 0, "au_suivant", t=11, joueur=1) == [] and e["s"]["au_guichet"] == 1, "double appui : pas tout de suite"
    assert dire(e, 3, "verifier", joueur=1, champ="patron") == [], "le Douanier seul ouvre le registre"
    # Le registre donne la vraie valeur, meme si le passeport du contrebandier est illisible.
    ev = dire(e, 0, "verifier", joueur=1, champ="patron")
    assert ev[0]["a"] is None and ev[0]["msg"]["valeur"] == e["s"]["passeports"]["1"]["champs"]["patron"]
    assert not any(c["valeur"] for c in P.po_prive(e, 1)["champs"] if c["cle"] == "patron"), "son passeport, lui, reste illisible"
    assert dire(e, 0, "verifier", joueur=1, champ="patron") == [] and e["s"]["verifications"] == 1, "deux fois la meme : gratuit"
    dire(e, 0, "au_suivant", t=20, joueur=1)
    assert e["s"]["au_guichet"] == 2
    assert dire(e, 0, "verifier", t=21, joueur=1, champ="metier") == [], "la personne n est plus au guichet"
    dire(e, 0, "verifier", t=21, joueur=2, champ="metier")
    assert refuse(dire(e, 0, "verifier", t=21, joueur=2, champ="duree"))
    # Un absent est rappele une fois, en dernier ; toujours absent, il n est pas interroge.
    P.po_joueur_parti(e, 3, 22)
    P.po_joueur_parti(e, 4, 22)
    vus = [2]
    while e["phase"] == "guichet":
        if e["s"]["au_guichet"] == 7:
            P.po_joueur_revenu(e, 3, 100)
        P.po_expirer(e, e["echeance"])
        if e["phase"] == "guichet":
            vus.append(e["s"]["au_guichet"])
    assert vus == [2, 5, 6, 7, 3] and e["phase"] == "courrier"


def essai_lettres():
    e = jusqu_a(table(), "guichet")
    assert dire(e, 0, "denoncer", cible=1) == [] and not e["s"]["lettres"], "pas le Douanier"
    dire(e, 1, "denoncer", cible=1)
    dire(e, 1, "denoncer", cible=0)
    assert not e["s"]["lettres"], "ni contre soi, ni contre le Douanier"
    dire(e, 5, "denoncer", cible=2)
    dire(e, 5, "denoncer", cible=1)                 # il change d avis
    assert e["s"]["lettres"] == {"5": 1} and P.po_prive(e, 5)["lettre"] == 1
    assert P.po_objet(e, 6) == [] and refuse(P.po_objet(e, 6)) and refuse(P.po_objet(e, 0))
    assert P.po_prive(e, 6)["marquee"] and not P.po_prive(e, 5)["marquee"]
    jusqu_a(e, "courrier")
    for i, c in ((1, 5), (2, None), (3, 5), (4, 1), (6, 5)):
        dire(e, i, "denoncer", cible=c)
    assert e["phase"] == "courrier"
    dire(e, 7, "denoncer", cible=None)
    assert e["phase"] == "verdict", "tout le monde a repondu : on n attend plus"
    assert P.po_etat_public(e, 0)["lettres"] == {"5": 5, "1": 2}, "une lettre a en-tete compte triple"
    dire(e, 7, "denoncer", cible=1)
    assert e["s"]["lettres"]["7"] is None, "trop tard"


def essai_verdict():
    # 1 et 2 contrebandiers, 3 complice, 4 indic (connait 1), 5 6 7 voyageurs.
    e = jusqu_a(table(), "guichet")
    for i, c in ((1, 5), (3, 1), (4, 1), (5, 2), (6, 5)):
        dire(e, i, "denoncer", cible=c)
    jusqu_a(e, "verdict")
    assert refuse(dire(e, 0, "juger", cibles=[1, 2, 3])) and dire(e, 5, "juger", cibles=[1]) == []
    dire(e, 0, "juger", cibles=[1, 5])
    assert e["phase"] == "vengeance" and P.po_etat_public(e, 0)["roles"] == {"1": "contrebandier", "5": "voyageur"}
    assert dire(e, 2, "accuser", cible=4) == [], "un contrebandier en fuite ne dit rien"
    assert dire(e, 1, "accuser", cible=5) == [] and e["phase"] == "vengeance", "pas quelqu un d arrete"
    dire(e, 1, "accuser", cible=4)
    assert e["phase"] == "bilan"
    #            Douanier  1 pris  2 passe  complice  indic repere  5 pris a tort  6  7
    assert e["points"] == [2, 1, 3, 0, 1, 3, 0, 0], e["points"]        # 5 : arrete a tort 2, bonne lettre 1
    assert e["gorgees"] == [2, 3, 0, 0, 2, 0, 1, 0], e["gorgees"]
    assert e["passages"][2] == 1 and e["captures"][0] == 1
    # L indic pas demasque gagne ; un service parfait ; le complice arrete gagne.
    e = jusqu_a(table(), "verdict")
    dire(e, 0, "juger", cibles=[2, 1])
    dire(e, 1, "accuser", cible=7)
    dire(e, 2, "accuser", cible=3)
    assert e["points"] == [6, 0, 0, 0, 2, 0, 0, 0] and e["gorgees"][0] == 0 and e["parfaits"][0] == 1
    e = jusqu_a(table(5), "verdict")
    dire(e, 0, "juger", cibles=[2])
    assert e["phase"] == "bilan" and e["points"] == [-1, 3, 3, 0, 0] and e["gorgees"][:2] == [2, 0]
    # L indic arrete : rien pour lui, et pas de vengeance.
    e = jusqu_a(table(), "verdict")
    dire(e, 0, "juger", cibles=[1, 4])
    assert e["phase"] == "bilan" and e["points"][4] == 0
    # Le Douanier ne valide pas : ce qu il a coche compte. Rien de coche, mais present : personne n est arrete.
    e = jusqu_a(table(), "verdict")
    dire(e, 0, "cocher", cibles=[1])
    assert P.po_prive(e, 0)["coches"] == [1]
    P.po_expirer(e, e["echeance"])
    assert e["s"]["arretes"] == [1]
    e = jusqu_a(table(), "verdict")
    P.po_expirer(e, e["echeance"])
    assert e["points"] == [0, 3, 3, 0, 0, 0, 0, 0] and e["gorgees"][0] == 2


def essai_absences():
    # Le Douanier n est pas la : on l attend, puis un autre prend sa place et il passera plus tard.
    e = table()
    P.po_joueur_parti(e, 0, 5)
    P.po_expirer(e, e["echeance"])
    assert e["phase"] == "papiers" and e["s"]["douanier"] == 0, "on lui laisse quelques secondes"
    P.po_expirer(e, e["echeance"])
    assert e["phase"] == "papiers" and e["service"] == 0 and e["s"]["douanier"] == 1
    assert sorted(e["ordre"]) == list(range(8)) and 0 not in e["s"]["file"]
    # Coupe pendant le verdict sans rien cocher : service annule, personne ne boit.
    e = jusqu_a(table(), "verdict")
    P.po_joueur_parti(e, 0, 5)
    P.po_expirer(e, e["echeance"])
    assert e["resultat"]["annule"] and e["points"] == [0] * 8 == e["gorgees"]
    # Un va-et-vient ne donne pas de temps.
    e = jusqu_a(table(), "courrier")
    fin = e["echeance"]
    for t in range(30):
        P.po_joueur_parti(e, 2, 5)
        P.po_joueur_revenu(e, 2, 5)
    assert e["echeance"] == fin
    # Moins de quatre : on attend, et ca repart au retour.
    e = jusqu_a(table(5), "bilan")
    P.po_joueur_parti(e, 1, 5)
    P.po_joueur_parti(e, 2, 5)
    P.po_expirer(e, e["echeance"])
    assert e["phase"] == "attente" and P.po_prive(e, 0) is None
    P.po_joueur_revenu(e, 2, 6)
    assert e["phase"] == "papiers" and len(e["s"]["file"]) == 3
    e = jusqu_a(table(4), "bilan")
    P.po_joueur_parti(e, 1, 5)
    jusqu_a(e, "attente")
    P.po_ajouter_joueur(e, "Z", 9)
    assert e["phase"] == "papiers"
    # Un retardataire regarde, puis fait la queue, et sera Douanier a son tour.
    e = jusqu_a(table(), "guichet")
    e["points"] = [3, -2, 0, 1, 1, 0, 0, 0]
    P.po_ajouter_joueur(e, "Z", 9)
    assert e["points"][8] == -2 and P.po_prive(e, 8)["role"] is None and e["ordre"][-1] == 8
    jusqu_a(e, "bilan")
    jusqu_a(e, "papiers")
    assert 8 in e["s"]["file"]


def essai_table_debordee():
    """Un joueur remplace pendant son absence revient : onze presents, la partie continue."""
    e = jusqu_a(table(10), "bilan")
    P.po_joueur_parti(e, 9, 1)
    P.po_ajouter_joueur(e, "Z", 1)
    P.po_joueur_revenu(e, 9, 2)
    jusqu_a(e, "papiers")
    assert len(e["s"]["file"]) == 10 and e["s"]["composition"]["voyageur"] == 5


def essai_modes_et_arret():
    assert len(table(8, mode="court")["ordre"]) == 4 and len(table(4, mode="double")["ordre"]) == 8
    assert [len(table(n, mode="soiree")["ordre"]) for n in (4, 6, 8, 10)] == [8, 5, 4, 4]
    e = jusqu_a(table(), "guichet")
    P.po_arreter(e)
    assert e["phase"] == "guichet" and len(e["ordre"]) == 1
    jusqu_a(e, "fin")
    assert e["service"] == 0
    e = table()
    P.po_arreter(e, forcer=True)
    assert e["phase"] == "fin" and not e["final"]["derniers"], "tous a zero : personne n est dernier"
    e = jusqu_a(table(), "guichet")
    assert P.po_action(e, 0, {"type": "po_au_suivant", "service": 2, "joueur": 1}, 50) == [], "un message d un autre service"


def equilibre(n, services=3000, flair=0.7):
    """
    Une table ou chacun joue son role. Le Douanier se fait une idee de chacun,
    juste mais bruitee (flair) ; le complice en fait trop, les voyageurs un
    peu ; chacun denonce son plus gros soupcon une fois sur deux.
    """
    random.seed(n)
    gagne, compte, boit, prises, total = {}, {}, 0, 0, 0
    for _ in range(services):
        e = P.po_initialiser([str(i) for i in range(n)], 0)
        s = e["s"]
        louche = {"contrebandier": 1.0, "complice": 1.2, "voyageur": 0.55, "indic": 0.3}
        signe = {i: louche[s["roles"][str(i)]] * flair for i in s["file"]}
        idee = lambda i: signe[i] + random.gauss(0, 0.6)
        jusqu_a_rapide(e, "guichet")
        for i in s["file"]:
            role = s["roles"][str(i)]
            autres = [j for j in s["file"] if j != i]
            cible = s["indique"] if role == "indic" else max(autres, key=idee)
            if role == "indic" or random.random() < 0.5:
                dire(e, i, "denoncer", cible=cible)
        jusqu_a_rapide(e, "verdict")
        lettres = P._compter_lettres(s)
        note = {i: idee(i) + 0.25 * lettres.get(str(i), 0) for i in s["file"]}
        dire(e, s["douanier"], "juger", cibles=sorted(s["file"], key=lambda i: -note[i])[:s["arrestations"]])
        for i in s["file"]:
            if e["phase"] == "vengeance":
                dire(e, i, "accuser", cible=random.choice([j for j in s["file"] if j not in s["arretes"]]))
        assert e["phase"] == "bilan"
        prises += e["captures"][s["douanier"]]
        total += s["composition"]["contrebandier"]
        boit += sum(e["resultat"]["boit"])
        for i, x in enumerate(e["resultat"]["points"]):
            r = s["roles"].get(str(i), "douanier")
            gagne[r], compte[r] = gagne.get(r, 0) + x, compte.get(r, 0) + 1
    return {r: round(gagne[r] / compte[r], 2) for r in gagne}, round(prises / total, 2), round(boit / services / n, 2)


def jusqu_a_rapide(e, phase):
    while e["phase"] != phase:
        P.po_expirer(e, e["echeance"])


def essai_equilibre():
    for n in range(4, 11):
        points, prises, boit = equilibre(n, 700)
        print(f"   à {n} : {points}, contrebandiers arrêtés {prises:.0%}, {boit} gorgée par joueur et par service")
        assert 0.25 <= prises <= 0.7, "ni impossible, ni gagne d avance"
        assert all(0.1 < x < 2.8 for x in points.values()), "aucun role inutile, aucun ecrasant"


if __name__ == "__main__":
    nb = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    services = sum(partie(4 + g % 7, g) for g in range(nb))
    print(f"{nb} parties au hasard, {services} services finis")
    for essai in (essai_roles, essai_passeports, essai_guichet, essai_lettres, essai_verdict, essai_absences, essai_table_debordee, essai_modes_et_arret,
                  essai_equilibre):
        essai()
        print("ok ", essai.__name__)
    print("Tout est bon.")
