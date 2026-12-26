"""
Moteur de regles du Coup de feu (tenir le bar ensemble, prefixe cf_).

Meme principe que casse.py : moteur PUR, sans reseau ni horloge implicite (le
temps est passe en parametre). Chaque action prend l etat (un dict serialisable
en JSON) et renvoie la liste des messages a envoyer, au format
{"a": index ou None pour tous, "msg": {...}}. jeux/coupdefeu.py diffuse cf_etat
quand la version change. Chiffres : coupdefeu_config.json. Boutons : coupdefeu_carte.py.

Tout le monde gagne ou perd ensemble : cinq services, trois vies.
  - « briefing » (30 s) : on lit son poste, on prend un role, on vote une
    amelioration payee par la caisse commune, et on decouvre l imprevu.
  - « service » (2 min) : une commande s affiche chez un joueur, mais les
    ingredients sont sur les postes DES AUTRES. Il faut la crier. Un appui sert la
    commande la plus pressee qui en a besoin ; un appui pour rien bloque le poste.
    Une commande trop lente fache un client. Trop de clients faches : service
    rate, le bar perd une vie et tout le monde boit.
  - « tournee » : service sans aucun client perdu, la table designe qui boit.
  - « bilan », puis le service suivant, plus dur.
  - SECRET : une commande n est lue que par celui qui la crie, un poste que par
    celui qui le tient (et par les chefs de salle).
  - Un joueur qui ne touche plus a rien « dort » : son poste ne sert plus et
    il ne recoit plus de commande, sinon il coulerait le bar a lui seul.
  - Pour classer (Grande Soiree) : un point par ingredient donne, et un par
    ingredient d une commande qu on a fait servir ; un de moins par erreur.
"""
import json
import math
import os
import random

import suivi
from coupdefeu_carte import BOUTONS, COMMANDES
from doses import lire_doses

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "coupdefeu_config.json"), encoding="utf-8") as _f:
    CF_CONFIG = json.load(_f)

CF_JOUEURS_MIN = CF_CONFIG["joueurs"]["min"]
CF_JOUEURS_MAX = CF_CONFIG["joueurs"]["max"]
_D = CF_CONFIG["delais"]
_G = CF_CONFIG["gorgees"]
_E = CF_CONFIG["effets"]
_I = CF_CONFIG["reglages_imprevus"]
_P = CF_CONFIG["pouvoirs"]
_SERVICES = CF_CONFIG["services"]
_ROLES = {r["id"]: r for r in CF_CONFIG["roles"]}
_AMELIORATIONS = {a["id"]: a for a in CF_CONFIG["ameliorations"]}
_IMPREVUS = {x["id"]: x for x in CF_CONFIG["imprevus"]}
GARDER = "garder"           # le vote « on garde l argent »
INDULGENCE = 1.5            # un doigt parti juste avant que la commande s en aille n est pas une erreur
DERNIER_CLIENT = 10         # plus de nouvelle commande si pres de la fin


# =============================================================
# OUTILS
# =============================================================
def _tous(msg):
    return {"a": None, "msg": msg}


def _prive(i, msg):
    return {"a": i, "msg": msg}


def _erreur(i, texte):
    return [_prive(i, {"type": "erreur", "message": texte})]


def _presents(etat):
    return [i for i in range(etat["nb_joueurs"]) if not etat["partis"][i]]


def _actifs(etat):
    """Ceux sur qui le bar peut compter : la, reveilles, un poste devant eux."""
    return [i for i in _presents(etat) if not etat["endormis"][i] and etat["postes"][i]]


def _palier(table, n):
    """La valeur du plus grand palier qui ne depasse pas n."""
    return table[str(max([int(k) for k in table if int(k) <= n], default=min(map(int, table))))]


def _a(etat, amelioration):
    return amelioration in etat["achats"]


def _imprevu(etat, ident):
    return ident in etat["imprevus"]


def _places_role(etat):
    return math.ceil(max(1, len(_presents(etat))) / len(_ROLES))


def _libelle(etape, touriste=True):
    b = BOUTONS[etape["id"]]
    nom = b["desc"] if touriste and etape["touriste"] else b["nom"]
    return nom + (f" : {etape['val']}" if etape["val"] is not None else "")


def _tenant(etat, ident):
    """Qui a ce bouton sur son poste (il change de mains aux chaises musicales)."""
    return next((i for i, poste in enumerate(etat["postes"]) if ident in poste), None)


def _reste(t, maintenant):
    return 0 if t is None else max(0, round(t - maintenant, 1))


# =============================================================
# CREATION
# =============================================================
def cf_initialiser(noms, maintenant, difficulte=None, doses=None):
    n = len(noms)
    if not isinstance(difficulte, str) or difficulte not in CF_CONFIG["difficultes"]:
        difficulte = "normal"
    imprevus = list(_IMPREVUS)
    random.shuffle(imprevus)
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "difficulte": difficulte,
        "nb_services": len(_SERVICES),
        "service": 0,
        "phase": "briefing",
        "vies": CF_CONFIG["vies"],
        "caisse": 0,                 # ce qu on peut depenser
        "recette": 0,                # tout ce que le bar a gagne
        "pioche": imprevus,          # les imprevus pas encore tombes
        "imprevus": [],              # ceux du service
        "achats": [],
        "offres": [],                # les ameliorations proposees
        "votes": [None] * n,         # amelioration, ou joueur designe (public)
        "roles": [None] * n,
        "prets": [False] * n,
        "postes": [[] for _ in range(n)],        # SECRET : lu par son joueur et les chefs de salle
        "commandes": [None] * n,     # SECRET : lue par celui qui la crie
        "numero": 0,
        "arrivees": [],              # quand entrent les prochains clients
        "agenda": [],                # [quand, imprevu]
        "fut": None,
        "noir": None,                # fin de la coupure
        "presse": None,              # fin de la sortie de match
        "ambiance": None,            # fin du double des pourboires
        "faches": 0,
        "limite": 0,
        "rates": 0,                  # commandes perdues, meme pardonnees : un service parfait n en a pas
        "manques": [],               # ce qu il manquait, pour le bilan
        "recents": [],               # [quand, bouton, valeur] : voir INDULGENCE
        "bloques": [None] * n,
        "pouvoirs": [None] * n,      # quand le pouvoir revient
        "gestes": [0] * n,           # dernier geste, pour reperer les endormis
        "ignores": [0] * n,          # commandes de suite que personne n a commencees
        "endormis": [False] * n,
        "doubles": [None] * n,       # objet de Grande Soiree
        "servis_le": [0] * n,        # derniere commande recue : chacun son tour
        "servies_service": 0,
        "gain_service": 0,
        "casses_service": [0] * n,
        "bilan": None,
        "historique": [],            # un mot par service fini : parfait, tenu, rate
        "points": [0] * n,
        "donnes": [0] * n,           # ingredients donnes
        "servies": [0] * n,          # commandes criees et servies
        "casses": [0] * n,
        "gorgees": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "gel": None,                 # plus assez de monde : le temps est arrete
        "final": None,
        "echeance": None,
        "fin_phase": None,
        "message": "",
    }
    _ouvrir_briefing(etat, maintenant)
    return etat


# =============================================================
# LES POSTES
# =============================================================
def _reglage(etat):
    return _SERVICES[min(etat["service"], len(_SERVICES) - 1)]


def _taille_poste(etat):
    return min(_reglage(etat)["postes"], _palier(CF_CONFIG["postes_max"], len(_presents(etat))))


def _pris(etat):
    return {b for poste in etat["postes"] for b in poste}


def _tirer_bouton(etat, i, sosie=False):
    """Un bouton libre pour ce poste. Au debut jamais deux sosies en jeu ; a la fin, expres."""
    pris = _pris(etat)
    if len(pris) >= len(BOUTONS):    # tout est distribue : les absents rendent le leur
        for j, parti in enumerate(etat["partis"]):
            if parti:
                etat["postes"][j] = []
        pris = _pris(etat)
    familles = {BOUTONS[b]["famille"] for b in pris}
    miens = [BOUTONS[b]["genre"] for b in etat["postes"][i]]
    libres = [b for b in BOUTONS if b not in pris]
    for test in (lambda b: (b["famille"] in familles) == sosie and miens.count(b["genre"]) < 1 + (b["genre"] == "simple") * 9,
                 lambda b: miens.count(b["genre"]) < 2 + (b["genre"] == "simple") * 9,
                 lambda b: True):
        choix = [b for b in libres if test(BOUTONS[b])]
        if choix:
            return random.choice(choix)
    return None


def _equiper(etat, i):
    """Complete le poste de i. Ce qu il a deja reste en place : on apprend qui a quoi."""
    poste, taille = etat["postes"][i], _taille_poste(etat)
    while len(poste) > taille:
        poste.pop(random.randrange(len(poste)))
    while len(poste) < taille:
        b = _tirer_bouton(etat, i)
        if b is None:
            break
        etat["postes"][i].append(b)


# =============================================================
# LE BRIEFING
# =============================================================
def _attendre(etat, maintenant):
    """Moins de deux joueurs : le temps s arrete, et reprendra ou il en etait."""
    etat["gel"] = {"phase": etat["phase"], "depuis": maintenant, "message": etat["message"]}
    etat.update(phase="attente", echeance=maintenant + _D["attente"],
                message="Il faut être deux pour tenir un bar. On attend du monde.")


def _ouvrir_briefing(etat, maintenant):
    n = etat["nb_joueurs"]
    reglage = _reglage(etat)
    etat.update(phase="briefing", votes=[None] * n, prets=[False] * n, commandes=[None] * n, arrivees=[], agenda=[],
                fut=None, noir=None, presse=None, ambiance=None, faches=0, rates=0, manques=[], recents=[], bilan=None,
                bloques=[None] * n, ignores=[0] * n, endormis=[False] * n, doubles=[None] * n, servis_le=[0] * n,
                servies_service=0, gain_service=0, casses_service=[0] * n, offres=[])
    etat["imprevus"] = [etat["pioche"].pop() for _ in range(min(reglage["imprevus"], len(etat["pioche"])))]
    for i in range(n):
        if etat["partis"][i]:
            etat["postes"][i] = []
    for i in _presents(etat):
        poste = etat["postes"][i]
        for _ in range(min(reglage["neufs"], len(poste))):
            neuf = _tirer_bouton(etat, i, sosie=True)
            if neuf is not None:
                poste[random.randrange(len(poste))] = neuf
        _equiper(etat, i)
    if etat["service"]:
        etat["offres"] = _tirer_offres(etat)
    duree = _D["briefing"] if etat["service"] else _D["premier"]
    etat["echeance"] = etat["fin_phase"] = maintenant + duree
    etat["message"] = "Choisis un rôle, et dis aux autres ce que tu as." if not etat["service"] else "On respire, et on s'organise."


def _clients(etat, n):
    """Combien de commandes en meme temps."""
    return min(n, _palier(CF_CONFIG["clients"], n))


def _prix(etat, ident):
    return max(10, round(_AMELIORATIONS[ident]["prix"] * _clients(etat, len(_presents(etat))) / 10) * 10)


def _tirer_offres(etat):
    """Trois ameliorations pas encore achetees, celles qu on peut payer d abord."""
    libres = [a for a in _AMELIORATIONS if a not in etat["achats"] and (a != "vie" or etat["vies"] < CF_CONFIG["vies"])]
    random.shuffle(libres)
    prix = {a: _prix(etat, a) for a in libres}
    libres.sort(key=lambda a: prix[a] > etat["caisse"])
    return [{"id": a, "prix": prix[a]} for a in libres[:CF_CONFIG["propositions"]]]


def _depouiller(etat):
    """L amelioration la plus demandee ; a egalite, la moins chere. Rien si la table garde l argent."""
    prix = {o["id"]: o["prix"] for o in etat["offres"]}
    voix = [v for i, v in enumerate(etat["votes"]) if v is not None and not etat["partis"][i]]
    if not voix:
        return None
    choix = min(set(voix), key=lambda v: (-voix.count(v), v == GARDER, prix.get(v, 0), v))
    if choix == GARDER or prix[choix] > etat["caisse"]:
        return None
    etat["caisse"] -= prix[choix]
    if choix == "vie":               # elle pourra resservir
        etat["vies"] += 1
    else:
        etat["achats"].append(choix)
    return choix


# =============================================================
# LE SERVICE
# =============================================================
def _ouvrir_service(etat, ev, maintenant):
    n = etat["nb_joueurs"]
    achat = _depouiller(etat)
    for i in _presents(etat):        # qui n a rien choisi prend ce qui reste
        if etat["roles"][i] is None:
            libres = [r for r in _ROLES if etat["roles"].count(r) < _places_role(etat)] or list(_ROLES)
            etat["roles"][i] = random.choice(libres)
    fin = maintenant + _D["service"]
    etat.update(phase="service", votes=[None] * n, fin_phase=fin, gestes=[maintenant] * n,
                pouvoirs=[maintenant + _P["premier"]] * n,
                limite=_palier(CF_CONFIG["limite"], len(_presents(etat))),
                message="Crie ta commande, écoute les autres !")
    for ident in etat["imprevus"]:
        quand = _I[ident].get("a", [])
        if _a(etat, "groupe"):
            quand = quand[:math.ceil(len(quand) / 2)]
        etat["agenda"] += [[maintenant + t, ident] for t in quand]
    _ajuster(etat, maintenant, premier=True)
    ev.append(_tous({"type": "cf_ouverture", "service": etat["service"] + 1, "achat": achat}))


def _ajuster(etat, maintenant, premier=False):
    """Autant de clients (servis ou en route) que le bar peut en tenir."""
    voulu = _clients(etat, len(_actifs(etat))) if len(_actifs(etat)) >= 2 else 0
    en_cours = sum(c is not None for c in etat["commandes"])
    while en_cours + len(etat["arrivees"]) > voulu and etat["arrivees"]:
        etat["arrivees"].pop()
    while en_cours + len(etat["arrivees"]) < voulu:
        k = len(etat["arrivees"])
        etat["arrivees"].append(maintenant + (1 + 1.5 * k if premier else random.uniform(*CF_CONFIG["entre_clients"])))


def _delai_commande(etat, maintenant):
    d = _reglage(etat)["delai"] + CF_CONFIG["delai_par_joueur"] * max(0, len(_actifs(etat)) - 2)
    d += _E["frigo"] * _a(etat, "frigo")
    d *= CF_CONFIG["difficultes"][etat["difficulte"]]["delai"]
    return d * (_I["presse"]["delai"] if _en_cours(etat["presse"], maintenant) else 1)


def _en_cours(fin, maintenant):
    return fin is not None and maintenant < fin


def _tirer_etape(etat, i, exclus):
    """Un ingredient tenu par un autre, de preference par qui a le moins a faire."""
    attendus = [e["id"] for c in etat["commandes"] if c for e in c["etapes"] if not e["fait"]]
    choix = []
    for j in _actifs(etat):
        if j != i:
            charge = sum(b in attendus or b in exclus for b in etat["postes"][j])
            choix += [(b in attendus, charge, random.random(), b) for b in etat["postes"][j] if b not in exclus]
    if not choix:
        return None
    b = BOUTONS[min(choix)[3]]
    part = _I["touriste"]["part"] * (0.5 if _a(etat, "groupe") else 1)
    return {"id": b["id"], "val": random.choice(b["valeurs"]) if b["valeurs"] else None,
            "touriste": _imprevu(etat, "touriste") and random.random() < part, "fait": False}


def _faire_entrer(etat, maintenant):
    """Un client passe commande, chez celui qui attend depuis le plus longtemps."""
    libres = [i for i in _actifs(etat) if etat["commandes"][i] is None]
    if not libres or len(_actifs(etat)) < 2 or etat["fin_phase"] - maintenant < DERNIER_CLIENT:
        return False
    i = min(libres, key=lambda j: (etat["servis_le"][j], random.random()))
    nb = random.randint(*_reglage(etat)["ingredients"])
    if _a(etat, "carte") and nb > 1 and random.random() < _E["carte"]:
        nb -= 1
    etapes = []
    for _ in range(nb):
        e = _tirer_etape(etat, i, [x["id"] for x in etapes])
        if e:
            etapes.append(e)
    duree = _delai_commande(etat, maintenant)
    part = _I["penible"]["part"] * (0.5 if _a(etat, "groupe") else 1)
    etat["numero"] += 1
    etat["servis_le"][i] = maintenant
    etat["commandes"][i] = {
        "no": etat["numero"], "nom": random.choice(COMMANDES), "etapes": etapes, "fin": maintenant + duree, "duree": duree,
        "change": maintenant + _I["penible"]["apres"] if _imprevu(etat, "penible") and random.random() < part else None}
    return True


def _changer_avis(etat, ev, i):
    c = etat["commandes"][i]
    c["change"] = None
    reste = [k for k, e in enumerate(c["etapes"]) if not e["fait"]]
    neuve = _tirer_etape(etat, i, [e["id"] for e in c["etapes"]])
    if not reste or neuve is None:
        return
    k = random.choice(reste)
    vieille, c["etapes"][k] = c["etapes"][k], neuve
    c["fin"] += _I["penible"]["bonus"]
    c["duree"] += _I["penible"]["bonus"]
    ev.append(_prive(i, {"type": "cf_avis", "avant": _libelle(vieille), "apres": _libelle(neuve)}))


def _retirer(etat, i, maintenant):
    """La commande de i quitte le bar (servie, perdue ou annulee)."""
    etat["recents"] = [r for r in etat["recents"] if maintenant - r[0] < INDULGENCE] + [
        [maintenant, e["id"], e["val"]] for e in etat["commandes"][i]["etapes"] if not e["fait"]]
    etat["commandes"][i] = None


def _verifier_servie(etat, ev, i, maintenant):
    c = etat["commandes"][i]
    if c is None or not all(e["fait"] for e in c["etapes"]):
        return
    p, n = CF_CONFIG["prix"], len(c["etapes"])
    gain = p["base"] + p["ingredient"] * n + p["vite"] * max(0, c["fin"] - maintenant) / c["duree"]
    gain *= _E["enseigne"] if _a(etat, "enseigne") else 1
    for fin in (etat["presse"], etat["ambiance"]):
        gain *= 2 if _en_cours(fin, maintenant) else 1
    gain = round(gain)
    etat["caisse"] += gain
    etat["recette"] += gain
    etat["gain_service"] += gain
    etat["servies_service"] += 1
    etat["servies"][i] += 1
    etat["ignores"][i] = 0
    _marquer(etat, i, n, maintenant)
    _retirer(etat, i, maintenant)
    _ajuster(etat, maintenant)
    ev.append(_tous({"type": "cf_servie", "joueur": i, "nom": c["nom"], "gain": gain}))


def _marquer(etat, i, points, maintenant):
    etat["points"][i] += points * (2 if _en_cours(etat["doubles"][i], maintenant) else 1)


def _facher(etat, ev, maintenant):
    """Un client de moins. Vrai si c est celui de trop."""
    etat["faches"] += 1
    etat["rates"] += 1
    if etat["faches"] < etat["limite"]:
        return False
    _finir_service(etat, ev, maintenant, rate=True)
    return True


def _perdre(etat, ev, i, maintenant):
    """Le client de i s en va fache."""
    c = etat["commandes"][i]
    manque = [{"texte": _libelle(e, touriste=False), "chez": _tenant(etat, e["id"])} for e in c["etapes"] if not e["fait"]]
    etat["manques"].append({"joueur": i, "nom": c["nom"], "manque": manque})
    rien = not any(e["fait"] for e in c["etapes"])
    _retirer(etat, i, maintenant)
    etat["ignores"][i] = etat["ignores"][i] + 1 if rien else 0
    ev.append(_tous({"type": "cf_ratee", "joueur": i, "nom": c["nom"], "manque": manque}))
    if _facher(etat, ev, maintenant):
        return
    longtemps = lambda j: maintenant - etat["gestes"][j] > CF_CONFIG["sommeil"]
    dorment = {m["chez"] for m in manque if m["chez"] is not None and longtemps(m["chez"])}
    if etat["ignores"][i] >= 2 and longtemps(i):
        dorment.add(i)
    for j in dorment:
        if not etat["endormis"][j]:
            etat["endormis"][j] = True
            _liberer(etat, ev, j, maintenant)
    _ajuster(etat, maintenant)


def _liberer(etat, ev, j, maintenant):
    """On ne compte plus sur j : sa commande s annule, et ce que les autres attendaient de lui est offert."""
    if etat["commandes"][j] is not None:
        _retirer(etat, j, maintenant)
    for i, c in enumerate(etat["commandes"]):
        if c is not None:
            for e in c["etapes"]:
                if e["id"] in etat["postes"][j]:
                    e["fait"] = True
            _verifier_servie(etat, ev, i, maintenant)
    _verifier_fut(etat, ev, maintenant)
    _ajuster(etat, maintenant)


def _declencher(etat, ev, ident, maintenant):
    moitie = 0.5 if _a(etat, "groupe") else 1
    if ident == "panne":
        etat["noir"] = maintenant + _I["panne"]["duree"] * moitie
    elif ident == "presse":
        etat["presse"] = maintenant + _I["presse"]["duree"] * moitie
    elif ident == "fut":
        if len(_actifs(etat)) < 2:
            return
        etat["fut"] = {"fin": maintenant + _I["fut"]["duree"], "faits": []}
    elif ident == "echange":
        ordre = random.sample(_actifs(etat), len(_actifs(etat)))
        if len(ordre) < 2:
            return
        # Des paires ; a trois ou s il en reste un, il entre dans la ronde de la derniere paire.
        groupes = [ordre[k:k + 2] for k in range(0, len(ordre), 2)]
        if len(groupes[-1]) == 1:
            seul = groupes.pop()
            groupes[-1] += seul
        for g in groupes:
            postes = [etat["postes"][i] for i in g]
            for i, poste in zip(g, postes[1:] + postes[:1]):
                etat["postes"][i] = poste
        ev.append(_tous({"type": "cf_echange", "groupes": groupes}))
        # Une commande qui se retrouve entierement chez celui qui la crie reste possible : il se sert.
        return
    ev.append(_tous({"type": "cf_imprevu", "id": ident}))


def _verifier_fut(etat, ev, maintenant):
    f = etat["fut"]
    if f is not None and all(i in f["faits"] for i in _actifs(etat)):
        etat["fut"] = None
        ev.append(_tous({"type": "cf_fut", "change": True, "manquent": []}))


def _finir_fut(etat, ev, maintenant):
    manquent = [i for i in _actifs(etat) if i not in etat["fut"]["faits"]]
    etat["fut"] = None
    ev.append(_tous({"type": "cf_fut", "change": False, "manquent": manquent}))
    etat["manques"].append({"joueur": None, "nom": "Le fût", "manque": [{"texte": "Pousser le fût", "chez": i} for i in manquent]})
    _facher(etat, ev, maintenant)


def _derouler(etat, ev, maintenant):
    """Tout ce qui devait arriver pendant le service, dans l ordre."""
    for _ in range(500):
        t = min(etat["fin_phase"], _prochain(etat))
        if etat["phase"] != "service" or t > maintenant:
            return
        if t >= etat["fin_phase"]:
            _finir_service(etat, ev, maintenant)
        elif etat["fut"] is not None and etat["fut"]["fin"] <= t:
            _finir_fut(etat, ev, maintenant)
        elif etat["agenda"] and min(etat["agenda"])[0] <= t:
            a = min(etat["agenda"])
            etat["agenda"].remove(a)
            _declencher(etat, ev, a[1], maintenant)
        elif etat["arrivees"] and min(etat["arrivees"]) <= t:
            etat["arrivees"].remove(min(etat["arrivees"]))
            if not _faire_entrer(etat, maintenant):
                etat["arrivees"].append(maintenant + 3)
        else:
            i = min((j for j, c in enumerate(etat["commandes"]) if c), key=lambda j: _moment(etat["commandes"][j]))
            if etat["commandes"][i]["change"] is not None and etat["commandes"][i]["change"] <= t:
                _changer_avis(etat, ev, i)
            else:
                _perdre(etat, ev, i, maintenant)


def _moment(c):
    return c["fin"] if c["change"] is None else min(c["fin"], c["change"])


def _prochain(etat):
    return min([_moment(c) for c in etat["commandes"] if c] + etat["arrivees"] + [a[0] for a in etat["agenda"]]
               + ([etat["fut"]["fin"]] if etat["fut"] else []) + [math.inf])


# =============================================================
# LA FIN DU SERVICE
# =============================================================
def _boire(etat, i, dose):
    if dose and not etat["partis"][i]:
        etat["gorgees"][i] += dose
        return dose
    return 0


def _finir_service(etat, ev, maintenant, rate=False):
    n = etat["nb_joueurs"]
    # Personne n a rien servi : le bar n a pas tenu, il dormait.
    rate = rate or etat["servies_service"] < _clients(etat, max(1, len(_presents(etat)))) and not etat["partis"].count(False) < 2
    parfait = not rate and not etat["rates"]
    boit, maladroits = [0] * n, []
    if rate:
        etat["vies"] -= 1
        boit = [_boire(etat, i, etat["doses"]["rate"]) for i in range(n)]
    elif not parfait:                # service parfait : on ne cherche pas de coupable, la table designe
        pire = max(etat["casses_service"])
        maladroits = [i for i in range(n) if pire and etat["casses_service"][i] == pire]
        for i in maladroits:
            boit[i] = _boire(etat, i, etat["doses"]["maladroit"])
    etat["historique"].append("rate" if rate else "parfait" if parfait else "tenu")
    etat["bilan"] = {"rate": rate, "parfait": parfait, "servies": etat["servies_service"], "rates": etat["rates"],
                     "gain": etat["gain_service"], "maladroits": maladroits, "manques": etat["manques"][-4:], "boit": boit,
                     "choisis": []}
    etat.update(commandes=[None] * n, arrivees=[], agenda=[], fut=None, noir=None, presse=None, ambiance=None,
                votes=[None] * n, prets=[False] * n)
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    ev.append(_tous({"type": "cf_service_fini", "rate": rate, "parfait": parfait}))
    if parfait:
        etat.update(phase="tournee", fin_phase=maintenant + _D["tournee"], message="Service parfait ! Qui boit ? Mettez-vous d'accord.")
    else:
        _ouvrir_bilan(etat, maintenant)


def _ouvrir_bilan(etat, maintenant):
    b = etat["bilan"]
    etat.update(phase="bilan", prets=[False] * etat["nb_joueurs"],
                fin_phase=maintenant + (_D["bilan"] if _presents(etat) else _D["absent"]))
    etat["message"] = ("Le bar perd une vie." if b["rate"] else "Pas un client perdu." if b["parfait"] else "Le bar a tenu.")


def _compter_tournee(etat, maintenant):
    voix = [v for i, v in enumerate(etat["votes"]) if v is not None and not etat["partis"][i]]
    haut = max((voix.count(v) for v in voix), default=0)
    choisis = sorted({v for v in voix if voix.count(v) == haut})
    for i in choisis:
        etat["bilan"]["boit"][i] += _boire(etat, i, etat["doses"]["parfait"])
    etat["bilan"]["choisis"] = choisis
    _ouvrir_bilan(etat, maintenant)


def _service_suivant(etat, ev, maintenant):
    etat["service"] += 1
    if etat["vies"] <= 0 or etat["service"] >= etat["nb_services"]:
        _terminer(etat, ev)
    else:
        _ouvrir_briefing(etat, maintenant)


def cf_ordre(etat, i):
    """Pour classer : les points, puis le moins d erreurs, puis les ingredients donnes, puis le moins de gorgees."""
    return (-etat["points"][i], etat["casses"][i], -etat["donnes"][i], etat["gorgees"][i])


def _terminer(etat, ev):
    n = etat["nb_joueurs"]
    gagne = etat["vies"] > 0
    ordre = {i: cf_ordre(etat, i) for i in range(n)}
    classement = sorted(range(n), key=lambda i: (ordre[i], i))
    boit = [0 if gagne else _boire(etat, i, etat["doses"]["ferme"]) for i in range(n)]
    pire = max(etat["casses"])
    etat["final"] = {
        "gagne": gagne,
        "tenus": sum(h != "rate" for h in etat["historique"]),
        "historique": etat["historique"],
        "recette": etat["recette"],
        "classement": classement,
        "employes": [i for i in range(n) if etat["points"][i] and ordre[i] == ordre[classement[0]]],
        "maladroits": [i for i in range(n) if pire and etat["casses"][i] == pire],
        "servies": etat["servies"],
        "donnes": etat["donnes"],
        "casses": etat["casses"],
        "boit": boit,
    }
    etat.update(phase="fin", echeance=None, fin_phase=None, gel=None, commandes=[None] * n, postes=[[] for _ in range(n)],
                arrivees=[], agenda=[], fut=None,
                message="Le bar a tenu jusqu'au bout !" if gagne else "Le bar ferme ses portes.")
    ev.append(_tous({"type": "cf_fin", "final": etat["final"]}))


def cf_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : le service en cours est le dernier."""
    ev = []
    if etat["phase"] == "fin":
        return ev
    if forcer or etat["phase"] in ("briefing", "bilan", "attente"):
        _terminer(etat, ev)
    else:
        etat["nb_services"] = etat["service"] + 1
        etat["message"] = "Temps écoulé : c'est le dernier service !"
    etat["version"] += 1
    return ev


# =============================================================
# ETAT PUBLIC ET PRIVE
# =============================================================
def cf_etat_public(etat, maintenant, crieurs=()):
    """crieurs : les bots, qui ne peuvent pas parler. Ce qu ils auraient crie s ecrit pour tous."""
    if etat["gel"]:                  # le temps est arrete : les durees aussi
        maintenant_jeu = etat["gel"]["depuis"]
    else:
        maintenant_jeu = maintenant
    fin = etat["echeance"] if etat["phase"] == "attente" else etat["fin_phase"]
    if etat["phase"] in ("briefing", "tournee", "bilan"):
        fin = etat["echeance"]
    f = etat["fut"]
    return {
        "type": "cf_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "endormis": etat["endormis"],
        "phase": etat["phase"],
        "difficulte": etat["difficulte"],
        "service": min(etat["service"] + 1, etat["nb_services"]),
        "nb_services": etat["nb_services"],
        "vies": etat["vies"],
        "vies_max": CF_CONFIG["vies"],
        "caisse": etat["caisse"],
        "recette": etat["recette"],
        "imprevus": [_IMPREVUS[x] for x in etat["imprevus"]],
        "achats": [{c: _AMELIORATIONS[a][c] for c in ("id", "titre", "icone", "texte")} for a in etat["achats"]],
        "offres": [{**{c: _AMELIORATIONS[o["id"]][c] for c in ("id", "titre", "icone", "texte")}, "prix": o["prix"]}
                   for o in etat["offres"]],
        "catalogue": CF_CONFIG["roles"],
        "places_role": _places_role(etat),
        "roles": etat["roles"],
        "votes": etat["votes"],
        "prets": etat["prets"],
        # D une commande, les autres ne voient que l avancement : le reste se crie.
        "commandes": [c and {"no": c["no"], "nom": c["nom"], "total": len(c["etapes"]), "faits": sum(e["fait"] for e in c["etapes"]),
                             "reste": _reste(c["fin"], maintenant_jeu), "duree": round(c["duree"], 1)} for c in etat["commandes"]],
        "cris": [{"joueur": i, "textes": [_libelle(e) for e in etat["commandes"][i]["etapes"] if not e["fait"]]}
                 for i in crieurs if i < etat["nb_joueurs"] and etat["commandes"][i]],
        "faches": etat["faches"],
        "limite": etat["limite"],
        "noir": _reste(etat["noir"], maintenant_jeu),
        "presse": _reste(etat["presse"], maintenant_jeu),
        "ambiance": _reste(etat["ambiance"], maintenant_jeu),
        "fut": f and {"faits": f["faits"], "reste": _reste(f["fin"], maintenant_jeu)},
        "bloques": [_reste(b, maintenant_jeu) for b in etat["bloques"]],
        "servies_service": etat["servies_service"],
        "gain_service": etat["gain_service"],
        "bilan": etat["bilan"],
        "historique": etat["historique"],
        "points": etat["points"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "final": etat["final"],
        "delai": None if fin is None else max(0, round(fin - maintenant, 1)),
        "message": etat["message"],
    }


def _bouton(ident):
    return {c: BOUTONS[ident][c] for c in ("id", "nom", "icone", "genre", "valeurs")}


def cf_prive(etat, i, maintenant):
    """Ce que le joueur i est seul a voir : son poste, et la commande qu il doit crier."""
    if not 0 <= i < etat["nb_joueurs"] or etat["phase"] == "fin":
        return None
    if etat["gel"]:
        maintenant = etat["gel"]["depuis"]
    c, role = etat["commandes"][i], etat["roles"][i]
    pret = etat["pouvoirs"][i]
    return {
        "type": "cf_prive", "index": i, "service": etat["service"] + 1,
        "poste": [_bouton(b) for b in etat["postes"][i]],
        "commande": c and {"no": c["no"], "nom": c["nom"], "etapes": [{"texte": _libelle(e), "fait": e["fait"]} for e in c["etapes"]]},
        "role": role,
        "pouvoir": None if role is None or _ROLES[role]["attente"] is None or pret is None else _reste(pret, maintenant),
        # Le chef de salle voit tous les postes.
        "carte": [{"joueur": j, "poste": [{"nom": BOUTONS[b]["nom"], "icone": BOUTONS[b]["icone"]} for b in etat["postes"][j]]}
                  for j in _actifs(etat) if j != i] if role == "chef" and etat["phase"] in ("briefing", "service") else None,
    }


# =============================================================
# ACTIONS
# =============================================================
def _accelerer(etat, maintenant):
    """Tout le monde est pret : encore un instant, et on y va."""
    if etat["phase"] == "service":
        etat["echeance"] = min(etat["fin_phase"], _prochain(etat))
    elif etat["phase"] in ("briefing", "tournee", "bilan"):
        presents = _presents(etat)
        faits = [etat["votes"][i] is not None if etat["phase"] == "tournee" else etat["prets"][i] for i in presents]
        if not presents:
            etat["echeance"] = min(etat["fin_phase"], maintenant + _D["absent"])
        else:
            etat["echeance"] = min(etat["fin_phase"], maintenant + _D["scelle"]) if all(faits) else etat["fin_phase"]


def _appuyer(etat, ev, i, message, maintenant):
    ident, val = message.get("bouton"), message.get("valeur")
    if not isinstance(ident, str) or ident not in etat["postes"][i]:
        return []                    # le poste vient de changer de mains : ce n est pas une erreur
    if BOUTONS[ident]["valeurs"]:
        if val not in BOUTONS[ident]["valeurs"]:
            return _erreur(i, "Choisis un dosage.")
    else:
        val = None
    if _en_cours(etat["bloques"][i], maintenant):
        return []
    attendent = [(c["fin"], j, e) for j, c in enumerate(etat["commandes"]) if c
                 for e in c["etapes"] if not e["fait"] and e["id"] == ident and e["val"] == val]
    if attendent:
        _, j, e = min(attendent, key=lambda x: x[:2])
        e["fait"] = True
        etat["donnes"][i] += 1
        _marquer(etat, i, 1, maintenant)
        # Un double appui, dans la foulee, n est pas une erreur non plus.
        etat["recents"].append([maintenant, ident, val])
        ev.append(_tous({"type": "cf_donne", "joueur": i, "pour": j}))
        _verifier_servie(etat, ev, j, maintenant)
        return ev
    if any(maintenant - t < INDULGENCE and b == ident and v == val for t, b, v in etat["recents"]):
        return []
    etat["bloques"][i] = maintenant + (_E["incassable"] if _a(etat, "incassable") else CF_CONFIG["blocage"])
    etat["casses"][i] += 1
    etat["casses_service"][i] += 1
    etat["points"][i] = max(0, etat["points"][i] - 1)
    ev.append(_tous({"type": "cf_casse", "joueur": i}))
    return ev


def _pouvoir(etat, ev, i, maintenant):
    role = _ROLES.get(etat["roles"][i])
    if role is None or role["attente"] is None:
        return _erreur(i, "Ton rôle n'a pas de bouton.")
    if _en_cours(etat["pouvoirs"][i], maintenant):
        return _erreur(i, "Pas encore prêt.")
    pressees = sorted((c["fin"], j) for j, c in enumerate(etat["commandes"]) if c)
    ident, sur = role["id"], None
    if ident in ("videur", "extra"):
        if not pressees:
            return _erreur(i, "Aucun client pour l'instant.")
        sur = pressees[0][1]
        c = etat["commandes"][sur]
        if ident == "videur":
            c["fin"] += _P["videur"]
            c["duree"] += _P["videur"]
        else:
            random.choice([e for e in c["etapes"] if not e["fait"]])["fait"] = True
    elif ident == "patron":
        if not etat["faches"]:
            return _erreur(i, "Aucun client fâché : garde ton verre.")
        etat["faches"] -= 1
    elif ident == "ambianceur":
        etat["ambiance"] = maintenant + _P["ambianceur"]
    vite = _E["cafe"] if _a(etat, "cafe") and ident != "patron" else 1
    etat["pouvoirs"][i] = maintenant + role["attente"] * vite
    ev.append(_tous({"type": "cf_pouvoir", "joueur": i, "role": ident, "sur": sur}))
    if ident == "extra":
        _verifier_servie(etat, ev, sur, maintenant)
    return ev


def _pousser(etat, ev, i, maintenant):
    if etat["fut"] is None or i in etat["fut"]["faits"]:
        return []
    etat["fut"]["faits"].append(i)
    _verifier_fut(etat, ev, maintenant)
    ev.append(_tous({"type": "cf_pousse", "joueur": i}))
    return ev


def _choisir_role(etat, ev, i, message):
    role = message.get("role")
    if not isinstance(role, str) or role not in _ROLES:
        return _erreur(i, "Ce rôle n'existe pas.")
    if etat["roles"][i] == role:
        return []
    pris = sum(etat["roles"][j] == role for j in _presents(etat))
    if pris >= _places_role(etat):
        return _erreur(i, "Ce rôle est déjà pris.")
    etat["roles"][i] = role
    return [_prive(i, {"type": "cf_note"})]


def _voter(etat, i, message):
    choix = message.get("choix")
    if etat["phase"] == "tournee":
        if not isinstance(choix, int) or isinstance(choix, bool) or not 0 <= choix < etat["nb_joueurs"] or etat["partis"][choix]:
            return _erreur(i, "Choisis quelqu'un de présent.")
    else:
        prix = {o["id"]: o["prix"] for o in etat["offres"]}
        if not isinstance(choix, str) or not etat["offres"] or (choix != GARDER and choix not in prix):
            return _erreur(i, "Ce n'est pas proposé.")
        if prix.get(choix, 0) > etat["caisse"]:
            return _erreur(i, "La caisse n'a pas assez.")
    if etat["votes"][i] == choix:
        return []
    etat["votes"][i] = choix
    return [_prive(i, {"type": "cf_note"})]


def cf_action(etat, i, message, maintenant):
    if not isinstance(i, int) or not 0 <= i < etat["nb_joueurs"] or etat["partis"][i]:
        return _erreur(i, "Tu ne joues pas cette partie.")
    type_, phase, ev = message.get("type"), etat["phase"], []
    if phase == "service":
        # Le minuteur passe un peu apres l heure : ce qui devait arriver arrive d abord.
        reveil = etat["endormis"][i]
        etat["gestes"][i] = maintenant
        if reveil:
            etat["endormis"][i] = False
            _ajuster(etat, maintenant)
            ev.append(_prive(i, {"type": "cf_note"}))
        elif type_ == "cf_appuyer":
            ev = _appuyer(etat, ev, i, message, maintenant)
        elif type_ == "cf_pouvoir":
            ev = _pouvoir(etat, ev, i, maintenant)
        elif type_ == "cf_pousser":
            ev = _pousser(etat, ev, i, maintenant)
    elif phase == "briefing" and type_ == "cf_role":
        ev = _choisir_role(etat, ev, i, message)
    elif phase in ("briefing", "tournee") and type_ == "cf_voter":
        ev = _voter(etat, i, message)
    elif phase in ("briefing", "bilan") and type_ == "cf_pret":
        if not etat["prets"][i]:
            etat["prets"][i] = True
            ev = [_prive(i, {"type": "cf_note"})]
    if ev and ev[0]["msg"]["type"] != "erreur":
        etat["version"] += 1
        _accelerer(etat, maintenant)
    return [e for e in ev if e["msg"]["type"] != "cf_note"]


def cf_objet(etat, i, maintenant):
    """Objet de Grande Soiree : ses points comptent double un moment."""
    if etat["phase"] != "service" or not 0 <= i < etat["nb_joueurs"] or not etat["postes"][i]:
        return _erreur(i, "À jouer pendant un service.")
    etat["doubles"][i] = maintenant + 30
    etat["version"] += 1
    return []


def cf_prochaine_echeance(etat):
    return etat["echeance"]


def cf_expirer(etat, maintenant):
    """L echeance est passee."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev, phase = [], etat["phase"]
    if phase == "briefing":
        _ouvrir_service(etat, ev, maintenant)
    elif phase == "service":
        _derouler(etat, ev, maintenant)
    elif phase == "tournee":
        _compter_tournee(etat, maintenant)
    elif phase == "bilan":
        _service_suivant(etat, ev, maintenant)
    else:                            # attente : personne n est revenu
        _terminer(etat, ev)
    etat["version"] += 1
    _accelerer(etat, maintenant)
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def _decaler(etat, dt):
    """Le temps s etait arrete : tout ce qui etait prevu est repousse d autant."""
    def plus(t):
        return None if t is None else t + dt
    for cle in ("fin_phase", "noir", "presse", "ambiance"):
        etat[cle] = plus(etat[cle])
    for cle in ("arrivees", "bloques", "pouvoirs", "gestes", "doubles", "servis_le"):
        etat[cle] = [plus(t) for t in etat[cle]]
    for liste in (etat["agenda"], etat["recents"]):
        for x in liste:
            x[0] += dt
    if etat["fut"]:
        etat["fut"]["fin"] += dt
    for c in filter(None, etat["commandes"]):
        c["fin"] += dt
        c["change"] = plus(c["change"])


def _reprendre(etat, maintenant):
    if etat["gel"] and len(_presents(etat)) >= 2:
        gel, etat["gel"] = etat["gel"], None
        etat.update(phase=gel["phase"], message=gel["message"])
        _decaler(etat, maintenant - gel["depuis"])


def _installer(etat, i, maintenant):
    """Quelqu un arrive ou revient : un poste tout de suite, et des clients en plus si le bar peut."""
    _reprendre(etat, maintenant)
    if etat["phase"] in ("briefing", "service"):
        if etat["phase"] == "service":
            etat["gestes"][i] = maintenant
            if etat["roles"][i] is None:
                etat["roles"][i] = min(_ROLES, key=lambda r: (etat["roles"].count(r), random.random()))
                etat["pouvoirs"][i] = maintenant + _P["premier"]
        _equiper(etat, i)
        if etat["phase"] == "service":
            _ajuster(etat, maintenant)
    if etat["phase"] != "attente":
        _accelerer(etat, maintenant)


def cf_ajouter_joueur(etat, nom, maintenant):
    """Un retardataire arrive avec les points du dernier des presents, et prend un poste aussitot."""
    depart = min([etat["points"][i] for i in _presents(etat)] or [0])
    i = etat["nb_joueurs"]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["points"].append(depart)
    etat["postes"].append([])
    for liste, v in (("partis", False), ("votes", None), ("roles", None), ("prets", False), ("commandes", None),
                     ("bloques", None), ("pouvoirs", None), ("endormis", False), ("doubles", None)):
        etat[liste].append(v)
    for liste in ("gestes", "ignores", "servis_le", "casses_service", "donnes", "servies", "casses", "gorgees"):
        etat[liste].append(0)
    if etat["bilan"]:
        etat["bilan"]["boit"].append(0)
    etat["version"] += 1
    _installer(etat, i, maintenant)
    etat["message"] = nom + " passe derrière le comptoir."


def cf_joueur_parti(etat, index, maintenant):
    """Rend les evenements : son depart peut faire servir la commande d un autre."""
    ev = []
    if not 0 <= index < etat["nb_joueurs"] or etat["partis"][index] or etat["phase"] == "fin":
        if 0 <= index < etat["nb_joueurs"]:
            etat["partis"][index] = True
            etat["version"] += 1
        return ev
    etat["partis"][index] = True
    etat["version"] += 1
    if etat["phase"] == "service":
        _liberer(etat, ev, index, maintenant)
    if etat["phase"] != "attente":
        if len(_presents(etat)) < 2:
            _attendre(etat, maintenant)
        else:
            _accelerer(etat, maintenant)
    return ev


def cf_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["endormis"][index] = False
    etat["version"] += 1
    if etat["phase"] != "fin":
        _installer(etat, index, maintenant)
