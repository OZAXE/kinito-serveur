"""
Un duel de La Guerre des comptoirs : les cartes, les trois bars, la mise.

Moteur PUR, comme les autres : le duel est un dict JSON, le temps n y entre pas
(comptoirs.py tient les chronos et le tournoi). Chiffres : comptoirs_config.json.

  - Deux cotes (0 et 1), trois bars, six tours. Au tour N on a N pieces.
  - Chacun pose ses cartes en secret (cote["poses"]), puis resoudre() les
    revele : d abord celles de qui mene, l une apres l autre.
  - Gagner deux bars sur trois. Egalite de bars : la force totale departage.
  - La mise : l un propose de doubler, l autre suit ou abandonne (il perd alors
    la mise d AVANT). Qui vient de doubler ne peut plus le refaire avant que
    l autre l ait fait.

Une carte : {"u": numero au hasard, "id", "b": force gagnee ou perdue, "t": tour
ou elle est entree, "c": cachee (Clandestin)}. Le numero ne dit rien de la carte.
"""
import json
import os
import random

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "comptoirs_config.json"), encoding="utf-8") as _f:
    GC_CONFIG = json.load(_f)

CARTES = {c["id"]: c for c in GC_CONFIG["cartes"]}
TOUTES = {**CARTES, "pote": GC_CONFIG["pote"]}
BARS = {b["id"]: b for b in GC_CONFIG["bars"]}
PAQUET = GC_CONFIG["paquet"]
TOURS = GC_CONFIG["tours"]
MULTIPLES = GC_CONFIG["multiples"]
PETITE = 2          # « les cartes a 1 ou 2 pieces »


# =============================================================
# PAQUETS
# =============================================================
def paquet_valide(cartes):
    return (isinstance(cartes, list) and len(cartes) == PAQUET and all(isinstance(c, str) and c in CARTES for c in cartes)
            and len(set(cartes)) == PAQUET)


# =============================================================
# CREATION
# =============================================================
def creer(joueurs, paquets, bars=None):
    """joueurs : les deux index. paquets : leurs douze cartes."""
    numeros = random.sample(range(1000, 10000), 2 * PAQUET)
    d = {
        "joueurs": list(joueurs), "tour": 0, "multiple": 0, "mene": random.randrange(2),
        "bars": list(bars or random.sample(sorted(BARS), 3)), "fermes": [None] * 3,     # tour a partir duquel plus rien n entre
        "peut_doubler": [True, True], "double": None, "double_au_tour": 0, "doubles": [0, 0],
        "cotes": [], "fini": None,
    }
    for c in range(2):
        pioche = [{"u": numeros[c * PAQUET + k], "id": id_, "b": 0} for k, id_ in enumerate(paquets[c])]
        random.shuffle(pioche)
        d["cotes"].append({"pioche": pioche, "main": [], "places": [[], [], []], "poses": [], "pret": False,
                           "pieces": 0, "bonus_pieces": 0, "vues": [], "passes": 0})
        piocher(d, c, GC_CONFIG["main"]["depart"])
    tour_suivant(d)
    return d


def piocher(d, c, n):
    cote = d["cotes"][c]
    for _ in range(n):
        if cote["pioche"] and len(cote["main"]) < GC_CONFIG["main"]["max"]:
            cote["main"].append(dict(cote["pioche"].pop()))


def tour_suivant(d):
    d["tour"] += 1
    for c, cote in enumerate(d["cotes"]):
        cote.update(poses=[], pret=False, pieces=d["tour"] + cote["bonus_pieces"], bonus_pieces=0)
        piocher(d, c, 1)


# =============================================================
# LIRE LE DUEL
# =============================================================
def revele(d, b):
    """Le bar b est-il deja connu ? Un par tour, sur les trois premiers."""
    return b < d["tour"]


def places(d, b):
    return BARS["cave"]["x"] if d["bars"][b] == "cave" and revele(d, b) else GC_CONFIG["places"]


def ouvert(d, b):
    """Peut-on entrer dans ce bar en ce moment ?"""
    if d["fermes"][b] is not None and d["tour"] >= d["fermes"][b]:
        return False
    return not (d["bars"][b] == "travaux" and revele(d, b) and d["tour"] < BARS["travaux"]["x"])


def admet(d, b, id_):
    return not (d["bars"][b] == "club" and revele(d, b) and TOUTES[id_]["cout"] <= PETITE)


def cout(d, b, id_):
    prix = TOUTES[id_]["cout"]
    return max(1, prix - 1) if d["bars"][b] == "happy" and revele(d, b) else prix


def depense(d, c):
    ids = {x["u"]: x["id"] for x in d["cotes"][c]["main"]}
    return sum(cout(d, p["bar"], ids[p["u"]]) for p in d["cotes"][c]["poses"])


def refus_pose(d, c, u, b):
    """Pourquoi la carte u ne peut pas aller au bar b (phrase), ou None."""
    cote = d["cotes"][c]
    carte = next((x for x in cote["main"] if x["u"] == u), None)
    if carte is None or any(p["u"] == u for p in cote["poses"]):
        return "Cette carte n'est pas dans ta main."
    if not ouvert(d, b):
        return "Ce bar est fermé."
    if not admet(d, b, carte["id"]):
        return "Pas de carte à 1 ou 2 pièces au Club privé."
    if len(cote["places"][b]) + sum(p["bar"] == b for p in cote["poses"]) >= places(d, b):
        return "Il n'y a plus de place dans ce bar."
    if depense(d, c) + cout(d, b, carte["id"]) > cote["pieces"]:
        return "Tu n'as pas assez de pièces."
    return None


def forces(d):
    """(forces de chaque carte {u: force}, totaux[bar][cote]). Une carte cachee ne compte pas encore."""
    f, totaux = {}, []
    actifs = []         # par bar : les permanents marchent-ils ?
    for b in range(3):
        actifs.append(not any(x["id"] == "coupure" and not x.get("c") for cote in d["cotes"] for x in cote["places"][b]))
    for b in range(3):
        bar = d["bars"][b] if revele(d, b) else None
        ligne = []
        for cote in d["cotes"]:
            chanteuses = sum(1 for k in range(3) if actifs[k] for x in cote["places"][k] if x["id"] == "chanteuse" and not x.get("c"))
            cartes = [x for x in cote["places"][b] if not x.get("c")]
            djs = sum(x["id"] == "dj" for x in cartes) if actifs[b] else 0
            total, doubles = 0, 0
            for x in cartes:
                fiche = TOUTES[x["id"]]
                v = fiche["force"] + x["b"]
                if fiche["cout"] <= PETITE:
                    v += CARTES["chanteuse"]["x"] * (chanteuses - (x["id"] == "chanteuse" and actifs[b]))
                    if bar == "terrasse":
                        v += BARS["terrasse"]["x"]
                if djs:
                    v += CARTES["dj"]["x"] * (djs - (x["id"] == "dj"))
                if actifs[b]:
                    if x["id"] == "bookmaker":
                        v += CARTES["bookmaker"]["x"] * MULTIPLES[d["multiple"]]
                    elif x["id"] == "patron":
                        doubles += 1
                f[x["u"]] = v
                total += v
            if doubles and total > 0:
                total *= 2 ** doubles
            if bar == "pub" and len(cartes) >= GC_CONFIG["places"]:
                total += BARS["pub"]["x"]
            elif bar == "rooftop" and len(cote["places"][b]) == 1 and cartes:
                total += BARS["rooftop"]["x"]
            ligne.append(total)
        totaux.append(ligne)
    return f, totaux


def qui_mene(d, totaux=None):
    """Le cote devant : bars, puis force totale. None en cas d egalite parfaite."""
    totaux = totaux or forces(d)[1]
    bars = [sum(t[c] > t[1 - c] for t in totaux) for c in range(2)]
    total = [sum(t[c] for t in totaux) for c in range(2)]
    if (bars[0], total[0]) == (bars[1], total[1]):
        return None
    return 0 if (bars[0], total[0]) > (bars[1], total[1]) else 1


# =============================================================
# REVELATION
# =============================================================
class _Pas:
    """Le film de la revelation : une ligne et une photo du plateau par evenement (rien si muet)."""
    def __init__(self, d, muet):
        self.d, self.muet, self.liste = d, muet, []

    def noter(self, genre, texte, c=None, b=None, u=None, u2=None):
        if not self.muet:
            self.liste.append({"genre": genre, "texte": texte, "cote": c, "bar": b, "u": u, "vers": u2, **plateau(self.d)})


def plateau(d):
    """Ce que tout le monde voit des trois bars : une carte cachee n a ni nom ni force."""
    f, totaux = forces(d)
    return {"places": [[[{"u": x["u"], "cachee": True} if x.get("c") else
                         {"u": x["u"], "id": x["id"], "force": f[x["u"]], "b": x["b"]} for x in lot] for lot in cote["places"]]
                       for cote in d["cotes"]], "totaux": totaux}


def _dehors(d, c, b, carte, pas):
    """Une carte quitte le bar pour de bon. Le Relou, lui, revient en main."""
    cote = d["cotes"][c]
    cote["places"][b].remove(carte)
    if carte["id"] == "relou" and len(cote["main"]) < GC_CONFIG["main"]["max"]:
        cote["main"].append({"u": carte["u"], "id": "relou", "b": carte["b"] + CARTES["relou"]["x"]})
        pas.noter("retour", "Le Relou revient en main, plus fort", c, b, carte["u"])


def _bar_suivant(d, c, b, id_):
    for k in (1, 2):
        v = (b + k) % 3
        if ouvert(d, v) and admet(d, v, id_) and len(d["cotes"][c]["places"][v]) < places(d, v):
            return v
    return None


def _visibles(d, c, b, sauf=None):
    return [x for x in d["cotes"][c]["places"][b] if not x.get("c") and x is not sauf]


def _pouvoir(d, c, b, carte, pas, poses):
    """Le pouvoir « a l arrivee » de cette carte. poses : bars ou chaque cote a pose ce tour-ci."""
    id_, x, moi, lui = carte["id"], TOUTES[carte["id"]].get("x"), d["cotes"][c], d["cotes"][1 - c]
    u = carte["u"]
    if id_ == "pickpocket":
        cibles = _visibles(d, 1 - c, b)
        if cibles:
            f = forces(d)[0]
            v = max(cibles, key=lambda k: f[k["u"]])
            v["b"] -= x
            carte["b"] += x
            pas.noter("vol", f"Le Pickpocket vole {x} de force", c, b, u, v["u"])
    elif id_ == "taxi":
        autres = _visibles(d, c, b, carte)
        vers = _bar_suivant(d, c, b, autres[-1]["id"]) if autres else None
        if vers is not None:
            v = autres[-1]
            moi["places"][b].remove(v)
            v["b"] += x
            moi["places"][vers].append(v)
            pas.noter("trajet", f"Le Taxi emmène {TOUTES[v['id']]['titre']}, +{x}", c, vers, v["u"])
    elif id_ == "commere":
        connues = {k["u"] for k in lui["main"]} & set(moi["vues"])
        neuves = [k["u"] for k in lui["main"] if k["u"] not in connues]
        # Les cartes que l autre vient de poser sont deja sur la table.
        moi["vues"] = sorted(connues) + random.sample(neuves, min(x, len(neuves)))
        pas.noter("ragot", "La Commère regarde dans la main d'en face", c, b, u)
    elif id_ == "physio":
        if b in poses[1 - c]:
            carte["b"] += x
            pas.noter("bonus", f"Le Physio l'avait vu venir : +{x}", c, b, u)
    elif id_ == "ardoise":
        moi["bonus_pieces"] += x
        pas.noter("bonus", f"L'Ardoise : +{x} pièce au prochain tour", c, b, u)
    elif id_ == "bande":
        for k in range(3):
            if k != b and ouvert(d, k) and admet(d, k, "pote") and len(moi["places"][k]) < places(d, k):
                # Le numero du pote se deduit de la Bande : rien a cacher.
                pote = {"u": u * 10 + k, "id": "pote", "b": 0, "t": d["tour"]}
                while any(y["u"] == pote["u"] for y in moi["places"][k]):       # Scene ouverte : deux fois
                    pote["u"] += 100000
                moi["places"][k].append(pote)
        pas.noter("bande", "La Bande s'éparpille dans les autres bars", c, b, u)
    elif id_ == "inspecteur":
        cibles = _visibles(d, 1 - c, b)
        for v in cibles:
            v["b"] -= x
        if cibles:
            pas.noter("malus", f"L'Inspecteur sanctionne : -{x} pour tout le monde en face", c, b, u)
    elif id_ == "cuistot":
        autres = _visibles(d, c, b, carte)
        if autres:
            for v in autres:
                carte["b"] += max(0, TOUTES[v["id"]]["force"] + v["b"]) + x
            pas.noter("cuisine", f"Le Cuistot passe {len(autres)} carte{'s' if len(autres) > 1 else ''} à la casserole", c, b, u)
            for v in autres:
                _dehors(d, c, b, v, pas)
    elif id_ == "sosie":
        cibles = _visibles(d, 1 - c, b)
        if cibles:
            f = forces(d)[0]
            gain = max(0, max(f[k["u"]] for k in cibles)) + x
            carte["b"] += gain
            pas.noter("bonus", f"Le Sosie copie la plus forte d'en face : +{gain}", c, b, u)
    elif id_ == "videur":
        cibles = _visibles(d, 1 - c, b)
        if cibles:
            f = forces(d)[0]
            v = min(cibles, key=lambda k: f[k["u"]])
            pas.noter("dehors", f"Le Videur sort {TOUTES[v['id']]['titre']}", c, b, u, v["u"])
            _dehors(d, 1 - c, b, v, pas)
    elif id_ == "barmaid":
        avant = len(moi["main"])
        piocher(d, c, x)
        pas.noter("pioche", f"La Barmaid : {len(moi['main']) - avant} carte(s) de plus en main", c, b, u)
    elif id_ == "anniversaire":
        for lot in moi["places"]:
            for v in lot:
                if v is not carte and not v.get("c"):
                    v["b"] += x
        pas.noter("fete", f"C'est l'Anniversaire : +{x} pour toutes ses cartes", c, b, u)
    elif id_ == "fermeture":
        d["fermes"][b] = d["tour"] + 1
        pas.noter("ferme", "Fermeture administrative : ce bar ferme ce soir", c, b, u)
    elif id_ == "voisin":
        f = forces(d)[0]
        for k in (1 - c, c):
            for v in _visibles(d, k, b, carte):
                if f[v["u"]] <= x:
                    pas.noter("dehors", f"Le Voisin vire {TOUTES[v['id']]['titre']}", c, b, u, v["u"])
                    _dehors(d, k, b, v, pas)
    elif id_ == "tournee":
        f = forces(d)[0]
        for k in range(3):
            lot = _visibles(d, c, k)
            if k != b and lot:
                min(lot, key=lambda v: f[v["u"]])["b"] += x
        pas.noter("fete", f"Tournée générale : +{x} dans les autres bars", c, b, u)


def _arriver(d, c, b, carte, pas, poses):
    """La carte, deja a sa place, se montre et joue son pouvoir."""
    carte.pop("c", None)
    if d["bars"][b] == "tripot":
        carte["b"] += random.randint(0, 3)
    pas.noter("carte", TOUTES[carte["id"]]["titre"], c, b, carte["u"])
    for v in d["cotes"][c]["places"][b]:
        if v["id"] == "stagiaire" and v is not carte and not v.get("c"):
            v["b"] += CARTES["stagiaire"]["x"]
    if TOUTES[carte["id"]]["quand"] == "arrivee" and d["bars"][b] != "vestiaire":
        for _ in range(2 if d["bars"][b] == "scene" else 1):
            _pouvoir(d, c, b, carte, pas, poses)


def resoudre(d, muet=False):
    """
    Revele les poses du tour, fait bouger les cartes, et passe au tour suivant (ou
    conclut). Rend le film : une liste de photos publiques, dans l ordre.
    """
    pas = _Pas(d, muet)
    ordre = (d["mene"], 1 - d["mene"])
    entrees, bars_poses = [], [{p["bar"] for p in cote["poses"]} for cote in d["cotes"]]
    for c in ordre:
        cote = d["cotes"][c]
        cote["passes"] = 0 if cote["poses"] or cote["pret"] else cote["passes"] + 1
        for p in cote["poses"]:
            carte = next(x for x in cote["main"] if x["u"] == p["u"])
            cote["main"].remove(carte)
            carte.update(t=d["tour"], c=True)
            entrees.append((c, p["bar"], carte))
        cote["poses"] = []
    # Tout est pose face cachee, puis se retourne une carte a la fois.
    for c, b, carte in entrees:
        d["cotes"][c]["places"][b].append(carte)
    if entrees:
        pas.noter("pose", "Les cartes sont posées")
    for c, b, carte in entrees:
        if d["bars"][b] == "clandestin":
            pas.noter("cachee", "Une carte entre au Clandestin, face cachée", c, b, carte["u"])
        elif carte in d["cotes"][c]["places"][b]:
            _arriver(d, c, b, carte, pas, bars_poses)
    # Les Fetards des tours d avant changent de bar.
    for c in ordre:
        partants = [(b, x) for b in range(3) for x in d["cotes"][c]["places"][b]
                    if x["id"] == "fetard" and not x.get("c") and x["t"] < d["tour"]]
        for b, x in partants:
            vers = _bar_suivant(d, c, b, "fetard")
            if vers is not None:
                d["cotes"][c]["places"][b].remove(x)
                x["b"] += CARTES["fetard"]["x"]
                d["cotes"][c]["places"][vers].append(x)
                pas.noter("trajet", "Le Fêtard change de bar", c, vers, x["u"])
    if d["tour"] >= TOURS:
        _ouvrir_clandestin(d, ordre, pas, bars_poses)
        _conclure(d)
    else:
        mene = qui_mene(d)
        d["mene"] = random.randrange(2) if mene is None else mene
        tour_suivant(d)
    return pas.liste


def _ouvrir_clandestin(d, ordre, pas, poses):
    if "clandestin" not in d["bars"]:
        return
    b = d["bars"].index("clandestin")
    file = sorted(((x["t"], k, c, x) for k, c in enumerate(ordre) for x in d["cotes"][c]["places"][b] if x.get("c")), key=lambda e: e[:2])
    for _, _, c, x in file:
        if x in d["cotes"][c]["places"][b]:
            _arriver(d, c, b, x, pas, poses)


def _conclure(d):
    totaux = forces(d)[1]
    d["fini"] = {"gagnant": qui_mene(d, totaux), "comment": "bars",
                 "bars": [None if t[0] == t[1] else int(t[1] > t[0]) for t in totaux]}


# =============================================================
# LA MISE
# =============================================================
def refus_double(d, c):
    if d["double"] is not None:
        return "Un double est déjà proposé."
    if d["multiple"] + 1 >= len(MULTIPLES):
        return "La mise est au maximum."
    if not d["peut_doubler"][c]:
        return "Tu as déjà doublé : c'est à l'autre de relancer."
    if d["double_au_tour"] == d["tour"]:
        return "Un seul double par tour."
    return None


def proposer(d, c):
    d["double"] = c
    d["double_au_tour"] = d["tour"]


def suivre(d):
    c = d["double"]
    d["multiple"] += 1
    d["doubles"][c] += 1
    d["peut_doubler"] = [c != 0, c != 1]
    d["double"] = None


def abandonner(d, c, comment="abandon"):
    """c perd la mise du moment (celle d avant le double, s il refuse de suivre)."""
    d["double"] = None
    d["fini"] = {"gagnant": 1 - c, "comment": comment, "bars": None}


def copie(d):
    """Copie rapide, pour les bots qui essaient des coups. Les cartes des pioches sont partagees : ne pas les modifier."""
    n = dict(d)
    n["fermes"], n["peut_doubler"], n["doubles"] = list(d["fermes"]), list(d["peut_doubler"]), list(d["doubles"])
    n["cotes"] = [{**cote, "pioche": list(cote["pioche"]), "main": [dict(x) for x in cote["main"]],
                   "places": [[dict(x) for x in lot] for lot in cote["places"]], "poses": list(cote["poses"]),
                   "vues": list(cote["vues"])} for cote in d["cotes"]]
    return n
