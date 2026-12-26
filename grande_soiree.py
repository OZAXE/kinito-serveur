"""
Moteur de regles de la Grande Soiree (prefixe gs_) : plusieurs jeux a la suite,
des pieces selon la place, des paris, des etoiles, un vainqueur.

Moteur PUR, comme les jeux : l etat est un dict JSON, le temps et le hasard sont
passes en parametre. Chaque fonction renvoie une liste d evenements :
  {"a": None (tous) ou un prenom, "msg": {...}}   a envoyer
  {"faire": "lancer" | "arreter" | "forcer" | "fermer_jeu"}   a executer sur la table
Les joueurs sont connus par leur prenom : l index change d un jeu a l autre.

Phases : attente -> pause -> lancement -> jeu -> fin_jeu -> podium -> vols -> pause ... -> final.
- vols : avant que quiconque puisse miser, et seulement si quelqu un peut voler. Une mise
  ne protege donc de rien, et aucun vol ne la touche (demande d Enzo, 25/12/2026).

- Les pieces ne bougent pour un pari qu au podium : la mise reste secrete. Elle
  est comptee a part (disponible = pieces - mise).
- Aucun bouclier : rien ne protege d un vol ni d un defi.
- Chiffres : grande_soiree_config.json. Regles et messages : README, « Grande Soiree ».
"""
import json
import os
import random

from doses import pour_la_table

_ICI = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(_ICI, "grande_soiree_config.json"), encoding="utf-8") as _f:
    CONFIG = json.load(_f)

NIVEAUX = list(CONFIG["niveaux"])
CRANS = (0, 1, "sans")
OUBLI = 24 * 3600           # une soiree laissee en plan est effacee
FINAL_VISIBLE = 6 * 3600
ATTENTE_LANCEMENT = 30      # sans reponse de la table, le lancement est considere rate
JOURNAL_MAX = 12

# jeu -> {"titre", "min", "max"} : rempli par le serveur depuis son registre.
CATALOGUE = {}
# Objets propres a un jeu : id -> {"jeu", "titre", "texte", "cible", "soi", "secret"} (jeux/objets.py).
# Ils se jouent pendant la partie, les autres (configuration) pendant la pause.
OBJETS_JEUX = {}


# =============================================================
# OUTILS
# =============================================================
def cle(nom):
    return " ".join(str(nom).split()).casefold()


def _tous(msg):
    return {"a": None, "msg": msg}


def _refus(nom, texte):
    return [{"a": nom, "msg": {"type": "gs_refus", "message": texte}}]


def _annonce(etat, t, genre, texte, **plus):
    etat["journal"] = (etat["journal"] + [{"quand": round(t), "genre": genre, "texte": texte}])[-JOURNAL_MAX:]
    return _tous({"type": "gs_annonce", "genre": genre, "texte": texte, **plus})


def _pieces(n):
    return f"{n} pièce{'s' if n > 1 else ''}"


def presents(etat):
    return [k for k in etat["ordre"] if etat["j"][k]["present"]]


def _humains(etat):
    return [k for k in presents(etat) if not etat["j"][k]["bot"]]


def _force(p):
    return (p["etoiles"], p["pieces"])


def classes(etat):
    """Les joueurs du premier au dernier : etoiles, puis pieces."""
    return sorted(etat["ordre"], key=lambda k: _force(etat["j"][k]), reverse=True)


PREMIERS_JEUX = ("kinito", "buckshot", "beerbattle", "menteur", "justepinte", "quidenous", "undercover", "mime")


def _rang(etat, k):
    return 1 + sum(1 for a in etat["ordre"] if _force(etat["j"][a]) > _force(etat["j"][k]))


def dernier_jeu(etat):
    return etat["numero"] == len(etat["programme"]) - 1


def _niveau(etat):
    return CONFIG["niveaux"][etat["niveau"]]


def _jeu(etat):
    return etat["programme"][etat["numero"]]


def titre(jeu):
    return CATALOGUE.get(jeu, {}).get("titre", jeu)


def _equipes(jeu):
    return bool(CONFIG["jeux"].get(jeu, {}).get("equipes"))


def jouables(n, connus=None):
    """Les jeux de la soiree qui vont a n joueurs. connus : ceux que la page de l hote sait ouvrir (None : tous)."""
    return [j for j in CONFIG["jeux"] if j in CATALOGUE and CATALOGUE[j]["min"] <= n <= CATALOGUE[j]["max"]
            and (connus is None or j in connus)]


def jeux_connus(jeux):
    """
    Les jeux annonces par la page dans gs_creer. Une page d avant les six jeux de fin decembre n annonce rien :
    elle ne recoit que les huit premiers. Sinon la soiree resterait bloquee sur un jeu dont elle n a pas la page.
    """
    if not isinstance(jeux, list):
        return list(PREMIERS_JEUX)
    return [j for j in CONFIG["jeux"] if j in jeux] or list(PREMIERS_JEUX)


def _connu(objet):
    """Un objet retire du jeu par une mise a jour reste en poche sans rien casser."""
    return objet in CONFIG["objets"]["types"] or objet in OBJETS_JEUX


def _type(objet):
    return CONFIG["objets"]["types"].get(objet) or OBJETS_JEUX[objet]


# =============================================================
# REGLES CHIFFREES
# =============================================================
def _arrondi(x):
    return int(x + 0.5)


def _rond(x):
    """Au multiple de `pas` le plus proche : toutes les pieces de la soiree restent des nombres ronds."""
    pas = CONFIG["pas"]
    return _arrondi(x / pas) * pas


def gains(n):
    """Les gains de chaque place a n joueurs : le bareme a 8, etire ou resserre."""
    b = CONFIG["gains"]
    if n <= 1:
        return [b[0]] * n
    out = []
    for p in range(n):
        x = p * (len(b) - 1) / (n - 1)
        i = min(int(x), len(b) - 2)
        out.append(b[i] + (b[i + 1] - b[i]) * (x - i))
    return out


def gains_places(places, double=False):
    """places : {joueur: place}. Des ex aequo touchent la moyenne (arrondie) des places qu ils partagent."""
    bareme = gains(len(places))
    ordre = sorted(places, key=places.get)
    fois = CONFIG["gain_dernier_jeu"] if double else 1
    out = {}
    for p in set(places.values()):
        rangs = [i for i, k in enumerate(ordre) if places[k] == p]
        moyenne = sum(bareme[i] for i in rangs) / len(rangs)
        for i in rangs:
            out[ordre[i]] = max(CONFIG["pas"], _rond(moyenne * fois))
    return out


def options_paris(n, equipes):
    """Les paris proposes a n joueurs, du plus sur au plus risque."""
    c = CONFIG["paris"]
    if equipes:
        return [{"id": "camp", "place": 1, "texte": "Mon camp gagne", "mult": c["equipe"]}]
    out = []
    moitie, quart = n // 2, _arrondi(n / 4)
    if moitie >= 2:
        out.append({"id": f"top{moitie}", "place": moitie, "texte": f"Top {moitie}", "mult": c["moitie"]})
    if 2 <= quart < moitie:
        out.append({"id": f"top{quart}", "place": quart, "texte": f"Top {quart}", "mult": c["quart"]})
    out.append({"id": "top1", "place": 1, "texte": "Premier", "mult": max(min(n, 3), _arrondi(n * c["premier"]))})
    return out


def _options(etat):
    return options_paris(len(presents(etat)), _equipes(_jeu(etat)))


def mise_max(etat, pieces):
    if dernier_jeu(etat):
        return pieces
    pas = CONFIG["pas"]
    return max(min(pas, pieces), int(pieces * CONFIG["paris"]["mise_max"]) // pas * pas)


def _au_pas(n, haut):
    """Une mise ronde : une page pas encore a jour peut envoyer 7. Le tapis passe tel quel."""
    pas = CONFIG["pas"]
    return n if n == haut else min(haut, max(pas, n // pas * pas))


def _montant_mise(p):
    return p["mise"]["montant"] if p["mise"] else 0


def _peut_payer(etat, p, prix):
    """La mise posee doit rester permise une fois le prix paye."""
    reste = p["pieces"] - prix
    return reste >= 0 and _montant_mise(p) <= mise_max(etat, reste)


# =============================================================
# PROGRAMME
# =============================================================
def programme_conseille(n, nb, rng=random, avant=(), connus=None):
    """
    nb jeux qui vont a n joueurs : sans se repeter tant que c est possible, les gros
    jeux et les calmes en alternance, un jeu fait pour la finale en dernier.
    avant : les jeux deja joues, proposes seulement s il en manque.
    """
    possibles = jouables(n, connus)
    if not possibles or nb <= 0:
        return []
    cfg = CONFIG["jeux"]
    rng.shuffle(possibles)
    neufs = [j for j in possibles if j not in avant]
    finales = [j for j in neufs if cfg[j].get("finale")] or [j for j in possibles if cfg[j].get("finale")] or possibles
    # Un gros jeu pour finir, s il y en a un.
    fin = next((j for j in finales if cfg[j]["rythme"] == "gros"), finales[0])
    sac = [j for j in neufs if j != fin]
    suite = []
    precedent = avant[-1] if avant else None
    while len(suite) < nb - 1:
        if not sac:
            sac = [j for j in possibles if j != fin] or possibles[:]
        veut = "calme" if precedent and cfg[precedent]["rythme"] == "gros" else "gros"
        choix = [j for j in sac if j != precedent] or sac
        choix = [j for j in choix if cfg[j]["rythme"] == veut] or choix
        precedent = choix[0]
        sac.remove(precedent)
        suite.append(precedent)
    return suite + [fin]


def _programme_valide(jeux, nb, connus=None):
    return isinstance(jeux, list) and len(jeux) == nb and all(
        isinstance(j, str) and j in CONFIG["jeux"] and j in CATALOGUE and (connus is None or j in connus) for j in jeux)


# =============================================================
# VIE DE LA SOIREE
# =============================================================
def nouvelle(code, table, hote, t, connus=None):
    return {
        "connus": connus,
        "code": code, "table": table, "hote": hote, "cree": t, "version": 1, "phase": "attente",
        "niveau": CONFIG["niveau_defaut"], "nb_jeux": CONFIG["nb_jeux_defaut"], "nb_choisi": False, "programme": [], "auto": True,
        "numero": 0, "echeance": t + OUBLI, "attente": False, "j": {}, "ordre": [], "bots_ont_joue": False,
        "evenements": [], "evenement": None, "leader": None, "podium": None, "final": None, "journal": [],
        "choix": None, "pauses_choix": {}, "resultats": [], "resultat": None, "fin_a": None, "arret": 0, "encore": False, "joues": 0,
    }


def _nouveau_joueur(nom, bot, pieces, etoiles):
    return {"nom": nom, "bot": bot, "pieces": pieces, "etoiles": etoiles, "objets": [], "pret": False, "mise": None,
            "defi": None, "objet": None, "caches": 0, "espion": None, "cran": 0, "present": True,
            "stats": dict.fromkeys(CONFIG["bonus_fin"]["types"], 0), "pire_rang": 0}


def recevoir_presents(etat, noms, t, rng=random):
    """
    noms : [(prenom, est un bot)] assis a la table. Les nouveaux entrent dans la soiree :
    au depart avec les pieces de depart, ensuite au niveau du dernier.
    """
    if etat["phase"] in ("final", "fermee"):
        return []
    evenements, change = [], False
    ici = {cle(n): (n, b) for n, b in noms}
    for k, p in list(etat["j"].items()):
        if p["present"] != (k in ici):
            p["present"] = k in ici
            change = True
            if not p["present"] and etat["phase"] == "attente":
                del etat["j"][k]
                etat["ordre"].remove(k)
    for k, (nom, bot) in ici.items():
        if k in etat["j"] or len(etat["ordre"]) >= CONFIG["joueurs"]["max"]:
            continue
        pieces, etoiles = CONFIG["pieces_depart"], 0
        if etat["joues"] and etat["ordre"]:
            etoiles, pieces = min(_force(p) for p in etat["j"].values())
        etat["j"][k] = _nouveau_joueur(nom, bot, pieces, etoiles)
        etat["ordre"].append(k)
        change = True
        if etat["phase"] != "attente":
            evenements.append(_annonce(etat, t, "retardataire", f"{nom} rejoint la soirée avec {_pieces(pieces)}.", de=nom))
    if change:
        etat["version"] += 1
        if etat["phase"] == "attente" and etat["auto"]:
            etat["programme"] = programme_conseille(len(presents(etat)), etat["nb_jeux"], rng, connus=etat["connus"])
        if etat["phase"] == "pause":
            _revoir_paris(etat)
            if etat["bots_ont_joue"]:
                _jouer_bots(etat, rng)
        if etat["phase"] == "vols":
            _prets_vols(etat)
        if etat["phase"] == "choix":
            _prets_choix(etat)
        evenements += _tous_prets(etat, t, rng)
    return evenements


def _revoir_paris(etat):
    """Le nombre de joueurs a change : un pari qui n existe plus devient le plus proche, en plus facile."""
    options = _options(etat)
    for p in etat["j"].values():
        if p["mise"] and p["mise"]["pari"] not in {o["id"] for o in options}:
            place = p["mise"]["place"]
            mieux = [o for o in options if o["place"] >= place] if p["mise"]["pari"] != "camp" else []
            p["mise"] = _pari(mieux[-1] if mieux else options[0], p["mise"]["montant"])


def _pari(option, montant):
    return {"pari": option["id"], "place": option["place"], "texte": option["texte"], "mult": option["mult"], "montant": montant}


def _demarrer(etat, t, rng):
    etat["numero"] = 0
    nb = len(etat["programme"])
    combien = min(CONFIG["evenements"]["nombre"].get(str(nb), 1), nb - 1)
    etat["evenements"] = sorted(rng.sample(range(1, nb), combien)) if nb > 1 else []
    # Les pauses ou le prochain jeu se choisit : jamais la premiere, toujours la derniere, et par vote.
    c = CONFIG["choix"]
    pauses = rng.sample(range(1, nb - 1), min(c["nombre"].get(str(nb), 1), nb - 2)) if nb > 2 else []
    etat["pauses_choix"] = {str(i): rng.choices(list(c["types"]), [x["poids"] for x in c["types"].values()])[0] for i in pauses}
    if nb > 1:
        etat["pauses_choix"][str(nb - 1)] = c["dernier_jeu"]
    return _ouvrir_pause(etat, t, rng)


def _ouvrir_pause(etat, t, rng, garder=False):
    """garder : on revient a la pause du meme jeu (lancement rate, redemarrage), les mises restent."""
    etat["phase"] = "pause"
    etat["attente"] = garder
    etat["echeance"] = t + (OUBLI if garder else CONFIG["durees"]["pause"])
    etat.update(resultats=[], resultat=None, fin_a=None, arret=0, encore=False)
    etat["bots_ont_joue"] = False
    etat["version"] += 1
    for p in etat["j"].values():
        p["pret"] = False
        if not garder:
            p.update(mise=None, defi=None, objet=None, caches=0, espion=None)
    evenements = []
    if not garder:
        etat["evenement"] = None
        n = etat["numero"]
        if n in etat["evenements"]:
            etat["evenements"].remove(n)
            if any(_vol_etoile_payable(etat, k) for k in presents(etat)):
                ident = rng.choice(list(CONFIG["evenements"]["types"]))
                etat["evenement"] = ident
                e = CONFIG["evenements"]["types"][ident]
                evenements.append(_annonce(etat, t, "evenement", f"{e['titre']} : {e['texte']}"))
            elif not dernier_jeu(etat) and n + 1 not in etat["evenements"]:
                etat["evenements"].append(n + 1)        # rien a voler, ou personne pour payer : ce sera pour la pause d apres
    evenements += _verifier_jeu(etat, t, rng)
    evenements += _changer_objets(etat, t, rng)
    if garder:
        return evenements
    etat["phase"] = "vols"
    _prets_vols(etat)
    if any(not etat["j"][k]["pret"] for k in presents(etat)):
        etat["echeance"] = t + CONFIG["durees"]["vols"]
        return evenements
    return evenements + _apres_vols(etat, t, rng)


def _apres_vols(etat, t, rng):
    """Certaines pauses, la table, le dernier ou le premier choisit le jeu, avant que l on mise dessus."""
    genre = etat.get("pauses_choix", {}).pop(str(etat["numero"]), None)
    jeux = _jeux_au_choix(etat, rng) if genre else []
    if len(jeux) < 2:
        return _ouvrir_mises(etat, t, rng)
    par = None
    if genre != "vote":
        ici = presents(etat)
        bord = (min if genre == "dernier" else max)(_force(etat["j"][k]) for k in ici)
        par = rng.choice([k for k in ici if _force(etat["j"][k]) == bord])
    etat.update(phase="choix", evenement=None, attente=False, echeance=t + CONFIG["durees"]["choix"],
                choix={"type": genre, "par": par, "jeux": jeux, "votes": {}})
    etat["version"] += 1
    for k in presents(etat):
        if etat["j"][k]["bot"] and par in (None, k):
            etat["choix"]["votes"][k] = rng.choice(jeux)
    for p in etat["j"].values():
        p["pret"] = False
    _prets_choix(etat)
    if par and etat["j"][par]["bot"]:
        return _conclure_choix(etat, t, rng)
    return []


def _jeux_au_choix(etat, rng):
    """Le jeu prevu et d autres pas encore joues. Pour finir, ceux faits pour la finale, quitte a en reprendre un."""
    prevu = _jeu(etat)
    joues = etat["programme"][:etat["numero"]]
    autres = [j for j in jouables(len(presents(etat)), etat["connus"]) if j != prevu]
    rng.shuffle(autres)
    neufs = [j for j in autres if j not in joues]
    if dernier_jeu(etat):
        def finale(j):
            return bool(CONFIG["jeux"][j].get("finale"))
        neufs.sort(key=finale, reverse=True)
        neufs += [j for j in autres if j in joues and finale(j) and j != joues[-1]]
    jeux = [prevu] + neufs[:CONFIG["choix"]["jeux"] - 1]
    rng.shuffle(jeux)
    return jeux


def _prets_choix(etat):
    """On n attend que ceux qui ont a choisir. Le seul qui choisissait est parti : le hasard tranchera."""
    c = etat["choix"]
    for k, p in etat["j"].items():
        p["pret"] = k in c["votes"] or c["par"] not in (None, k)


def _conclure_choix(etat, t, rng):
    c = etat["choix"]
    ici = presents(etat)
    votes = [j for k, j in c["votes"].items() if k in ici]
    possibles = [j for j in c["jeux"] if j in jouables(len(ici), etat["connus"])] or c["jeux"]
    haut = max(votes.count(j) for j in possibles)
    tetes = [j for j in possibles if votes.count(j) == haut]
    choisi = rng.choice(tetes)
    n = etat["numero"]
    prog = etat["programme"]
    avant = prog[n]
    # Le jeu ecarte prend la place de celui qui est avance ; sinon il quitte la soiree.
    if choisi != avant and choisi in prog[n + 1:]:
        prog[prog.index(choisi, n + 1)] = avant
    prog[n] = choisi
    if not haut:
        texte = f"Personne n'a choisi : le hasard dit {titre(choisi)}."
    elif c["par"]:
        texte = f"{etat['j'][c['par']]['nom']} a choisi {titre(choisi)}."
    else:
        texte = f"La table a choisi {titre(choisi)}" + (", au tirage entre ex aequo." if len(tetes) > 1 else ".")
    etat["choix"] = None
    evenements = [_annonce(etat, t, "choix", texte)]
    evenements += _verifier_jeu(etat, t, rng)
    evenements += _changer_objets(etat, t, rng)
    return evenements + _ouvrir_mises(etat, t, rng)


def _changer_objets(etat, t, rng):
    """L objet d un jeu qui ne se jouera plus devient un objet qui sert partout."""
    types = CONFIG["objets"]["types"]
    perdus = set()
    for p in etat["j"].values():
        for i, o in enumerate(p["objets"]):
            jeu = OBJETS_JEUX[o]["jeu"] if o in OBJETS_JEUX else None
            if jeu and jeu not in etat["programme"][etat["numero"]:]:
                p["objets"][i] = rng.choices(list(types), [x["poids"] for x in types.values()])[0]
                perdus.add(jeu)
    return [_annonce(etat, t, "echange", f"{titre(j)} ne se jouera plus : ses objets sont échangés contre d'autres.") for j in sorted(perdus)]


def _choisir(etat, k, p, m, t, rng):
    c = etat["choix"]
    if c["par"] not in (None, k):
        return _refus(p["nom"], f"C'est à {etat['j'][c['par']]['nom']} de choisir.")
    if m.get("jeu") not in c["jeux"]:
        return _refus(p["nom"], "Ce jeu n'est pas dans le choix.")
    c["votes"][k] = m["jeu"]
    etat["version"] += 1
    _prets_choix(etat)
    return _conclure_choix(etat, t, rng) if c["par"] else _tous_prets(etat, t, rng)


def _ouvrir_mises(etat, t, rng):
    """Les vols sont faits : on peut miser."""
    etat.update(phase="pause", evenement=None, attente=False, echeance=t + CONFIG["durees"]["pause"])
    etat["version"] += 1
    for p in etat["j"].values():
        p["pret"] = False
    _jouer_bots(etat, rng)
    return []


def _vol_etoile_payable(etat, k):
    return etat["j"][k]["pieces"] >= CONFIG["vol_etoile"]["prix"] and any(
        etat["j"][a]["etoiles"] for a in presents(etat) if a != k)


def _peut_voler(etat, k):
    """Ce joueur a-t-il un vol a faire maintenant ?"""
    p = etat["j"][k]
    if _vol_etoile_ouvert(etat) and _vol_etoile_payable(etat, k):
        return True
    if p["objet"]:
        return False
    return ("vol_pieces" in p["objets"] and any(etat["j"][a]["pieces"] for a in presents(etat) if a != k)
            or "vol_etoile" in p["objets"] and _vol_etoile_payable(etat, k))


def _prets_vols(etat):
    """Pendant les vols, on n attend que ceux qui peuvent voler."""
    for k, p in etat["j"].items():
        p["pret"] = p["pret"] or p["bot"] or not _peut_voler(etat, k)


def _verifier_jeu(etat, t, rng):
    """Le jeu prevu ne va plus au nombre de presents : un autre prend sa place."""
    n = len(presents(etat))
    jeu = _jeu(etat)
    possibles = jouables(n, etat["connus"])
    if jeu in possibles or not possibles:
        return []
    joues = etat["programme"][:etat["numero"]]
    reste = etat["programme"][etat["numero"] + 1:]
    neuf = programme_conseille(n, 1, rng, joues, etat["connus"]) if dernier_jeu(etat) else [
        j for j in programme_conseille(n, len(possibles) + 1, rng, joues, etat["connus"]) if j not in joues + reste]
    etat["programme"][etat["numero"]] = (neuf or [j for j in possibles if not joues or j != joues[-1]] or possibles)[0]
    etat["version"] += 1
    _revoir_paris(etat)
    return [_annonce(etat, t, "remplace", f"{titre(jeu)} ne se joue pas à {n} : place à {titre(_jeu(etat))}.")]


def _jouer_bots(etat, rng):
    """Mode test : les bots misent au hasard et sont prets."""
    etat["bots_ont_joue"] = True
    for k in presents(etat):
        p = etat["j"][k]
        if not p["bot"] or p["pret"]:
            continue
        haut = mise_max(etat, p["pieces"])
        if _peut_payer(etat, p, CONFIG["etoile"]["prix"]):
            p["pieces"] -= CONFIG["etoile"]["prix"]
            p["etoiles"] += 1
            haut = mise_max(etat, p["pieces"])
        if haut and not p["mise"]:
            p["mise"] = _pari(rng.choice(_options(etat)), _au_pas(rng.randint(1, haut), haut))
        p["pret"] = True


def _tous_prets(etat, t, rng):
    """Tout le monde est pret : on n attend pas la fin du temps."""
    humains = _humains(etat)
    if not humains or not all(etat["j"][k]["pret"] for k in humains):
        return []
    if etat["phase"] == "pause" and not etat["attente"]:
        return _vers_lancement(etat, t, rng)
    if etat["phase"] == "vols" and not etat["attente"]:
        return _apres_vols(etat, t, rng)
    if etat["phase"] == "choix" and not etat["attente"]:
        return _conclure_choix(etat, t, rng)
    if etat["phase"] == "podium":
        return _apres_podium(etat, t, rng)
    return []


def _vers_lancement(etat, t, rng):
    evenements = _verifier_jeu(etat, t, rng)
    n = len(presents(etat))
    if _jeu(etat) not in jouables(n, etat["connus"]):
        etat.update(attente=True, echeance=t + OUBLI)
        etat["version"] += 1
        return evenements + [_tous({"type": "gs_refus", "message": f"Vous êtes {n} : aucun jeu de la soirée ne se joue à ce nombre."})]
    if _niveau(etat)["mise_obligatoire"]:
        for k in presents(etat):
            p = etat["j"][k]
            if not p["mise"] and p["pieces"]:
                p["mise"] = _pari(_options(etat)[0], min(CONFIG["pas"], p["pieces"]))
    etat.update(phase="lancement", attente=False, echeance=t + CONFIG["durees"]["lancement"])
    # Leader de la soiree : celui que la prime vise. Personne au premier jeu, ni en cas d egalite.
    tete = classes(etat)
    seul = len(tete) > 1 and _force(etat["j"][tete[0]]) > _force(etat["j"][tete[1]])
    etat["leader"] = tete[0] if seul and etat["joues"] else None
    etat["version"] += 1
    return evenements


def duree_jeu(etat):
    return CONFIG["jeux"][_jeu(etat)].get("duree") or CONFIG["durees"]["jeu"]


def options_lancement(etat):
    """Ce que le niveau ajoute au message de lancement du jeu."""
    return pour_la_table(_niveau(etat)["jeux"].get(_jeu(etat), {}), len(presents(etat)))


def reglages_table(etat, t):
    """salon["gs"] : ce qu un jeu peut lire pendant la partie."""
    duree = duree_jeu(etat)
    return {"niveau": etat["niveau"], "duree": duree, "fin_a": etat["fin_a"] or t + duree,
            "crans": {p["nom"]: p["cran"] for p in etat["j"].values() if p["cran"]}}


def jeu_lance(etat, t):
    """La table confirme que la partie a demarre."""
    if etat["phase"] not in ("lancement", "fin_jeu"):
        return []
    etat["fin_a"] = etat["fin_a"] or t + duree_jeu(etat)
    etat.update(phase="jeu", echeance=etat["fin_a"], arret=0, encore=False)
    etat["version"] += 1
    return []


def lancement_rate(etat, t, rng=random):
    if etat["phase"] == "fin_jeu" and etat["resultat"]:
        return _podium(etat, etat["resultat"], t, rng)      # la revanche n a pas pu partir : le premier resultat compte
    if etat["phase"] != "lancement":
        return []
    evenements = _ouvrir_pause(etat, t, rng, garder=True)
    return evenements + [_tous({"type": "gs_refus", "message": f"{titre(_jeu(etat))} n'a pas pu démarrer. L'hôte peut relancer."})]


def jeu_perdu(etat, t, rng=random):
    """La partie n existe plus (serveur redemarre, table desertee) : on revient a sa pause, mises gardees."""
    if etat["phase"] not in ("lancement", "jeu", "fin_jeu"):
        return []
    if etat["phase"] == "fin_jeu" and etat["resultat"]:
        return _podium(etat, etat["resultat"], t, rng)
    evenements = _ouvrir_pause(etat, t, rng, garder=True)
    return evenements + [_annonce(etat, t, "reprise", f"{titre(_jeu(etat))} a été interrompu. L'hôte relance quand vous êtes là.")]


def reprise(etat, t):
    """Le serveur vient de redemarrer : plus personne a table, les parties sont perdues."""
    for p in etat["j"].values():
        p["present"] = False
    if etat["phase"] in ("lancement", "jeu", "fin_jeu"):
        jeu_perdu(etat, t)
    elif etat["phase"] in ("vols", "choix", "pause"):
        etat.update(attente=True, echeance=t + OUBLI)
    elif etat["phase"] == "podium":
        etat["echeance"] = max(etat["echeance"], t + CONFIG["durees"]["podium"])
    etat["version"] += 1


def jeu_fini(etat, resultat, t, cumuler=None):
    """Le jeu rend son classement. S il reste assez de temps et que le jeu est court, on le rejoue."""
    if etat["phase"] != "jeu":
        return []
    etat["resultats"].append(resultat)
    # Plusieurs parties dans le meme creneau : c est leur total qui compte.
    etat["resultat"] = cumuler(etat["resultats"]) if cumuler and len(etat["resultats"]) > 1 else resultat
    encore = bool(cumuler and CONFIG["jeux"][_jeu(etat)].get("rejouer") and not etat["arret"]
                  and etat["fin_a"] - t >= CONFIG["durees"]["rejouer_min"])
    etat.update(phase="fin_jeu", encore=encore, echeance=t + CONFIG["durees"]["fin_jeu"])
    etat["version"] += 1
    return []


# =============================================================
# PODIUM ET FIN
# =============================================================
def _tirer_objet(etat, rng):
    """Un objet au hasard ; propre a un jeu, seulement si ce jeu reste a jouer."""
    c = CONFIG["objets"]
    a_venir = etat["programme"][etat["numero"] + 1:]
    poids = {i: o["poids"] for i, o in c["types"].items()}
    poids.update({i: c["poids_jeu"] for i, o in OBJETS_JEUX.items() if o["jeu"] in a_venir})
    return rng.choices(list(poids), list(poids.values()))[0]


def _compter(p, critere, n=1):
    """Un point de plus pour une etoile bonus (un critere retire de la configuration ne compte plus)."""
    if critere in p["stats"]:
        p["stats"][critere] += n


def _podium(etat, resultat, t, rng):
    """Gains, paris, defis, prime et objets, dans cet ordre. resultat None : personne n est classe."""
    lignes_jeu = {}
    for ligne in (resultat or {}).get("classement", []):
        k = cle(ligne["nom"])
        if k in etat["j"] and ligne.get("place") is not None and ligne.get("statut") != "spectateur":
            lignes_jeu[k] = ligne
    # Places recalculees entre inscrits : 1, 1, 3.
    places = {k: 1 + sum(1 for a in lignes_jeu.values() if a["place"] < x["place"]) for k, x in lignes_jeu.items()}
    nul = len(places) > 1 and len(set(places.values())) == 1
    dernier, jeu, niveau = dernier_jeu(etat), _jeu(etat), _niveau(etat)
    touche = gains_places(places, double=dernier)
    lignes = {k: {"nom": etat["j"][k]["nom"], "place": places.get(k), "gain": touche.get(k, 0), "pari": None, "defis": [],
                  "prime": 0, "etoile": 0, "objet": None, "raison_objet": None, "poche_pleine": False, "gorgees": 0,
                  "detail": lignes_jeu.get(k, {}).get("detail"), "exploit": lignes_jeu.get(k, {}).get("exploit")} for k in etat["ordre"]}
    for k, gain in touche.items():
        etat["j"][k]["pieces"] += gain

    for k in etat["ordre"]:
        p = etat["j"][k]
        m = p["mise"]
        if not m:
            continue
        rendu = k not in places or nul
        _compter(p, "ambitieux", int(m["pari"] == "top1" and not rendu))
        gagne = not rendu and places[k] <= m["place"]
        delta = 0
        if gagne:
            delta = m["montant"] * (m["mult"] - 1) * (2 if p["objet"] == "double" else 1)
            _compter(p, "parieur")
            p["stats"]["flambeur"] = max(p["stats"].get("flambeur", 0), delta)
        elif not rendu:
            rendu = p["objet"] == "assurance"
            delta = 0 if rendu else -min(m["montant"], p["pieces"])
            # Un cran plus bas : la moitie. Sans alcool : pareil que les autres, dans un autre verre.
            lignes[k]["gorgees"] = niveau["gorgees_pari_rate"] // (2 if p["cran"] == 1 else 1)
            _compter(p, "perdant", -delta)
        p["pieces"] += delta
        lignes[k]["pari"] = {"texte": m["texte"], "mise": m["montant"], "gagne": gagne, "delta": delta, "rembourse": rendu}

    for k in etat["ordre"]:
        c = etat["j"][k]["defi"]
        if c is None or k not in places or c not in places or places[k] == places[c]:
            continue
        _compter(etat["j"][c], "cible")
        haut, bas = (k, c) if places[k] < places[c] else (c, k)
        montant = min(niveau["defi"], etat["j"][bas]["pieces"])
        etat["j"][bas]["pieces"] -= montant
        etat["j"][haut]["pieces"] += montant
        _compter(etat["j"][haut], "duelliste")
        lignes[haut]["defis"].append({"contre": etat["j"][bas]["nom"], "delta": montant})
        lignes[bas]["defis"].append({"contre": etat["j"][haut]["nom"], "delta": -montant})

    if etat["leader"] in places:
        for k in places:
            if places[k] < places[etat["leader"]]:
                etat["j"][k]["pieces"] += CONFIG["prime_leader"]
                lignes[k]["prime"] = CONFIG["prime_leader"]
                _compter(etat["j"][k], "chasseur")

    if dernier and places and not nul:
        # Il reste ainsi quelque chose a jouer, meme sans temps pour depenser ses pieces.
        for k in places:
            if places[k] == 1:
                etat["j"][k]["etoiles"] += CONFIG["etoile_dernier_jeu"]
                lignes[k]["etoile"] = CONFIG["etoile_dernier_jeu"]

    if places and not nul:
        fond = max(places.values())
        for k in places:
            p = etat["j"][k]
            _compter(p, "exploits", int(bool(lignes_jeu[k].get("exploit"))))
            _compter(p, "regulier", int(places[k] <= 3))
            _compter(p, "poisse", int(places[k] == fond))
            # Ce que le jeu a compte lui-meme : menteurs demasques, reponses dans le mille...
            for critere, n in (lignes_jeu[k].get("comptes") or {}).items():
                _compter(p, critere, n)
        if not dernier:
            _donner_objets(etat, places, fond, lignes_jeu, lignes, rng)

    for k, p in etat["j"].items():
        p["pire_rang"] = max(p["pire_rang"], _rang(etat, k))
        p["stats"]["fortune"] = max(p["stats"].get("fortune", 0), p["pieces"])
    for k, ligne in lignes.items():
        ligne["total"] = etat["j"][k]["pieces"]
        etat["j"][k].update(mise=None, defi=None, objet=None, caches=0, espion=None, pret=etat["j"][k]["bot"])
    ordre = sorted(etat["ordre"], key=lambda k: (places.get(k, 99), etat["ordre"].index(k)))
    etat["podium"] = {"jeu": jeu, "titre": titre(jeu), "equipes": _equipes(jeu), "nul": nul, "dernier": dernier,
                      "lignes": [lignes[k] for k in ordre]}
    etat["joues"] += 1
    etat["evenement"] = None
    etat.update(phase="podium", echeance=t + CONFIG["durees"]["podium"], resultats=[], resultat=None, fin_a=None, arret=0, encore=False)
    etat["version"] += 1
    return [{"faire": "fermer_jeu"}]


def _donner_objets(etat, places, fond, lignes_jeu, lignes, rng):
    """Un objet au plus par joueur et par jeu : un des derniers, chaque exploit, le plus gros buveur."""
    c = CONFIG["objets"]
    elus = [(rng.choice([k for k in places if places[k] == fond]), "dernier")]
    elus += [(k, "exploit") for k in places if lignes_jeu[k].get("exploit")]
    bu = {k: lignes_jeu[k].get("gorgees") or 0 for k in places}
    pire = max(bu.values())
    if pire >= c["bu_minimum"]:
        elus.append((rng.choice([k for k in places if bu[k] == pire]), "bu"))
    for k, raison in elus:
        if lignes[k]["raison_objet"]:
            continue
        lignes[k]["raison_objet"] = raison
        objet = _tirer_objet(etat, rng)
        if len(etat["j"][k]["objets"]) >= c["poche"]:
            lignes[k]["poche_pleine"] = True        # montre, mais perdu
        else:
            etat["j"][k]["objets"].append(objet)
        lignes[k]["objet"] = {"id": objet, "titre": _type(objet)["titre"], "jeu": _type(objet).get("jeu")}


def _apres_podium(etat, t, rng):
    if dernier_jeu(etat):
        return _finir(etat, t, rng)
    etat["numero"] += 1
    return _ouvrir_pause(etat, t, rng)


def _finir(etat, t, rng):
    """Les bonus, puis le classement : aux etoiles, les pieces departagent."""
    c = CONFIG["bonus_fin"]
    for k in etat["ordre"]:
        p = etat["j"][k]
        if "remontee" in p["stats"]:
            p["stats"]["remontee"] = max(0, p["pire_rang"] - _rang(etat, k))
    possibles = []
    for ident in c["types"]:
        valeurs = {k: etat["j"][k]["stats"].get(ident, 0) for k in etat["ordre"]}
        haut = max(valeurs.values(), default=0)
        noms = [k for k in valeurs if haut and valeurs[k] == haut]
        # Personne, trop d ex aequo ou toute la table : ce critere ne distingue pas un joueur.
        if noms and len(noms) <= c["ex_aequo_max"] and len(noms) < len(valeurs):
            possibles.append((ident, noms, haut))
    bonus = []
    for ident, noms, haut in rng.sample(possibles, min(c["nombre"], len(possibles))):
        for k in noms:
            etat["j"][k]["etoiles"] += 1
        bonus.append({"id": ident, **c["types"][ident], "valeur": haut, "noms": [etat["j"][k]["nom"] for k in noms]})
    rangs = [{"nom": etat["j"][k]["nom"], "etoiles": etat["j"][k]["etoiles"], "pieces": etat["j"][k]["pieces"],
              "place": _rang(etat, k)} for k in classes(etat)]
    etat["final"] = {"vainqueurs": [r["nom"] for r in rangs if r["place"] == 1], "classement": rangs,
                     "bonus": bonus, "convertis": []}
    etat.update(phase="final", attente=False, evenement=None, echeance=t + FINAL_VISIBLE)
    etat["version"] += 1
    return []


# =============================================================
# TEMPS
# =============================================================
def prochaine_echeance(etat):
    return None if etat["phase"] == "fermee" else etat["echeance"]


def expirer(etat, t, rng=random):
    if etat["phase"] == "fermee" or t < etat["echeance"]:
        return []
    phase = etat["phase"]
    if phase in ("attente", "final") or (phase in ("vols", "choix", "pause") and etat["attente"]):
        etat["phase"] = "fermee"
        etat["version"] += 1
        return []
    if phase == "vols":
        return _apres_vols(etat, t, rng)
    if phase == "choix":
        return _conclure_choix(etat, t, rng)
    if phase == "pause":
        if not _humains(etat):
            # Tous les telephones en veille : la soiree les attend.
            etat.update(attente=True, echeance=t + OUBLI)
            etat["version"] += 1
            return []
        return _vers_lancement(etat, t, rng)
    if phase == "lancement":
        if etat["fin_a"] == 0:
            etat["fin_a"] = None
            return lancement_rate(etat, t, rng)
        etat["fin_a"] = 0           # demande partie, on attend jeu_lance
        etat["echeance"] = t + ATTENTE_LANCEMENT
        return [{"faire": "lancer"}]
    if phase == "jeu":
        etat["arret"] += 1
        etat["version"] += 1
        if etat["arret"] == 1:
            etat["echeance"] = t + CONFIG["durees"]["arret_max"]
            return [{"faire": "arreter"}]
        if etat["arret"] == 2:
            etat["echeance"] = t + ATTENTE_LANCEMENT
            return [{"faire": "forcer"}]
        # Le jeu ne repond plus du tout : ce qu on sait deja compte, sinon personne n est classe.
        return _podium(etat, etat["resultat"], t, rng)
    if phase == "fin_jeu":
        if etat["encore"]:
            etat["encore"] = False
            etat["echeance"] = t + ATTENTE_LANCEMENT
            return [{"faire": "lancer"}]
        return _podium(etat, etat["resultat"], t, rng)
    if phase == "podium":
        return _apres_podium(etat, t, rng)
    return []


# =============================================================
# ACTIONS
# =============================================================
ACTIONS_HOTE = ("gs_regler", "gs_programme", "gs_niveau", "gs_lancer", "gs_attendre", "gs_finir_jeu", "gs_arreter", "gs_fermer")


def action(etat, nom, m, t, rng=random):
    genre = m.get("type")
    k = cle(nom)
    p = etat["j"].get(k)
    if genre in ACTIONS_HOTE:
        if k != cle(etat["hote"]):
            return _refus(nom, f"Seul l'hôte ({etat['hote']}) peut faire ça.")
        return _action_hote(etat, nom, genre, m, t, rng)
    if p is None:
        return _refus(nom, "Assieds-toi à la table pour jouer la Grande Soirée.")
    if genre == "gs_cran":
        c = m.get("cran")
        if isinstance(c, bool) or c not in CRANS:
            return []
        p["cran"] = c
        etat["version"] += 1
        return []
    if genre == "gs_pret":
        if etat["phase"] not in ("vols", "pause", "podium"):
            return []
        p["pret"] = m.get("oui") is not False
        etat["version"] += 1
        return _tous_prets(etat, t, rng)
    if genre == "gs_choisir":
        if etat["phase"] != "choix":
            return _refus(nom, "Trop tard, le jeu est choisi.")
        return _choisir(etat, k, p, m, t, rng)
    if genre not in _ACTIONS_PAUSE:
        return []
    vol = genre == "gs_voler_etoile" or genre == "gs_objet" and m.get("objet") in ("vol_pieces", "vol_etoile")
    if etat["phase"] == "vols":
        if not vol:
            return _refus(nom, "D'abord les vols : tu pourras le faire juste après.")
        evenements = _ACTIONS_PAUSE[genre](etat, k, p, m, t, rng)
        _prets_vols(etat)
        return evenements + _tous_prets(etat, t, rng)
    if vol:
        return _refus(nom, "Les vols se font au début de la pause, avant les mises.")
    if etat["phase"] == "choix":
        return _refus(nom, "D'abord le choix du jeu : tu pourras le faire juste après.")
    if etat["phase"] != "pause":
        return _refus(nom, "Trop tard, le jeu démarre." if etat["phase"] == "lancement" else "Ce sera possible à la prochaine pause.")
    return _ACTIONS_PAUSE[genre](etat, k, p, m, t, rng)


def _action_hote(etat, nom, genre, m, t, rng):
    phase = etat["phase"]
    if genre == "gs_regler" and phase == "attente":
        if isinstance(m.get("niveau"), str) and m["niveau"] in NIVEAUX and m["niveau"] != etat["niveau"]:
            etat["niveau"] = m["niveau"]
            # Un niveau ou l on boit beaucoup se joue plus court, sauf si l hote a choisi lui-meme.
            nb = _niveau(etat).get("nb_jeux_defaut", CONFIG["nb_jeux_defaut"])
            if not etat["nb_choisi"] and nb != etat["nb_jeux"]:
                etat.update(nb_jeux=nb, auto=True)
        if m.get("nb_jeux") in CONFIG["nb_jeux"] and not isinstance(m["nb_jeux"], bool):
            etat["nb_choisi"] = True
            if m["nb_jeux"] != etat["nb_jeux"]:
                etat.update(nb_jeux=m["nb_jeux"], auto=True)
        if m.get("programme") is not None:
            if not _programme_valide(m["programme"], etat["nb_jeux"], etat["connus"]):
                return _refus(nom, f"Il faut {etat['nb_jeux']} jeux dans le programme.")
            etat.update(programme=list(m["programme"]), auto=False)
        if etat["auto"]:
            etat["programme"] = programme_conseille(len(presents(etat)), etat["nb_jeux"], rng, connus=etat["connus"])
        etat["version"] += 1
        return []
    if genre == "gs_programme" and phase == "pause":
        n = len(etat["programme"]) - etat["numero"]
        if not _programme_valide(m.get("jeux"), n, etat["connus"]):
            return _refus(nom, f"Il faut {n} jeux pour finir la soirée.")
        etat["programme"][etat["numero"]:] = m["jeux"]
        etat["version"] += 1
        evenements = _verifier_jeu(etat, t, rng)
        evenements += _changer_objets(etat, t, rng)
        _revoir_paris(etat)
        return evenements
    if genre == "gs_niveau" and phase == "pause":
        if isinstance(m.get("niveau"), str) and m["niveau"] in NIVEAUX and m["niveau"] != etat["niveau"]:
            etat["niveau"] = m["niveau"]
            etat["version"] += 1
            return [_annonce(etat, t, "niveau", f"La soirée passe en {_niveau(etat)['titre'].lower()}.")]
        return []
    if genre == "gs_lancer" and phase == "attente":
        n = len(presents(etat))
        if n < CONFIG["joueurs"]["min"] or not jouables(n, etat["connus"]):
            return _refus(nom, "Il manque du monde à la table pour commencer." if n < 8 else "Vous êtes trop nombreux à cette table.")
        if len(etat["programme"]) != etat["nb_jeux"]:
            etat["programme"] = programme_conseille(n, etat["nb_jeux"], rng, connus=etat["connus"])
        return _demarrer(etat, t, rng) + _tous_prets(etat, t, rng)
    if genre == "gs_lancer" and phase == "pause":
        return _vers_lancement(etat, t, rng)
    if genre == "gs_lancer" and phase == "vols":
        return _apres_vols(etat, t, rng)
    if genre == "gs_lancer" and phase == "choix":
        return _conclure_choix(etat, t, rng)
    if genre == "gs_attendre" and phase in ("vols", "choix", "pause"):
        oui = m.get("oui") is not False
        etat.update(attente=oui, echeance=t + (OUBLI if oui else CONFIG["durees"][phase]))
        etat["version"] += 1
        return _tous_prets(etat, t, rng)
    if genre == "gs_finir_jeu" and phase == "jeu" and not etat["arret"]:
        etat["echeance"] = etat["fin_a"] = t
        return expirer(etat, t, rng)
    if genre == "gs_arreter" and phase not in ("final", "fermee"):
        if not etat["joues"]:
            etat["phase"] = "fermee"
            etat["version"] += 1
        else:
            _finir(etat, t, rng)
        return [{"faire": "fermer_jeu"}] if phase in ("jeu", "fin_jeu", "lancement") else []
    if genre == "gs_fermer" and phase in ("attente", "final"):
        etat["phase"] = "fermee"
        etat["version"] += 1
    return []


def _miser(etat, k, p, m, t, rng):
    if m.get("pari") is None:
        p["mise"] = None
        etat["version"] += 1
        return []
    option = next((o for o in _options(etat) if o["id"] == m["pari"]), None)
    n = m.get("montant")
    haut = mise_max(etat, p["pieces"])
    if option is None:
        return _refus(p["nom"], "Ce pari n'existe plus : choisis-en un autre.")
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= haut:
        return _refus(p["nom"], f"Tu peux miser de {min(CONFIG['pas'], haut)} à {_pieces(haut)}." if haut else "Tu n'as plus de pièces à miser.")
    p["mise"] = _pari(option, _au_pas(n, haut))
    etat["version"] += 1
    return []


def _cible(etat, k, m):
    """La cible designee, si c est un autre joueur present."""
    c = cle(m["cible"]) if isinstance(m.get("cible"), str) else None
    return c if c != k and c in etat["j"] and etat["j"][c]["present"] else None


def _defier(etat, k, p, m, t, rng):
    if m.get("cible") is None:
        p["defi"] = None
        etat["version"] += 1
        return []
    c = _cible(etat, k, m)
    if c is None:
        return _refus(p["nom"], "Choisis un joueur présent.")
    if etat["j"][c]["defi"] == k:
        return _refus(p["nom"], f"{etat['j'][c]['nom']} t'a déjà défié.")
    if p["defi"] == c:
        return []
    p["defi"] = c
    etat["version"] += 1
    return [_annonce(etat, t, "defi", f"{p['nom']} défie {etat['j'][c]['nom']} !", de=p["nom"], a=etat["j"][c]["nom"],
                     montant=_niveau(etat)["defi"])]


def _acheter_etoile(etat, k, p, m, t, rng):
    prix = CONFIG["etoile"]["prix"]
    if not _peut_payer(etat, p, prix):
        return _refus(p["nom"], f"Une étoile coûte {_pieces(prix)}." if p["pieces"] < prix else "Baisse d'abord ta mise.")
    p["pieces"] -= prix
    p["etoiles"] += 1
    etat["version"] += 1
    return [_annonce(etat, t, "etoile", f"{p['nom']} achète une étoile.", de=p["nom"], montant=prix)]


def _vol_etoile_ouvert(etat):
    return bool(etat["evenement"] and CONFIG["evenements"]["types"][etat["evenement"]].get("vol_etoile"))


def _prendre_etoile(etat, k, p, m, t):
    """Le vol lui-meme, paye. Rend (evenements, reussi)."""
    prix = CONFIG["vol_etoile"]["prix"]
    c = _cible(etat, k, m)
    if c is None or not etat["j"][c]["etoiles"]:
        return _refus(p["nom"], "Choisis un joueur qui a une étoile."), False
    if not _peut_payer(etat, p, prix):
        return _refus(p["nom"], f"Voler une étoile coûte {_pieces(prix)}." if p["pieces"] < prix else "Baisse d'abord ta mise."), False
    p["pieces"] -= prix
    p["etoiles"] += 1
    etat["j"][c]["etoiles"] -= 1
    etat["version"] += 1
    return [_annonce(etat, t, "vol_etoile", f"{p['nom']} vole une étoile à {etat['j'][c]['nom']} !", de=p["nom"],
                     a=etat["j"][c]["nom"], montant=prix)], True


def _voler_etoile(etat, k, p, m, t, rng):
    if not _vol_etoile_ouvert(etat):
        return _refus(p["nom"], "Les étoiles ne se volent que pendant un événement, ou avec un objet.")
    return _prendre_etoile(etat, k, p, m, t)[0]


def _utiliser_objet(etat, k, p, m, t, rng):
    o = m.get("objet")
    if not isinstance(o, str) or o not in p["objets"]:
        return _refus(p["nom"], "Tu n'as pas cet objet.")
    if p["objet"]:
        return _refus(p["nom"], "Un seul objet par jeu.")
    if not _connu(o):
        return _refus(p["nom"], "Cet objet n'existe plus.")
    if o in OBJETS_JEUX:
        return _refus(p["nom"], f"Cet objet se joue pendant {titre(_type(o)['jeu'])}.")
    evenements = []
    if o == "vol_etoile":
        evenements, reussi = _prendre_etoile(etat, k, p, m, t)
        if not reussi:
            return evenements
    elif o in ("vol_pieces", "espion"):
        c = _cible(etat, k, m)
        if c is None:
            return _refus(p["nom"], "Choisis un joueur présent.")
        victime = etat["j"][c]
        if o == "espion":
            p["espion"] = c
        else:
            n = min(CONFIG["vol_pieces"], victime["pieces"])
            if not n:
                return _refus(p["nom"], f"{victime['nom']} n'a plus une pièce.")
            victime["pieces"] -= n
            p["pieces"] += n
            _compter(p, "voleur", n)
            _compter(victime, "vole", n)
            evenements.append(_annonce(etat, t, "vol_pieces", f"{p['nom']} vole {_pieces(n)} à {victime['nom']} !",
                                       de=p["nom"], a=victime["nom"], montant=n))
    p["objets"].remove(o)
    p["objet"] = o
    _compter(p, "outille")
    etat["version"] += 1
    return evenements


def objet_jouable(etat, nom, objet):
    """Un objet propre au jeu en cours, pendant la partie : None s il peut servir, sinon le refus."""
    p = etat["j"].get(cle(nom))
    if p is None or not isinstance(objet, str) or objet not in p["objets"]:
        return "Tu n'as pas cet objet."
    if etat["phase"] != "jeu" or objet not in OBJETS_JEUX or OBJETS_JEUX[objet]["jeu"] != _jeu(etat):
        return "Cet objet ne sert pas maintenant."
    if p["objet"]:
        return "Un seul objet par jeu."
    return None


def objet_servi(etat, nom, objet, t):
    """Le jeu a applique l objet. Secret : la table ne voit rien, pas meme une poche qui se vide."""
    p = etat["j"].get(cle(nom))
    if p is None or objet not in p["objets"]:
        return []
    p["objets"].remove(objet)
    p["objet"] = objet
    _compter(p, "outille")
    etat["version"] += 1
    if _type(objet).get("secret"):
        p["caches"] = 1
        return []
    return [_annonce(etat, t, "objet", f"{p['nom']} utilise « {_type(objet)['titre']} ».", de=p["nom"])]


_ACTIONS_PAUSE = {"gs_miser": _miser, "gs_defier": _defier, "gs_acheter_etoile": _acheter_etoile,
                  "gs_voler_etoile": _voler_etoile, "gs_objet": _utiliser_objet}


# =============================================================
# CE QUE CHACUN VOIT
# =============================================================
def _secondes(etat, t):
    if etat["phase"] in ("attente", "final", "fermee") or (etat["phase"] in ("vols", "choix", "pause") and etat["attente"]):
        return None
    if etat["phase"] == "lancement" and etat["fin_a"] == 0:
        return 0
    fin = etat["fin_a"] if etat["phase"] == "jeu" else etat["echeance"]
    return max(0, round(fin - t))


def _choix_vu(etat):
    c = etat.get("choix")
    if etat["phase"] != "choix" or not c:
        return None
    votes = list(c["votes"].values())
    x = CONFIG["choix"]["types"][c["type"]]
    return {"type": c["type"], "par": etat["j"][c["par"]]["nom"] if c["par"] else None, "titre": x["titre"], "texte": x["texte"],
            "jeux": [{"jeu": j, "titre": titre(j), "voix": votes.count(j), "deja_joue": j in etat["programme"][:etat["numero"]]}
                     for j in c["jeux"]]}


def vue_publique(etat, t):
    """Aucune mise ici : seulement qui a mise."""
    en_soiree = etat["phase"] not in ("attente", "final", "fermee")
    pause = etat["phase"] in ("pause", "lancement")
    niveau = _niveau(etat)
    evenement = etat["evenement"] and CONFIG["evenements"]["types"][etat["evenement"]]

    def etape(i):
        # Pendant la pause, le jeu suivant n a pas commence : l hote peut encore le changer.
        if i > etat["numero"] or i == etat["numero"] and etat["phase"] in ("attente", "vols", "choix", "pause"):
            return "a_venir"
        return "joue" if i < etat["numero"] or etat["phase"] in ("podium", "final") else "en_cours"

    return {
        "type": "gs_etat", "phase": etat["phase"], "version": etat["version"], "hote": etat["hote"], "table": etat["table"],
        "niveau": etat["niveau"], "nb_jeux": etat["nb_jeux"], "numero": etat["numero"] + 1,
        "programme": [{"jeu": j, "titre": titre(j), "etat": etape(i), "equipes": _equipes(j)} for i, j in enumerate(etat["programme"])],
        "avertissement": niveau.get("avertissement") if etat["phase"] == "attente" and etat["nb_jeux"] > niveau.get("nb_jeux_defaut", 99) else None,
        "secondes": _secondes(etat, t), "attente": etat["phase"] in ("vols", "choix", "pause") and etat["attente"],
        "arret_demande": etat["phase"] == "jeu" and etat["arret"] > 0,
        "joueurs": [{"nom": p["nom"], "pieces": p["pieces"], "etoiles": p["etoiles"], "objets": len(p["objets"]) + p["caches"],
                     "present": p["present"], "pret": p["pret"] and etat["phase"] != "vols", "a_mise": bool(p["mise"]), "cran": p["cran"],
                     "rang": _rang(etat, k)} for k in classes(etat) for p in [etat["j"][k]]],
        "etoile_dernier": en_soiree and dernier_jeu(etat) and CONFIG["etoile_dernier_jeu"] > 0,
        "dernier": en_soiree and dernier_jeu(etat), "eau": niveau["eau"] and etat["phase"] in ("pause", "podium"),
        "evenement": {"id": etat["evenement"], "titre": evenement["titre"], "texte": evenement["texte"]} if evenement else None,
        "choix": _choix_vu(etat),
        "defis": [{"de": p["nom"], "a": etat["j"][p["defi"]]["nom"]} for p in etat["j"].values() if p["defi"]],
        "paris": _options(etat) if pause else [],
        "prix": {"etoile": CONFIG["etoile"]["prix"], "vol_etoile": CONFIG["vol_etoile"]["prix"], "vol_pieces": CONFIG["vol_pieces"],
                 "defi": niveau["defi"], "prime": CONFIG["prime_leader"]},
        "vol_etoile_ouvert": _vol_etoile_ouvert(etat), "journal": etat["journal"],
        "leader": etat["j"][etat["leader"]]["nom"] if etat["leader"] else None,
        "podium": etat["podium"] if etat["phase"] in ("podium", "final") else None, "final": etat["final"],
        "bonus_possibles": [{"titre": b["titre"], "texte": b["texte"]} for b in CONFIG["bonus_fin"]["types"].values()],
        "reglages": {"nb_jeux": CONFIG["nb_jeux"], "niveaux": NIVEAUX,
                     "gorgees_heure": {n: x["gorgees_heure"] for n, x in CONFIG["niveaux"].items()},
                     "jeux": [{"jeu": j, **CATALOGUE[j]} for j in CONFIG["jeux"]
                              if j in CATALOGUE and (etat["connus"] is None or j in etat["connus"])]},
    }


def _mise_vue(m):
    return {"pari": m["pari"], "texte": m["texte"], "montant": m["montant"]} if m else None


def vue_privee(etat, nom):
    k = cle(nom)
    p = etat["j"].get(k)
    if p is None:
        return None
    pause = etat["phase"] == "pause"
    vols = etat["phase"] == "vols"
    voler = vols and _vol_etoile_payable(etat, k)

    def possible(o):
        if o in OBJETS_JEUX:
            return objet_jouable(etat, nom, o) is None
        if p["objet"]:
            return False
        return vols if o == "vol_pieces" else voler if o == "vol_etoile" else pause
    espionne = etat["j"].get(p["espion"]) if p["espion"] else None
    haut = mise_max(etat, p["pieces"]) if pause else 0
    return {
        "nom": p["nom"], "hote": k == cle(etat["hote"]), "pieces": p["pieces"], "etoiles": p["etoiles"],
        "disponible": p["pieces"] - _montant_mise(p), "place": _rang(etat, k), "cran": p["cran"], "pret": p["pret"],
        "vote": etat["choix"]["votes"].get(k) if etat["phase"] == "choix" else None,
        "mise": _mise_vue(p["mise"]), "mise_max": haut, "mise_min": min(CONFIG["pas"], haut), "mise_pas": CONFIG["pas"], "mise_obligatoire": _niveau(etat)["mise_obligatoire"],
        "objets": [{"id": o, "titre": _type(o)["titre"], "texte": _type(o)["texte"], "cible": bool(_type(o).get("cible")),
                    "soi": bool(_type(o).get("soi")),
                    "jeu": _type(o).get("jeu"), "possible": possible(o),
                    "quand": "jeu" if o in OBJETS_JEUX else "vols" if o in ("vol_pieces", "vol_etoile") else "pause"} for o in p["objets"] if _connu(o)],
        "objet_utilise": p["objet"],
        "espion": {"nom": espionne["nom"], "pari": _mise_vue(espionne["mise"])} if espionne else None,
        "defi": etat["j"][p["defi"]]["nom"] if p["defi"] else None,
        "etoile_possible": pause and _peut_payer(etat, p, CONFIG["etoile"]["prix"]),
        "vol_etoile_possible": voler and _vol_etoile_ouvert(etat),
    }


def vue(etat, nom, t, publique=None):
    return {**(publique or vue_publique(etat, t)), "moi": vue_privee(etat, nom)}


def resume(etat):
    """Pour l accueil : ou en est la soiree."""
    return {"phase": etat["phase"], "table": etat["table"], "numero": etat["numero"] + 1, "nb_jeux": etat["nb_jeux"]}
