"""
Un telephone qui part et revient sans arret (reseau faible, joueur qui passe
d une appli a l autre) pendant que la table l attend : chaque retour lui rendait
du temps, l echeance reculait toujours et la partie se figeait pour tous.
On verifie, moteur par moteur, que la table finit par avancer sans lui.
Usage : python tests/va_et_vient_essai.py
"""
import copy
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import baratin as ba
import justepinte as jp
import loupgarou as lg
import mime as mm
import petitbac as pb
import quidenous as qn
import undercover as uc

NOMS = ["Ana", "Bob", "Cyd", "Dan", "Eve", "Fox"]
TOUS = range(len(NOMS))


def va_et_vient(quoi, etat, parti, revenu, expirer, moment, i, maximum):
    """Le joueur i se coupe 1 s toutes les 5, 8, 12 ou 18 s : le moment doit changer avant `maximum` secondes."""
    for periode in (5, 8, 12, 18):
        e, t, absent = copy.deepcopy(etat), 0, False
        depart = moment(e)
        while moment(e) == depart:
            t += 1
            assert t <= maximum, f"{quoi} : fige par un va-et-vient toutes les {periode} s"
            if t >= e["echeance"]:
                expirer(e, t)
            elif absent:
                revenu(e, i, t)
                absent = False
            elif t % periode == 0:
                parti(e, i, t)
                absent = True


def essai_mime():
    e = mm.mm_initialiser(NOMS, 0)
    mm.mm_action(e, 0, {"type": "mm_lancer"}, 0)
    va_et_vient("Mime", e, mm.mm_joueur_parti, mm.mm_joueur_revenu, mm.mm_expirer,
                lambda e: (e["phase"], e["joueur"]), e["joueur"], 120)


def essai_votes_secrets():
    e = qn.qn_initialiser(NOMS, 0)
    va_et_vient("Qui de nous", e, qn.qn_joueur_parti, qn.qn_joueur_revenu, qn.qn_expirer, lambda e: e["phase"], 0, 60)
    e = jp.jp_initialiser(NOMS, 0)
    va_et_vient("Juste Pinte", e, jp.jp_joueur_parti, jp.jp_joueur_revenu, jp.jp_expirer, lambda e: e["phase"], 0, 60)
    e = pb.pb_initialiser(NOMS, 0)
    pb.pb_expirer(e, e["echeance"])
    va_et_vient("Petit Bac", e, pb.pb_joueur_parti, pb.pb_joueur_revenu, pb.pb_expirer, lambda e: e["phase"], 0, 100)


def essai_baratin():
    va = (ba.ba_joueur_parti, ba.ba_joueur_revenu, ba.ba_expirer)
    e = ba.ba_initialiser(NOMS, 0)
    va_et_vient("Le Baratin, ecriture", e, *va, lambda e: e["phase"], 0, 110)
    ba.ba_expirer(e, 1000)
    e["echeance"] = 45
    va_et_vient("Le Baratin, vote", e, *va, lambda e: e["phase"], 0, 80)


def essai_undercover():
    va = (uc.uc_joueur_parti, uc.uc_joueur_revenu, uc.uc_expirer)
    e = uc.uc_initialiser(NOMS, 0)
    va_et_vient("Undercover, lecture", e, *va, lambda e: e["phase"], 0, 60)
    for i in TOUS:
        uc.uc_action(e, i, {"type": "uc_pret"}, 0)
    va_et_vient("Undercover, parole", e, *va, lambda e: (e["phase"], e["parole"]), e["ordre"][0], 120)
    for i in list(e["ordre"]):
        uc.uc_action(e, i, {"type": "uc_fini"}, 0)
    assert e["phase"] == "vote"
    va_et_vient("Undercover, vote", e, *va, lambda e: e["phase"], 0, uc.UC_DELAI_VOTE + 60)


def essai_loupgarou():
    va = (lg.lg_joueur_parti, lg.lg_joueur_revenu, lg.lg_expirer)
    e = lg.lg_initialiser(NOMS, 0)
    va_et_vient("Loup-Garou, roles", e, *va, lambda e: e["phase"], 0, 90)
    for i in TOUS:
        lg.lg_action(e, i, {"type": "lg_pret"}, 0)
    assert e["phase"] == "nuit"
    va_et_vient("Loup-Garou, nuit", e, *va, lambda e: e["phase"], 0, 120)
    while e["phase"] != "debat":
        e["echeance"] = 0
        lg.lg_expirer(e, 0)
    vivant = next(i for i in TOUS if e["vivants"][i])
    va_et_vient("Loup-Garou, debat", e, *va, lambda e: e["phase"], vivant, lg._D["debat"] + 60)


def reglages_absurdes():
    """Un message de depart tordu lance quand meme une partie."""
    for v in ([], {}, [1], float("inf"), "x" * 500, -1, True, None):
        assert uc.uc_initialiser(NOMS, 0, v, v, v)["phase"] == "lecture"
        assert mm.mm_initialiser(NOMS, 0, mots=v)["phase"] == "equipes"
        assert qn.qn_initialiser(NOMS, 0, manches=v, paquet=v)["phase"] == "vote"
        assert jp.jp_initialiser(NOMS, 0, manches=v)["phase"] == "question"
        assert lg.lg_initialiser(NOMS, 0, loups=v, speciaux=v, capitaine=v, nuit_calme=v)["phase"] == "role"


if __name__ == "__main__":
    random.seed(1)
    essai_mime()
    essai_votes_secrets()
    essai_baratin()
    essai_undercover()
    essai_loupgarou()
    reglages_absurdes()
    print("Va-et-vient : aucun jeu ne se fige. OK")
