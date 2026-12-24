"""
Fin d un vote oral, commune au Loup-Garou et a Undercover.

On debat a voix haute pendant que chacun vote. Avant, le dernier vote fermait
le scrutin a l instant : impossible de changer d avis, et un joueur dont le
telephone s etait mis en veille etait oublie. Desormais :
  - tous ont vote : un compte a rebours de DELAI_CLOTURE secondes, pendant
    lequel on peut encore changer son vote ;
  - il ne manque qu un joueur absent (telephone en veille, coupure) : la table
    lui laisse DELAI_ABSENT secondes pour revenir. S il a deja manque son tour
    sans revenir, on ne l attend plus ;
  - « +1 min » (PROLONGATIONS fois par scrutin) rallonge le debat.

Moteur PUR, comme les jeux : l etat est un dict JSON, le temps un parametre.
etat["scrutin"] suit le vote en cours, etat["oublies"] les absents qu on
n attend plus (jusqu a leur retour).
"""
DELAI_CLOTURE = 5
DELAI_ABSENT = 20
PROLONGATION = 60
PROLONGATIONS = 2
RALLONGES = 2           # retours d un meme telephone qui rendent du temps, par attente


def rallonge(etat, index, attente, fois=RALLONGES):
    """
    Un absent revient : lui rend-on du temps ? Oui, mais pas sans fin. Un
    telephone qui part et revient toutes les 10 secondes (reseau faible, joueur
    qui passe d une appli a l autre) repoussait l echeance a chaque retour, et
    toute la table attendait pour toujours. attente : ce qu on attend
    (phase, manche...) ; une nouvelle attente remet le compte a zero.
    """
    r = etat.get("rallonges")
    if r is None or r["attente"] != attente:
        r = etat["rallonges"] = {"attente": attente, "fois": {}}
    r["fois"][str(index)] = r["fois"].get(str(index), 0) + 1
    return r["fois"][str(index)] <= fois


def ouvrir(etat, maintenant, duree):
    etat["scrutin"] = {"limite": maintenant + duree, "absent_depuis": None, "cloture": None,
                       "pause": False, "prolongations": PROLONGATIONS, "retours": {}}
    etat["echeance"] = maintenant + duree


def armer(etat, maintenant, presents, absents, vote=False):
    """
    presents, absents : ceux qui n ont pas encore vote. vote : un vote vient
    d arriver (il met fin a la minute demandee pendant le compte a rebours).
    """
    s = etat["scrutin"]
    if vote:
        s["pause"] = False
    if presents:
        s["absent_depuis"] = s["cloture"] = None
        s["pause"] = False
        etat["echeance"] = s["limite"]
        return
    if s["pause"]:
        return
    if [j for j in absents if j not in etat["oublies"]]:
        if s["absent_depuis"] is None:
            s["absent_depuis"] = maintenant
        s["cloture"] = "absent"
        fin = max(s["absent_depuis"] + DELAI_ABSENT, maintenant + DELAI_CLOTURE)
    else:
        s["cloture"] = "vote"
        fin = maintenant + DELAI_CLOTURE
    etat["echeance"] = min(s["limite"], fin)


def prolonger(etat, maintenant):
    """Une minute de plus. Faux s il n en reste pas."""
    s = etat["scrutin"]
    if s["prolongations"] <= 0:
        return False
    s["prolongations"] -= 1
    if s["cloture"]:
        s["cloture"] = s["absent_depuis"] = None
        s["pause"] = True
        etat["echeance"] = maintenant + PROLONGATION
        s["limite"] = max(s["limite"], etat["echeance"])
    else:
        s["limite"] += PROLONGATION
        etat["echeance"] = max(etat["echeance"] + PROLONGATION, maintenant)
    return True


def revenir(etat, index, maintenant):
    """Un absent revient sans avoir vote : il a le temps de le faire (RALLONGES fois par vote)."""
    s = etat["scrutin"]
    s["retours"][str(index)] = s["retours"].get(str(index), 0) + 1
    if s["retours"][str(index)] > RALLONGES:
        return
    s["limite"] = max(s["limite"], maintenant + DELAI_ABSENT)


def oublier(etat, absents):
    """Ces absents ont manque leur tour : on ne les attendra plus, sauf retour."""
    etat["oublies"] = sorted(set(etat["oublies"]) | set(absents))


def public(etat):
    s = etat["scrutin"]
    return {"cloture": s["cloture"], "pause": s["pause"], "prolongations": s["prolongations"]}
