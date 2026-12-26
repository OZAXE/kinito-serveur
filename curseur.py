"""
Moteur de regles du Curseur (deux equipes, prefixe cu_).

Meme principe que mime.py : moteur PUR, sans reseau ni horloge implicite (le
temps est passe en parametre). Chaque action prend l etat (un dict serialisable
en JSON) et renvoie la liste des messages a envoyer, au format {"a": index ou
None pour tous, "msg": {...}}. Chiffres : curseur_config.json, paires :
curseur_paires.py.

Regles :
  - Phase « equipes » : le Malt et le Houblon, tires au hasard ; chacun peut
    changer de camp, on part quand quelqu un lance (2 joueurs au moins de
    chaque cote).
  - Les equipes jouent a tour de role. A chaque tour, un de ses joueurs est le
    Brasseur : lui seul voit ou est la zone sur le cadran, de 0 a 100.
  - Phase « indice » : il choisit une paire d extremes sur deux, puis dit UN
    indice a voix haute.
  - Phase « reglage » : ses coequipiers deplacent l aiguille, la meme pour
    tous. Elle est fixee quand plus de la moitie d entre eux valident la meme
    position ; bouger l aiguille efface les validations.
  - Phase « contre » : l equipe d en face parie sur la zone, a gauche de
    l aiguille, a droite, ou en plein dessous. La majorite decide.
  - Phase « revelation » : points et gorgees, puis a l autre equipe.
  - Fin : apres autant de tours pour chaque equipe, le plus de points gagne.

La position de la zone et la paire ecartee ne sortent jamais de l etat avant la
revelation, sauf vers le Brasseur (cu_moi).
"""
import json
import os
import random

from curseur_paires import CU_PAIRES
from doses import lire_doses
from scrutin import rallonge
import suivi

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "curseur_config.json"), encoding="utf-8") as _f:
    CU_CONFIG = json.load(_f)

CU_JOUEURS_MIN = CU_CONFIG["joueurs"]["min"]
CU_JOUEURS_MAX = CU_CONFIG["joueurs"]["max"]
CU_EQUIPES = ("Malt", "Houblon")
PAR_EQUIPE = 2              # joueurs au moins dans chaque equipe pour lancer
COTES = ("gauche", "centre", "droite")
MILIEU = 50
_D = CU_CONFIG["delais"]
_G = CU_CONFIG["gorgees"]
_ZONES = CU_CONFIG["zones"]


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


def _membres(etat, equipe):
    return [i for i in range(etat["nb_joueurs"]) if etat["equipes"][i] == equipe]


def _devineurs(etat):
    """Ceux qui reglent l aiguille : l equipe qui joue, sans le Brasseur, presents seulement."""
    return [i for i in _membres(etat, etat["equipe"]) if i != etat["joueur"] and not etat["partis"][i]]


def _adversaires(etat):
    return [i for i in _membres(etat, 1 - etat["equipe"]) if not etat["partis"][i]]


def _entier(v):
    if isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return None


def _boire(n):
    return f"{n} gorgée{'s' if n > 1 else ''}"


# =============================================================
# CREATION
# =============================================================
def _repartir(etat):
    """Deux equipes au hasard, a un joueur pres."""
    ordre = list(range(etat["nb_joueurs"]))
    random.shuffle(ordre)
    premier = random.randrange(2)
    for k, i in enumerate(ordre):
        etat["equipes"][i] = (k + premier) % 2


def cu_initialiser(noms, maintenant, manches=None, deja=None, doses=None):
    n = len(noms)
    c = CU_CONFIG["manches"]
    manches = _entier(manches)
    if manches not in c["choix"] + [c["grande"]]:
        manches = c["defaut"]
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "equipes": [0] * n,
        "phase": "equipes",
        "nb_manches": manches,
        "tour": 0,                  # 0, 1, 2... : deux par manche
        "premiere": random.randrange(2),
        "equipe": 0,
        "joueur": None,             # le Brasseur
        "passages": [0] * n,        # fois ou chacun a ete Brasseur (ou a manque son tour)
        "manques": [False] * n,     # absent a son tour : plus attendu jusqu a son retour
        "cartes": [],               # SECRET : les paires proposees au Brasseur
        "paire": None,              # celle qu il a choisie
        "cible": None,              # SECRET : le centre de la zone
        "aiguille": MILIEU,
        "coup": 0,                  # change a chaque mouvement : on ne valide que ce qu on a vu
        "accords": [],
        "paris": {},                # index (texte) -> cote
        "agi": False,               # quelqu un a touche a quelque chose pendant ce tour
        "tours_vides": 0,
        "resultat": None,
        "scores": [0, 0],
        "apports": [0] * n,         # points rapportes en tant que Brasseur
        "gorgees": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "suivants": [False] * n,
        "deja": [d for d in (deja or []) if isinstance(d, str)],      # paires vues ce soir
        "final": None,
        "echeance": maintenant + _D["equipes"],
        "limite": None,             # pari d en face : la fin prevue, avant qu une cloture l avance
        "message": "Choisissez vos équipes.",
    }
    etat["equipe"] = etat["premiere"]
    _repartir(etat)
    return etat


def cu_ajouter_joueur(etat, nom):
    """Un retardataire : il renforce l equipe la moins nombreuse, et aide des le tour en cours."""
    presents = _presents(etat)
    tailles = [sum(1 for i in presents if etat["equipes"][i] == e) for e in (0, 1)]
    if tailles[0] == tailles[1]:
        equipe = 0 if etat["scores"][0] <= etat["scores"][1] else 1       # a egalite, l equipe derriere
    else:
        equipe = 0 if tailles[0] < tailles[1] else 1
    # Il passe apres ceux de son equipe qui ont le moins joue, sans rattraper les tours d avant.
    vus = [etat["passages"][i] for i in presents if etat["equipes"][i] == equipe]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["equipes"].append(equipe)
    etat["passages"].append(min(vus) if vus else 0)
    for cle, valeur in (("partis", False), ("manques", False), ("apports", 0), ("gorgees", 0),
                        ("suivants", etat["phase"] == "revelation")):       # il ne retient pas le bilan
        etat[cle].append(valeur)
    if etat["resultat"]:
        etat["resultat"]["boit"].append(0)
    etat["message"] = f"{nom} rejoint le {CU_EQUIPES[equipe]}."
    etat["version"] += 1


# =============================================================
# ETAT PUBLIC ET PARTIE SECRETE
# =============================================================
def cu_etat_public(etat, maintenant):
    delai = None
    if etat["echeance"] is not None:
        delai = max(0, round(etat["echeance"] - maintenant, 1))
    return {
        "type": "cu_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "equipes": etat["equipes"],
        "phase": etat["phase"],
        "manche": min(etat["tour"] // 2 + 1, etat["nb_manches"]),
        "nb_manches": etat["nb_manches"],
        "tour": etat["tour"],
        "equipe": etat["equipe"],
        "joueur": etat["joueur"],
        "paire": etat["paire"],
        "aiguille": etat["aiguille"],
        "coup": etat["coup"],
        "accords": etat["accords"],
        "a_valider": len(_devineurs(etat)) // 2 + 1,
        "paris": etat["paris"],
        "zones": _ZONES,
        "resultat": etat["resultat"],
        "scores": etat["scores"],
        "apports": etat["apports"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "suivants": etat["suivants"],
        "final": etat["final"],
        "delai": delai,
        "message": etat["message"],
    }


def cu_moi(etat, i):
    """Le Brasseur, et lui seul : la zone et, tant qu il n a pas choisi, les deux paires."""
    if etat["phase"] not in ("indice", "reglage", "contre") or i != etat["joueur"]:
        return None
    return {"type": "cu_moi", "index": i, "tour": etat["tour"], "cible": etat["cible"],
            "cartes": etat["cartes"] if etat["phase"] == "indice" else []}


# =============================================================
# DEROULEMENT
# =============================================================
def _prochain(etat, equipe):
    """Celui de l equipe qui a le moins joue. Ceux qui ont manque leur tour sont sautes."""
    attendus = [i for i in _membres(etat, equipe) if not (etat["partis"][i] and etat["manques"][i])]
    return min(attendus, key=lambda i: (etat["passages"][i], i)) if attendus else None


def _tirer_paires(etat):
    """Des paires pas encore vues ce soir, si possible."""
    nb = CU_CONFIG["paires"]
    neuves = [p for p in CU_PAIRES if "|".join(p) not in etat["deja"]]
    if len(neuves) < nb:
        etat["deja"].clear()          # la liste est partagee avec la memoire du salon
        neuves = CU_PAIRES
    cartes = [list(p) for p in random.sample(neuves, nb)]
    etat["deja"] += ["|".join(p) for p in cartes]
    return cartes


def _fini(etat):
    """
    Assez de tours, ou temps ecoule en Grande Soiree : toujours apres autant de
    tours pour les deux equipes.
    """
    return etat["tour"] >= 2 * etat["nb_manches"] or (
        suivi.arret_demande(etat) and etat["tour"] % 2 == 0 and etat["tour"] > 0)


def _preparer_tour(etat, maintenant):
    """Le tour d apres. Une equipe ou plus personne n est attendu passe le sien."""
    for _ in range(2):
        if _fini(etat):
            _terminer(etat)
            return
        equipe = (etat["premiere"] + etat["tour"]) % 2
        i = _prochain(etat, equipe)
        if i is not None:
            break
        etat["tour"] += 1
    else:
        _terminer(etat)
        return
    c = CU_CONFIG["cible"]
    etat.update(phase="indice", equipe=equipe, joueur=i, cartes=_tirer_paires(etat), paire=None,
                cible=random.randint(c["min"], c["max"]), aiguille=MILIEU, accords=[], paris={}, agi=False,
                resultat=None, echeance=maintenant + _D["absent" if etat["partis"][i] else "indice"],
                message=f"{etat['noms'][i]} est le Brasseur du {CU_EQUIPES[equipe]}.")
    etat["coup"] += 1


def _tour_vide(etat):
    """Personne n a rien touche. Plusieurs tours de suite (telephones poses) : on arrete la partie."""
    etat["tours_vides"] = 0 if etat["agi"] else etat["tours_vides"] + 1
    return etat["tours_vides"] >= CU_CONFIG["tours_vides"]


def _ouvrir_reglage(etat, maintenant):
    if etat["paire"] is None:
        etat["paire"] = etat["cartes"][0]
    etat["phase"] = "reglage"
    etat["echeance"] = maintenant + _D["reglage" if _devineurs(etat) else "absent"]
    etat["message"] = f"Le {CU_EQUIPES[etat['equipe']]} règle l'aiguille."


def _ouvrir_contre(etat, maintenant):
    etat["phase"] = "contre"
    etat["echeance"] = etat["limite"] = maintenant + (_D["contre"] if _adversaires(etat) else 1)
    etat["message"] = f"Au {CU_EQUIPES[1 - etat['equipe']]} de parier."


def _majorite(etat):
    """Le cote le plus choisi, None si personne n a parie ou en cas d egalite."""
    comptes = [sum(1 for v in etat["paris"].values() if v == c) for c in COTES]
    haut = max(comptes)
    return COTES[comptes.index(haut)] if haut and comptes.count(haut) == 1 else None


def _cote(etat):
    """Ou est vraiment la zone par rapport a l aiguille. « centre » : la bande la plus fine."""
    ecart = etat["cible"] - etat["aiguille"]
    if abs(ecart) <= _ZONES[0]["rayon"]:
        return "centre"
    return "gauche" if ecart < 0 else "droite"


def _reveler(etat, maintenant):
    e, d = etat["equipe"], etat["doses"]
    ecart = abs(etat["cible"] - etat["aiguille"])
    points = next((z["points"] for z in _ZONES if ecart <= z["rayon"]), 0)
    choix, vrai = _majorite(etat), _cote(etat)
    juste = choix == vrai
    boit = [0] * etat["nb_joueurs"]
    en_face, devineurs = _adversaires(etat), _devineurs(etat)
    if points == 0 and devineurs:         # un Brasseur reste seul n y pouvait rien
        for i in devineurs + ([] if etat["partis"][etat["joueur"]] else [etat["joueur"]]):
            boit[i] += d["rate"]
    if not juste:
        # En plein dedans et pas vu venir : la grosse dose, a la place de celle du mauvais pari.
        for i in en_face:
            boit[i] += d["mille"] if vrai == "centre" else d["pari_rate"]
    etat["scores"][e] += points
    etat["scores"][1 - e] += CU_CONFIG["contre"] if juste else 0
    etat["apports"][etat["joueur"]] += points
    etat["gorgees"] = [a + b for a, b in zip(etat["gorgees"], boit)]
    etat["passages"][etat["joueur"]] += 1
    suivi.ronde(etat, [i for i, p in enumerate(etat["partis"]) if p])
    etat["resultat"] = {"equipe": e, "joueur": etat["joueur"], "cible": etat["cible"], "aiguille": etat["aiguille"],
                        "ecart": round(ecart, 1), "points": points, "cote": vrai, "pari": choix, "juste": juste,
                        "bonus": CU_CONFIG["contre"] if juste else 0, "boit": boit}
    etat["phase"] = "revelation"
    etat["suivants"] = [False] * etat["nb_joueurs"]
    etat["echeance"] = maintenant + _D["revelation"]
    if points == 0:
        etat["message"] = f"À côté ! Le {CU_EQUIPES[e]} ne marque rien."
    else:
        etat["message"] = f"{'En plein dedans' if vrai == 'centre' else 'Dans la zone'} : {points} points pour le {CU_EQUIPES[e]}."


def _suite(etat, maintenant):
    """Apres le bilan : au tour de l autre equipe, ou fin de la partie."""
    vide = _tour_vide(etat)
    etat["tour"] += 1
    if vide:
        _terminer(etat)
    else:
        _preparer_tour(etat, maintenant)


def _terminer(etat):
    s = etat["scores"]
    gagnante = None if s[0] == s[1] else (0 if s[0] > s[1] else 1)
    dose = etat["doses"]["fin_perdants"]
    perdants = [] if gagnante is None else [i for i in _membres(etat, 1 - gagnante) if not etat["partis"][i]]
    for i in perdants:
        etat["gorgees"][i] += dose
    haut = max(etat["apports"])
    etat["final"] = {
        "scores": list(s),
        "gagnante": gagnante,
        "gagnants": [] if gagnante is None else _membres(etat, gagnante),
        "boivent": perdants,
        "gorgees": dose if perdants else 0,
        "meilleurs": [i for i in range(etat["nb_joueurs"]) if haut and etat["apports"][i] == haut],
    }
    etat.update(phase="fin", joueur=None, paire=None, resultat=None, echeance=None,
                message="Égalité parfaite !" if gagnante is None else f"Le {CU_EQUIPES[gagnante]} gagne !")


def cu_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule. Le bilan en cours reste a l ecran : _suite arrete ensuite."""
    if etat["phase"] == "fin":
        return []
    # Le premier tour d une manche, pas encore commence : les deux equipes ont joue autant.
    if forcer or (etat["phase"] == "indice" and etat["paire"] is None and _fini(etat)):
        _terminer(etat)
    elif etat["phase"] != "revelation":
        etat["message"] = "Temps écoulé : on finit la manche. " + etat["message"]
    etat["version"] += 1
    return []


# =============================================================
# ACTIONS
# =============================================================
def _camp(etat, ev, i, message, maintenant):
    if etat["phase"] != "equipes":
        return []
    equipe = _entier(message.get("equipe"))
    if equipe not in (0, 1) or equipe == etat["equipes"][i]:
        return []
    etat["equipes"][i] = equipe
    etat["message"] = f"{etat['noms'][i]} passe au {CU_EQUIPES[equipe]}."
    return ev


def _melanger(etat, ev, i, message, maintenant):
    if etat["phase"] != "equipes":
        return []
    _repartir(etat)
    etat["message"] = "Équipes mélangées."
    return ev


def _lancer(etat, ev, i, message, maintenant):
    if etat["phase"] != "equipes":
        return []
    if any(len(_membres(etat, e)) < PAR_EQUIPE for e in (0, 1)):
        return _erreur(i, f"Il faut au moins {PAR_EQUIPE} joueurs dans chaque équipe.")
    _preparer_tour(etat, maintenant)
    return ev


def _choisir(etat, ev, i, message, maintenant):
    """Le Brasseur prend une paire. Definitif : toute la table la voit."""
    k = _entier(message.get("carte"))
    if etat["phase"] != "indice" or i != etat["joueur"] or etat["paire"] is not None \
            or k is None or not 0 <= k < len(etat["cartes"]):
        return []
    etat["paire"] = etat["cartes"][k]
    etat["agi"] = True
    etat["message"] = f"{etat['noms'][i]} cherche son indice."
    return ev


def _donner(etat, ev, i, message, maintenant):
    """L indice est dit : a ses coequipiers."""
    if etat["phase"] != "indice" or i != etat["joueur"] or etat["paire"] is None:
        return []
    _ouvrir_reglage(etat, maintenant)
    return ev


def _bouger(etat, ev, i, message, maintenant):
    """
    L aiguille bouge. Un message leger part a tous ; l etat entier seulement si
    des validations viennent de sauter (sinon un doigt qui glisse l enverrait
    six fois par seconde a toute la table).
    """
    pos = message.get("pos")
    if etat["phase"] != "reglage" or i not in _devineurs(etat) or _entier(message.get("tour")) != etat["tour"] \
            or isinstance(pos, bool) or not isinstance(pos, (int, float)) or not 0 <= pos <= 100:
        return []
    pos = round(pos, 1)
    if pos == etat["aiguille"]:
        return []
    etat["aiguille"], etat["agi"] = pos, True
    etat["coup"] += 1
    ev.append(_tous({"type": "cu_aiguille", "pos": pos, "joueur": i, "coup": etat["coup"], "tour": etat["tour"]}))
    if etat["accords"]:
        etat["accords"] = []
        return ev
    return list(ev)       # pas de nouvelle version


def _accorder(etat, maintenant):
    """Plus de la moitie des devineurs presents d accord : l aiguille est fixee."""
    la = _devineurs(etat)
    if la and sum(1 for i in etat["accords"] if i in la) * 2 > len(la):
        _ouvrir_contre(etat, maintenant)


def _valider(etat, ev, i, message, maintenant):
    if etat["phase"] != "reglage" or i not in _devineurs(etat) or i in etat["accords"]:
        return []
    if _entier(message.get("coup")) != etat["coup"]:
        return _erreur(i, "L'aiguille vient de bouger : regarde avant de valider.")
    etat["accords"].append(i)
    etat["agi"] = True
    _accorder(etat, maintenant)
    return ev


def _tous_ont_parie(etat):
    return all(str(j) in etat["paris"] for j in _adversaires(etat))


def _parier(etat, ev, i, message, maintenant):
    """On peut changer d avis jusqu a la cloture. A egalite des voix, on attend qu ils se mettent d accord."""
    cote = message.get("cote")
    if etat["phase"] != "contre" or i not in _adversaires(etat) or cote not in COTES or etat["paris"].get(str(i)) == cote:
        return []
    etat["paris"][str(i)] = cote
    etat["agi"] = True
    # Quelqu un change d avis et cree une egalite : le temps d origine revient.
    etat["echeance"] = min(etat["limite"], maintenant + _D["cloture"]) if _tous_ont_parie(etat) and _majorite(etat) else etat["limite"]
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] != "revelation" or etat["suivants"][i]:
        return []
    etat["suivants"][i] = etat["agi"] = True
    if all(etat["suivants"][j] for j in _presents(etat)):
        _suite(etat, maintenant)
    return ev


CU_ACTIONS = {
    "cu_camp": _camp,
    "cu_melanger": _melanger,
    "cu_lancer": _lancer,
    "cu_choisir": _choisir,
    "cu_donner": _donner,
    "cu_bouger": _bouger,
    "cu_valider": _valider,
    "cu_parier": _parier,
    "cu_suivant": _suivant,
}


def cu_action(etat, i, message, maintenant):
    fn = CU_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"]:
        return []
    ev = []
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] += 1
    return res


def cu_objet(etat, i, maintenant):
    """
    Grande Soiree, objet « Le manometre » : de quel cote de l aiguille est la zone, pour soi seul.
    Hors de CU_ACTIONS : seul jeux/objets.py l appelle, pour qui a l objet.
    """
    if etat["phase"] != "reglage" or i not in _devineurs(etat):
        return _erreur(i, "Garde-le pour quand ton équipe règle l'aiguille.")
    ecart = etat["cible"] - etat["aiguille"]
    if abs(ecart) <= _ZONES[0]["rayon"]:
        texte = "Le manomètre : l'aiguille est en plein dedans, n'y touche plus !"
    else:
        texte = f"Le manomètre : la zone est plus à {'gauche' if ecart < 0 else 'droite'} que l'aiguille."
    return [_prive(i, {"type": "gs_objet_effet", "texte": texte})]


# =============================================================
# MINUTEUR
# =============================================================
def cu_prochaine_echeance(etat):
    return etat["echeance"]


def cu_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    phase, i = etat["phase"], etat["joueur"]
    if phase == "equipes":
        if any(len(_membres(etat, e)) < PAR_EQUIPE for e in (0, 1)):
            _repartir(etat)
        _preparer_tour(etat, maintenant)
    elif phase == "indice" and etat["partis"][i]:
        etat["passages"][i] += 1
        etat["manques"][i] = True
        _preparer_tour(etat, maintenant)      # un coequipier prend la main, avec une autre zone
    elif phase == "indice":
        _ouvrir_reglage(etat, maintenant)     # il a sans doute parle sans toucher au bouton
    elif phase == "reglage":
        _ouvrir_contre(etat, maintenant)
    elif phase == "contre":
        _reveler(etat, maintenant)
    elif phase == "revelation":
        _suite(etat, maintenant)
    etat["version"] += 1
    return []


# =============================================================
# DEPARTS ET RETOURS
# =============================================================
def cu_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    phase = etat["phase"]
    if phase == "indice" and index == etat["joueur"]:
        etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])
    elif phase == "reglage":
        if not _devineurs(etat):
            etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])
        else:
            _accorder(etat, maintenant)
    elif phase == "contre" and _tous_ont_parie(etat) and (_majorite(etat) or not _adversaires(etat)):
        etat["echeance"] = min(etat["echeance"], maintenant + _D["cloture"])
    elif phase == "revelation" and all(etat["suivants"][j] for j in _presents(etat)):
        etat["echeance"] = min(etat["echeance"], maintenant + 3)


def cu_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["manques"][index] = False
    etat["version"] += 1
    attendu = (etat["phase"] == "indice" and index == etat["joueur"]) or \
              (etat["phase"] == "reglage" and _devineurs(etat) == [index]) or \
              (etat["phase"] == "contre" and _adversaires(etat) == [index] and str(index) not in etat["paris"])
    if attendu and rallonge(etat, index, [etat["phase"], etat["tour"]]):
        etat["echeance"] = max(etat["echeance"], maintenant + _D["retour"])
        if etat["phase"] == "contre":
            etat["limite"] = max(etat["limite"], etat["echeance"])
