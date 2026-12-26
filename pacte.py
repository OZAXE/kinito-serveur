"""
Moteur de regles du Pacte (partager ou trahir, prefixe pa_).

Meme principe que quidenous.py : moteur PUR, sans reseau ni horloge implicite
(le temps est passe en parametre). Chaque action prend l etat (un dict
serialisable en JSON) et renvoie la liste des messages a envoyer, au format
{"a": index ou None pour tous, "msg": {...}}. jeux/pacte.py diffuse pa_etat
apres chaque action acceptee. Chiffres : pacte_config.json.

Regles :
  - A chaque manche, la table est coupee en paires, qui changent pour que
    chacun croise tout le monde. Chaque paire a une cagnotte.
  - Phase « nego » : on se parle, puis chacun signe en secret, partager ou
    trahir. On peut changer d avis jusqu a la fin de la phase.
  - Phase « revelation » : les pactes se decouvrent un par un, la plus grosse
    cagnotte en dernier. Deux partages : moitie chacun. Un seul traitre : il
    rafle tout, l autre boit. Deux traitres : rien pour personne, les deux boivent.
  - La confiance (des coeurs, 0 a 4, vus de tous) : +1 quand on partage, zero
    quand on trahit. Elle gonfle la cagnotte, et chaque coeur garde rapporte des
    points a la fin. Trahir quelqu un qui n a plus aucun coeur ne coute rien : la
    table peut punir un traitre, qui ne gagne donc pas en trahissant tout le temps.
  - Table impaire : le joueur sans partenaire est l indic. Il ecoute et parie
    sur l issue d un pacte. Chacun l est a son tour.
  - Toutes les trois manches, une clause : cagnottes doublees et une contrainte.
  - Pas de signature : le pacte est rompu, celui qui a signe garde sa moitie.
"""
import json
import os
import random

import suivi
from doses import lire_doses
from scrutin import rallonge

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "pacte_config.json"), encoding="utf-8") as _f:
    PA_CONFIG = json.load(_f)

PA_JOUEURS_MIN = PA_CONFIG["joueurs"]["min"]
PA_JOUEURS_MAX = PA_CONFIG["joueurs"]["max"]
_D = PA_CONFIG["delais"]
_G = PA_CONFIG["gorgees"]
_C = PA_CONFIG["confiance"]
ISSUES = ("partage", "trahison", "double")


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


def _paire_de(etat, i):
    return next((p for p in etat["paires"] if i in p["joueurs"]), None)


def _cle(a, b):
    return f"{min(a, b)}-{max(a, b)}"


# =============================================================
# CREATION
# =============================================================
def pa_initialiser(noms, maintenant, manches=None, doses=None):
    n = len(noms)
    if isinstance(manches, bool) or not isinstance(manches, int) or manches not in PA_CONFIG["manches"]["choix"]:
        manches = PA_CONFIG["manches"]["defaut"]
    clauses = list(range(len(PA_CONFIG["clauses"]["types"])))
    random.shuffle(clauses)
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "nb_manches": manches,
        "manche": 0,
        "phase": "nego",
        "paires": [],                # {joueurs, cagnotte, issue, choix, gains, boit, avocat} : a decouvrir une par une
        "devoiles": 0,
        "clause": None,
        "clauses": clauses,          # ordre de tirage
        "choix": {},                 # str(joueur) -> "partager" ou "trahir" : SECRET jusqu a la revelation
        "avocats": [],               # objet de Grande Soiree : SECRET aussi
        "indic": None,
        "pari": None,                # {"paire", "issue"} : SECRET jusqu a la revelation de ce pacte
        "indic_resultat": None,
        "suivants": [False] * n,
        "points": [0] * n,
        "confiance": [_C["depart"]] * n,
        "gorgees": [0] * n,
        "doses": lire_doses(_G, {"doses": doses}),
        "partages": [0] * n,
        "trahisons": [0] * n,
        "rafles": [0] * n,           # trahisons reussies
        "plus_gros": [0] * n,        # la plus grosse cagnotte raflee seul
        "pire": None,                # la pire trahison, pour l album de la soiree : {"traitre", "victime", "pot"}
        "fois_indic": [0] * n,
        "rencontres": {},            # "a-b" -> nombre de pactes ensemble
        "dernieres_paires": [],
        "souvenirs": {},             # "i>j" -> ce que i a fait a j la derniere fois
        "final": None,
        "echeance": None,
        "fin_nego": None,
        "message": "",
    }
    _commencer_manche(etat, maintenant)
    etat["echeance"] = etat["fin_nego"] = maintenant + _D["nego"] + _D["premier"]
    return etat


def _tirer_paires(etat, presents):
    """
    Les paires qui se sont le moins vues, sans refaire celles de la manche d avant.
    Table impaire : l indic est un de ceux qui l ont le moins ete.
    """
    libres = list(presents)
    indic = None
    if len(libres) % 2:
        moins = min(etat["fois_indic"][i] for i in libres)
        candidats = [i for i in libres if etat["fois_indic"][i] == moins]
        frais = [i for i in candidats if i != etat["indic"]]
        indic = random.choice(frais or candidats)
        libres.remove(indic)
    meilleur, paires = None, []
    for _ in range(150):
        random.shuffle(libres)
        essai = [sorted(libres[k:k + 2]) for k in range(0, len(libres), 2)]
        cles = [_cle(a, b) for a, b in essai]
        cout = sum(3 ** min(12, etat["rencontres"].get(c, 0)) + (2 if c in etat["dernieres_paires"] else 0) for c in cles)
        if meilleur is None or cout < meilleur:
            meilleur, paires = cout, essai
    return paires, indic


def _commencer_manche(etat, maintenant):
    n = etat["nb_joueurs"]
    presents = _presents(etat)
    etat.update(choix={}, avocats=[], pari=None, indic_resultat=None, devoiles=0, clause=None, suivants=[False] * n)
    if len(presents) < 2:
        etat.update(phase="attente", paires=[], echeance=maintenant + _D["attente"],
                    message="Il faut être deux pour un pacte. On attend du monde.")
        return
    paires, indic = _tirer_paires(etat, presents)
    numero, c = etat["manche"] + 1, PA_CONFIG["clauses"]
    if numero % c["tous_les"] == 0 and numero < etat["nb_manches"]:
        etat["clause"] = dict(c["types"][etat["clauses"][numero // c["tous_les"] % len(etat["clauses"])]], fois=c["fois"])
    fois = etat["clause"]["fois"] if etat["clause"] else 1
    q = PA_CONFIG["cagnotte"]
    etat["paires"] = sorted((
        {"joueurs": p, "cagnotte": fois * (q["base"] + q["par_coeur"] * sum(etat["confiance"][i] for i in p)),
         "issue": None, "choix": None, "gains": None, "boit": None, "avocat": None} for p in paires),
        key=lambda p: p["cagnotte"])
    etat["dernieres_paires"] = [_cle(*p) for p in paires]
    for c_ in etat["dernieres_paires"]:
        etat["rencontres"][c_] = etat["rencontres"].get(c_, 0) + 1
    etat["indic"] = indic
    if indic is not None:
        etat["fois_indic"][indic] += 1
    etat["phase"] = "nego"
    etat["echeance"] = etat["fin_nego"] = maintenant + _D["nego"]
    etat["message"] = ("Dernier pacte !" if numero == etat["nb_manches"] else
                       "Premier pacte : parlez-vous !" if numero == 1 else "Parlez-vous, puis signez en secret.")
    _accelerer(etat, maintenant)


# =============================================================
# ETAT PUBLIC
# =============================================================
def pa_etat_public(etat, maintenant):
    delai = None
    if etat["echeance"] is not None:
        delai = max(0, round(etat["echeance"] - maintenant))
    n = etat["nb_joueurs"]
    return {
        "type": "pa_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": etat["phase"],
        "manche": min(etat["manche"] + 1, etat["nb_manches"]),
        "nb_manches": etat["nb_manches"],
        "clause": etat["clause"],
        # Un pacte pas encore decouvert n a ni choix, ni issue, ni gains.
        "paires": etat["paires"],
        "devoiles": etat["devoiles"],
        "indic": etat["indic"],
        "indic_resultat": etat["indic_resultat"],
        "indic_gains": PA_CONFIG["indic"],
        "a_signe": [str(i) in etat["choix"] or (i == etat["indic"] and etat["pari"] is not None) for i in range(n)],
        "suivants": etat["suivants"],
        "points": etat["points"],
        "confiance": etat["confiance"],
        "confiance_max": _C["max"],
        "points_coeur": _C["points_fin"],
        "partages": etat["partages"],
        "trahisons": etat["trahisons"],
        "souvenirs": etat["souvenirs"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "final": etat["final"],
        "delai": delai,
        "message": etat["message"],
    }


def pa_choix(etat, i):
    """Ce que le joueur i a deja signe ou parie, pour lui seul (page rechargee). None s il n a rien fait."""
    if etat["phase"] != "nego" or not 0 <= i < etat["nb_joueurs"]:
        return None
    pari = etat["pari"] if i == etat["indic"] else None
    choix = etat["choix"].get(str(i))
    if choix is None and pari is None and i not in etat["avocats"]:
        return None
    return {"type": "pa_choix", "index": i, "manche": etat["manche"] + 1, "choix": choix, "pari": pari,
            "avocat": i in etat["avocats"]}


# =============================================================
# DEROULEMENT
# =============================================================
def _decouvrir(etat, ev, maintenant):
    """Le pacte suivant se decouvre : gains, confiance, gorgees, et le pari de l indic s il porte dessus."""
    k = etat["devoiles"]
    p = etat["paires"][k]
    joueurs, pot, doses, noms = p["joueurs"], p["cagnotte"], etat["doses"], etat["noms"]
    choix = [etat["choix"].get(str(i)) for i in joueurs]
    gains, boit = [0, 0], [0, 0]
    if None in choix:
        issue = "rompu"
        for c, i in enumerate(joueurs):
            if choix[c] is not None:
                gains[c] = pot // 2
            elif not etat["partis"][i]:
                boit[c] = doses["sans_signature"]
        muets = [noms[i] for c, i in enumerate(joueurs) if choix[c] is None]
        etat["message"] = "Pacte rompu : pas de signature de " + " ni de ".join(muets) + "."
    elif choix[0] == choix[1] == "partager":
        issue, gains = "partage", [pot // 2, pot // 2]
        etat["message"] = f"{noms[joueurs[0]]} et {noms[joueurs[1]]} tiennent parole."
    elif choix[0] == choix[1]:
        issue, boit = "double", [doses["double"]] * 2
        etat["message"] = f"{noms[joueurs[0]]} et {noms[joueurs[1]]} se trahissent : tout est perdu !"
    else:
        issue = "trahison"
        t = choix.index("trahir")
        gains[t], boit[1 - t] = pot, doses["trahi"]
        i = joueurs[t]
        etat["rafles"][i] += 1
        etat["plus_gros"][i] = max(etat["plus_gros"][i], pot)
        if etat["pire"] is None or pot >= etat["pire"]["pot"]:
            etat["pire"] = {"traitre": i, "victime": joueurs[1 - t], "pot": pot}
        etat["message"] = f"{noms[i]} trahit {noms[joueurs[1 - t]]} et rafle {pot} !"
    p.update(issue=issue, choix=choix, gains=gains, boit=boit, avocat=[i in etat["avocats"] for i in joueurs])
    coeurs = [etat["confiance"][i] for i in joueurs]
    for c, i in enumerate(joueurs):
        etat["points"][i] += gains[c]
        etat["gorgees"][i] += boit[c]
        if issue == "rompu":
            continue
        avant, avocat = coeurs[c], p["avocat"][c]
        etat["souvenirs"][f"{i}>{joueurs[1 - c]}"] = choix[c]
        if choix[c] == "partager":
            etat["partages"][i] += 1
            etat["confiance"][i] = min(_C["max"], avant + (2 if avocat else 1))
        else:
            etat["trahisons"][i] += 1
            if coeurs[1 - c]:            # un traitre connu se trahit sans rien perdre
                etat["confiance"][i] = max(0, avant - 1) if avocat else 0
    pari = etat["pari"]
    if pari is not None and pari["paire"] == k:
        bon = pari["issue"] == issue
        # Un pacte rompu ne se devinait pas : le pari est annule.
        gain = PA_CONFIG["indic"][issue] if bon else 0
        boit_i = 0 if bon or issue == "rompu" else doses["indic_rate"]
        etat["points"][etat["indic"]] += gain
        etat["gorgees"][etat["indic"]] += boit_i
        etat["indic_resultat"] = {"joueur": etat["indic"], "paire": k, "pari": pari["issue"], "bon": bon,
                                  "gain": gain, "boit": boit_i}
    etat["devoiles"] += 1
    ev.append(_tous({"type": "pa_decouvert", "paire": k, **p}))


def _reveler(etat, maintenant):
    etat["phase"] = "revelation"
    etat["echeance"] = maintenant + _D["suspense"]
    etat["message"] = "Tout est signé. On ouvre les pactes…"


def _bilan(etat, maintenant):
    etat["phase"] = "bilan"
    i = etat["indic"]
    if i is not None and etat["pari"] is None and not etat["partis"][i]:
        dose = etat["doses"]["sans_signature"]
        etat["gorgees"][i] += dose
        etat["indic_resultat"] = {"joueur": i, "paire": None, "pari": None, "bon": False, "gain": 0, "boit": dose}
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    etat["echeance"] = maintenant + (_D["bilan"] if _presents(etat) else _D["absent"])


def _manche_suivante(etat, ev, maintenant):
    etat["manche"] += 1
    if etat["manche"] >= etat["nb_manches"]:
        _terminer(etat, ev)
    else:
        _commencer_manche(etat, maintenant)


def pa_ordre(etat, i):
    """Le classement : les points, puis la confiance gardee, puis la plus belle rafle, puis le moins de gorgees."""
    return (-etat["points"][i], -etat["confiance"][i], -etat["plus_gros"][i], etat["gorgees"][i])


def _terminer(etat, ev):
    n = etat["nb_joueurs"]
    bonus = [c * _C["points_fin"] for c in etat["confiance"]]
    etat["points"] = [p + b for p, b in zip(etat["points"], bonus)]
    ordre = {i: pa_ordre(etat, i) for i in range(n)}
    classement = sorted(range(n), key=lambda i: (ordre[i], i))
    pire = min(etat["points"])
    derniers = [i for i in range(n) if etat["points"][i] == pire] if pire < max(etat["points"]) else []
    gagnants = [i for i in range(n) if ordre[i] == ordre[classement[0]]]
    for i in derniers:
        etat["gorgees"][i] += etat["doses"]["fin_dernier"]

    def titre(valeurs):
        haut = max(valeurs)
        return [i for i in range(n) if haut > 0 and valeurs[i] == haut]
    etat["final"] = {
        "classement": classement,
        "gagnants": gagnants,
        "bonus": bonus,
        "derniers": [{"joueur": i, "boit": etat["doses"]["fin_dernier"]} for i in derniers],
        "traitres": titre(etat["rafles"]),
        "rafles": etat["rafles"],
        "loyaux": titre([0 if etat["trahisons"][i] else etat["partages"][i] for i in range(n)]),
    }
    etat.update(phase="fin", echeance=None, choix={}, pari=None, avocats=[],
                message="Le plus malin : " + ", ".join(etat["noms"][i] for i in gagnants) + " !")
    ev.append(_tous({"type": "pa_fin", "final": etat["final"]}))


def pa_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : la manche en cours est la derniere."""
    ev = []
    if etat["phase"] == "fin":
        return ev
    if forcer or etat["phase"] == "attente":
        _terminer(etat, ev)
    else:
        etat["nb_manches"] = etat["manche"] + 1
        if etat["phase"] == "nego":
            etat["message"] = "Temps écoulé : dernier pacte !"
    etat["version"] += 1
    return ev


# =============================================================
# ACTIONS
# =============================================================
def _signer(etat, ev, i, message, maintenant):
    if etat["phase"] != "nego":
        return _erreur(i, "Trop tard, les pactes sont scellés.")
    if _paire_de(etat, i) is None:
        return _erreur(i, "Tu n'as pas de pacte à signer cette fois.")
    choix = message.get("choix")
    if choix not in ("partager", "trahir"):
        return _erreur(i, "Choisis : partager ou trahir.")
    if etat["choix"].get(str(i)) == choix:
        return []
    etat["choix"][str(i)] = choix
    ev.append(_prive(i, pa_choix(etat, i)))
    _accelerer(etat, maintenant)
    return ev


def _parier(etat, ev, i, message, maintenant):
    if etat["phase"] != "nego":
        return _erreur(i, "Trop tard, les pactes sont scellés.")
    if i != etat["indic"]:
        return _erreur(i, "Seul l'indic parie.")
    k, issue = message.get("paire"), message.get("issue")
    if isinstance(k, bool) or not isinstance(k, int) or not 0 <= k < len(etat["paires"]) or issue not in ISSUES:
        return _erreur(i, "Choisis un pacte et son issue.")
    if etat["pari"] == {"paire": k, "issue": issue}:
        return []
    etat["pari"] = {"paire": k, "issue": issue}
    ev.append(_prive(i, pa_choix(etat, i)))
    _accelerer(etat, maintenant)
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] != "bilan" or etat["suivants"][i]:
        return []
    etat["suivants"][i] = True
    if not _attendus(etat):
        _manche_suivante(etat, ev, maintenant)
    return ev


def pa_objet(etat, i, maintenant):
    """
    Grande Soiree, objet « L avocat » : trahir ne coute qu un coeur, partager en rapporte
    deux. Hors de PA_ACTIONS : seul jeux/objets.py l appelle, pour qui a l objet.
    """
    if etat["phase"] != "nego" or _paire_de(etat, i) is None:
        return _erreur(i, "Garde-le pour quand tu as un pacte à signer.")
    if i in etat["avocats"]:
        return _erreur(i, "Ton avocat est déjà sur ce pacte.")
    etat["avocats"].append(i)
    etat["version"] += 1
    return [_prive(i, pa_choix(etat, i))]


PA_ACTIONS = {
    "pa_signer": _signer,
    "pa_parier": _parier,
    "pa_suivant": _suivant,
}


def pa_action(etat, i, message, maintenant):
    fn = PA_ACTIONS.get(message.get("type"))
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
    presents = _presents(etat)
    if etat["phase"] == "nego":
        return [i for i in presents if (_paire_de(etat, i) and str(i) not in etat["choix"])
                or (i == etat["indic"] and etat["pari"] is None)]
    if etat["phase"] == "bilan":
        return [i for i in presents if not etat["suivants"][i]]
    return []


def _accelerer(etat, maintenant):
    """Tout le monde a signe : encore un instant pour changer d avis, puis on ouvre."""
    if etat["phase"] == "nego" and not _attendus(etat):
        etat["echeance"] = min(etat["fin_nego"], maintenant + _D["scelle"])


def pa_prochaine_echeance(etat):
    return etat["echeance"]


def pa_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev = []
    avant = etat["version"]
    if etat["phase"] == "nego":
        _reveler(etat, maintenant)
    elif etat["phase"] == "revelation":
        if etat["devoiles"] < len(etat["paires"]):
            _decouvrir(etat, ev, maintenant)
            etat["echeance"] = maintenant + _D["decouverte"]
        else:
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
def pa_ajouter_joueur(etat, nom, maintenant):
    """
    Un retardataire s assoit avec les points du dernier des presents. Il signe des
    la manche suivante ; d ici la, il fait l indic si la place est libre.
    """
    points = [etat["points"][i] for i in _presents(etat)] or etat["points"]
    i = etat["nb_joueurs"]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["suivants"].append(etat["phase"] == "bilan")
    etat["points"].append(min(points, default=0))
    etat["confiance"].append(_C["depart"])
    for compte in ("gorgees", "partages", "trahisons", "rafles", "plus_gros"):
        etat[compte].append(0)
    etat["fois_indic"].append(min(etat["fois_indic"]))
    etat["version"] += 1
    if etat["phase"] == "attente":
        _commencer_manche(etat, maintenant)
    elif etat["phase"] == "nego" and etat["indic"] is None:
        etat["indic"] = i
        etat["fois_indic"][i] += 1
        etat["echeance"] = etat["fin_nego"] = max(etat["fin_nego"], maintenant + _D["arrivee"])
    etat["message"] = nom + " rejoint la partie."


def pa_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    _accelerer(etat, maintenant)
    if etat["phase"] == "bilan" and not _attendus(etat):
        etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])


def pa_joueur_revenu(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"]:
        return
    etat["partis"][index] = False
    etat["version"] += 1
    if etat["phase"] == "attente" and len(_presents(etat)) >= 2:
        _commencer_manche(etat, maintenant)
    elif etat["phase"] == "nego" and index in _attendus(etat):
        # Le temps de signer, une seule fois par manche ; sinon il retrouve le chrono normal.
        if rallonge(etat, index, etat["manche"]):
            etat["fin_nego"] = max(etat["fin_nego"], maintenant + _D["retour"])
        etat["echeance"] = etat["fin_nego"]
