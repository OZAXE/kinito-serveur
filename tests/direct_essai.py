"""
Essai du direct des mini-jeux (jeux/direct.py), sans reseau : de faux telephones
autour d une vraie partie de La Tournee.
On verifie que chacun voit les autres, qu un telephone bloque ne retient
personne et ne recoit ensuite que le plus recent, que la partie n est jamais
republiee pour ca, et que les messages tordus ne passent pas.
Usage : python tests/direct_essai.py
"""
import asyncio
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import tournee as T
from jeux import direct
from jeux import tournee as J
from jeux.table import salons


class Telephone:
    def __init__(self):
        self.recus, self.libre = [], asyncio.Event()
        self.libre.set()

    async def send_text(self, texte):
        await self.libre.wait()
        self.recus.append(json.loads(texte))

    def direct(self):
        return [m for m in self.recus if m["type"] == "tr_direct"]


def table(n):
    noms = ["J" + str(i) for i in range(n)]
    etat = T.tr_initialiser(noms, time.time())
    T._lancer_minijeu(etat, [], time.time())
    salon = {"joueurs": [{"nom": x, "index": i, "ws": Telephone()} for i, x in enumerate(noms)], "etat": etat, "jeu": "tournee"}
    salons["TEST"] = salon
    return salon, etat, [j["ws"] for j in salon["joueurs"]]


async def dire(salon, i, **champs):
    await J.tr_traiter("TEST", salon["joueurs"][i], {"type": "tr_direct", "cle": salon["etat"]["minijeu"]["graine"], **champs})


async def main():
    salon, etat, tel = table(8)
    version = etat["version"]

    # Le premier message part tout de suite, aux autres seulement.
    await dire(salon, 0, b={"v": 3})
    await asyncio.sleep(0.05)
    assert all(t.direct()[-1]["j"] == {"0": {"b": {"v": 3}}} for t in tel[1:]) and not tel[0].direct()

    # Un telephone bloque : les autres continuent, lui saute les etats intermediaires.
    tel[1].libre.clear()
    debut = time.time()
    for k in range(1, 21):
        for i in range(8):
            await dire(salon, i, b={"v": k * 10 + i})
        await asyncio.sleep(0.05)
    assert time.time() - debut < 2, "personne n attend le telephone bloque"
    await asyncio.sleep(0.4)
    vus = {}
    for m in tel[2].direct():
        vus.update(m["j"])
    assert {i: e["b"]["v"] for i, e in vus.items()} == {str(i): 200 + i for i in range(8) if i != 2}, "le dernier etat arrive"
    assert len(tel[2].direct()) <= 14, "regroupe : " + str(len(tel[2].direct()))
    avant = len(tel[1].direct())
    tel[1].libre.set()
    await asyncio.sleep(0.4)
    assert len(tel[1].direct()) - avant <= 2 and tel[1].direct()[-1]["j"]["7"]["b"]["v"] == 207, "pas de file d attente"
    assert all(m["type"] == "tr_direct" for t in tel for m in t.recus) and etat["version"] == version, "la partie n est pas republiee"

    # L objet libre des jeux d equipe : a part de la bande, lisible par le serveur.
    await dire(salon, 3, o={"tapes": 12, "dos": True, "xy": [0.5, 1]})
    await asyncio.sleep(0.2)
    assert direct.lire(salon, etat["minijeu"]["graine"]) == {3: {"tapes": 12, "dos": True, "xy": [0.5, 1]}}
    assert tel[0].direct()[-1]["j"]["3"]["b"] == {"v": 203}, "l autre moitie reste"

    # Messages tordus.
    for faux in ({"b": "x"}, {"b": [1]}, {"o": None}, {}):
        await dire(salon, 4, **faux)
    await dire(salon, 4, b={"v": 1, "long": "x" * 500, "nan": float("nan"), "d": {"a": 1}, "k" * 99: 1, "l": [[1]], **{"c" + str(i): i for i in range(40)}})
    b = salon["direct"]["joueurs"][4]["b"]
    assert b["v"] == 1 and len(b) <= direct.CLES_MAX and not {"long", "nan", "d", "l"} & set(b), b
    await J.tr_traiter("TEST", salon["joueurs"][4], {"type": "tr_direct", "cle": 0, "b": {"v": 999}})
    assert salon["direct"]["joueurs"][4]["b"]["v"] == 1, "une autre manche ne compte pas"

    # Le score retenu par le serveur a le dernier mot.
    await J.tr_traiter("TEST", salon["joueurs"][5], {"type": "tr_score", "score": 7})
    await dire(salon, 5, b={"v": 9999})
    await asyncio.sleep(0.2)
    assert tel[0].direct()[-1]["j"]["5"]["b"] == {"v": 7, "f": True}

    # Un retour en plein mini-jeu retrouve tout le monde ; un parti ne recoit rien.
    salon["joueurs"][6]["parti"] = True
    n = len(tel[6].recus)
    await dire(salon, 0, b={"v": 500})
    await asyncio.sleep(0.2)
    assert len(tel[6].recus) == n
    salon["joueurs"][6]["parti"] = False
    await J.tr_rattraper(salon, salon["joueurs"][6])
    assert tel[6].recus[-1]["j"]["0"]["b"]["v"] == 500 and len(tel[6].recus[-1]["j"]) == 8

    # Fini : plus aucune tache ne tourne, et rien ne passe hors d un mini-jeu.
    await asyncio.sleep(0.4)
    assert salon["direct"]["tache"].done()
    etat["phase"] = "des"
    await J.tr_traiter("TEST", salon["joueurs"][0], {"type": "tr_direct", "cle": etat["minijeu"]["graine"], "b": {"v": 1}})
    assert salon["direct"]["tache"].done()
    J.tr_programmer("TEST")
    salon["tr_minuteur"] and salon["tr_minuteur"].cancel()
    print("Le direct des mini-jeux : OK.")


asyncio.run(main())
