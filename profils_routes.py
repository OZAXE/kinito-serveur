"""
Routes HTTP des profils (moteur : profils.py). Le telephone s identifie par
l en-tete « X-Profil: Enzo26:jeton », jamais dans l adresse (elle finit dans les
journaux). serveur.py passe ce dont elles ont besoin : elles ne l importent pas.
"""
import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from profils import Refus
from protection import Fenetre

TAILLE_MAX = 2048
CREATIONS = Fenetre(20)     # comptes crees par adresse et par minute (toute une soiree sur le meme wifi)
ESSAIS = Fenetre(30)        # identifiants inconnus essayes par adresse et par minute


async def _corps(request):
    brut = b""
    async for bout in request.stream():
        brut += bout
        if len(brut) > TAILLE_MAX:
            raise Refus("taille", "Message trop gros.", 413)
    try:
        corps = json.loads(brut or b"{}")
    except (ValueError, RecursionError):
        corps = None
    if not isinstance(corps, dict):
        raise Refus("forme", "Message illisible.", 400)
    return corps


def creer_routes(profils, ip_requete, nettoyer_prenom, soiree_valide, ou):
    """soiree_valide(code) : le code s il designe une soiree ouverte, sinon None. ou : voir Profils.vue."""
    routes = APIRouter()

    def refuser(r):
        return JSONResponse({"raison": r.raison, "detail": r.texte, **r.plus}, status_code=r.statut)

    def ouvrir(request):
        """Le compte de ce telephone, d apres son en-tete. Rend (cle, jeton)."""
        ip = ip_requete(request)
        identifiant, _, jeton = request.headers.get("x-profil", "").partition(":")
        # Un farceur qui essaie des identifiants ne bloque pas les autres telephones du meme wifi.
        if ESSAIS.plein(ip) and not profils.reconnu(identifiant, jeton):
            raise Refus("trop", "Trop d'essais, réessaie dans une minute.", 429)
        try:
            return profils.entrer(identifiant, jeton)
        except Refus as r:
            if r.raison == "inconnu":
                ESSAIS.autoriser(ip)
            raise

    def prenom(corps):
        nom = corps.get("nom")
        return nettoyer_prenom(nom) if isinstance(nom, str) else ""

    def rendre(cle, jeton):
        return {"jeton": jeton, "profil": profils.vue(cle, ou)}

    @routes.post("/profil/creer")
    async def creer(request: Request):
        try:
            corps = await _corps(request)
            if not CREATIONS.autoriser(ip_requete(request)):
                raise Refus("trop", "Trop de profils créés, réessaie dans une minute.", 429)
            return rendre(*profils.creer(corps.get("identifiant"), prenom(corps)))
        except Refus as r:
            return refuser(r)

    @routes.get("/profil")
    async def lire(request: Request):
        """Ouvre le compte (ou le garde ouvert) et rend tout le profil."""
        try:
            return rendre(*ouvrir(request))
        except Refus as r:
            return refuser(r)

    @routes.post("/profil/signe")
    async def signe(request: Request):
        """Toutes les 30 s : je suis la, sous ce prenom, dans cette soiree."""
        try:
            corps = await _corps(request)
            cle, jeton = ouvrir(request)
            pris = profils.signe(cle, prenom(corps), soiree_valide(corps.get("soiree")))
            return {"jeton": jeton, "nom_pris": pris, "demandes": len(profils.comptes[cle]["demandes"])}
        except Refus as r:
            return refuser(r)

    @routes.post("/profil/quitter")
    async def quitter(request: Request):
        try:
            cle, jeton = ouvrir(request)
            profils.quitter(cle, jeton)
            return {"ok": True}
        except Refus as r:
            return refuser(r)

    @routes.post("/profil/amis")
    async def amis(request: Request):
        """action : demander, accepter, refuser ou retirer ; pub : le joueur."""
        try:
            corps = await _corps(request)
            cle, jeton = ouvrir(request)
            action, pub = corps.get("action"), corps.get("pub")
            if pub is not None and not isinstance(pub, str):
                raise Refus("forme", "Message illisible.", 400)
            if action == "demander":
                profils.demander_ami(cle, pub)
            elif action in ("accepter", "refuser"):
                profils.repondre_ami(cle, pub, action == "accepter")
            elif action == "retirer":
                profils.retirer_ami(cle, pub)
            else:
                raise Refus("forme", "Action inconnue.", 400)
            return rendre(cle, jeton)
        except Refus as r:
            return refuser(r)

    @routes.get("/classement")
    async def classement(request: Request, soiree: str = "", saison: str = ""):
        """
        Le classement de la soiree est ouvert a ceux qui en ont le code ; le general, aux profils.
        saison : une des `saisons` rendues, celle en cours par defaut.
        """
        try:
            cle = ouvrir(request)[0] if request.headers.get("x-profil") else None
            code = soiree_valide(soiree)
            return {"soiree": profils.classement_soiree(code, cle) if code else [],
                    "general": profils.classement_general(cle, saison or None) if cle else None,
                    "saison": saison or profils.saison(), "saisons": profils.saisons()}
        except Refus as r:
            return refuser(r)

    return routes
