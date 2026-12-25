"""
Moteur de regles du Mime du comptoir (deux equipes, prefixe mm_).

Meme principe que quidenous.py : moteur PUR, sans reseau ni horloge
implicite (le temps est passe en parametre). Chaque action prend l etat (un
dict serialisable en JSON) et renvoie la liste des messages a envoyer, au
format {"a": index ou None pour tous, "msg": {...}}. Chiffres :
mime_config.json, mots : mime_mots.py.

Regles :
  - Phase « equipes » : deux equipes tirees au hasard (Blondes et Brunes) ;
    chacun peut changer de camp, on part quand quelqu un lance (2 joueurs au
    moins de chaque cote).
  - Trois manches avec la MEME pile de mots : decrire, un seul mot, mimer.
    Les equipes jouent a tour de role, et dans chaque equipe les joueurs
    passent l un apres l autre.
  - Phase « pret » : le joueur attendu lance son tour. Le joueur d avant peut
    encore retirer un mot compte par erreur : il retourne dans la pile.
  - Phase « tour » : lui seul voit le mot. Trouve : 1 point pour l equipe.
    Passe : le mot va au bout de la pile. Faute (mot interdit dit, ou son
    pendant le mime) : le mot va au bout de la pile et il boit 1.
  - Abandon : quand il reste 3 mots au plus, celui qui joue peut en retirer un
    que personne ne trouve (« Passer » le redonnait sans fin). Il quitte la
    partie, sans point ni gorgee.
  - Pile vide : phase « manche ». L equipe derriere sur CETTE manche boit
    l ecart, 3 au plus, chacun. Puis la pile repart entiere.
  - Fin : l equipe qui a le plus de mots sur les trois manches gagne.

Un telephone en veille passe pour un depart, alors que le joueur est bien la :
un joueur attendu mais deconnecte garde donc son tour un court moment, et ce
n est qu apres l avoir manque qu on ne l attend plus jusqu a son retour.
"""
import json
import os
import random

from doses import lire_doses
import suivi
from mime_mots import MM_MOTS
from scrutin import rallonge

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "mime_config.json"), encoding="utf-8") as _f:
    MM_CONFIG = json.load(_f)

MM_JOUEURS_MIN = MM_CONFIG["joueurs"]["min"]
MM_JOUEURS_MAX = MM_CONFIG["joueurs"]["max"]
MM_EQUIPES = ("Blondes", "Brunes")
NB_MANCHES = 3
PAR_EQUIPE = 2          # joueurs au moins dans chaque equipe pour lancer
_D = MM_CONFIG["delais"]
_G = MM_CONFIG["gorgees"]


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


def _entier(v):
    if isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return None


# =============================================================
# CREATION
# =============================================================
def _composer_pile(nb, deja):
    """Les mots de la partie : des mots pas encore joues ce soir, si possible."""
    neufs = [m for m in MM_MOTS if m not in deja]
    if len(neufs) < nb:
        deja, neufs = [], MM_MOTS
    pile = random.sample(neufs, nb)
    return pile, deja + pile


def _repartir(etat):
    """Deux equipes au hasard, a un joueur pres."""
    ordre = list(range(etat["nb_joueurs"]))
    random.shuffle(ordre)
    premier = random.randrange(2)
    for k, i in enumerate(ordre):
        etat["equipes"][i] = (k + premier) % 2


def mm_initialiser(noms, maintenant, mots=None, deja=None, doses=None):
    n = len(noms)
    c = MM_CONFIG["mots"]
    mots = _entier(mots)
    if mots not in c["choix"]:
        mots = c["defaut_grande"] if n >= c["grande_table"] else c["defaut"]
    pile, deja = _composer_pile(mots, [d for d in (deja or []) if isinstance(d, str)])
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "equipes": [0] * n,
        "phase": "equipes",
        "manche": 0,
        "nb_mots": len(pile),       # le reglage choisi ; un mot abandonne ne le change pas
        "mots": pile,               # SECRET : tous les mots de la partie, sans les abandonnes
        "pile": [],                 # SECRET : ce qu il reste a trouver ; pile[0] est le mot montre
        "numero": 0,                # change a chaque mot montre : un double appui ne compte pas deux fois
        "deja": deja,
        "equipe": random.randrange(2),
        "joueur": None,
        "passages": [0] * n,        # tours deja joues (ou manques) par chacun
        "manques": [False] * n,     # absent a son tour : plus attendu jusqu a son retour
        "tours_vides": 0,
        "tour": None,               # le tour en cours, ou le dernier joue
        "scores": [[0, 0] for _ in range(NB_MANCHES)],
        "trouves": [0] * n,         # mots que chacun a fait deviner
        "gorgees": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "suivants": [False] * n,
        "bilan": None,
        "final": None,
        "echeance": maintenant + _D["equipes"],
        "message": "Choisissez vos équipes.",
    }
    _repartir(etat)
    return etat


def mm_ajouter_joueur(etat, nom):
    """Un retardataire : il renforce l equipe la moins nombreuse."""
    presents = _presents(etat)
    tailles = [sum(1 for i in presents if etat["equipes"][i] == e) for e in (0, 1)]
    totaux = _totaux(etat)
    if tailles[0] == tailles[1]:
        equipe = 0 if totaux[0] <= totaux[1] else 1      # a egalite, l equipe derriere
    else:
        equipe = 0 if tailles[0] < tailles[1] else 1
    # Il passe apres ceux de son equipe qui ont le moins joue, sans rattraper les tours d avant.
    vus = [etat["passages"][i] for i in presents if etat["equipes"][i] == equipe]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["equipes"].append(equipe)
    etat["passages"].append(min(vus) if vus else 0)
    for cle, valeur in (("partis", False), ("manques", False), ("trouves", 0), ("gorgees", 0), ("suivants", False)):
        etat[cle].append(valeur)
    etat["message"] = f"{nom} rejoint les {MM_EQUIPES[equipe]}."
    etat["version"] += 1


# =============================================================
# ETAT PUBLIC
# =============================================================
def _totaux(etat):
    return [sum(s[e] for s in etat["scores"]) for e in (0, 1)]


def _abandon_permis(etat):
    return etat["phase"] == "tour" and len(etat["pile"]) <= MM_CONFIG["abandon"]["restants_max"]


def mm_etat_public(etat, maintenant):
    delai = None
    if etat["echeance"] is not None:
        delai = max(0, round(etat["echeance"] - maintenant, 1))
    phase = etat["phase"]
    t = etat["tour"]
    tour = None
    if t is not None:
        # Les mots trouves ont ete dits a voix haute. Les mots passes ou
        # rates restent dans la pile : on n en donne que le nombre.
        tour = {k: t[k] for k in ("joueur", "equipe", "manche", "trouves", "passes", "fautes")}
    return {
        "type": "mm_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "equipes": etat["equipes"],
        "phase": phase,
        "manche": min(etat["manche"] + 1, NB_MANCHES),
        "nb_mots": etat["nb_mots"],
        "restants": len(etat["pile"]),
        "abandon": _abandon_permis(etat),
        "equipe": etat["equipe"],
        "joueur": etat["joueur"],
        "ensuite": _prochain(etat, 1 - etat["equipe"]) if phase in ("pret", "tour") else None,
        "tour": tour,
        "scores": etat["scores"],
        "totaux": _totaux(etat),
        "trouves": etat["trouves"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "suivants": etat["suivants"],
        "bilan": etat["bilan"] if phase in ("manche", "fin") else None,
        "final": etat["final"],
        "delai": delai,
        "message": etat["message"],
    }


def mm_mot(etat, i):
    """Le mot a faire deviner : pour le joueur dont c est le tour, et lui seul."""
    if etat["phase"] != "tour" or i != etat["joueur"] or not etat["pile"]:
        return None
    return {"type": "mm_mot", "index": i, "mot": etat["pile"][0], "numero": etat["numero"]}


# =============================================================
# DEROULEMENT
# =============================================================
def _prochain(etat, equipe):
    """Celui de l equipe qui a le moins joue. Ceux qui ont manque leur tour sont sautes."""
    attendus = [i for i in _membres(etat, equipe) if not (etat["partis"][i] and etat["manques"][i])]
    return min(attendus, key=lambda i: (etat["passages"][i], i)) if attendus else None


def _preparer_tour(etat, equipe, maintenant):
    """L equipe a son tour ; si plus personne n y est attendu, l autre rejoue."""
    for e in (equipe, 1 - equipe):
        i = _prochain(etat, e)
        if i is not None:
            break
    else:
        _terminer(etat)
        return
    if _temps_ecoule(etat, e):
        _terminer(etat)
        return
    etat["phase"] = "pret"
    etat["equipe"], etat["joueur"] = e, i
    etat["message"] = f"Au tour de {etat['noms'][i]}, pour les {MM_EQUIPES[e]}."
    etat["echeance"] = maintenant + _D["absent" if etat["partis"][i] else "pret"]


def _temps_ecoule(etat, equipe):
    """
    Grande Soiree, temps ecoule : on s arrete des que les deux equipes ont eu
    autant de tours. equipe : celle qui jouerait ; si elle a deja joue plus que
    l autre (toute partie, par exemple), attendre ne servirait a rien.
    """
    a, b = (suivi.lire(etat, "tours", e) for e in (equipe, 1 - equipe))
    return suivi.arret_demande(etat) and a >= b and a > 0


def mm_arreter(etat, forcer=False):
    """Le bilan d une manche reste a l ecran : _suite arrete ensuite."""
    if forcer or (etat["phase"] == "pret" and _temps_ecoule(etat, etat["equipe"])):
        _terminer(etat)
    elif etat["phase"] in ("equipes", "pret", "tour"):
        etat["message"] = "Temps écoulé : dernier tour ! " + etat["message"]
    etat["version"] += 1
    return []


def _commencer_manche(etat, equipe, maintenant):
    etat["pile"] = list(etat["mots"])
    random.shuffle(etat["pile"])
    etat["bilan"] = None
    etat["tour"] = None
    _preparer_tour(etat, equipe, maintenant)


def _tour_vide(etat):
    """Un present n a pas lance son tour. Plusieurs de suite (telephones poses) : on arrete la partie."""
    etat["tours_vides"] += 1
    if etat["tours_vides"] < max(4, len(_presents(etat))):
        return False
    _terminer(etat)
    return True


def _finir_tour(etat, maintenant):
    """Le chrono sonne : au tour de l autre equipe."""
    t = etat["tour"]
    etat["passages"][t["joueur"]] += 1
    suivi.ronde(etat, [i for i, p in enumerate(etat["partis"]) if p])
    random.shuffle(etat["pile"])          # le mot reste en plan ne sort pas a coup sur en premier
    _preparer_tour(etat, 1 - t["equipe"], maintenant)


def _finir_manche(etat, maintenant):
    t = etat["tour"]
    etat["passages"][t["joueur"]] += 1
    suivi.ronde(etat, [i for i, p in enumerate(etat["partis"]) if p])
    etat["tours_vides"] = 0
    score = etat["scores"][etat["manche"]]
    ecart = abs(score[0] - score[1])
    perdante = None if ecart == 0 else (0 if score[0] < score[1] else 1)
    dose = min(ecart, etat["doses"]["manche_max"])
    boivent = [] if perdante is None else _membres(etat, perdante)
    for i in boivent:
        etat["gorgees"][i] += dose
    etat["bilan"] = {"manche": etat["manche"] + 1, "score": list(score), "perdante": perdante,
                     "gorgees": dose, "boivent": boivent}
    etat["phase"] = "manche"
    etat["suivants"] = [False] * etat["nb_joueurs"]
    etat["echeance"] = maintenant + _D["manche"]
    if perdante is None:
        etat["message"] = "Égalité : personne ne boit."
    else:
        etat["message"] = f"Les {MM_EQUIPES[perdante]} boivent {dose} gorgée{'s' if dose > 1 else ''} chacun."


def _suite(etat, maintenant):
    """Apres le bilan : manche suivante, ou fin de la partie."""
    etat["manche"] += 1
    if etat["manche"] >= NB_MANCHES or suivi.arret_demande(etat):
        _terminer(etat)
        return
    _commencer_manche(etat, 1 - etat["tour"]["equipe"], maintenant)


def _terminer(etat):
    totaux = _totaux(etat)
    gagnante = None if totaux[0] == totaux[1] else (0 if totaux[0] > totaux[1] else 1)
    haut = max(etat["trouves"])
    etat["final"] = {
        "totaux": totaux,
        "gagnante": gagnante,
        "gagnants": [] if gagnante is None else _membres(etat, gagnante),
        "meilleurs": [i for i in range(etat["nb_joueurs"]) if haut and etat["trouves"][i] == haut],
    }
    etat["phase"] = "fin"
    etat["joueur"] = None
    etat["echeance"] = None
    etat["message"] = "Égalité parfaite !" if gagnante is None else f"Les {MM_EQUIPES[gagnante]} gagnent !"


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
    etat["message"] = f"{etat['noms'][i]} passe chez les {MM_EQUIPES[equipe]}."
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
    _commencer_manche(etat, etat["equipe"], maintenant)
    return ev


def _commencer(etat, ev, i, message, maintenant):
    if etat["phase"] != "pret" or i != etat["joueur"]:
        return []
    etat["phase"] = "tour"
    etat["tours_vides"] = 0               # quelqu un joue, meme si aucun mot n est trouve
    etat["tour"] = {"joueur": i, "equipe": etat["equipe"], "manche": etat["manche"] + 1,
                    "trouves": [], "passes": 0, "fautes": 0}
    suivi.noter(etat, "tours", etat["equipe"])
    etat["numero"] += 1
    etat["echeance"] = maintenant + _D["tour"]
    etat["message"] = f"{etat['noms'][i]} fait deviner aux {MM_EQUIPES[etat['equipe']]}."
    ev.append(_prive(i, mm_mot(etat, i)))
    return ev


def mm_objet(etat, i, maintenant):
    """
    Grande Soiree, objet « Rallonge » : quelques secondes de plus pour son equipe, une fois par
    tour. Hors de MM_ACTIONS : seul jeux/objets.py l appelle, pour qui a l objet.
    """
    if etat["phase"] != "tour" or not 0 <= i < etat["nb_joueurs"] or etat["equipes"][i] != etat["equipe"]:
        return _erreur(i, "Garde-la pour quand ton équipe fait deviner.")
    if etat["tour"].get("rallonge"):
        return _erreur(i, "Ton équipe a déjà eu une rallonge pendant ce tour.")
    etat["tour"]["rallonge"] = True
    etat["echeance"] += _D["rallonge"]
    etat["message"] = f"{etat['noms'][i]} donne {_D['rallonge']} secondes de plus aux {MM_EQUIPES[etat['equipe']]} !"
    etat["version"] += 1
    return [_tous({"type": "mm_rallonge", "joueur": i, "equipe": etat["equipe"], "secondes": _D["rallonge"]})]


def _mon_mot(etat, i, message):
    """C est bien son tour, et l appui vise bien le mot affiche."""
    return etat["phase"] == "tour" and i == etat["joueur"] and _entier(message.get("numero")) == etat["numero"]


def _mot_suivant(etat, ev, i, maintenant):
    etat["numero"] += 1
    if etat["pile"]:
        ev.append(_prive(i, mm_mot(etat, i)))
    else:
        _finir_manche(etat, maintenant)
    return ev


def _trouve(etat, ev, i, message, maintenant):
    if not _mon_mot(etat, i, message):
        return []
    etat["tour"]["trouves"].append(etat["pile"].pop(0))
    etat["scores"][etat["manche"]][etat["equipe"]] += 1
    etat["trouves"][i] += 1
    return _mot_suivant(etat, ev, i, maintenant)


def _passer(etat, ev, i, message, maintenant):
    if not _mon_mot(etat, i, message):
        return []
    etat["tour"]["passes"] += 1
    etat["pile"].append(etat["pile"].pop(0))
    return _mot_suivant(etat, ev, i, maintenant)


def _faute(etat, ev, i, message, maintenant):
    if not _mon_mot(etat, i, message):
        return []
    etat["tour"]["fautes"] += 1
    etat["gorgees"][i] += etat["doses"]["faute"]
    etat["pile"].append(etat["pile"].pop(0))
    etat["message"] = f"Faute ! {etat['noms'][i]} boit {etat['doses']['faute']} gorgée{'s' if etat['doses']['faute'] > 1 else ''}."
    return _mot_suivant(etat, ev, i, maintenant)


def _abandonner(etat, ev, i, message, maintenant):
    """Un des derniers mots reste introuvable : il quitte la partie, sinon la manche ne finit jamais."""
    if not _mon_mot(etat, i, message) or not _abandon_permis(etat):
        return []
    etat["mots"].remove(etat["pile"].pop(0))
    etat["message"] = f"{etat['noms'][i]} abandonne un mot : il sort de la partie."
    return _mot_suivant(etat, ev, i, maintenant)


def _retirer(etat, ev, i, message, maintenant):
    """Un mot compte par erreur pendant le tour qui vient de finir : il repart dans la pile."""
    t = etat["tour"]
    mot = message.get("mot")
    if etat["phase"] != "pret" or t is None or i != t["joueur"] or mot not in t["trouves"]:
        return []
    t["trouves"].remove(mot)
    etat["pile"].insert(random.randint(0, len(etat["pile"])), mot)
    etat["scores"][etat["manche"]][t["equipe"]] -= 1
    etat["trouves"][i] -= 1
    etat["message"] = f"{etat['noms'][i]} retire « {mot} »."
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] != "manche" or etat["suivants"][i]:
        return []
    etat["suivants"][i] = True
    if all(etat["suivants"][j] for j in _presents(etat)):
        _suite(etat, maintenant)
    return ev


MM_ACTIONS = {
    "mm_camp": _camp,
    "mm_melanger": _melanger,
    "mm_lancer": _lancer,
    "mm_commencer": _commencer,
    "mm_trouve": _trouve,
    "mm_passer": _passer,
    "mm_faute": _faute,
    "mm_abandonner": _abandonner,
    "mm_retirer": _retirer,
    "mm_suivant": _suivant,
}


def mm_action(etat, i, message, maintenant):
    fn = MM_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"]:
        return []
    ev = []
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] += 1
    return res


# =============================================================
# MINUTEUR
# =============================================================
def mm_prochaine_echeance(etat):
    return etat["echeance"]


def mm_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    phase = etat["phase"]
    if phase == "equipes":
        if any(len(_membres(etat, e)) < PAR_EQUIPE for e in (0, 1)):
            _repartir(etat)
        _commencer_manche(etat, etat["equipe"], maintenant)
    elif phase == "pret":
        i = etat["joueur"]
        etat["passages"][i] += 1
        etat["manques"][i] = True         # ne sert que s il est deconnecte (voir _prochain)
        # Un absent ne compte pas : sinon une equipe entiere en veille arretait la partie de l autre.
        if etat["partis"][i] or not _tour_vide(etat):
            _preparer_tour(etat, etat["equipe"], maintenant)      # un coequipier prend la main
    elif phase == "tour":
        _finir_tour(etat, maintenant)
    elif phase == "manche":
        _suite(etat, maintenant)
    etat["version"] += 1
    return []


# =============================================================
# DEPARTS ET RETOURS
# =============================================================
def mm_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    if etat["phase"] == "pret" and index == etat["joueur"]:
        etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])
    elif etat["phase"] == "manche" and all(etat["suivants"][j] for j in _presents(etat)):
        etat["echeance"] = min(etat["echeance"], maintenant + 3)
    # En plein tour, le chrono court : il peut revenir, sinon il sonne et l autre equipe joue.


def mm_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["manques"][index] = False
    etat["version"] += 1
    if etat["phase"] == "pret" and index == etat["joueur"] \
            and rallonge(etat, index, [etat["manche"], etat["passages"][index]]):
        etat["echeance"] = maintenant + _D["pret"]
