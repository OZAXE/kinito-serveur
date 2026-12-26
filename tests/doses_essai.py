"""
Les gorgees reglables au lancement (doses.py) : sans "doses", chaque jeu boit comme
d habitude ; avec les reglages de chaque niveau de la Grande Soiree, l etat public
porte les bons chiffres et personne ne boit autrement.

Usage : python tests/doses_essai.py
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import grande_soiree
import serveur
from doses import NIVEAUX, doses_du_niveau, gorgees_dues, lire_doses, pour_la_table

DEMARRAGE = {j: serveur.JEUX[j].demarrage for j in grande_soiree.CONFIG["jeux"]}


class WS:
    query_params = {}

    def __init__(self):
        self.recus = []

    async def send_text(self, t):
        self.recus.append(json.loads(t))

    async def close(self, code=1000):
        pass


async def lancer(jeu, options, n=6):
    code = "DOSE"
    if code in serveur.salons:
        serveur.arreter_minuteurs(serveur.salons.pop(code))
    salon = serveur.salons[code] = serveur.nouveau_salon()
    async with serveur.verrou(salon):
        joueurs = [await serveur.arrivee(code, salon, WS(), f"J{i}") for i in range(n)]
        await serveur.traiter_message(code, joueurs[0], {"type": DEMARRAGE[jeu], **options})
    return code, salon, joueurs


def publie(joueur):
    return [m["doses"] for m in joueur["ws"].recus if "doses" in m][-1]


async def principal():
    assert lire_doses({"a": 1, "b": 2}, {"doses": {"a": 3, "b": -1, "c": 9}}) == {"a": 3, "b": 2}
    for mauvais in (None, {}, {"doses": 3}, {"doses": {"a": True}}, {"doses": {"a": "5"}}, {"doses": {"a": 1.5}}, {"doses": {"a": 10 ** 9}}):
        assert lire_doses({"a": 1}, mauvais) == {"a": 1}, mauvais
    # 3 coups pour une gorgee : 2 coups, puis 5, puis 1.
    d = {"coups": 3, "gorgees": 1}
    assert [gorgees_dues(d, a, b) for a, b in ((0, 2), (2, 7), (7, 8))] == [0, 2, 0]
    assert gorgees_dues({"coups": 0, "gorgees": 1}, 0, 2) == 2, "jamais de division par zero"

    tables = {"manches": 15, "doses": {"4": {"a": 1}, "6": {"a": 2}, "10": {"a": 3}}}
    assert [pour_la_table(tables, n)["doses"]["a"] for n in (2, 4, 5, 6, 9, 10, 15)] == [1, 1, 1, 2, 2, 3, 3]
    assert pour_la_table(tables, 4)["manches"] == 15 and pour_la_table({}, 4) == {}

    for jeu in DEMARRAGE:
        _, salon, joueurs = await lancer(jeu, {})
        habituelles = dict(salon["etat"]["doses"])
        assert publie(joueurs[1]) == habituelles, jeu
        for nom, niveau in grande_soiree.CONFIG["niveaux"].items():
            options = niveau["jeux"][jeu]
            assert all(set(d) <= set(habituelles) for d in options["doses"].values()), (nom, jeu, "dose inconnue")
            options = pour_la_table(options, 4)
            _, salon, joueurs = await lancer(jeu, options)
            assert salon.get("jeu") == jeu and publie(joueurs[1]) == {**habituelles, **options["doses"]}, (nom, jeu)
    print("ok : les huit jeux publient les doses de chaque niveau")

    # Hors Grande Soiree : la page dit seulement le niveau, et la table l apprend.
    DEMARRAGE.update({j: serveur.JEUX[j].demarrage for j in ("tournee", "conquete")})    # hors Grande Soiree
    for jeu in DEMARRAGE:
        if jeu in ("kinito", "comptoirs"):
            continue                                    # ils ont leurs propres niveaux
        vues = []
        for niveau in NIVEAUX:
            for n in (serveur.JEUX[jeu].min_joueurs, 6, serveur.JEUX[jeu].max_joueurs):
                attendues = doses_du_niveau(jeu, niveau, n)
                _, salon, joueurs = await lancer(jeu, {"niveau": niveau}, n)
                assert attendues and {**salon["etat"]["doses"], **attendues} == salon["etat"]["doses"], (jeu, niveau, n)
                assert [m for m in joueurs[-1]["ws"].recus if m["type"] == "salon_jeu"][-1]["niveau"] == niveau
                if n == 6:
                    vues.append(json.dumps(attendues))
        assert len(set(vues)) == len(NIVEAUX) or jeu in ("quidenous", "justepinte", "menteur"), (jeu, vues)
    for mauvais in ("enfer", 3, ["facile"], {"a": 1}, None):
        assert doses_du_niveau("bombe", mauvais, 6) is None
        _, salon, joueurs = await lancer("bombe", {"niveau": mauvais})
        assert "niveau" not in [m for m in joueurs[0]["ws"].recus if m["type"] == "salon_jeu"][-1], mauvais
    print("ok : chaque jeu se regle sur quatre niveaux")

    # Buckshot : une soiree tranquille compte les coups pareil, mais fait boire moins.
    code, salon, joueurs = await lancer("buckshot", {"doses": {"coups": 3, "gorgees": 1}})
    e = salon["etat"]
    e.update(phase="objets", pile=["reel"] * 5, courant=0)
    for _ in range(4):
        async with serveur.verrou(salon):
            await serveur.traiter_message(code, joueurs[e["courant"]], {"type": "bt_tirer", "cible": 1})
    tirs = [m for m in joueurs[0]["ws"].recus if m["type"] == "bt_tir"]
    assert e["gorgees"][1] == 4 and [m["a_boire"] for m in tirs] == [0, 0, 1, 0], tirs
    print("ok : Buckshot, une gorgee tous les trois coups")

    # Kinito : le 21 a un prix en gorgees, sinon c est un vrai cul sec.
    from jeux.kinito import appliquer_difficulte
    for doses, attendu in (({}, None), ({"doses": {"cul_sec": 4, "pourcent": 25}}, 4)):
        _, salon, _ = await lancer("kinito", doses)
        assert appliquer_difficulte(salon["etat"], None) == attendu
    assert appliquer_difficulte(salon["etat"], 24) == 6 and appliquer_difficulte(salon["etat"], 0) == 0
    print("ok : Kinito, part du tableau et prix du 21")
    serveur.arreter_minuteurs(serveur.salons.pop("DOSE"))
    print("Tout est bon.")


asyncio.run(principal())
