"""
Le cerveau des bots de La Guerre des comptoirs, qui sert aussi a equilibrer les
cartes (tests/comptoirs_essai.py). PUR. Il ne lit que ce que son joueur voit : le
plateau public, sa main, et les cartes que la Commere lui a montrees. Ce que
l autre va poser est tire au hasard parmi les cartes qu on ne lui connait pas.

Methode : essayer tous ses coups possibles contre quelques reponses imaginees,
et garder celui qui donne la meilleure chance de tenir deux bars sur trois.
"""
import math
import random

from comptoirs_duel import CARTES, GC_CONFIG, MULTIPLES, PAQUET, TOURS, TOUTES, admet, copie, cout, forces, ouvert, places, resoudre

COUPS_MAX = 70

# Ce qu une carte promet pour les tours suivants, que le plateau du moment ne montre pas (par tour restant).
AVENIR = {"stagiaire": 0.6, "fetard": 1.0, "chanteuse": 0.7, "dj": 1.2, "ardoise": 0.7, "relou": 0.2, "barmaid": 0.6,
          "patron": 1.0, "fermeture": 0.5}


def _aveugle(d, c):
    """Le duel vu par c : la main, les poses et les cartes cachees d en face sont remplacees par du hasard."""
    n = copie(d)
    lui = n["cotes"][1 - c]
    vues = set(lui_vues(d, c))
    connues = {x["id"] for lot in lui["places"] for x in lot if not x.get("c")} | {x["id"] for x in lui["main"] if x["u"] in vues}
    inconnues = [k for k in CARTES if k not in connues]
    random.shuffle(inconnues)

    def tirer(maxi=9):
        k = next((k for k, id_ in enumerate(inconnues) if CARTES[id_]["cout"] <= maxi), None)
        return "pilier" if k is None else inconnues.pop(k)
    for lot in lui["places"]:
        for x in lot:
            if x.get("c"):
                x["id"], x["b"] = tirer(x["t"]), 0
    lui["poses"] = []
    for x in lui["main"]:
        if x["u"] not in vues:
            x["id"], x["b"] = tirer(), 0
    # Des cartes neuves : copie() partage celles des pioches avec le vrai duel.
    lui["pioche"] = [{**x, "id": tirer()} for x in lui["pioche"]]
    # Sa propre pioche : il en connait les cartes, pas l ordre.
    random.shuffle(n["cotes"][c]["pioche"])
    return n


def lui_vues(d, c):
    return d["cotes"][c]["vues"]


def _coups(d, c, plafond=COUPS_MAX):
    """Des listes de poses possibles, de la plus chere a la moins chere (melangees a prix egal)."""
    cote = d["cotes"][c]
    libres = [places(d, b) - len(cote["places"][b]) if ouvert(d, b) else 0 for b in range(3)]
    main = sorted(cote["main"], key=lambda x: -CARTES[x["id"]]["cout"])
    coups = []

    def explorer(k, reste, libres, poses, total):
        if len(coups) > 4000:
            return
        if k == len(main):
            coups.append((total, random.random(), poses))
            return
        x = main[k]
        for b in range(3):
            if libres[b] > 0 and admet(d, b, x["id"]):
                prix = cout(d, b, x["id"])
                if prix <= reste:
                    suite = list(libres)
                    suite[b] -= 1
                    explorer(k + 1, reste - prix, suite, poses + [{"u": x["u"], "bar": b}], total + CARTES[x["id"]]["cout"])
        explorer(k + 1, reste, libres, poses, total)
    explorer(0, cote["pieces"], libres, [], 0)
    coups.sort(key=lambda e: (-e[0], e[1]))
    haut = coups[0][0]
    garde = [e[2] for e in coups if e[0] >= haut - 1][:plafond]
    # Quelques coups moins chers : garder une carte pour plus tard est parfois mieux.
    reste = [e[2] for e in coups if e[0] < haut - 1]
    garde += random.sample(reste, min(len(reste), plafond // 5))
    return garde


def _reponse(d, c):
    """Des poses au hasard, mais qui depensent bien, pour le cote c."""
    cote = d["cotes"][c]
    libres = [places(d, b) - len(cote["places"][b]) if ouvert(d, b) else 0 for b in range(3)]
    reste, poses = cote["pieces"], []
    main = list(cote["main"])
    random.shuffle(main)
    if random.random() < 0.7:
        main.sort(key=lambda x: -CARTES[x["id"]]["cout"])
    for x in main:
        choix = [b for b in range(3) if libres[b] > 0 and admet(d, b, x["id"]) and cout(d, b, x["id"]) <= reste]
        if choix:
            b = random.choice(choix)
            libres[b] -= 1
            reste -= cout(d, b, x["id"])
            poses.append({"u": x["u"], "bar": b})
    return poses


def chance(d, c):
    """La chance estimee de c de gagner, au vu du plateau (0 a 1)."""
    if d["fini"]:
        g = d["fini"]["gagnant"]
        return 0.5 if g is None else float(g == c)
    totaux = forces(d)[1]
    reste = TOURS - d["tour"] + 1
    large = 1.6 + 1.7 * reste
    p, ecart = [], 0
    for b in range(3):
        diff = totaux[b][c] - totaux[b][1 - c]
        for k, signe in ((c, 1), (1 - c, -1)):
            for x in d["cotes"][k]["places"][b]:
                if not x.get("c"):
                    diff += signe * AVENIR.get(x["id"], 0) * (reste - 1)
        # Un bar ferme est presque joue.
        l = 1.0 if not ouvert(d, b) and d["fermes"][b] is not None else large
        ecart += diff
        p.append(1 / (1 + math.exp(-diff / l * 1.7)))
    a, b, e = p
    deux = a * b * (1 - e) + a * e * (1 - b) + b * e * (1 - a) + a * b * e
    pieces = 0.012 * (len(d["cotes"][c]["main"]) - len(d["cotes"][1 - c]["main"]))
    return min(1.0, max(0.0, deux + 0.002 * ecart + pieces))


def jouer(d, c, essais=3, plafond=COUPS_MAX):
    """Les meilleures poses trouvees pour c, et leur chance estimee."""
    if not d["cotes"][c]["main"]:
        return [], chance(d, c)
    mondes = []
    for _ in range(essais):
        m = _aveugle(d, c)
        m["cotes"][1 - c]["poses"] = _reponse(m, 1 - c)
        mondes.append(m)
    meilleur, note = [], -1.0
    for poses in _coups(d, c, plafond):
        total = 0.0
        for m in mondes:
            n = copie(m)
            n["cotes"][c]["poses"] = poses
            resoudre(n, muet=True)
            total += chance(n, c)
        total = total / len(mondes) + random.uniform(0, 0.015)
        if total > note:
            meilleur, note = poses, total
    return meilleur, note


def suit(p, d):
    """Suivre un double ? Perdre 1 pour sur, ou jouer 2 : des qu on a plus d une chance sur quatre."""
    return p > 0.27


def double(p, d):
    """Proposer de doubler : favori, sans que l autre ait une bonne raison de fuir."""
    return p > 0.68 and d["multiple"] + 1 < len(MULTIPLES)


def paquet_au_hasard():
    """Un paquet jouable : une vraie courbe de couts, pas douze grosses cartes."""
    while True:
        p = random.sample(sorted(CARTES), PAQUET)
        couts = [CARTES[k]["cout"] for k in p]
        if sum(x <= 2 for x in couts) >= 4 and sum(x >= 5 for x in couts) in (2, 3, 4):
            return p


def modele():
    return list(random.choice(GC_CONFIG["paquets"])["cartes"])
