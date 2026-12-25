"""
Moteur de regles du Petit Bac du comptoir (prefixe pb_).

Meme principe que mime.py : moteur PUR, sans reseau ni horloge implicite (le
temps est passe en parametre). Chaque action prend l etat (un dict serialisable
en JSON) et renvoie la liste des messages a envoyer, au format {"a": index ou
None pour tous, "msg": {...}}. Chiffres : petitbac_config.json, categories et
lettres : petitbac_categories.py, comparaison des reponses : petitbac_mots.py.

Une manche :
  - « lettre » : les cinq categories sont la, la lettre se fait attendre.
  - « ecriture » : chacun remplit sa feuille en secret. Le telephone envoie au
    fil de la frappe : a la fin du temps, ce qui est ecrit compte. Le premier a
    avoir tout rempli crie « Bac ! » : il reste 10 secondes aux autres.
  - « controle » : toutes les reponses sont devoilees, les identiques deja
    rassemblees, celles qui n ont pas la bonne lettre deja barrees. Chacun peut
    contester, deux fois au plus. Rien de conteste : on passe aux points.
  - « vote » : la table juge les reponses contestees, toutes sur un seul ecran.
    Ceux qui l ont ecrite ne votent pas. Il faut plus de contre que de pour pour
    refuser ; qui ne vote pas laisse decider les autres.
  - « resultat » : 1 point par reponse valable, 2 si personne d autre ne l a. Une
    reponse refusee fait boire son auteur, une fausse alerte celui qui conteste.
    Le moins de points de la manche boit. Le premier « Bac ! » dont tout est
    valable distribue 2 gorgees.
Fin : le dernier au classement boit 3.
"""
import json
import os
import random

import suivi
from distribution import dire_distribution, lire_distribution
from doses import lire_doses
from petitbac_categories import PB_CATEGORIES, PB_LETTRES, PB_RARES, PB_THEMES
from petitbac_mots import initiales, mots, regrouper
from scrutin import rallonge

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "petitbac_config.json"), encoding="utf-8") as _f:
    PB_CONFIG = json.load(_f)

PB_JOUEURS_MIN = PB_CONFIG["joueurs"]["min"]
PB_JOUEURS_MAX = PB_CONFIG["joueurs"]["max"]
NB_CATEGORIES = PB_CONFIG["categories_par_manche"]
_D = PB_CONFIG["delais"]
_G = PB_CONFIG["gorgees"]
_C = PB_CONFIG["contestations"]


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


def _entier(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _propre(v):
    """Une reponse recue : une ligne de texte bornee."""
    if not isinstance(v, str):
        return ""
    v = "".join(c if c.isprintable() else " " for c in v[:4 * PB_CONFIG["longueur_max"]])
    return " ".join(v.split())[:PB_CONFIG["longueur_max"]].strip()


def _lettres(etat, i):
    """Les lettres permises au joueur i : celle de la manche, et sa lettre de secours."""
    return {etat["tirage"][etat["manche"]]["lettre"], etat["secours"].get(str(i))} - {None}


def _defaut(etat, i, k):
    """Pourquoi la reponse k du joueur i ne vaut rien d office : "vide", "lettre", "court" ou None."""
    texte = etat["reponses"].get(str(i), [""] * NB_CATEGORIES)[k]
    if not texte:
        return "vide"
    if not initiales(texte, etat["tirage"][etat["manche"]]["categories"][k]["genre"]) & _lettres(etat, i):
        return "lettre"
    return "court" if len("".join(mots(texte))) < 2 else None


def _remplis(etat, i):
    return sum(1 for t in etat["reponses"].get(str(i), []) if t)


# =============================================================
# CREATION
# =============================================================
def _tirer_lettres(nb, deja):
    """nb lettres differentes, une rare au plus, pas celles de la partie d avant s il en reste assez."""
    fraiches = [x for x in PB_LETTRES if x not in deja]
    if len(fraiches) < nb:
        fraiches = list(PB_LETTRES)
    lettres = random.sample(fraiches, nb)
    if random.random() < PB_CONFIG["lettre_rare"]:
        lettres[random.randrange(nb)] = random.choice(PB_RARES)
    return lettres


def _tirer_categories(lettre, deja):
    """Cinq themes differents, dont toujours un classique et un de bar ou de soiree ; jamais une categorie infaisable."""
    themes = ["classique", random.choice(["bar", "soiree"])]
    themes += random.sample([t for t in PB_THEMES if t not in themes], NB_CATEGORIES - 2)
    choisies = []
    for theme in themes:
        possibles = [c for c in PB_CATEGORIES if c[0] == theme and lettre not in c[2]]
        neuves = [c for c in possibles if c[1] not in deja] or possibles
        choisies.append(random.choice(neuves))
    random.shuffle(choisies)
    return [{"theme": t, "nom_theme": PB_THEMES[t], "texte": texte, "genre": genre} for t, texte, _, genre in choisies]


def pb_initialiser(noms, maintenant, manches=None, deja=None, lettres=None, doses=None):
    """deja, lettres : les categories de la soiree et les lettres de la partie d avant."""
    n = len(noms)
    manches = _entier(manches)
    if manches not in PB_CONFIG["manches"]["choix"]:
        manches = PB_CONFIG["manches"]["defaut"]
    # Quand presque tout est sorti, on repart de zero.
    deja = [d for d in (deja or []) if isinstance(d, str)]
    if len(deja) + manches * NB_CATEGORIES > 0.7 * len(PB_CATEGORIES):
        deja = []
    tirage = []
    for lettre in _tirer_lettres(manches, lettres or []):
        categories = _tirer_categories(lettre, deja)
        deja = deja + [c["texte"] for c in categories]
        tirage.append({"lettre": lettre, "categories": categories})
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "nb_manches": manches,
        "tirage": tirage,            # SECRET : les lettres et les categories a venir
        "deja": deja,
        "lettres": [t["lettre"] for t in tirage],
        "manche": 0,                 # indice de la manche en cours
        "phase": "lettre",
        "points": [0] * n,
        "gorgees": [0] * n,
        "uniques": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "final": None,
        "echeance": None,
        "message": "",
    }
    _ouvrir_manche(etat, maintenant)
    return etat


def _ouvrir_manche(etat, maintenant):
    etat.update(
        phase="lettre",
        reponses={},                 # str(joueur) -> cinq textes : SECRET jusqu au controle
        finis=[False] * etat["nb_joueurs"],
        bac=None,                    # le premier a avoir tout rempli
        secours={},                  # str(joueur) -> lettre : SECRET jusqu au controle (objet)
        groupes=[],                  # les reponses valables, rassemblees (a partir du controle)
        rejets=[],                   # celles qui n ont pas la bonne lettre
        votes={},                    # str(groupe) -> {str(joueur): valable ?} : SECRET jusqu au resultat
        suivants=[False] * etat["nb_joueurs"],
        resultat=None,
        echeance=maintenant + _D["lettre"],
    )
    reste = etat["nb_manches"] - etat["manche"]
    etat["message"] = "Dernière lettre !" if reste == 1 else "La lettre arrive…"


# =============================================================
# ETAT PUBLIC ET MESSAGES PRIVES
# =============================================================
def pb_etat_public(etat, maintenant):
    phase = etat["phase"]
    delai = None
    if etat["echeance"] is not None:
        # La marge du reseau est pour le serveur : a 0, le telephone envoie sa derniere frappe.
        marge = _D["reseau"] if phase == "ecriture" else 0
        delai = max(0, round(etat["echeance"] - marge - maintenant))
    t = etat["tirage"][etat["manche"]] if etat["manche"] < len(etat["tirage"]) else None
    devoile = phase in ("controle", "vote", "resultat")
    groupes = None
    if devoile:
        groupes = []
        for g in etat["groupes"]:
            pub = {k: g[k] for k in ("id", "categorie", "texte", "joueurs", "conteste_par")}
            if phase == "resultat":
                pub.update({k: g[k] for k in ("valable", "points", "pour", "contre")})
            groupes.append(pub)
    return {
        "type": "pb_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": phase,
        "manche": etat["manche"] + (0 if phase == "fin" else 1),
        "nb_manches": etat["nb_manches"],
        "lettre": t["lettre"] if t and phase not in ("lettre", "fin") else None,
        "categories": [{k: c[k] for k in ("theme", "nom_theme", "texte", "genre")} for c in t["categories"]]
        if t and phase != "fin" else [],
        "remplis": [_remplis(etat, i) for i in range(etat["nb_joueurs"])],
        "finis": etat["finis"],
        "bac": etat["bac"],
        "groupes": groupes,
        "rejets": etat["rejets"] if devoile else None,
        "secours": etat["secours"] if devoile else {},
        "a_vote": [not _a_juger(etat, i) for i in range(etat["nb_joueurs"])] if phase == "vote" else None,
        "contestations": _C,
        "suivants": etat["suivants"],
        "points": etat["points"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "resultat": etat["resultat"] if phase == "resultat" else None,
        "final": etat["final"],
        "delai": delai,
        "message": etat["message"],
    }


def pb_prive(etat, i):
    """Ce que le joueur i est seul a savoir : sa feuille, sa lettre de secours, ses votes (page rechargee)."""
    if not 0 <= i < etat["nb_joueurs"] or etat["phase"] == "fin":
        return None
    return {"type": "pb_feuille", "index": i, "manche": etat["manche"] + 1,
            "reponses": etat["reponses"].get(str(i), [""] * NB_CATEGORIES),
            "secours": etat["secours"].get(str(i)),
            "votes": {g: v[str(i)] for g, v in etat["votes"].items() if str(i) in v}}


# =============================================================
# DEROULEMENT
# =============================================================
def _devoiler(etat, maintenant):
    """Fin de l ecriture : on rassemble les reponses identiques et on barre les mauvaises lettres."""
    etat["groupes"], etat["rejets"] = [], []
    for k, c in enumerate(etat["tirage"][etat["manche"]]["categories"]):
        bonnes = []
        for i in range(etat["nb_joueurs"]):
            defaut = _defaut(etat, i, k)
            if defaut is None:
                bonnes.append((i, etat["reponses"][str(i)][k]))
            elif defaut != "vide":
                etat["rejets"].append({"categorie": k, "joueur": i, "texte": etat["reponses"][str(i)][k], "raison": defaut})
        for g in regrouper(bonnes, c["genre"]):
            etat["groupes"].append({"id": len(etat["groupes"]), "categorie": k, **g, "conteste_par": [],
                                    "valable": True, "points": 0, "pour": [], "contre": []})
    if not etat["groupes"]:
        _compter(etat, maintenant)
        return
    etat["phase"] = "controle"
    etat["suivants"] = [False] * etat["nb_joueurs"]
    etat["message"] = "Une réponse douteuse ? Touche-la."
    duree = min(_D["controle_max"], _D["controle"] + _D["controle_joueur"] * len(_presents(etat)))
    etat["echeance"] = maintenant + duree
    _rearmer(etat, maintenant)


def _contestes(etat):
    return [g for g in etat["groupes"] if g["conteste_par"]]


def _a_juger(etat, i):
    """Les reponses contestees sur lesquelles le joueur i n a pas encore vote."""
    return [g["id"] for g in _contestes(etat) if i not in g["joueurs"] and str(i) not in etat["votes"].get(str(g["id"]), {})]


def _attendus_vote(etat):
    # suivants : un retardataire arrive en plein vote peut voter, mais on ne l attend pas.
    return [i for i in _presents(etat) if not etat["suivants"][i] and _a_juger(etat, i)]


def _apres_controle(etat, ev, maintenant):
    contestes = _contestes(etat)
    if not contestes:
        _compter(etat, maintenant)
        return
    etat["phase"] = "vote"
    etat["suivants"] = [False] * etat["nb_joueurs"]
    # Contester, c est deja voter contre (on peut encore changer d avis).
    etat["votes"] = {str(g["id"]): {str(i): False for i in g["conteste_par"]} for g in contestes}
    ev.extend(_prive(i, pb_prive(etat, i)) for i in sorted({i for g in contestes for i in g["conteste_par"]}))
    etat["message"] = "La table juge : on garde ou on refuse ?"
    etat["echeance"] = maintenant + _D["vote"]
    if not _attendus_vote(etat):
        _compter(etat, maintenant)


def _compter(etat, maintenant):
    """La fin de la manche : les votes, les points, les gorgees."""
    n, d, pts = etat["nb_joueurs"], etat["doses"], PB_CONFIG["points"]
    gains, boit = [0] * n, [0] * n
    valables, uniques = [0] * n, [0] * n
    refusees, alertes = [], []
    for g in etat["groupes"]:
        if g["conteste_par"]:
            votes = etat["votes"].get(str(g["id"]), {})
            g["pour"] = sorted(int(i) for i, v in votes.items() if v)
            g["contre"] = sorted(int(i) for i, v in votes.items() if not v)
            g["valable"] = len(g["contre"]) <= len(g["pour"])
            fautifs = g["conteste_par"] if g["valable"] else g["joueurs"]
            for i in fautifs:
                boit[i] += d["fausse_alerte"] if g["valable"] else d["refusee"]
                (alertes if g["valable"] else refusees).append({"joueur": i, "groupe": g["id"]})
        if not g["valable"]:
            continue
        seul = len(g["joueurs"]) == 1
        g["points"] = pts["unique"] if seul else pts["partagee"]
        for i in g["joueurs"]:
            gains[i] += g["points"]
            valables[i] += 1
            uniques[i] += seul
    presents = _presents(etat)
    pire = min((gains[i] for i in presents), default=0)
    derniers = [i for i in presents if gains[i] == pire] if any(gains[i] > pire for i in presents) else []
    for i in derniers:
        boit[i] += d["dernier"]
    for i in range(n):
        etat["points"][i] += gains[i]
        etat["gorgees"][i] += boit[i]
        etat["uniques"][i] += uniques[i]
        if uniques[i] == NB_CATEGORIES:
            suivi.noter(etat, "carton", i)
    cartons = [i for i in range(n) if uniques[i] == NB_CATEGORIES]
    bac = etat["bac"]
    distribution = None
    if bac is not None and valables[bac] == NB_CATEGORIES and d["bac_distribue"] and len(presents) > 1 \
            and not etat["partis"][bac]:
        distribution = {"joueur": bac, "nb": d["bac_distribue"], "pour": None}   # None tant qu il n a pas choisi
    etat["resultat"] = {"manche": etat["manche"] + 1, "gains": gains, "boit": boit, "derniers": derniers,
                        "refusees": refusees, "alertes": alertes, "cartons": cartons, "distribution": distribution}
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    etat["phase"] = "resultat"
    etat["suivants"] = [False] * n
    noms, mieux = etat["noms"], max(gains, default=0)
    if cartons:
        etat["message"] = "Carton plein : " + ", ".join(noms[i] for i in cartons) + " !"
    elif mieux:
        etat["message"] = f"Meilleure feuille : {', '.join(noms[i] for i in range(n) if gains[i] == mieux)} ({mieux} pts)."
    else:
        etat["message"] = "Personne ne marque sur cette lettre."
    etat["echeance"] = maintenant + _D["resultat"]
    _rearmer(etat, maintenant)


def _manche_suivante(etat, ev, maintenant):
    etat["manche"] += 1
    if etat["manche"] >= etat["nb_manches"]:
        _terminer(etat, ev)
    else:
        _ouvrir_manche(etat, maintenant)


def pb_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : la lettre en cours est la derniere."""
    ev = []
    if etat["phase"] == "fin":
        return ev
    # La lettre n est pas encore tombee, et on a deja joue : inutile d en ouvrir une de plus.
    if forcer or (etat["phase"] == "lettre" and etat["manche"] > 0):
        _terminer(etat, ev)
    else:
        etat["nb_manches"] = etat["manche"] + 1
        if etat["phase"] in ("lettre", "ecriture"):
            etat["message"] = "Temps écoulé : dernière lettre !"
    etat["version"] += 1
    return ev


def _terminer(etat, ev):
    n, pts = etat["nb_joueurs"], etat["points"]
    ordre = sorted(range(n), key=lambda j: (-pts[j], -etat["uniques"][j], j))
    meilleur, pire = max(pts, default=0), min(pts, default=0)
    gagnants = [j for j in range(n) if pts[j] == meilleur]
    derniers = [j for j in range(n) if pts[j] == pire and pire != meilleur]
    dose = etat["doses"]["fin_dernier"]
    for j in derniers:
        etat["gorgees"][j] += dose
    originaux = [j for j in range(n) if etat["uniques"][j] == max(etat["uniques"]) > 0]
    etat["final"] = {"classement": ordre, "gagnants": gagnants, "uniques": etat["uniques"], "originaux": originaux,
                     "derniers": [{"joueur": j, "boit": dose} for j in derniers]}
    etat["phase"] = "fin"
    etat["echeance"] = None
    etat["message"] = "Victoire de " + ", ".join(etat["noms"][j] for j in gagnants) + " !"
    ev.append(_tous({"type": "pb_fin", "final": etat["final"]}))


# =============================================================
# ACTIONS
# =============================================================
def _noter(etat, i, message):
    """Range la feuille recue. Vrai si le nombre de cases remplies a change (la table le voit)."""
    recues = message.get("reponses")
    if not isinstance(recues, list) or len(recues) != NB_CATEGORIES:
        return False
    avant = _remplis(etat, i)
    etat["reponses"][str(i)] = [_propre(t) for t in recues]
    return _remplis(etat, i) != avant


def _ecrire(etat, ev, i, message, maintenant):
    """La frappe, au fil de l eau. Sans reponse, et sans prevenir la table tant que le compte ne bouge pas."""
    if etat["phase"] != "ecriture" or message.get("manche") != etat["manche"] + 1 or etat["finis"][i]:
        return []
    return ev if _noter(etat, i, message) else []


def _a_corriger(etat, i):
    """Ce qui manque a sa feuille pour crier « Bac ! », ou None."""
    for k in range(NB_CATEGORIES):
        defaut = _defaut(etat, i, k)
        if defaut == "vide":
            return "Il te reste des cases vides."
        if defaut:
            return (f"« {etat['reponses'][str(i)][k]} » ne va pas : il faut un mot en "
                    f"{' ou '.join(sorted(_lettres(etat, i)))}.")
    return None


def _bac(etat, ev, i, message, maintenant):
    if etat["phase"] != "ecriture" or message.get("manche") != etat["manche"] + 1:
        return _erreur(i, "Trop tard, les feuilles sont ramassées.")
    if etat["finis"][i]:
        return []
    change = _noter(etat, i, message)
    refus = _a_corriger(etat, i)
    if refus:
        if not change:
            return _erreur(i, refus)
        ev.extend(_erreur(i, refus))     # la feuille a bouge : la table voit le nouveau compte
        return ev
    etat["finis"][i] = True
    if etat["bac"] is None:
        etat["bac"] = i
        etat["message"] = f"{etat['noms'][i]} a tout rempli : plus que {_D['bac']} secondes !"
        etat["echeance"] = min(etat["echeance"], maintenant + _D["bac"] + _D["reseau"])
        ev.append(_tous({"type": "pb_bac", "joueur": i}))
    if all(etat["finis"][j] for j in _presents(etat)):
        _devoiler(etat, maintenant)
    return ev


def _groupe(etat, message):
    k = _entier(message.get("groupe"))
    return etat["groupes"][k] if k is not None and 0 <= k < len(etat["groupes"]) else None


def _contester(etat, ev, i, message, maintenant):
    g = _groupe(etat, message)
    if etat["phase"] != "controle" or g is None:
        return _erreur(i, "Trop tard pour contester.")
    if i in g["joueurs"]:
        return _erreur(i, "C'est ta réponse !")
    if message.get("oui") is False:
        if i not in g["conteste_par"]:
            return []
        g["conteste_par"].remove(i)
        return ev
    if i in g["conteste_par"]:
        return []
    if sum(1 for x in etat["groupes"] if i in x["conteste_par"]) >= _C["par_joueur"]:
        return _erreur(i, f"{_C['par_joueur']} contestations au plus par lettre. Retire-en une d'abord.")
    if not g["conteste_par"] and len(_contestes(etat)) >= _C["table"]:
        return _erreur(i, f"La table a déjà {_C['table']} réponses à juger.")
    g["conteste_par"].append(i)
    return ev


def _voter(etat, ev, i, message, maintenant):
    g = _groupe(etat, message)
    if etat["phase"] != "vote" or g is None or not g["conteste_par"]:
        return _erreur(i, "Le vote est fini.")
    if i in g["joueurs"]:
        return _erreur(i, "Tu ne votes pas pour ta réponse : défends-la !")
    if not isinstance(message.get("valable"), bool):
        return []
    votes = etat["votes"][str(g["id"])]
    if votes.get(str(i)) is message["valable"]:
        return []
    votes[str(i)] = message["valable"]
    ev.append(_prive(i, pb_prive(etat, i)))
    if not _attendus_vote(etat):
        _compter(etat, maintenant)
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] not in ("controle", "resultat") or etat["suivants"][i]:
        return []
    # Un double appui, parti a l ecran d avant, ne doit pas valoir pour le suivant.
    if message.get("phase") not in (None, etat["phase"]):
        return []
    etat["suivants"][i] = True
    if all(etat["suivants"][j] for j in _presents(etat)):
        if etat["phase"] == "controle":
            _apres_controle(etat, ev, maintenant)
        else:
            _manche_suivante(etat, ev, maintenant)
    return ev


def _distribuer(etat, ev, i, message, maintenant):
    if etat["phase"] != "resultat":
        return _erreur(i, "Trop tard pour distribuer.")
    d = etat["resultat"]["distribution"]
    if d is None or d["joueur"] != i or d["pour"] is not None:
        return []
    pour = lire_distribution(message.get("pour"), i, d["nb"], etat["partis"])
    if pour is None:
        return _erreur(i, "Choisis à qui tu donnes tes gorgées.")
    d["pour"] = pour
    for j in pour:
        etat["gorgees"][j] += 1
    etat["message"] = f"{etat['noms'][i]} distribue : {dire_distribution(pour, etat['noms'])}."
    ev.append(_tous({"type": "pb_distribution", "joueur": i, "pour": pour}))
    # Que chacun ait le temps de voir ce qu il recoit avant la lettre suivante.
    etat["echeance"] = max(etat["echeance"] or 0, maintenant + _D["apres_distribution"])
    return ev


def pb_objet(etat, i):
    """
    Grande Soiree, objet « Lettre de secours » : pour lui seul, une deuxieme lettre
    vaut aussi sur cette feuille. Hors de PB_ACTIONS : seul jeux/objets.py l appelle.
    """
    if etat["phase"] != "ecriture" or not 0 <= i < etat["nb_joueurs"] or etat["finis"][i]:
        return _erreur(i, "Garde-la pour quand tu remplis ta feuille.")
    if str(i) in etat["secours"]:
        return _erreur(i, "Tu as déjà une lettre de secours sur cette feuille.")
    t = etat["tirage"][etat["manche"]]
    textes = {c["texte"] for c in t["categories"]}
    interdites = {t["lettre"]} | {x for c in PB_CATEGORIES if c[1] in textes for x in c[2]}
    etat["secours"][str(i)] = random.choice([x for x in PB_LETTRES if x not in interdites]
                                            or [x for x in PB_LETTRES if x != t["lettre"]])
    etat["version"] += 1
    return [_prive(i, {"type": "pb_secours", "index": i, "manche": etat["manche"] + 1, "lettre": etat["secours"][str(i)]})]


PB_ACTIONS = {
    "pb_ecrire": _ecrire,
    "pb_bac": _bac,
    "pb_contester": _contester,
    "pb_voter": _voter,
    "pb_suivant": _suivant,
    "pb_distribuer": _distribuer,
}


def pb_action(etat, i, message, maintenant):
    fn = PB_ACTIONS.get(message.get("type"))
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
def pb_prochaine_echeance(etat):
    return etat["echeance"]


def pb_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev = []
    phase = etat["phase"]
    if phase == "lettre":
        etat["phase"] = "ecriture"
        etat["message"] = f"Un mot en {etat['tirage'][etat['manche']]['lettre']} par case !"
        etat["echeance"] = maintenant + _D["ecriture"] + _D["reseau"]
    elif phase == "ecriture":
        _devoiler(etat, maintenant)
    elif phase == "controle":
        _apres_controle(etat, ev, maintenant)
    elif phase == "vote":
        _compter(etat, maintenant)
    elif phase == "resultat":
        _manche_suivante(etat, ev, maintenant)
    etat["version"] += 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def pb_ajouter_joueur(etat, nom, maintenant):
    """
    Un retardataire s assoit avec les points du dernier des presents, et joue des
    la lettre en cours. Pendant le controle, le vote ou les points, on ne l attend pas.
    """
    points = [etat["points"][j] for j in _presents(etat)] or etat["points"]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["finis"].append(False)
    etat["suivants"].append(etat["phase"] in ("controle", "vote", "resultat"))
    etat["points"].append(min(points, default=0))
    etat["gorgees"].append(0)
    etat["uniques"].append(0)
    if etat["resultat"]:
        etat["resultat"]["gains"].append(0)
        etat["resultat"]["boit"].append(0)
    etat["version"] += 1
    etat["message"] = nom + " rejoint la partie."
    if etat["phase"] == "ecriture":
        etat["echeance"] = max(etat["echeance"] or 0, maintenant + _D["arrivee"] + _D["reseau"])


def pb_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    _rearmer(etat, maintenant)


def pb_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    if etat["phase"] == "ecriture" and not etat["finis"][index] and rallonge(etat, index, etat["manche"]):
        etat["echeance"] = max(etat["echeance"] or 0, maintenant + _D["retour"] + _D["reseau"])


def _rearmer(etat, maintenant):
    """Un depart : si plus personne n est attendu, on avance vite."""
    presents, phase = _presents(etat), etat["phase"]
    if phase == "ecriture":
        attendus = [j for j in presents if not etat["finis"][j]]
    elif phase in ("controle", "resultat"):
        attendus = [j for j in presents if not etat["suivants"][j]]
    elif phase == "vote":
        attendus = _attendus_vote(etat)
    else:
        return
    if not attendus:
        etat["echeance"] = min(etat["echeance"] or maintenant, maintenant + _D["absent"])
