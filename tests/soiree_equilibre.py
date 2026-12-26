"""
Equilibre de la Grande Soiree : des centaines de soirees jouees d un bout a l autre
par le vrai moteur (grande_soiree.py) et des joueurs fictifs, sans reseau.

Chaque joueur a un niveau (tire au hasard, le meme toute la soiree) et un temperament
(prudent, normal, flambeur). Il mise, defie, vole, achete ; sa place a chaque jeu vient
de son niveau et de la chance. Les jeux eux-memes ne sont pas joues.

Ce qu on regarde, a la mi-temps et a la fin :
  tete        le premier a la mi-temps gagne la soiree (trop haut : c est plie)
  dernier     le dernier a la mi-temps finit dans la premiere moitie
  meilleur_x  le meilleur joueur gagne tant de fois plus que si tout etait au hasard
  renverse    le premier avant le dernier jeu ne gagne pas la soiree
  bonus       les etoiles bonus tirees au sort changent le vainqueur
  fin_seule   les etoiles bonus et celle du dernier jeu, ensemble, le changent
              (les criteres propres a un jeu ne sont pas simules : seuls les autres sont tires)
  zero        part des joueurs qui finissent sans une etoile
  fauche      part des pauses ou un joueur n a plus une piece a miser
  serre       une etoile d ecart au plus entre les deux premiers

Usage : python tests/soiree_equilibre.py [--soirees 2000] [--niveau moyenne] [--set cle=valeur ...]
        ex. --set etoile.prix=25 --set bonus_fin.nombre=0   (pour essayer un chiffre sans toucher au fichier)
Sort en erreur si un cas sort des bornes de CIBLES.
"""
import argparse
import json
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import grande_soiree as gs

BORNES = {"kinito": (2, 14), "buckshot": (2, 8), "beerbattle": (3, 8), "menteur": (2, 8), "justepinte": (2, 12),
          "quidenous": (3, 12), "undercover": (3, 15), "mime": (4, 20),
          "baratin": (3, 12),
          "bombe": (3, 12),
          "encheres": (3, 12),
          "petitbac": (3, 12),
          "pacte": (3, 12),
          "eclair": (2, 8),
          "bourse": (3, 12),
          "poste": (4, 10),
          "casse": (3, 12),
          "blackout": (3, 12),
          "patrons": (3, 12),
          "comptoirs": (2, 12),
          "faussaire": (4, 12),
          "curseur": (4, 20),
          "coupdefeu": (2, 12)}
POIDS_NIVEAU = 0.5     # ecart-type du niveau, contre 1 pour la chance d un jeu
CIBLES = {"tete": (0.0, 0.58), "dernier": (0.12, 1.0), "meilleur_x": (1.3, 3.5), "renverse": (0.2, 0.6), "bonus": (0.05, 0.4), "fin_seule": (0.1, 0.5), "zero": (0.0, 0.30), "fauche": (0.0, 0.10)}


def jouer(rng, niveau, equipe):
    n = len(niveau)
    if equipe:
        ordre = list(range(n))
        rng.shuffle(ordre)
        a = set(ordre[:n // 2])
        force = sum(niveau[i] for i in a) / len(a) - sum(niveau[i] for i in range(n) if i not in a) / (n - len(a))
        gagne = force + rng.gauss(0, 1) > 0
        k = len(a) if gagne else n - len(a)
        return [1 if (i in a) == gagne else k + 1 for i in range(n)]
    score = [niveau[i] + rng.gauss(0, 1) for i in range(n)]
    ordre = sorted(range(n), key=lambda i: -score[i])
    rangs = [0] * n
    for r, i in enumerate(ordre):
        rangs[i] = r + 1
    return rangs


def vols(rng, e, noms, t):
    """Avant les mises, du dernier au premier : une etoile a qui en a le plus, des pieces au plus riche."""
    for nom in [e["j"][k]["nom"] for k in reversed(gs.classes(e))]:
        if e["phase"] != "vols":
            return
        p = e["j"][gs.cle(nom)]
        autres = [x for x in noms if x != nom]
        etoile = max(autres, key=lambda x: gs._force(e["j"][gs.cle(x)]))
        if gs._force(e["j"][gs.cle(etoile)]) > gs._force(p) or rng.random() < 0.3:
            if gs._vol_etoile_ouvert(e):
                gs.action(e, nom, {"type": "gs_voler_etoile", "cible": etoile}, t, rng)
            elif "vol_etoile" in p["objets"]:
                gs.action(e, nom, {"type": "gs_objet", "objet": "vol_etoile", "cible": etoile}, t, rng)
        if e["phase"] == "vols" and "vol_pieces" in p["objets"] and not p["objet"]:
            riche = max(autres, key=lambda x: e["j"][gs.cle(x)]["pieces"])
            gs.action(e, nom, {"type": "gs_objet", "objet": "vol_pieces", "cible": riche}, t, rng)


def pause(rng, e, noms, niveau, audace, t):
    """Une pause : du dernier au premier, chacun achete, defie, sort un objet et mise."""
    def fait(nom, **m):
        gs.action(e, nom, m, t, rng)

    ordre = [e["j"][k]["nom"] for k in reversed(gs.classes(e))]
    for rang, nom in enumerate(ordre):
        p = e["j"][gs.cle(nom)]
        autres = [x for x in noms if x != nom]
        riche = max(autres, key=lambda x: e["j"][gs.cle(x)]["pieces"])
        while p["pieces"] >= gs.CONFIG["etoile"]["prix"] + rng.choice((0, 3, 6)) * gs.CONFIG["pas"]:
            fait(nom, type="gs_acheter_etoile")
        for o, chance in (("double", 0.6), ("assurance", 0.6), ("espion", 0.5)):
            if o in p["objets"] and not p["objet"] and rng.random() < chance:
                fait(nom, type="gs_objet", objet=o, cible=riche)
        if rng.random() < 0.25:
            fait(nom, type="gs_defier", cible=rng.choice(autres))
        # Un flambeur vise haut, un prudent la moitie de table ; un bon joueur ose plus, un dernier aussi.
        haut = gs.mise_max(e, p["pieces"])
        if haut:
            i = noms.index(nom)
            part = audace[i] * (1.6 if rang < 2 else 1) * (1.8 if gs.dernier_jeu(e) else 1)
            envie = audace[i] + 0.15 * niveau[i] + rng.gauss(0, 0.12)
            options = gs._options(e)
            o = options[min(0 if envie < 0.35 else 1 if envie < 0.55 else 2, len(options) - 1)]
            fait(nom, type="gs_miser", pari=o["id"], montant=gs._au_pas(min(haut, max(1, round(p["pieces"] * part))), haut))


def soiree(rng, n, nb_jeux, niveau_soiree):
    noms = [f"J{i}" for i in range(n)]
    niveau = [rng.gauss(0, POIDS_NIVEAU) for _ in range(n)]
    audace = [rng.choice((0.15, 0.3, 0.3, 0.5)) for _ in range(n)]
    t = 0.0
    e = gs.nouvelle("SIMU", "SIMU", noms[0], t)
    gs.recevoir_presents(e, [(x, False) for x in noms], t, rng)
    gs.action(e, noms[0], {"type": "gs_regler", "nb_jeux": nb_jeux, "niveau": niveau_soiree}, t, rng)
    gs.action(e, noms[0], {"type": "gs_lancer"}, t, rng)
    fauches = 0
    mi_temps = None
    while e["phase"] != "final":
        if e["phase"] == "vols":
            vols(rng, e, noms, t)
            if e["phase"] == "vols":
                t = e["echeance"] or t
                gs.expirer(e, t, rng)
        elif e["phase"] == "pause":
            fauches += sum(p["pieces"] < 1 for p in e["j"].values())
            if e["numero"] == nb_jeux // 2:
                mi_temps = [p["nom"] for p in map(e["j"].get, gs.classes(e))]
            pause(rng, e, noms, niveau, audace, t)
            avant_fin = e["j"][gs.classes(e)[0]]["nom"]
            gs.action(e, noms[0], {"type": "gs_lancer"}, t, rng)
        elif e["phase"] == "jeu":
            places = jouer(rng, niveau, gs._equipes(gs._jeu(e)))
            gs.jeu_fini(e, {"classement": [{"nom": x, "place": p} for x, p in zip(noms, places)]}, t)
        else:
            t = e["echeance"]
            if {"faire": "lancer"} in gs.expirer(e, t, rng):
                gs.jeu_lance(e, t)
    fin = [x["nom"] for x in e["final"]["classement"]]
    etoiles = [x["etoiles"] for x in e["final"]["classement"]]
    # Le vainqueur s il n y avait pas eu les etoiles bonus, puis sans l etoile du dernier jeu non plus.
    bonus = [x for b in e["final"]["bonus"] for x in b["noms"]]
    derniere = [x for x, p in zip(noms, places) if p == 1]
    etoile_fin = gs.CONFIG["etoile_dernier_jeu"]

    def sans(retirer_derniere):
        return max(e["final"]["classement"], key=lambda x: (
            x["etoiles"] - bonus.count(x["nom"]) - (etoile_fin if retirer_derniere and x["nom"] in derniere else 0), x["pieces"]))["nom"]
    return {
        "bonus": fin[0] != sans(False), "fin_seule": fin[0] != sans(True),
        "tete": fin[0] == mi_temps[0], "dernier": fin.index(mi_temps[-1]) < (n + 1) // 2, "dernier_gagne": fin[0] == mi_temps[-1],
        "renverse": fin[0] != avant_fin,
        "meilleur": fin[0] == noms[niveau.index(max(niveau))], "pire": fin[0] == noms[niveau.index(min(niveau))],
        "zero": etoiles.count(0) / n, "fauche": fauches / n / nb_jeux, "serre": etoiles[0] - etoiles[1] <= 1,
        "vainqueur": etoiles[0], "moyenne": sum(etoiles) / n,
    }


def mesurer(n, nb_jeux, soirees, niveau="moyenne", graine=1):
    rng = random.Random(graine)
    tout = [soiree(rng, n, nb_jeux, niveau) for _ in range(soirees)]
    m = {k: sum(x[k] for x in tout) / soirees for k in tout[0]}
    m["meilleur_x"] = m["meilleur"] * n
    return m


def principal():
    p = argparse.ArgumentParser()
    p.add_argument("--soirees", type=int, default=2000)
    p.add_argument("--niveau", default="moyenne")
    p.add_argument("--set", action="append", default=[])
    a = p.parse_args()
    gs.CATALOGUE.update({j: {"titre": j, "min": BORNES[j][0], "max": BORNES[j][1]} for j in gs.CONFIG["jeux"]})
    for s in a.set:
        chemin, v = s.split("=", 1)
        *debut, cle = chemin.split(".")
        d = gs.CONFIG
        for k in debut:
            d = d[k]
        d[cle] = json.loads(v)
    cols = ("tete", "dernier", "dernier_gagne", "renverse", "bonus", "fin_seule", "meilleur", "meilleur_x", "pire", "zero", "fauche", "serre", "vainqueur", "moyenne")
    print("jeux  n " + " ".join(f"{k[:9]:>9}" for k in cols))
    rates = []
    for nb_jeux in gs.CONFIG["nb_jeux"]:
        for n in (4, 5, 6, 8):
            m = mesurer(n, nb_jeux, a.soirees, a.niveau)
            print(f"{nb_jeux:4d} {n:2d} " + " ".join(f"{m[k]:9.2f}" for k in cols), flush=True)
            rates += [f"{nb_jeux} jeux a {n} : {k} = {m[k]:.2f}" for k, (bas, haut) in CIBLES.items() 
                      # Le hasard du tirage : trois ecarts-types d une proportion, 0,03 pour 2000 soirees.
                      if not bas - (marge := 3 * (0.25 / a.soirees) ** 0.5) <= m[k] <= haut + marge]
    for r in rates:
        print("HORS CIBLE " + r)
    sys.exit(1 if rates else 0)


if __name__ == "__main__":
    principal()
