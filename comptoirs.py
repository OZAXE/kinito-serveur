"""
Moteur de regles de La Guerre des comptoirs (duels de cartes, prefixe gc_) : le
tournoi autour des duels. Le duel lui-meme est dans comptoirs_duel.py.

Meme principe que pacte.py : moteur PUR, sans reseau ni horloge implicite (le
temps est passe en parametre). Chaque action prend l etat (un dict serialisable
en JSON) et renvoie la liste des messages a envoyer, au format {"a": index ou
None pour tous, "msg": {...}}. jeux/comptoirs.py diffuse gc_etat (public) et
gc_prive (sa main, son paquet) apres chaque action acceptee.

Regles :
  - Phase « compo » : chacun choisit ses douze cartes parmi vingt-six, en secret.
  - Phase « duels » : tout le monde joue en meme temps, deux par deux. Chaque duel
    a son propre chrono. Table impaire : celui qui reste parie sur un duel, et
    c est chacun son tour. Les duels finis regardent les autres.
  - Le gagnant marque la mise du duel, le perdant la boit. Doubler fait boire et
    marquer deux fois plus.
  - Aux duels suivants, on affronte quelqu un d autre, de niveau proche si possible.
  - Un joueur parti perd son duel par forfait au bout de deux tours sans rien poser.
"""
import random

import comptoirs_duel as duel
import suivi
from comptoirs_duel import GC_CONFIG, MULTIPLES
from doses import lire_doses
from scrutin import rallonge

GC_JOUEURS_MIN = GC_CONFIG["joueurs"]["min"]
GC_JOUEURS_MAX = GC_CONFIG["joueurs"]["max"]
_D = GC_CONFIG["delais"]
_NIVEAUX = GC_CONFIG["niveaux"]
_P = GC_CONFIG["points"]


# =============================================================
# OUTILS
# =============================================================
def _tous(msg):
    return {"a": None, "msg": msg}


def _erreur(i, texte):
    return [{"a": i, "msg": {"type": "erreur", "message": texte}}]


def _entier(v, maxi):
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v < maxi


def _presents(etat):
    return [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i]]


def _ma_place(etat, i):
    """(numero du duel, cote) du joueur i, ou (None, None) s il ne joue pas cette fois."""
    if etat["phase"] in ("duels", "bilan"):
        for k, d in enumerate(etat["duels"]):
            if i in d["joueurs"]:
                return k, d["joueurs"].index(i)
    return None, None


def _paquet_modele():
    return list(random.choice(GC_CONFIG["paquets"])["cartes"])


# =============================================================
# CREATION
# =============================================================
def gc_initialiser(noms, maintenant, duels=None, doses=None, niveau=None):
    n = len(noms)
    if not isinstance(niveau, str) or niveau not in _NIVEAUX:
        niveau = GC_CONFIG["niveau_defaut"]
    if not _entier(duels, 100) or duels not in GC_CONFIG["duels"]["choix"]:
        duels = GC_CONFIG["duels"]["defaut"]
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "nb_manches": duels,
        "manche": 0,
        "phase": "compo",
        "paquets": [_paquet_modele() for _ in range(n)],    # SECRET
        "prets": [False] * n,
        "duels": [],                 # mains, pioches, poses : SECRET
        "paris": {},                 # str(joueur) -> {"duel", "cote", "bon"}
        "suivants": [False] * n,
        "points": [0] * n,
        "gorgees": [0] * n,
        "victoires": [0] * n,
        "ecarts": [0] * n,           # force d avance cumulee, pour departager
        "flambes": [0] * n,          # duels gagnes avec une mise doublee
        "plus_gros": [0] * n,        # la plus grosse mise gagnee
        "fois_libre": [0] * n,
        "rencontres": {},            # "a-b" -> nombre de duels
        "niveau": niveau,
        "doses": lire_doses(_NIVEAUX[niveau], {"doses": doses}),
        "final": None,
        "fin_compo": None,
        "echeance": None,            # celle de la phase ; chaque duel a la sienne
        "message": "",
    }
    _composer(etat, maintenant)
    return etat


def _composer(etat, maintenant):
    n = etat["nb_joueurs"]
    etat.update(duels=[], paris={}, prets=[False] * n, suivants=[False] * n)
    if len(_presents(etat)) < 2:
        etat.update(phase="attente", echeance=maintenant + _D["attente"],
                    message="Il faut être deux pour un duel. On attend du monde.")
        return
    premiere = etat["manche"] == 0
    etat["phase"] = "compo"
    etat["fin_compo"] = etat["echeance"] = maintenant + _D["compo" if premiere else "compo_suite"]
    etat["message"] = "Choisis tes 12 cartes." if premiere else "Tu peux changer des cartes avant le prochain duel."


def _tirer(etat, presents):
    """Les duels : on evite de rejouer contre le meme, puis on rapproche les scores. Rend (paires, joueur libre)."""
    ici, libre = list(presents), None
    if len(ici) % 2:
        moins = min(etat["fois_libre"][i] for i in ici)
        libre = random.choice([i for i in ici if etat["fois_libre"][i] == moins])
        ici.remove(libre)
    meilleur, paires = None, []
    for _ in range(200):
        random.shuffle(ici)
        essai = [ici[k:k + 2] for k in range(0, len(ici), 2)]
        prix = sum(50 * etat["rencontres"].get(_cle(a, b), 0) + abs(etat["points"][a] - etat["points"][b]) for a, b in essai)
        if meilleur is None or prix < meilleur:
            meilleur, paires = prix, essai
    return paires, libre


def _cle(a, b):
    return f"{min(a, b)}-{max(a, b)}"


def _lancer_duels(etat, maintenant):
    presents = _presents(etat)
    if len(presents) < 2:
        _composer(etat, maintenant)
        return
    paires, libre = _tirer(etat, presents)
    etat["duels"] = []
    for a, b in paires:
        d = duel.creer([a, b], [etat["paquets"][a], etat["paquets"][b]])
        d.update(limite=maintenant + _D["tour"] + _D["film"], echeance=None, reponse=None, film=0, film_fin=0, gains=None, boit=None,
                 tenus=[None] * 3, prise=None)
        d["echeance"] = d["limite"]
        etat["duels"].append(d)
        etat["rencontres"][_cle(a, b)] = etat["rencontres"].get(_cle(a, b), 0) + 1
    if libre is not None:
        etat["fois_libre"][libre] += 1
    etat.update(phase="duels", echeance=None, message="Deux bars sur trois, et c'est gagné.")


# =============================================================
# ETATS ENVOYES
# =============================================================
def _duel_public(etat, d, maintenant):
    echeance = d["reponse"] if d["double"] is not None else d["echeance"]
    return {
        "joueurs": d["joueurs"],
        "tour": d["tour"],
        "multiple": MULTIPLES[d["multiple"]],
        # Un bar pas encore ouvert au public reste un mystere.
        "bars": [id_ if duel.revele(d, b) else None for b, id_ in enumerate(d["bars"])],
        "ouverts": [duel.ouvert(d, b) for b in range(3)],
        "mene": d["mene"],
        "double": d["double"],
        "peut_doubler": [duel.refus_double(d, c) is None and not etat["partis"][d["joueurs"][1 - c]] and not d["fini"] for c in range(2)],
        "mains": [len(cote["main"]) for cote in d["cotes"]],
        "prets": [cote["pret"] for cote in d["cotes"]],
        **duel.plateau(d),
        "fini": d["fini"],
        "gains": d["gains"],
        "boit": d["boit"],
        # Les bars pris au tour d avant, et ce que ca a fait boire : la page l annonce.
        "prise": d["prise"],
        "delai": None if echeance is None or d["fini"] else max(0, round(echeance - maintenant)),
    }


def gc_etat_public(etat, maintenant):
    return {
        "type": "gc_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": etat["phase"],
        "manche": min(etat["manche"] + 1, etat["nb_manches"]),
        "nb_manches": etat["nb_manches"],
        "tours": duel.TOURS,
        "prets": etat["prets"],
        "suivants": etat["suivants"],
        "duels": [_duel_public(etat, d, maintenant) for d in etat["duels"]],
        "paris": etat["paris"],
        "pari_jusqu_au_tour": GC_CONFIG["pari_jusqu_au_tour"],
        "bareme": _P,
        "points": etat["points"],
        "victoires": etat["victoires"],
        "gorgees": etat["gorgees"],
        "niveau": etat["niveau"],
        "doses": etat["doses"],
        "final": etat["final"],
        "delai": None if etat["echeance"] is None else max(0, round(etat["echeance"] - maintenant)),
        "message": etat["message"],
    }


def gc_regles():
    """Les fiches des cartes et des bars : la page n en recopie aucune."""
    return {k: GC_CONFIG[k] for k in ("cartes", "pote", "bars", "paquets", "paquet", "places", "multiples")}


def gc_prive(etat, i):
    """Ce que seul le joueur i sait : son paquet, sa main, ses poses, et ce que la Commere a vu."""
    k, c = _ma_place(etat, i)
    r = {"type": "gc_prive", "index": i, "manche": etat["manche"] + 1, "paquet": etat["paquets"][i], "duel": k, "cote": c, "jeu": None}
    if k is not None and not etat["duels"][k]["fini"]:
        d = etat["duels"][k]
        moi, lui = d["cotes"][c], d["cotes"][1 - c]
        r["jeu"] = {
            "tour": d["tour"], "main": moi["main"], "poses": moi["poses"], "pieces": moi["pieces"], "pret": moi["pret"],
            "pioche": sorted(x["id"] for x in moi["pioche"]),       # quelles cartes restent, pas leur ordre
            "vues": [x for x in lui["main"] if x["u"] in moi["vues"]],
            # Au Clandestin, on se souvient des siennes.
            "cachees": {str(x["u"]): x["id"] for lot in moi["places"] for x in lot if x.get("c")},
        }
    return r


# =============================================================
# DEROULEMENT DES DUELS
# =============================================================
def _resoudre(etat, k, ev, maintenant):
    d = etat["duels"][k]
    tour = d["tour"]
    pas = duel.resoudre(d)
    if not d["fini"]:
        limites = GC_CONFIG["forfait_tours"]
        hors = [cote["passes"] >= limites["absent" if etat["partis"][d["joueurs"][c]] else "muet"] for c, cote in enumerate(d["cotes"])]
        if all(hors):
            d["fini"] = {"gagnant": duel.qui_mene(d), "comment": "forfait", "bars": None}
        elif any(hors):
            duel.abandonner(d, hors.index(True), "forfait")
    d["film"] = _D["film"] + _D["pas"] * len(pas)
    d["film_fin"] = maintenant + d["film"]
    ev.append(_tous({"type": "gc_film", "duel": k, "manche": etat["manche"] + 1, "tour": tour, "pas": pas, "duree": d["film"]}))
    if d["fini"]:
        _verdict(etat, k, maintenant)
        return
    _bars_pris(etat, k, tour)
    d["limite"] = d["echeance"] = maintenant + d["film"] + _D["tour_fin" if d["tour"] == duel.TOURS else "tour"]
    _presser(etat, d, maintenant)


def _bars_pris(etat, k, tour):
    """
    Passer devant dans un bar fait boire l autre (et ceux qui ont parie sur lui). Un bar a
    egalite reste a son dernier meneur. Pas au dernier tour : la on boit la mise.
    """
    d = etat["duels"][k]
    pris = [[], []]              # par cote : les bars qu il vient de prendre
    for b, (x, y) in enumerate(duel.forces(d)[1]):
        meneur = None if x == y else int(y > x)
        if meneur is not None and meneur != d["tenus"][b]:
            d["tenus"][b] = meneur
            pris[meneur].append(b)
    dose = etat["doses"]["prise"]
    boit = [0 if etat["partis"][i] else dose * len(pris[1 - c]) for c, i in enumerate(d["joueurs"])]
    for c, i in enumerate(d["joueurs"]):
        etat["gorgees"][i] += boit[c]
    for i, p in etat["paris"].items():
        if p["duel"] == k and not etat["partis"][int(i)]:
            etat["gorgees"][int(i)] += dose * len(pris[1 - p["cote"]])
    d["prise"] = {"tour": tour, "pris": pris, "boit": boit}


def _verdict(etat, k, maintenant):
    """Le duel est joue : points, gorgees, et les paris poses dessus."""
    d = etat["duels"][k]
    m, g = MULTIPLES[d["multiple"]], d["fini"]["gagnant"]
    if g is None:
        gains, boit = [_P["egalite"]] * 2, [etat["doses"]["egalite"]] * 2
    else:
        gains, boit = [0, 0], [0, 0]
        gains[g], boit[1 - g] = _P["mise"] * m, etat["doses"]["mise"] * m
        i = d["joueurs"][g]
        etat["victoires"][i] += 1
        etat["flambes"][i] += d["multiple"] > 0
        etat["plus_gros"][i] = max(etat["plus_gros"][i], gains[g])
    totaux = duel.forces(d)[1]
    for c, i in enumerate(d["joueurs"]):
        if etat["partis"][i]:
            boit[c] = 0
        etat["points"][i] += gains[c]
        etat["gorgees"][i] += boit[c]
        etat["ecarts"][i] += sum(t[c] - t[1 - c] for t in totaux)
    for i, p in etat["paris"].items():
        if p["duel"] == k:
            p["bon"] = None if g is None else p["cote"] == g
            if p["bon"]:
                etat["points"][int(i)] += _P["pari"]
            elif g is not None and not etat["partis"][int(i)]:
                etat["gorgees"][int(i)] += etat["doses"]["pari_rate"]
    d.update(gains=gains, boit=boit, echeance=None, reponse=None)
    if all(x["fini"] for x in etat["duels"]):
        # Le film d un autre duel, fini juste avant celui-ci, tourne peut-etre encore.
        etat["echeance"] = max(maintenant + d["film"], *(x["film_fin"] for x in etat["duels"])) + _D["verdict"]


def _presser(etat, d, maintenant):
    """Les deux sont prets (ou l un est parti) : on n attend pas la fin du chrono."""
    if d["fini"] or d["double"] is not None:
        return
    prets = [cote["pret"] for cote in d["cotes"]]
    partis = [etat["partis"][i] for i in d["joueurs"]]
    if all(prets):
        d["echeance"] = min(d["limite"], maintenant + _D["scelle"])
    elif all(p or q for p, q in zip(prets, partis)):
        d["echeance"] = min(d["limite"], max(maintenant, d["film_fin"]) + _D["absent"])
    else:
        d["echeance"] = d["limite"]


def _bilan(etat, maintenant):
    etat["phase"] = "bilan"
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    derniere = etat["manche"] + 1 >= etat["nb_manches"]
    etat["message"] = "Le dernier duel est joué." if derniere else "Au prochain duel, tu changes d'adversaire." if etat["nb_joueurs"] > 2 else "La revanche arrive."
    etat["echeance"] = maintenant + (_D["bilan"] if _presents(etat) else _D["bilan_absent"])


def _manche_suivante(etat, ev, maintenant):
    etat["manche"] += 1
    if etat["manche"] >= etat["nb_manches"]:
        _terminer(etat, ev)
    else:
        _composer(etat, maintenant)


def gc_ordre(etat, i):
    """Le classement : les points, puis les duels gagnes, puis la force d avance, puis le moins de gorgees."""
    return (-etat["points"][i], -etat["victoires"][i], -etat["ecarts"][i], etat["gorgees"][i])


def _terminer(etat, ev):
    n = etat["nb_joueurs"]
    ordre = {i: gc_ordre(etat, i) for i in range(n)}
    classement = sorted(range(n), key=lambda i: (ordre[i], i))
    gagnants = [i for i in range(n) if ordre[i] == ordre[classement[0]]]
    pire = ordre[classement[-1]]
    derniers = [] if len(gagnants) == n else [i for i in range(n) if ordre[i] == pire]
    for i in derniers:
        etat["gorgees"][i] += etat["doses"]["fin_dernier"]
    haut = max(etat["plus_gros"])
    etat["final"] = {
        "classement": classement,
        "gagnants": gagnants,
        "derniers": [{"joueur": i, "boit": etat["doses"]["fin_dernier"]} for i in derniers],
        "flambeurs": [i for i in range(n) if haut > _P["mise"] and etat["plus_gros"][i] == haut],
        "plus_gros": haut,
    }
    etat.update(phase="fin", echeance=None,
                message="Le roi du quartier : " + ", ".join(etat["noms"][i] for i in gagnants) + " !")
    ev.append(_tous({"type": "gc_fin", "final": etat["final"]}))


def gc_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : les duels en cours sont les derniers."""
    ev = []
    if etat["phase"] == "fin":
        return ev
    if forcer and etat["phase"] == "duels":
        # Arret immediat : chaque duel va a qui mene en ce moment.
        for k, d in enumerate(etat["duels"]):
            if not d["fini"]:
                d["double"] = None
                d["fini"] = {"gagnant": duel.qui_mene(d), "comment": "arret", "bars": None}
                _verdict(etat, k, 0)
    if forcer or etat["phase"] == "attente" or (etat["phase"] == "compo" and etat["manche"] > 0):
        _terminer(etat, ev)
    else:
        etat["nb_manches"] = etat["manche"] + 1
        etat["message"] = "Temps écoulé : dernier duel !"
    etat["version"] += 1
    return ev


# =============================================================
# ACTIONS
# =============================================================
def _paquet(etat, ev, i, message, maintenant):
    if etat["phase"] != "compo":
        return _erreur(i, "Les duels ont commencé : tes cartes sont faites.")
    cartes = message.get("cartes")
    if cartes is not None:
        if not duel.paquet_valide(cartes):
            return _erreur(i, f"Il faut {duel.PAQUET} cartes différentes.")
        etat["paquets"][i] = list(cartes)
    etat["prets"][i] = message.get("pret") is True
    _accelerer(etat, maintenant)
    return ev


def _mon_duel(etat, i):
    k, c = _ma_place(etat, i)
    if etat["phase"] != "duels" or k is None or etat["duels"][k]["fini"]:
        return None, None
    return etat["duels"][k], c


def _jouer(etat, ev, i, message, maintenant):
    """Toutes les poses du tour d un coup : le dernier envoi remplace les precedents."""
    d, c = _mon_duel(etat, i)
    if d is None:
        return _erreur(i, "Ton duel est fini.")
    if message.get("tour") != d["tour"]:
        return []       # parti trop tard : les cartes sont deja retournees
    poses, cote = message.get("poses"), d["cotes"][c]
    if not isinstance(poses, list) or len(poses) > GC_CONFIG["main"]["max"]:
        return _erreur(i, "Pose illisible.")
    avant, cote["poses"] = cote["poses"], []
    for p in poses:
        u, b = (p.get("u"), p.get("bar")) if isinstance(p, dict) else (None, None)
        refus = "Pose illisible." if not _entier(b, 3) or not _entier(u, 10 ** 6) else duel.refus_pose(d, c, u, b)
        if refus:
            cote["poses"] = avant
            return _erreur(i, refus)
        cote["poses"].append({"u": u, "bar": b})
    cote["pret"] = message.get("pret") is True
    _presser(etat, d, maintenant)
    return ev


def _doubler(etat, ev, i, message, maintenant):
    d, c = _mon_duel(etat, i)
    if d is None or message.get("tour") != d["tour"]:
        return []
    refus = duel.refus_double(d, c)
    if refus is None and etat["partis"][d["joueurs"][1 - c]]:
        refus = "On ne double pas contre un absent."
    if refus:
        return _erreur(i, refus)
    duel.proposer(d, c)
    # Le temps que l annonce s affiche si la revelation tourne encore, puis celui de repondre.
    d["reponse"] = max(maintenant, d["film_fin"]) + _D["reponse"]
    d["limite"] = max(d["limite"], d["reponse"] + _D["reponse"])
    ev.append(_tous({"type": "gc_double", "duel": _ma_place(etat, i)[0], "de": i, "a": d["joueurs"][1 - c]}))
    return ev


def _repondre(etat, ev, i, message, maintenant):
    d, c = _mon_duel(etat, i)
    if d is None or d["double"] != 1 - c or not isinstance(message.get("suivre"), bool):
        return []
    _reponse_double(etat, d, ev, message["suivre"], maintenant)
    return ev


def _reponse_double(etat, d, ev, suit, maintenant):
    k = etat["duels"].index(d)
    c = 1 - d["double"]
    d["reponse"] = None
    d["film"] = 0
    ev.append(_tous({"type": "gc_reponse", "duel": k, "de": d["joueurs"][c], "suivre": suit}))
    if suit:
        duel.suivre(d)
        _presser(etat, d, maintenant)
    else:
        duel.abandonner(d, c)
        _verdict(etat, k, maintenant)


def _abandonner(etat, ev, i, message, maintenant):
    d, c = _mon_duel(etat, i)
    if d is None or message.get("tour") != d["tour"]:
        return []
    if d["double"] == c:
        return _erreur(i, "Attends la réponse à ton double.")
    duel.abandonner(d, c)
    d["film"] = 0
    _verdict(etat, etat["duels"].index(d), maintenant)
    return ev


def _parier(etat, ev, i, message, maintenant):
    k, cote = message.get("duel"), message.get("cote")
    if etat["phase"] != "duels" or _ma_place(etat, i)[0] is not None:
        return _erreur(i, "Seuls ceux qui n'ont pas de duel peuvent parier.")
    if not _entier(k, len(etat["duels"])) or not _entier(cote, 2):
        return _erreur(i, "Choisis un duel et un joueur.")
    mien = etat["paris"].get(str(i))
    if mien is not None:
        return _erreur(i, "Ton pari est déjà posé.")
    d = etat["duels"][k]
    if d["fini"] or d["tour"] > GC_CONFIG["pari_jusqu_au_tour"]:
        return _erreur(i, "Trop tard pour parier sur ce duel.")
    etat["paris"][str(i)] = {"duel": k, "cote": cote, "bon": None}
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] != "bilan" or etat["suivants"][i]:
        return []
    etat["suivants"][i] = True
    if not _attendus(etat):
        _manche_suivante(etat, ev, maintenant)
    return ev


def gc_objet(etat, i):
    """
    Grande Soiree, objet « L antiseche » : voir toute la main d en face. Hors de
    GC_ACTIONS : seul jeux/objets.py l appelle, pour qui a l objet.
    """
    d, c = _mon_duel(etat, i)
    if d is None:
        return _erreur(i, "Garde-la pour un duel en cours.")
    d["cotes"][c]["vues"] = sorted(x["u"] for x in d["cotes"][1 - c]["main"])
    etat["version"] += 1
    return []


GC_ACTIONS = {
    "gc_paquet": _paquet,
    "gc_jouer": _jouer,
    "gc_doubler": _doubler,
    "gc_repondre": _repondre,
    "gc_abandonner": _abandonner,
    "gc_parier": _parier,
    "gc_suivant": _suivant,
}


def gc_action(etat, i, message, maintenant):
    fn = GC_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"]:
        return []
    ev = []
    avant = etat["version"]
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] = avant + 1
    return res


# =============================================================
# MINUTEUR
# =============================================================
def _attendus(etat):
    if etat["phase"] == "compo":
        return [i for i in _presents(etat) if not etat["prets"][i]]
    if etat["phase"] == "bilan":
        return [i for i in _presents(etat) if not etat["suivants"][i]]
    return []


def _accelerer(etat, maintenant):
    if etat["phase"] == "compo":
        etat["echeance"] = etat["fin_compo"] if _attendus(etat) else min(etat["fin_compo"], maintenant + _D["scelle"])


def _echeances(etat):
    if etat["phase"] == "duels":
        for d in etat["duels"]:
            if not d["fini"]:
                yield d["reponse"] if d["double"] is not None else d["echeance"]
    if etat["echeance"] is not None:
        yield etat["echeance"]


def gc_prochaine_echeance(etat):
    return min(_echeances(etat), default=None)


def gc_expirer(etat, maintenant):
    """Une echeance au moins est passee : on avance sans ceux qu on attend."""
    prochaine = gc_prochaine_echeance(etat)
    if prochaine is None or maintenant < prochaine:
        return []
    ev = []
    avant = etat["version"]
    if etat["phase"] == "compo":
        _lancer_duels(etat, maintenant)
    elif etat["phase"] == "duels":
        for k, d in enumerate(etat["duels"]):
            if d["fini"]:
                continue
            if d["double"] is not None:
                # Pas de reponse : on suit. Une coupure de reseau ne doit pas faire perdre le duel.
                if maintenant >= d["reponse"]:
                    _reponse_double(etat, d, ev, True, maintenant)
            elif maintenant >= d["echeance"]:
                _resoudre(etat, k, ev, maintenant)
        if etat["echeance"] is not None and maintenant >= etat["echeance"]:
            _bilan(etat, maintenant)
    elif etat["phase"] == "bilan":
        _manche_suivante(etat, ev, maintenant)
    else:                            # attente : personne n est revenu
        _terminer(etat, ev)
    etat["version"] = avant + 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def gc_ajouter_joueur(etat, nom, maintenant):
    """
    Un retardataire s assoit avec les points du dernier des presents. Il joue des
    le prochain duel ; d ici la, il regarde, et parie si un duel commence a peine.
    """
    points = [etat["points"][i] for i in _presents(etat)] or etat["points"]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["paquets"].append(_paquet_modele())
    etat["prets"].append(False)
    etat["suivants"].append(etat["phase"] == "bilan")
    etat["points"].append(min(points, default=0))
    for compte in ("gorgees", "victoires", "ecarts", "flambes", "plus_gros"):
        etat[compte].append(0)
    etat["fois_libre"].append(min(etat["fois_libre"], default=0))
    etat["version"] += 1
    etat["message"] = nom + " rejoint la partie."
    if etat["phase"] == "attente":
        _composer(etat, maintenant)
    elif etat["phase"] == "compo":
        etat["fin_compo"] = max(etat["fin_compo"], maintenant + _D["compo_suite"])
        _accelerer(etat, maintenant)


def gc_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    _accelerer(etat, maintenant)
    d, _ = _mon_duel(etat, index)
    if d is not None:
        _presser(etat, d, maintenant)
    if etat["phase"] == "bilan" and not _attendus(etat):
        etat["echeance"] = min(etat["echeance"], maintenant + _D["bilan_absent"])


def gc_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    if etat["phase"] == "attente" and len(_presents(etat)) >= 2:
        _composer(etat, maintenant)
        return
    # Le temps de jouer, deux fois au plus par tour (scrutin.py) ; sinon il retrouve le chrono normal.
    if etat["phase"] == "compo":
        if rallonge(etat, index, etat["manche"]):
            etat["fin_compo"] = max(etat["fin_compo"], maintenant + _D["retour"])
        _accelerer(etat, maintenant)
    d, _ = _mon_duel(etat, index)
    if d is not None:
        if rallonge(d, index, d["tour"]):
            d["limite"] = max(d["limite"], maintenant + _D["retour"])
        _presser(etat, d, maintenant)
