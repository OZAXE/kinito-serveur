"""
Signalements « Ça bugue » et « Trop long » : un joueur appuie pendant un jeu, et
la liste se lit le lendemain (page signalements.html du site).

Chaque signalement est une ligne a part dans la base (« signal:<soiree>:<id> »),
ecrite aussitot : il survit donc a la mise en veille et au redemarrage du
serveur, et rien n est jamais relu puis reecrit, donc rien ne peut etre ecrase.

La liste d une soiree est ouverte a qui en a le code. Ce qu un joueur avait a
l ecran n y figure qu une fois sa partie finie : sinon, on y lirait un secret.
serveur.py passe ce dont les routes ont besoin : elles ne l importent pas.
"""
import json
import logging
import re
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from protection import Fenetre

journal = logging.getLogger("signalements")

GENRES = ("bug", "long")
TAILLE_MAX = 4096
ENVOIS_PAR_IP = 60          # par minute : toute une soiree sur le meme wifi
LECTURES_PAR_IP = 120       # soirees lues par minute et par adresse : essayer tous les codes prendrait des jours
SOIREES_LUES = 8            # soirees au plus par lecture
PAR_SOIREE = 300            # signalements gardes par soiree
PAR_LANCEMENT = 3000        # et en tout depuis le demarrage, pour ne pas remplir la base gratuite
AGE_DIRECT = 20             # secondes : au-dela, la partie a pu changer depuis l appui
AGE_MAX = 7 * 24 * 3600
IDENTIFIANT = re.compile(r"[0-9a-f]{16}")


def _texte(valeur, longueur):
    if not isinstance(valeur, str):
        return ""
    # Postgres refuse le caractere nul et les moities d emoji : l ecriture echouerait sans fin.
    valeur = valeur.replace("\0", " ").encode("utf-8", "ignore").decode()
    return " ".join(valeur.split())[:longueur]


class Signalements:
    def __init__(self, horloge=time.time):
        self.horloge = horloge
        self.sauvegarde = None
        self.recents = {}       # cle -> signalement recu depuis le demarrage

    def brancher(self, sauvegarde):
        """Au demarrage, puis quand une base muette repond enfin : (re)note tout ce qu elle n a pas."""
        self.sauvegarde = sauvegarde
        for cle in self.recents:
            self._sauver(cle)

    def _sauver(self, cle):
        if self.sauvegarde is not None:
            self.sauvegarde.marquer(cle, lambda: self.recents[cle])

    def plein(self, soiree):
        prefixe = f"signal:{soiree}:"
        return (len(self.recents) >= PAR_LANCEMENT
                or sum(1 for c in self.recents if c.startswith(prefixe)) >= PAR_SOIREE)

    def noter(self, soiree, ident, signal):
        """Le meme envoi recu deux fois (reponse perdue en route) ne compte qu une fois."""
        cle = f"signal:{soiree}:{ident}"
        if cle not in self.recents:
            self.recents[cle] = signal
            self._sauver(cle)

    async def lire(self, stock, soiree):
        """Tous les signalements d une soiree, du plus ancien au plus recent. Leve si la base ne repond pas."""
        prefixe = f"signal:{soiree}:"
        tous = dict(await stock.lister(prefixe))
        tous.update({c: v for c, v in self.recents.items() if c.startswith(prefixe)})
        return sorted(tous.values(), key=lambda s: s["quand"])


def creer_routes(signalements, ip_requete, nettoyer_prenom, normaliser_code, titre_jeu, contexte, partie_en_cours, base):
    """
    titre_jeu(jeu) : son titre, ou None s il n existe pas.
    contexte(table, jeu) : ou en est la partie (dict), {} si ce jeu ne tourne pas a cette table.
    partie_en_cours(table, partie) : vrai tant que cette partie-la n est pas finie.
    base() : (stockage, vrai s il manque peut-etre des signalements).
    """
    routes = APIRouter()
    envois, lectures = Fenetre(ENVOIS_PAR_IP), Fenetre(LECTURES_PAR_IP)

    def refus(statut, detail):
        return JSONResponse({"detail": detail}, status_code=statut)

    @routes.post("/signaler")
    async def signaler(request: Request):
        # 400 : inutile de renvoyer. Tout autre refus : le telephone garde le signalement et reessaie.
        brut = b""
        async for bout in request.stream():
            brut += bout
            if len(brut) > TAILLE_MAX:
                return refus(400, "Message trop gros.")
        try:
            corps = json.loads(brut)
        except (ValueError, RecursionError):
            corps = None
        if not isinstance(corps, dict):
            return refus(400, "Message illisible.")
        table = normaliser_code(corps["table"]) if isinstance(corps.get("table"), str) else None
        jeu, ident, age = corps.get("jeu"), corps.get("id"), corps.get("age", 0)
        if (table is None or corps.get("genre") not in GENRES or not isinstance(jeu, str) or titre_jeu(jeu) is None
                or not isinstance(ident, str) or not IDENTIFIANT.fullmatch(ident)
                or isinstance(age, bool) or not isinstance(age, (int, float)) or not 0 <= age <= AGE_MAX):
            return refus(400, "Signalement illisible.")
        if not envois.autoriser(ip_requete(request)):
            return refus(429, "Trop de signalements, réessaie dans une minute.")
        soiree = table.split("-", 1)[0]
        if signalements.plein(soiree):
            return refus(503, "Trop de signalements.")
        nom = corps.get("nom")
        erreurs = corps.get("erreurs")
        signalements.noter(soiree, ident, {
            "quand": signalements.horloge() - age,
            "genre": corps["genre"], "jeu": jeu, "table": table,
            "nom": nettoyer_prenom(_texte(nom, 100)),
            "ecran": _texte(corps.get("ecran"), 160),
            "appareil": _texte(corps.get("appareil"), 40),
            "erreurs": [_texte(e, 200) for e in erreurs[:3] if isinstance(e, str)] if isinstance(erreurs, list) else [],
            **(contexte(table, jeu) if age <= AGE_DIRECT else {}),
        })
        return {"ok": True}

    @routes.get("/signalements")
    async def liste(request: Request, soirees: str = ""):
        codes = []
        for c in soirees.split(","):
            code = normaliser_code(c)
            if code and "-" not in code and code not in codes:
                codes.append(code)
        stock, incomplet = base()
        rendu = []
        for code in codes[:SOIREES_LUES]:
            if not lectures.autoriser(ip_requete(request)):
                return refus(429, "Trop de demandes, réessaie dans une minute.")
            try:
                signaux = await signalements.lire(stock, code)
            except Exception:
                journal.exception("Lecture des signalements impossible")
                return refus(503, "La liste est indisponible pour le moment, réessaie dans une minute.")
            if signaux:
                rendu.append({"code": code, "signalements": [_montrer(s) for s in signaux]})
        return {"soirees": rendu, "incomplet": incomplet}

    def _montrer(s):
        vu = {k: v for k, v in s.items() if k != "partie"}
        vu["titre"] = titre_jeu(s["jeu"]) or s["jeu"]
        if s.get("partie") and partie_en_cours(s["table"], s["partie"]):
            vu.update(ecran="", phase=None, erreurs=[], en_cours=True)
        return vu

    return routes
