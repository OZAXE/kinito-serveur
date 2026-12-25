"""
Les gorgees d un jeu, reglables au lancement.

La Grande Soiree joint au message de lancement `"doses": {...}`, selon le niveau de
la soiree (grande_soiree_config.json, niveaux.<niveau>.jeux.<jeu>). Sans ce champ,
un jeu garde ses gorgees habituelles. L etat public porte les doses : les pages
affichent toujours ce qu on boit vraiment.
"""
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


def gorgees_dues(doses, avant, apres):
    """
    Jeux ou l on compte des coups (Buckshot, BeerBattle) : `gorgees` a boire tous
    les `coups` recus. Le compte du jeu ne change pas, seulement ce qu on boit.
    """
    pas = max(1, doses["coups"])
    return (apres // pas - avant // pas) * doses["gorgees"]
