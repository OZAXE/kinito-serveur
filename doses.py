"""
Les gorgees d un jeu, reglables au lancement.

La Grande Soiree joint au message de lancement `"doses": {...}`, selon le niveau de
la soiree et le nombre de joueurs (grande_soiree_config.json, niveaux.<niveau>.jeux.<jeu>). Sans ce champ,
un jeu garde ses gorgees habituelles. L etat public porte les doses : les pages
affichent toujours ce qu on boit vraiment.

Hors Grande Soiree, la page joint `"niveau"` (tranquille, facile, moyenne, hardcore) :
lancer_jeu y ajoute les doses de ce niveau. Elles viennent de niveaux_config.json si le
jeu y est, sinon de la Grande Soiree. Ajouter un jeu = remplir l un des deux.
"""
import json
import os


def _lire(fichier):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), fichier), encoding="utf-8") as f:
        return json.load(f)


_SOIREE = _lire("grande_soiree_config.json")["niveaux"]
_PROPRES = _lire("niveaux_config.json")["jeux"]
NIVEAUX = tuple(_SOIREE)
DOSE_MAX = 1000     # large : une dose peut etre un pourcentage (Kinito)


def lire_doses(defaut, message):
    """Les doses par defaut, corrigees par celles du message (entiers, cles connues)."""
    doses = dict(defaut)
    recues = (message or {}).get("doses")
    if isinstance(recues, dict):
        for cle, v in recues.items():
            if cle in doses and isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= DOSE_MAX:
                doses[cle] = v
    return doses


def pour_la_table(options, n):
    """
    Les options d un jeu (niveaux.<niveau>.jeux.<jeu>) pour n joueurs. `doses` y est range
    par taille de table : la plus grande taille qui ne depasse pas n (la plus petite sinon).
    A 4, chacun est servi deux fois plus souvent qu a 8 : sans ca, le rythme doublerait.
    """
    options = dict(options)
    tables = options.pop("doses", None)
    if tables:
        tailles = sorted(map(int, tables))
        options["doses"] = dict(tables[str(max([x for x in tailles if x <= n], default=tailles[0]))])
    return options


def gorgees_dues(doses, avant, apres):
    """
    Jeux ou l on compte des coups (Buckshot, BeerBattle) : `gorgees` a boire tous
    les `coups` recus. Le compte du jeu ne change pas, seulement ce qu on boit.
    """
    pas = max(1, doses["coups"])
    return (apres // pas - avant // pas) * doses["gorgees"]


def doses_du_niveau(jeu, niveau, n):
    """Les doses de ce niveau pour n joueurs, ou None (niveau inconnu, jeu qui a ses propres reglages)."""
    if not isinstance(niveau, str) or niveau not in NIVEAUX:
        return None
    tables = _PROPRES.get(jeu, {}).get(niveau) or _SOIREE[niveau]["jeux"].get(jeu, {}).get("doses")
    return pour_la_table({"doses": tables}, n)["doses"] if tables else None
