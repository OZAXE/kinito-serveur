"""
L album de la soiree : ce qu on en garde pour le lendemain, sur une page a partager.
Le podium, le plus gros buveur, la pire trahison et les meilleurs dessins.

Rien n est demande aux jeux pendant la partie : le serveur note ici chaque partie
qui se termine (`evenement`), et la Grande Soiree ses vols, ses paris et son
classement (`grande_soiree`). Rien d une partie en cours, donc aucun secret.

- L album a son propre identifiant, impossible a deviner : le lien ne donne ni le
  code de la soiree (il ouvrirait les tables), ni l identifiant d un profil (il
  ouvrirait le compte). Que des prenoms.
- Il est ecrit dans la base a chaque partie, et relu a la demande : il reste
  lisible apres un redemarrage du serveur, et bien apres la soiree.
- Sans base joignable, les faits s accumulent en memoire et `lien` ne rend rien :
  un lien partage doit marcher le lendemain.
"""
import logging
import re
import secrets
import time

from doses import gorgees_dues
from profils import CONFIG as _PROFILS
from telephone import _vide as page_blanche

journal = logging.getLogger("album")

SOIREE = _PROFILS["soiree"]     # sans partie depuis ce delai, le meme code commence un nouvel album
CUL_SEC = 10                    # en gorgees, comme dans jeux/classement.py
PARTIES_MAX = 200
VOLS_MAX = 100
DESSINS_GARDES = 12             # sur toute la soiree : un dessin pese jusqu a 10 ko
DESSINS_MONTRES = 6
DESSINS_PAR_PARTIE = 2          # Gribouillophone, plus le plus mal compris
TRAHISONS_MONTREES = 4
LARCINS_MIN = 3                 # Le Casse : en dessous, ce n est pas une trahison, c est un apero
RELUS_MAX = 20                  # vieux albums gardes en memoire apres lecture
IDENT = re.compile(r"[0-9a-f]{24}")


def cle(nom):
    return " ".join(str(nom).split()).casefold()


# =============================================================
# CE QU ON LIT DANS LA PARTIE FINIE
# =============================================================
def gorgees_de(jeu, etat):
    """Ce que chaque joueur (par index) a bu depuis le debut de la partie. Kinito : voir `evenement`."""
    if jeu == "beerbattle":
        return dict(enumerate(etat["bues"]))
    if jeu == "buckshot":           # il compte des coups, pas des gorgees
        return {i: gorgees_dues(etat["doses"], 0, g) for i, g in enumerate(etat["gorgees"])}
    if jeu == "menteur":            # une balle sans dose, c est un cul sec
        return {i: g + (0 if etat["vivants"][i] or etat["doses"]["balle"] else CUL_SEC) for i, g in enumerate(etat["gorgees"])}
    if jeu == "conquete":
        return {i: j["bu"] for i, j in enumerate(etat["j"])}
    if jeu == "telephone":
        bu = {}
        for g in etat["gorgees"]:
            if g["sens"] == "boit":
                bu[g["joueur"]] = bu.get(g["joueur"], 0) + g["n"]
        return bu
    g = etat.get("gorgees")
    return dict(enumerate(g)) if isinstance(g, list) else {}


def trahison_de(jeu, etat):
    """Le pire coup de la partie, ou None. grave : seulement pour comparer deux coups du meme jeu."""
    if jeu == "pacte" and etat.get("pire"):
        p = etat["pire"]
        return {"genre": "pacte", "de": etat["noms"][p["traitre"]], "a": etat["noms"][p["victime"]], "grave": p["pot"]}
    if jeu == "casse" and etat.get("final"):
        n = max(etat["final"]["discrets"])
        if n >= LARCINS_MIN:
            return {"genre": "casse", "de": ", ".join(etat["noms"][i] for i in etat["final"]["voleurs"]), "a": None, "grave": n}
    return None


def dessins_de(jeu, etat):
    if jeu == "faussaire" and etat.get("chef_d_oeuvre"):
        t = etat["chef_d_oeuvre"]
        return [{"genre": "faussaire", "traits": t["traits"], "legende": t["mot"], "auteur": None, "voix": 0,
                 "faussaire": etat["noms"][t["faussaire"]], "issue": t["issue"]}]
    if jeu != "telephone" or not etat.get("final"):
        return []
    albums = etat["albums"]

    def dessin(a, k, voix, mal=False):
        album, d = albums[a], albums[a][k]
        if d["type"] != "dessin" or d["auteur"] is None or page_blanche("dessin", d["contenu"]):
            return None
        suite = album[k + 1]["contenu"] if k + 1 < len(album) and album[k + 1]["type"] == "texte" else None
        return {"genre": "telephone", "traits": d["contenu"], "auteur": etat["noms"][d["auteur"]], "voix": voix, "mal_compris": mal,
                "legende": album[k - 1]["contenu"] if album[k - 1]["type"] == "texte" else None, "compris": suite}
    voix = sorted(((n, -r["album"], -int(k)) for r in etat["resultats"] for k, n in r["votes"].items()), reverse=True)
    out, vus = [], set()
    for n, a, k in voix:
        d = dessin(-a, -k, n)
        if d and len(out) < DESSINS_PAR_PARTIE:
            out.append(d)
            vus.add((-a, -k))
    for a, k in etat["final"]["mal_compris"][:1]:
        d = dessin(a, k, 0, True)
        if d and (a, k) not in vus:
            out.append(d)
        elif d:
            next(x for x in out if x["traits"] is d["traits"])["mal_compris"] = True
    return out


# =============================================================
# LES ALBUMS
# =============================================================
class Albums:
    def __init__(self, horloge=time.time):
        self.horloge = horloge
        self.sauvegarde = None
        self.stock = None
        self.disponible = False
        self.courants = {}      # code de soiree -> l album de ce soir
        self.relus = {}         # identifiant -> vieil album, relu dans la base

    # --- Sauvegarde ----------------------------------------------------
    async def charger(self, stock, sauvegarde, prevue=False):
        """
        Retrouve les albums des soirees en cours. prevue : une base est attendue.
        Rend faux si elle ne repond pas ; le serveur reessaie, et ce qui a ete note
        entre-temps rejoint alors l album d avant la coupure.
        """
        self.disponible = False
        self.stock, self.sauvegarde = stock, sauvegarde
        if prevue and not stock.durable:
            return False
        try:
            trouves = {}
            for c, v in await stock.lister("albumcourant:"):
                a = await stock.lire("album:" + v["id"])
                if a and self._en_cours(a):
                    trouves[c.split(":", 1)[1]] = a
                else:
                    await stock.supprimer(c)
        except Exception:
            journal.exception("Lecture des albums impossible")
            return False
        for soiree, a in trouves.items():
            ici = self.courants.get(soiree)
            if ici is not None and ici["id"] != a["id"]:
                a["parties"] += ici["parties"]
                a["vols"] += ici["vols"]
                a.update(maj=ici["maj"], gs=ici["gs"] or a["gs"], classement=ici["classement"] or a["classement"])
            self.courants[soiree] = a
        self.disponible = True
        for soiree in self.courants:
            self._sauver(soiree)
        return True

    def _sauver(self, soiree):
        if self.sauvegarde is None or not self.disponible:
            return
        a = self.courants[soiree]
        self.sauvegarde.marquer("album:" + a["id"], lambda: a)
        self.sauvegarde.marquer("albumcourant:" + soiree, lambda: {"id": a["id"]} if self.courants.get(soiree) is a else None)

    def _en_cours(self, a):
        return self.horloge() - a["maj"] < SOIREE

    def _ouvrir(self, soiree):
        a = self.courants.get(soiree)
        if a is None or not self._en_cours(a):
            t = self.horloge()
            a = self.courants[soiree] = {"id": secrets.token_hex(12), "debut": t, "maj": t, "parties": [], "vols": [],
                                         "classement": [], "gs": None}
        return a

    def ranger(self):
        """Passage regulier : une soiree finie quitte la memoire, son album reste dans la base."""
        for soiree, a in list(self.courants.items()):
            if self.disponible and not self._en_cours(a):
                del self.courants[soiree]
                self.sauvegarde.marquer("albumcourant:" + soiree, lambda: None)

    # --- Ce qui se passe -------------------------------------------------
    def evenement(self, table, salon, jeu, type_evt, gagnants=(), perdants=(), details=None):
        """Un jeu signale un resultat (serveur.signaler). Une partie sans fin (Kinito) se complete a chaque manche."""
        etat = (salon or {}).get("etat")
        if etat is None:
            return
        details = details or {}
        soiree, t = table.split("-", 1)[0], self.horloge()
        debut = salon.get("debut_jeu") or t
        assis = {j["index"]: j["nom"] for j in salon["joueurs"] if j["index"] < etat.get("nb_joueurs", len(salon["joueurs"]))}
        bu = {assis[i]: n for i, n in gorgees_de(jeu, etat).items() if i in assis and n}
        courant = self.courants.get(soiree)
        p = next((x for x in reversed(courant["parties"]) if x["table"] == table and x["debut"] == debut), None) if courant else None
        if p is None:
            if type_evt == "fin_jeu" and not bu:
                return              # lance puis quitte : rien a raconter
            a = self._ouvrir(soiree)
            p = {"table": table, "debut": debut, "fin": t, "jeu": jeu, "joueurs": [], "gagnants": [], "gorgees": {}, "paris": {},
                 "bots": False, "trahison": None, "dessins": []}
            a["parties"] = (a["parties"] + [p])[-PARTIES_MAX:]
        else:
            a = courant
        if type_evt != "fin_jeu":   # l ecran de fin peut rester ouvert longtemps
            p["fin"] = a["maj"] = t
        p["joueurs"] = list(dict.fromkeys(p["joueurs"] + list(assis.values())))
        p["bots"] = p["bots"] or any(j.get("bot") for j in salon["joueurs"])
        p["gagnants"] = list(gagnants) or p["gagnants"]
        if jeu == "kinito":
            if type_evt == "manche":
                doses = [(n, CUL_SEC if details.get("gorgees") is None else details["gorgees"]) for n in perdants]
                doses += [(x["nom"], etat["doses"]["pari"]) for x in details.get("paris") or [] if not x["gagne"]]
                for nom, n in doses:
                    p["gorgees"][nom] = p["gorgees"].get(nom, 0) + n
        else:
            p["gorgees"] = {**p["gorgees"], **bu}
        p["trahison"] = trahison_de(jeu, etat) or p["trahison"]
        p["dessins"] = dessins_de(jeu, etat) or p["dessins"]
        self._alleger(a)
        self._sauver(soiree)

    @staticmethod
    def _alleger(a):
        tous = sorted((d for p in a["parties"] for d in p["dessins"]), key=lambda d: -d["voix"])
        trop = {id(d) for d in tous[DESSINS_GARDES:]}
        for p in a["parties"] if trop else ():
            p["dessins"] = [d for d in p["dessins"] if id(d) not in trop]

    def grande_soiree(self, soiree, etat, evenements):
        """La Grande Soiree a bouge : ses vols, les gorgees de ses paris, et son classement a la fin."""
        vols = [e["msg"] for e in evenements if e.get("msg", {}).get("genre") in ("vol_etoile", "vol_pieces")]
        suite = {"cree": etat["cree"], "joues": etat["joues"], "fini": etat["final"] is not None}
        a = self.courants.get(soiree)
        gs = a["gs"] if a and self._en_cours(a) else None
        if not vols and (not etat["joues"] or gs and all(gs[k] == v for k, v in suite.items())):
            return
        a = self._ouvrir(soiree)
        bots = any(p["bot"] for p in etat["j"].values())
        t = self.horloge()
        a["vols"] = (a["vols"] + [{"genre": m["genre"], "de": m["de"], "a": m["a"], "grave": m["montant"], "quand": t, "bots": bots}
                                  for m in vols])[-VOLS_MAX:]
        podium = etat["podium"]
        if podium and (gs is None or (gs["cree"], gs["joues"]) != (suite["cree"], suite["joues"])):
            p = next((x for x in reversed(a["parties"]) if x["table"] == etat["table"] and x["jeu"] == podium["jeu"]), None)
            if p is not None:
                p["paris"] = {x["nom"]: x["gorgees"] for x in podium["lignes"] if x["gorgees"]}
                if not p["gagnants"] and not podium["nul"]:
                    p["gagnants"] = [x["nom"] for x in podium["lignes"] if x["place"] == 1]
        a["gs"] = {**suite, "bots": bots, "classement": etat["final"]["classement"] if etat["final"] else []}
        a["maj"] = t
        self._sauver(soiree)

    def classer(self, soiree, lignes):
        """Le classement aux points de la soiree (profils.classement_soiree), tant qu elle dure."""
        a = self.courants.get(soiree)
        neuf = [{"nom": x["nom"], "points": x["points"], "place": x["rang"]} for x in lignes]
        if a is not None and neuf and neuf != a["classement"] and self._en_cours(a):
            a["classement"] = neuf
            self._sauver(soiree)

    # --- Ce qu on montre ---------------------------------------------------
    def lien(self, soiree):
        """L identifiant de l album de ce soir, des qu il y a quelque chose dedans."""
        a = self.courants.get(soiree)
        return a["id"] if a and self.disponible and a["parties"] and self._en_cours(a) else None

    async def lire(self, ident):
        """L album, ou None s il n existe pas. Leve si la base ne repond pas."""
        if not IDENT.fullmatch(ident):
            return None
        a = next((x for x in self.courants.values() if x["id"] == ident), None) or self.relus.get(ident)
        if a is None:
            if not self.disponible:
                raise ConnectionError("base pas encore relue")
            a = await self.stock.lire("album:" + ident)
            if a is not None:
                self.relus[ident] = a
                while len(self.relus) > RELUS_MAX:
                    del self.relus[next(iter(self.relus))]
        return a


def _classer(valeurs, champ):
    """{prenom: n} -> [{"nom", champ, "place"}], du plus grand au plus petit, ex aequo compris."""
    ordre = sorted(valeurs.items(), key=lambda x: (-x[1], cle(x[0])))
    return [{"nom": nom, champ: n, "place": 1 + sum(1 for _, m in ordre if m > n)} for nom, n in ordre]


def vue(a, titre):
    """
    La page de l album. titre(jeu) : le nom d un jeu. Les parties avec des bots
    (mode test) ne comptent que s il n y a rien d autre.
    """
    vraies = [p for p in a["parties"] if not p["bots"]]
    essai = not vraies
    parties = vraies or a["parties"]
    noms = {}                       # « lea » et « Léa  » : la meme personne, sous sa premiere ecriture

    def nom_de(n):
        return noms.setdefault(cle(n), n)
    bu, victoires = {}, {}
    for p in parties:
        for n in p["joueurs"]:
            nom_de(n)
        for source in (p["gorgees"], p["paris"]):
            for n, g in source.items():
                bu[nom_de(n)] = bu.get(nom_de(n), 0) + g
        for n in p["gagnants"]:
            victoires[nom_de(n)] = victoires.get(nom_de(n), 0) + 1

    gs = a["gs"] if a["gs"] and (essai or not a["gs"]["bots"]) else None
    if gs and gs["classement"]:
        podium = {"source": "grande_soiree", "lignes": [
            {"nom": x["nom"], "place": x["place"], "etoiles": x["etoiles"], "pieces": x["pieces"]} for x in gs["classement"]]}
    elif a["classement"]:
        podium = {"source": "points", "lignes": a["classement"]}
    else:
        podium = {"source": "victoires", "lignes": _classer(victoires, "victoires")}

    # Une etoile volee change la soiree, une trahison au Pacte est faite les yeux dans les yeux,
    # au Casse on vole toute la bande ; quelques pieces, c est de bonne guerre.
    ordre = {"vol_etoile": 0, "pacte": 1, "casse": 2, "vol_pieces": 3}
    coups = [{**v, "jeu": None} for v in a["vols"] if essai or not v["bots"]]
    coups += [{**p["trahison"], "jeu": p["jeu"], "quand": p["fin"]} for p in parties if p["trahison"]]
    coups.sort(key=lambda c: (ordre[c["genre"]], -c["grave"], -c["quand"]))
    dessins = sorted((d for p in parties for d in p["dessins"]), key=lambda d: -d["voix"])
    return {
        "debut": round(min(p["debut"] for p in parties)), "fin": round(max(p["fin"] for p in parties)), "essai": essai,
        "joueurs": list(noms.values()),
        "podium": podium,
        "buveurs": _classer(bu, "gorgees"),
        "trahisons": [{k: c[k] for k in ("genre", "de", "a", "grave")} for c in coups[:TRAHISONS_MONTREES]],
        "dessins": dessins[:DESSINS_MONTRES],
        "parties": [{"titre": titre(p["jeu"]), "jeu": p["jeu"], "debut": round(p["debut"]), "gagnants": p["gagnants"]} for p in parties],
    }
