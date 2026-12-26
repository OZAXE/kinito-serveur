"""
Moteur de regles du Poste-frontiere (un Douanier contre toute la file, prefixe po_).

Meme principe que encheres.py : moteur PUR, sans reseau ni horloge implicite
(le temps est passe en parametre). Chaque action prend l etat (un dict
serialisable en JSON) et renvoie la liste des messages a envoyer, au format
{"a": index ou None pour tous, "msg": {...}}. Chiffres : poste_config.json,
passeports : poste_passeports.py.

Un service = un joueur est le Douanier, les autres font la queue.
  - « papiers » : chacun decouvre en secret son role et son passeport. Celui
    d un contrebandier a des lignes illisibles : il devra inventer.
  - « guichet » : une personne a la fois, questions a voix haute. Le Douanier
    peut verifier quelques reponses au registre, qui donne la VRAIE valeur, a
    toute la table. Une reponse fausse ne prouve rien : un voyageur a le droit
    de mentir, il gagne a etre arrete. Pendant ce temps, chaque personne de la
    file peut ecrire une lettre anonyme contre une autre.
  - « courrier » : quelques secondes pour les dernieres lettres.
  - « verdict » : le nombre de lettres contre chacun s affiche, le Douanier
    arrete qui il veut, dans la limite permise.
  - « vengeance » : s il y a un indic en liberte et un contrebandier arrete,
    les contrebandiers arretes cherchent l indic.
  - « bilan » : tous les roles, points et gorgees, puis le service suivant.
« attente » : moins de quatre presents.

SECRETS jusqu au bilan : les roles, les lignes illisibles, l auteur des
lettres ; le nombre de lettres jusqu au verdict ; ce que coche le Douanier.
Chacun recoit sa part dans po_prive, jamais dans po_etat.
Une coupure de telephone n arrete rien : on joue a voix haute.
"""
import json
import os
import random

import suivi
from doses import lire_doses
from poste_passeports import CHAMPS, tirer_passeports

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "poste_config.json"), encoding="utf-8") as _f:
    PO_CONFIG = json.load(_f)

PO_JOUEURS_MIN = PO_CONFIG["joueurs"]["min"]
PO_JOUEURS_MAX = PO_CONFIG["joueurs"]["max"]
PO_MODES = ("court", "tous", "double", "soiree")
_D = PO_CONFIG["delais"]
_P = PO_CONFIG["points"]


# =============================================================
# OUTILS
# =============================================================
def _tous(msg):
    return {"a": None, "msg": msg}


def _erreur(i, texte):
    return [{"a": i, "msg": {"type": "erreur", "message": texte}}]


def _presents(etat, parmi=None):
    return [i for i in (range(etat["nb_joueurs"]) if parmi is None else parmi) if not etat["partis"][i]]


def _entier(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _avec_role(etat, role):
    s = etat["s"]
    return [i for i in s["file"] if s["roles"][str(i)] == role]


# =============================================================
# CREATION
# =============================================================
def po_initialiser(noms, maintenant, mode=None, doses=None):
    n = len(noms)
    if mode not in PO_MODES:
        mode = "tous"
    tour = random.sample(range(n), n)
    services = {"court": min(n, PO_CONFIG["services_court"]), "tous": n, "double": 2 * n,
                "soiree": PO_CONFIG["services_soiree"].get(str(n), n)}[mode]
    ordre = (tour * 2)[:services]
    etat = {
        "version": 0,
        "nb_joueurs": n,
        "noms": list(noms),
        "partis": [False] * n,
        "mode": mode,
        "ordre": ordre,              # les Douaniers, un par service
        "service": 0,
        "reprises": 0,               # Douaniers absents au moment d ouvrir, pour ce service
        "phase": "papiers",
        "s": None,                   # le service en cours, voir _ouvrir_service
        "suivants": [False] * n,
        "points": [0] * n,
        "gorgees": [0] * n,
        "doses": lire_doses(PO_CONFIG["gorgees"], {"doses": doses}),
        "contrebandes": [0] * n,     # fois ou chacun a ete contrebandier, pour equilibrer
        "passages": [0] * n,         # fois ou il est passe
        "captures": [0] * n,         # contrebandiers arretes, comme Douanier
        "parfaits": [0] * n,         # services sans une erreur, avec au moins deux contrebandiers
        "resultat": None,
        "final": None,
        "echeance": None,
        "message": "",
    }
    _ouvrir_service(etat, maintenant)
    return etat


# =============================================================
# CE QUE VOIT LA TABLE, ET CE QUE VOIT CHACUN
# =============================================================
def po_etat_public(etat, maintenant):
    phase, s = etat["phase"], etat["s"]
    public = {
        "type": "po_etat",
        "version": etat["version"],
        "joueurs": etat["noms"],
        "partis": etat["partis"],
        "phase": phase,
        "mode": etat["mode"],
        "service": min(etat["service"] + 1, len(etat["ordre"])),
        "nb_services": len(etat["ordre"]),
        "questions": [{"cle": c, "titre": t, "question": q} for c, (t, q) in CHAMPS.items()],
        "suivants": etat["suivants"],
        "points": etat["points"],
        "gorgees": etat["gorgees"],
        "doses": etat["doses"],
        "bareme": _P,
        "resultat": etat["resultat"],
        "final": etat["final"],
        "delai": None if etat["echeance"] is None else max(0, round(etat["echeance"] - maintenant, 1)),
        "message": etat["message"],
        "douanier": None,
    }
    if s is None:
        return public
    public.update({
        "douanier": s["douanier"],
        "file": s["file"],
        "identites": {i: {"nom": p["nom"], "destination": p["destination"]} for i, p in s["passeports"].items()},
        "composition": s["composition"],
        "arrestations": s["arrestations"],
        "prise": s["prise"],
        "au_guichet": s["au_guichet"],
        "vus": s["vus"],
        "peut_verifier": s["verifications"],
        "verifications": s["verifiees"],
        "prets": s["prets"] if phase == "papiers" else [],
        "lettres": _compter_lettres(s) if phase in ("verdict", "vengeance", "bilan") else None,
        "arretes": s["arretes"],
        # Les roles des arretes se decouvrent tout de suite, les autres au bilan.
        "roles": {str(i): s["roles"][str(i)] for i in s["arretes"] or []} if phase == "vengeance"
        else s["roles"] if phase == "bilan" else {},
    })
    return public


def po_prive(etat, i):
    """Le secret du joueur i, pour lui seul. None s il n a pas de place dans ce service."""
    s, cle = etat["s"], str(i)
    if s is None or etat["phase"] in ("attente", "fin"):
        return None
    prive = {"type": "po_prive", "service": etat["service"] + 1, "role": None}
    if i == s["douanier"]:
        return {**prive, "role": "douanier", "coches": s["coches"]}
    if i not in s["file"]:
        return prive
    p, trous, role = s["passeports"][cle], s["trous"].get(cle, []), s["roles"][cle]
    sait = _avec_role(etat, "contrebandier") if role == "complice" else [s["indique"]] if role == "indic" else []
    return {**prive, "role": role, "sait": sait,
            "champs": [{"cle": c, "titre": CHAMPS[c][0], "valeur": None if c in trous else v} for c, v in p["champs"].items()],
            "a_ecrit": cle in s["lettres"], "lettre": s["lettres"].get(cle), "marquee": cle in s["marquees"],
            "a_accuse": cle in s["soupcons"], "soupcon": s["soupcons"].get(cle)}


def _compter_lettres(s):
    recues = {}
    for auteur, cible in s["lettres"].items():
        if cible is not None:
            recues[str(cible)] = recues.get(str(cible), 0) + (PO_CONFIG["lettre_marquee"] if auteur in s["marquees"] else 1)
    return recues


# =============================================================
# DEROULEMENT
# =============================================================
def _choisir_douanier(etat):
    """Le Douanier prevu ; absent, il echange son tour avec un present qui passe plus tard."""
    ordre, k = etat["ordre"], etat["service"]
    if etat["partis"][ordre[k]]:
        plus_tard = [j for j in range(k + 1, len(ordre)) if not etat["partis"][ordre[j]]]
        if plus_tard:
            j = plus_tard[0]
            ordre[k], ordre[j] = ordre[j], ordre[k]
        else:
            faits = ordre[:k]
            ordre[k] = min(_presents(etat), key=lambda i: (faits.count(i), random.random()))
    return ordre[k]


def _ouvrir_service(etat, maintenant):
    etat.update(s=None, resultat=None, suivants=[False] * etat["nb_joueurs"])
    presents = _presents(etat)
    if len(presents) < PO_JOUEURS_MIN:
        etat.update(phase="attente", echeance=maintenant + _D["attente"],
                    message=f"Il faut {PO_JOUEURS_MIN} joueurs : on attend les absents.")
        return
    douanier = _choisir_douanier(etat)
    file = [i for i in presents if i != douanier]
    random.shuffle(file)
    # Un joueur revenu apres avoir ete remplace peut faire depasser la table prevue : un voyageur de plus.
    c = PO_CONFIG["roles"][str(min(len(file), PO_JOUEURS_MAX - 1))]
    # Contrebandier surtout a qui l a le moins ete, avec assez de hasard pour que la table ne le devine pas.
    tires = sorted(file, key=lambda i: etat["contrebandes"][i] + random.random() * 2)
    contrebandiers, reste = tires[:c["contrebandier"]], tires[c["contrebandier"]:]
    random.shuffle(reste)
    roles = {str(i): "voyageur" for i in file}
    for i in contrebandiers:
        roles[str(i)] = "contrebandier"
    for i in reste[:c["complice"]]:
        roles[str(i)] = "complice"
    for i in reste[c["complice"]:c["complice"] + c["indic"]]:
        roles[str(i)] = "indic"
    etat["s"] = {
        "douanier": douanier,
        "file": file,
        "roles": roles,                                                                          # SECRET
        "passeports": {str(i): p for i, p in zip(file, tirer_passeports(len(file)))},            # SECRET sauf nom et destination
        "trous": {str(i): random.sample(list(CHAMPS), PO_CONFIG["trous"]) for i in contrebandiers},     # SECRET
        "indique": random.choice(contrebandiers) if c["indic"] else None,                        # SECRET : celui que l indic connait
        "composition": {r: list(roles.values()).count(r) for r in ("voyageur", "contrebandier", "complice", "indic")},
        "arrestations": c["arrestations"],
        "prise": c["prise"],
        "verifications": c["verifications"],
        "verifiees": [],             # {"joueur", "champ", "valeur"} : public
        "prets": [],
        "attendu": False,            # on a deja laisse du temps au Douanier
        "a_voir": list(file),
        "repousses": [],             # absents a l appel, rappeles en dernier
        "au_guichet": None,
        "debut_guichet": None,
        "vus": [],
        "lettres": {},               # str(auteur) -> cible ou None. SECRET
        "marquees": [],              # objet de Grande Soiree. SECRET
        "coches": [],                # SECRET
        "arretes": None,
        "soupcons": {},              # str(contrebandier arrete) -> qui il prend pour l indic
    }
    etat.update(phase="papiers", message=f"{etat['noms'][douanier]} prend son service. Lisez vos papiers en cachette.",
                echeance=maintenant + _D["papiers_premier" if etat["service"] == 0 else "papiers"])


def _ouvrir_guichet(etat, ev, maintenant):
    s = etat["s"]
    if etat["partis"][s["douanier"]]:
        if not s["attendu"]:
            s["attendu"] = True
            etat["echeance"] = maintenant + _D["attendre_douanier"]
            etat["message"] = f"On attend le téléphone de {etat['noms'][s['douanier']]}."
        elif etat["reprises"] < 2:
            etat["reprises"] += 1
            _ouvrir_service(etat, maintenant)
        else:
            _conclure(etat, ev, maintenant, annule=True)
        return
    etat["phase"] = "guichet"
    _appeler(etat, ev, maintenant)


def _appeler(etat, ev, maintenant):
    """La personne suivante au guichet. Un absent est rappele une fois, a la fin."""
    s = etat["s"]
    while s["a_voir"]:
        i = s["a_voir"].pop(0)
        if etat["partis"][i]:
            if i not in s["repousses"]:
                s["repousses"].append(i)
                s["a_voir"].append(i)
            continue
        s["au_guichet"], s["debut_guichet"] = i, maintenant
        s["vus"].append(i)
        etat["echeance"] = maintenant + _D["guichet_grande_table" if len(s["file"]) > PO_CONFIG["grande_table"] else "guichet"]
        etat["message"] = f"{etat['noms'][i]} au guichet !"
        ev.append(_tous({"type": "po_appel", "joueur": i}))
        return
    s["au_guichet"] = None
    etat["phase"] = "courrier"
    etat["echeance"] = maintenant + _D["absent" if not _attendus(etat) else "courrier"]
    etat["message"] = "Dernière levée du courrier."


def _ouvrir_verdict(etat, maintenant):
    etat["phase"] = "verdict"
    etat["echeance"] = maintenant + _D["verdict"]
    etat["message"] = f"{etat['noms'][etat['s']['douanier']]} décide qui arrêter."


def _arreter(etat, ev, maintenant, cibles):
    s = etat["s"]
    s["arretes"] = list(cibles)
    ev.append(_tous({"type": "po_arrestation", "arretes": s["arretes"]}))
    indics = _avec_role(etat, "indic")
    if indics and indics[0] not in s["arretes"] and _presents(etat, _vengeurs(etat)):
        etat["phase"] = "vengeance"
        etat["echeance"] = maintenant + _D["vengeance"]
        etat["message"] = "Qui a vendu la mèche ? Les contrebandiers arrêtés cherchent l'indic."
    else:
        _conclure(etat, ev, maintenant)


def _vengeurs(etat):
    return [i for i in _avec_role(etat, "contrebandier") if i in etat["s"]["arretes"]]


def _conclure(etat, ev, maintenant, annule=False):
    n, s, d = etat["nb_joueurs"], etat["s"], etat["doses"]
    points, boit = [0] * n, [0] * n
    douanier, arretes = s["douanier"], s["arretes"] or []
    repere = False
    if not annule:
        role = {i: s["roles"][str(i)] for i in s["file"]}
        for i in s["file"]:
            pris, r = i in arretes, role[i]
            if r == "contrebandier":
                etat["contrebandes"][i] += 1
                if pris:
                    points[douanier] += s["prise"]
                    boit[i] += d["attrape"]
                    etat["captures"][douanier] += 1
                else:
                    points[i] += _P["passe"]
                    boit[douanier] += d["passe"]
                    etat["passages"][i] += 1
            elif pris:
                points[douanier] += _P["innocent"]
                boit[douanier] += d["innocent"]
                points[i] += 0 if r == "indic" else _P[r]
        for auteur, cible in s["lettres"].items():
            if cible is None:
                continue
            if role[cible] != "contrebandier":
                boit[int(auteur)] += d["calomnie"]
            elif role[int(auteur)] != "complice":       # lui les connait tous : ce serait gratuit
                points[int(auteur)] += _P["denonce"]
        for indic in _avec_role(etat, "indic"):
            trouve = [int(c) for c, x in s["soupcons"].items() if x == indic]
            for c in trouve:
                points[c] += _P["flair"]
            repere = bool(trouve)
            if repere:
                boit[indic] += d["repere"]
            elif s["indique"] in arretes and indic not in arretes:
                points[indic] += _P["indic"]
        contrebandiers = _avec_role(etat, "contrebandier")
        if len(contrebandiers) > 1 and sorted(arretes) == sorted(contrebandiers):
            etat["parfaits"][douanier] += 1
    for j in range(n):
        etat["points"][j] += points[j]
        etat["gorgees"][j] += boit[j]
    etat["resultat"] = {
        "annule": annule, "douanier": douanier, "arretes": arretes, "roles": s["roles"], "indique": s["indique"],
        "repere": repere, "lettres": s["lettres"], "soupcons": s["soupcons"], "points": points, "boit": boit,
        "invente": {i: [CHAMPS[c][0] for c in t] for i, t in s["trous"].items()},
    }
    suivi.ronde(etat, [j for j, p in enumerate(etat["partis"]) if p])
    pris = sum(1 for i in _avec_role(etat, "contrebandier") if i in arretes)
    total = s["composition"]["contrebandier"]
    etat["phase"] = "bilan"
    etat["suivants"] = [False] * n
    etat["echeance"] = maintenant + _D["bilan"]
    etat["message"] = "Service annulé, le Douanier n'est pas là." if annule else \
        "Tous les contrebandiers sont passés !" if not pris else \
        "Aucun contrebandier n'est passé !" if pris == total else f"{pris} contrebandier{'s' if pris > 1 else ''} sur {total} arrêté{'s' if pris > 1 else ''}."
    ev.append(_tous({"type": "po_resultat", "resultat": etat["resultat"]}))


def _service_suivant(etat, ev, maintenant):
    if etat["service"] + 1 >= len(etat["ordre"]):
        _terminer(etat, ev)
        return
    etat["service"] += 1
    etat["reprises"] = 0
    _ouvrir_service(etat, maintenant)


def po_ordre(etat, i):
    """La plus petite cle devant : les points, puis les coups reussis (captures et passages)."""
    return -etat["points"][i], -(etat["captures"][i] + etat["passages"][i])


def _terminer(etat, ev):
    n, pts = etat["nb_joueurs"], etat["points"]
    classement = sorted(range(n), key=lambda j: (*po_ordre(etat, j), j))
    meilleur, pire = max(pts), min(pts)
    gagnants = [j for j in range(n) if pts[j] == meilleur]
    derniers = [j for j in range(n) if pts[j] == pire and pire != meilleur]
    for j in derniers:
        etat["gorgees"][j] += etat["doses"]["fin_dernier"]
    etat["final"] = {
        "classement": classement,
        "gagnants": gagnants,
        "derniers": [{"joueur": j, "boit": etat["doses"]["fin_dernier"]} for j in derniers],
        "passeur": _champion(etat["passages"]),
        "limier": _champion(etat["captures"]),
    }
    etat["phase"] = "fin"
    etat["echeance"] = None
    etat["message"] = ("Gagnant : " if len(gagnants) == 1 else "Égalité : ") + \
        ", ".join(etat["noms"][j] for j in gagnants) + " !"
    ev.append(_tous({"type": "po_fin", "final": etat["final"]}))


def _champion(compte):
    haut = max(compte)
    qui = [j for j, x in enumerate(compte) if x == haut]
    return {"joueur": qui[0], "n": haut} if haut and len(qui) == 1 else None


def po_arreter(etat, forcer=False):
    """Grande Soiree, temps ecoule : le service en cours est le dernier."""
    if etat["phase"] == "fin":
        return []
    ev = []
    if forcer or etat["phase"] == "attente":
        _terminer(etat, ev)
    else:
        etat["ordre"] = etat["ordre"][:etat["service"] + 1]
    etat["version"] += 1
    return ev


# =============================================================
# ACTIONS
# Chaque message porte le service qu il vise : un appui parti juste avant le
# changement ne compte pas pour le service d apres.
# =============================================================
def _pret(etat, ev, i, message, maintenant):
    s = etat["s"]
    if etat["phase"] != "papiers" or i in s["prets"] or (i not in s["file"] and i != s["douanier"]):
        return []
    s["prets"].append(i)
    if not _attendus(etat):
        _ouvrir_guichet(etat, ev, maintenant)
    return ev


def _au_suivant(etat, ev, i, message, maintenant):
    s = etat["s"]
    if etat["phase"] != "guichet" or i != s["douanier"] or message.get("joueur") != s["au_guichet"]:
        return []
    if maintenant < s["debut_guichet"] + _D["guichet_minimum"]:
        return []
    _appeler(etat, ev, maintenant)
    return ev


def _verifier(etat, ev, i, message, maintenant):
    """Le registre donne la vraie valeur, a toute la table. Il ne dit pas si la personne l avait sur son passeport."""
    s, champ = etat["s"], message.get("champ")
    if etat["phase"] != "guichet" or i != s["douanier"] or message.get("joueur") != s["au_guichet"]:
        return []
    if not isinstance(champ, str) or champ not in CHAMPS:
        return []
    j = s["au_guichet"]
    if any(v["joueur"] == j and v["champ"] == champ for v in s["verifiees"]):
        return []
    if s["verifications"] < 1:
        return _erreur(i, "Le registre est fermé : plus de vérification pour ce service.")
    s["verifications"] -= 1
    v = {"joueur": j, "champ": champ, "valeur": s["passeports"][str(j)]["champs"][champ]}
    s["verifiees"].append(v)
    ev.append(_tous({"type": "po_registre", "titre": CHAMPS[champ][0], **v}))
    return ev


def _denoncer(etat, ev, i, message, maintenant):
    """Une lettre par personne de la file, modifiable jusqu au verdict. cible None : personne."""
    s, cible = etat["s"], message.get("cible")
    if etat["phase"] not in ("guichet", "courrier") or i not in s["file"]:
        return []
    if cible is not None and (_entier(cible) is None or cible not in s["file"] or cible == i):
        return []
    s["lettres"][str(i)] = cible
    if etat["phase"] == "courrier" and not _attendus(etat):
        _ouvrir_verdict(etat, maintenant)
    return ev


def _cibles(etat, message):
    s, cibles = etat["s"], message.get("cibles")
    if not isinstance(cibles, list) or len(cibles) > s["arrestations"] or any(_entier(x) is None for x in cibles) \
            or len(set(cibles)) != len(cibles) or not set(cibles) <= set(s["file"]):
        return None
    return cibles


def _cocher(etat, ev, i, message, maintenant):
    """Ce que le Douanier a coche compte s il ne valide pas a temps."""
    s = etat["s"]
    if etat["phase"] != "verdict" or i != s["douanier"]:
        return []
    cibles = _cibles(etat, message)
    if cibles is None or cibles == s["coches"]:
        return []
    s["coches"] = cibles
    return ev


def _juger(etat, ev, i, message, maintenant):
    if etat["phase"] != "verdict" or i != etat["s"]["douanier"]:
        return []
    cibles = _cibles(etat, message)
    if cibles is None:
        return _erreur(i, f"Tu peux arrêter {etat['s']['arrestations']} personne(s) au plus.")
    _arreter(etat, ev, maintenant, cibles)
    return ev


def _accuser(etat, ev, i, message, maintenant):
    if etat["phase"] != "vengeance" or i not in _vengeurs(etat) or str(i) in etat["s"]["soupcons"]:
        return []
    cible = _entier(message.get("cible"))
    if cible is None or cible not in etat["s"]["file"] or cible in etat["s"]["arretes"]:
        return []
    etat["s"]["soupcons"][str(i)] = cible
    if not _attendus(etat):
        _conclure(etat, ev, maintenant)
    return ev


def _suivant(etat, ev, i, message, maintenant):
    if etat["phase"] != "bilan" or etat["suivants"][i]:
        return []
    etat["suivants"][i] = True
    if not _attendus(etat):
        _service_suivant(etat, ev, maintenant)
    return ev


PO_ACTIONS = {
    "po_pret": _pret,
    "po_au_suivant": _au_suivant,
    "po_verifier": _verifier,
    "po_denoncer": _denoncer,
    "po_cocher": _cocher,
    "po_juger": _juger,
    "po_accuser": _accuser,
    "po_suivant": _suivant,
}


def po_action(etat, i, message, maintenant):
    fn = PO_ACTIONS.get(message.get("type"))
    if fn is None or not 0 <= i < etat["nb_joueurs"] or etat["s"] is None or message.get("service") != etat["service"] + 1:
        return []
    ev = []
    res = fn(etat, ev, i, message, maintenant)
    if res is ev:
        etat["version"] += 1
    return res


def po_objet(etat, i):
    """
    Grande Soiree, objet « Papier a en-tete » : la lettre de ce service compte
    triple. Hors de PO_ACTIONS : seul jeux/poste.py l appelle, pour qui a l objet.
    """
    s = etat["s"]
    if s is None or etat["phase"] not in ("papiers", "guichet", "courrier") or i not in s["file"]:
        return _erreur(i, "Garde-le pour quand tu fais la queue, avant le verdict.")
    if str(i) in s["marquees"]:
        return _erreur(i, "Ta lettre compte déjà triple.")
    s["marquees"].append(str(i))
    etat["version"] += 1
    return []


# =============================================================
# MINUTEUR
# =============================================================
def _attendus(etat):
    """Ceux dont la reponse ferait avancer la phase avant l echeance."""
    phase, s = etat["phase"], etat["s"]
    if phase == "papiers":
        return [i for i in _presents(etat, s["file"] + [s["douanier"]]) if i not in s["prets"]]
    if phase == "courrier":
        return [i for i in _presents(etat, s["file"]) if str(i) not in s["lettres"]]
    if phase == "vengeance":
        return [i for i in _presents(etat, _vengeurs(etat)) if str(i) not in s["soupcons"]]
    if phase == "bilan":
        return [i for i in _presents(etat) if not etat["suivants"][i]]
    return []


def po_prochaine_echeance(etat):
    return etat["echeance"]


def po_expirer(etat, maintenant):
    """L echeance est passee : on avance sans ceux qu on attend."""
    if etat["echeance"] is None or maintenant < etat["echeance"]:
        return []
    ev, phase, s = [], etat["phase"], etat["s"]
    if phase == "attente":
        _terminer(etat, ev)
    elif phase == "papiers":
        _ouvrir_guichet(etat, ev, maintenant)
    elif phase == "guichet":
        _appeler(etat, ev, maintenant)
    elif phase == "courrier":
        _ouvrir_verdict(etat, maintenant)
    elif phase == "verdict":
        if etat["partis"][s["douanier"]] and not s["coches"]:
            _conclure(etat, ev, maintenant, annule=True)
        else:
            _arreter(etat, ev, maintenant, s["coches"])
    elif phase == "vengeance":
        _conclure(etat, ev, maintenant)
    elif phase == "bilan":
        _service_suivant(etat, ev, maintenant)
    etat["version"] += 1
    return ev


# =============================================================
# ARRIVEES, DEPARTS ET RETOURS
# =============================================================
def po_ajouter_joueur(etat, nom, maintenant):
    """
    Un retardataire s assoit avec les points du dernier des presents. Il regarde
    le service en cours, et fait la queue au suivant. Si chacun doit etre
    Douanier, il le sera aussi, en dernier.
    """
    points = [etat["points"][j] for j in _presents(etat)] or etat["points"]
    etat["nb_joueurs"] += 1
    etat["noms"].append(nom)
    etat["partis"].append(False)
    etat["suivants"].append(etat["phase"] == "bilan")        # on ne l attend pas pour la suite
    etat["points"].append(min(points, default=0))
    for cle in ("gorgees", "contrebandes", "passages", "captures", "parfaits"):
        etat[cle].append(0)
    if etat["resultat"] is not None:
        etat["resultat"]["points"].append(0)
        etat["resultat"]["boit"].append(0)
    # Pas apres un arret : le service en cours est alors le dernier.
    if etat["mode"] in ("tous", "double") and not suivi.arret_demande(etat):
        etat["ordre"].append(etat["nb_joueurs"] - 1)
    if etat["phase"] == "attente":
        _reprendre(etat, maintenant)
    etat["version"] += 1


def _reprendre(etat, maintenant):
    if len(_presents(etat)) >= PO_JOUEURS_MIN:
        _ouvrir_service(etat, maintenant)


def po_joueur_parti(etat, index, maintenant):
    if not 0 <= index < etat["nb_joueurs"] or etat["partis"][index]:
        return
    etat["partis"][index] = True
    etat["version"] += 1
    if etat["phase"] in ("papiers", "courrier", "vengeance", "bilan") and not _attendus(etat):
        etat["echeance"] = min(etat["echeance"], maintenant + _D["absent"])


def po_joueur_revenu(etat, index, maintenant):
    """Aucun temps rendu : tout avance deja sans lui, et un va-et-vient ne doit rien retarder."""
    if 0 <= index < etat["nb_joueurs"] and etat["partis"][index]:
        etat["partis"][index] = False
        if etat["phase"] == "attente":
            _reprendre(etat, maintenant)
        etat["version"] += 1
