"""
Serveur multijoueur pour le Kinito, BeerBattle, Buckshot, Picopoly, Menteur, le Casino
et Undercover.
Technologie : FastAPI + WebSockets pour la communication temps reel.

Architecture :
- Un joueur cree un salon (code a 4 lettres)
- Les autres rejoignent avec ce code
- Chaque action est envoyee au serveur via WebSocket
- Le serveur met a jour l etat et le renvoie a tous les joueurs
"""
import asyncio
import json
import logging
import os
import random
import re
import secrets
import string
import time
import unicodedata
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
# Le moteur de Picolopoly vit dans son propre fichier : c est un Monopoly
# complet, et il est pur (ni reseau ni asyncio), donc testable hors ligne.
from picolopoly import (
    PP_CASES, PP_JOUEURS_MIN, PP_JOUEURS_MAX, pp_ajouter_joueur, pp_etat_public, pp_rearmer,
)
# Menteur (bluff aux cartes + roulette) : meme principe, moteur pur a part.
from menteur import (
    MT_JOUEURS_MIN, MT_JOUEURS_MAX, mt_etat_public, mt_main, mt_joueur_parti,
    mt_joueur_revenu,
)
# Undercover (deduction sociale, indices a l oral) : meme principe.
from undercover import (
    UC_JOUEURS_MIN, UC_JOUEURS_MAX, uc_etat_public, uc_mot, uc_joueur_parti,
    uc_joueur_revenu,
)
# Gribouillophone (on ecrit, on dessine, on devine) : meme principe.
from telephone import TD_JOUEURS_MIN, TD_JOUEURS_MAX, td_etat_public, td_tache, td_galerie
# Royaumes (conquete de regions, race + pouvoir) : meme principe.
from conquete import (
    SW_JOUEURS_MIN, SW_JOUEURS_MAX, sw_etat_public, sw_catalogue, sw_joueur_parti,
    sw_joueur_revenu,
)
# Le Juste Pinte (estimation, une question chiffree par manche) : meme principe.
from justepinte import (
    JP_JOUEURS_MIN, JP_JOUEURS_MAX, jp_etat_public, jp_reponse, jp_joueur_parti,
    jp_joueur_revenu, jp_ajouter_joueur,
)
# Qui de nous ? (vote social) : meme principe.
from quidenous import (
    QN_JOUEURS_MIN, QN_JOUEURS_MAX, qn_etat_public, qn_vote, qn_joueur_parti,
    qn_joueur_revenu, qn_ajouter_joueur,
)
# La Tournee (party game plateau + mini-jeux) : meme principe.
from tournee import (
    TR_JOUEURS_MIN, TR_JOUEURS_MAX, tr_etat_public, tr_score, tr_joueur_parti,
    tr_joueur_revenu,
)
# Loup-Garou (roles caches, nuit et jour) : meme principe.
from loupgarou import (
    LG_JOUEURS_MIN, LG_JOUEURS_MAX, lg_etat_public, lg_vue, lg_joueur_parti,
    lg_joueur_revenu,
)
from mime import (
    MM_JOUEURS_MAX, MM_JOUEURS_MIN, mm_ajouter_joueur, mm_etat_public, mm_joueur_parti,
    mm_joueur_revenu, mm_mot,
)
from pichenette import (
    PF_JOUEURS_MIN, PF_JOUEURS_MAX, pf_etat_public, pf_vue, pf_catalogue, pf_joueur_parti,
    pf_joueur_revenu,
)
# Casino (roulette, blackjack, poker) : meme principe, moteur pur a part.
from casino import (
    CS_JOUEURS_MIN, CS_JOUEURS_MAX, cs_ajouter_joueur, cs_etat_public, cs_main_poker,
    cs_joueur_parti, cs_joueur_revenu,
)

# La partie en ligne de chaque jeu (actions, minuteurs, messages) : un fichier par
# jeu dans jeux/. jeux/table.py : les salons et les envois, communs a tous.
from jeux.table import (
    DELAI_ENVOI, asseoir_spectateurs, brancher_signal, diffuser, envoyer, envoyer_indices, meme_prenom,
    personne_a_table, salons, verrou,
)
from jeux.kinito import (
    KN_JOUEURS_MAX,
    SCORES_ANNONCABLES, construire_etat_public, demarrer_kinito,
    kinito_abandonner, kinito_annoncer, kinito_joueur_parti, kinito_lancer,
    kinito_nouvelle_manche, kinito_parier, kinito_reacteur, kinito_reaction, kinito_reprendre,
)
from jeux.beerbattle import (
    BB_JOUEURS_MAX, bb_as_deplacer_frapper, bb_asseoir, bb_attaquer, bb_dame, bb_demarrer,
    bb_deplacer, bb_etat_public, bb_joueur_parti, bb_ne_rien_faire, bb_parier, bb_placer, bb_poser_arme,
    bb_programmer_seul, bb_ramasser, bb_revenu,
)
from jeux.buckshot import (
    BT_JOUEURS_MAX, bt_asseoir, bt_composer, bt_demarrer, bt_etat_public, bt_jouer_objet, bt_joueur_parti,
    bt_revenu, bt_tirer,
)
from jeux.picolopoly import (
    pp_demarrer, pp_joueur_parti, pp_programmer, pp_publier, pp_traiter,
)
from jeux.inactif import suivre_inactif
from doses import NIVEAUX, doses_du_niveau
from vote import Votes, noter_joue
from jeux.menteur import mt_demarrer, mt_programmer, mt_publier, mt_traiter
from jeux.undercover import uc_asseoir, uc_demarrer, uc_programmer, uc_publier, uc_traiter
from jeux.justepinte import jp_demarrer, jp_programmer, jp_publier, jp_traiter
from jeux.quidenous import qn_demarrer, qn_ecrire_cartes, qn_programmer, qn_publier, qn_traiter
from jeux.tournee import tr_asseoir, tr_demarrer, tr_programmer, tr_publier, tr_rattraper, tr_traiter
from jeux.loupgarou import lg_asseoir, lg_demarrer, lg_programmer, lg_publier, lg_traiter
from jeux.mime import mm_demarrer, mm_programmer, mm_publier, mm_traiter
from jeux.eclair import (
    EC_JOUEURS_MAX, EC_JOUEURS_MIN, ec_asseoir, ec_demarrer, ec_etat_public, ec_instantane, ec_parti, ec_programmer,
    ec_revenu, ec_traiter,
)
from jeux.bourse import (
    BR_JOUEURS_MAX, BR_JOUEURS_MIN, br_arrivee, br_demarrer, br_etat_public, br_instantane, br_parti, br_programmer,
    br_revenu, br_traiter,
)
from jeux.blackout import (
    BL_JOUEURS_MAX, BL_JOUEURS_MIN, bl_arrivee, bl_demarrer, bl_etat_public, bl_instantane, bl_parti, bl_programmer,
    bl_revenu, bl_traiter,
)
from jeux.patrons import (
    LP_JOUEURS_MAX, LP_JOUEURS_MIN, lp_arrivee, lp_demarrer, lp_etat_public, lp_instantane, lp_parti, lp_programmer,
    lp_revenu, lp_traiter,
)
from jeux.pichenette import pf_asseoir, pf_demarrer, pf_programmer, pf_publier, pf_traiter
from jeux.telephone import _td_parti, _td_revenu, td_asseoir, td_demarrer, td_programmer, td_publier, td_traiter
from jeux.conquete import sw_asseoir, sw_demarrer, sw_programmer, sw_publier, sw_traiter
from jeux.casino import cs_demarrer, cs_programmer, cs_publier, cs_traiter
from jeux.baratin import (
    BA_JOUEURS_MAX, BA_JOUEURS_MIN, ba_asseoir, ba_demarrer, ba_etat_public, ba_instantane, ba_parti, ba_programmer,
    ba_revenu, ba_traiter,
)
from jeux.bombe import (
    BO_JOUEURS_MAX, BO_JOUEURS_MIN, bo_arrivee, bo_demarrer, bo_etat_public, bo_instantane, bo_parti, bo_programmer,
    bo_revenu, bo_traiter,
)
from jeux import encheres
from jeux import poste
from jeux import casse, comptoirs
from jeux import faussaire
from jeux import curseur
from jeux import coupdefeu
from petitbac import PB_JOUEURS_MAX, PB_JOUEURS_MIN, pb_etat_public
from jeux.petitbac import (
    pb_arrivee, pb_demarrer, pb_instantane, pb_parti, pb_programmer, pb_revenu, pb_traiter,
)
from jeux.pacte import (
    PA_JOUEURS_MAX, PA_JOUEURS_MIN, pa_arrivee, pa_demarrer, pa_etat_public, pa_instantane, pa_parti, pa_programmer,
    pa_revenu, pa_traiter,
)

# Stockage durable (base Neon si DATABASE_URL est defini) et couches
# paralleles d une soiree (l Enquete).
import bots
from profils import Profils
from profils_routes import creer_routes
from album import Albums, vue as vue_album
from signalements import Signalements, creer_routes as routes_signalements
from stockage import creer_stockage, Sauvegarde
from couches import Contexte, TYPES_COUCHES
from protection import Debit, Fenetre, Connexions, ip_client
import enquete_couche  # noqa: F401  (enregistre la couche « enq » : l Enquete)
from grande_soiree_couche import Regie, soiree_qui_tient
import bingo_couche  # noqa: F401  (enregistre la couche « bng » : le Bingo de soiree)
import recipients_couche  # noqa: F401  (enregistre la couche « rcp » : le tirage des recipients)

# =============================================================
# CREATION DE L APPLICATION FASTAPI
# =============================================================


@asynccontextmanager
async def cycle_de_vie(_app):
    await demarrage()
    demarrer_veilleur()     # nettoie aussi les salons crees mais jamais rejoints
    yield
    await arret()


app = FastAPI(lifespan=cycle_de_vie)

# =============================================================
# LIMITES PAR ADRESSE IP
# Une soiree, c est souvent 10 a 20 telephones sur le meme wifi (donc la meme
# adresse) : chacun a une connexion de table, parfois une connexion soiree,
# se reconnecte apres une coupure et l accueil interroge le serveur toutes
# les 8 s. Les limites laissent cette marge, mais bloquent un script qui
# ouvre des milliers de connexions ou essaie les codes un par un.
# =============================================================
CONNEXIONS_PAR_IP = 120         # WebSockets ouvertes en meme temps (20 telephones, jeu + Enquete + Bingo + tirage)
OUVERTURES_PAR_IP = 300         # nouvelles WebSockets par minute
REQUETES_PAR_IP = 600           # requetes HTTP par minute
CREATIONS_PAR_IP = 30           # soirees / tables creees ou rouvertes par minute
RATES_PAR_IP = 30               # codes inexistants essayes par minute

connexions_ip = Connexions(CONNEXIONS_PAR_IP)
ouvertures_ip = Fenetre(OUVERTURES_PAR_IP)
requetes_ip = Fenetre(REQUETES_PAR_IP)
creations_ip = Fenetre(CREATIONS_PAR_IP)
rates_ip = Fenetre(RATES_PAR_IP)
rates_codes = Fenetre(1)        # (adresse, code) : le meme code inexistant ne compte qu une fois par minute


def _ip_requete(request):
    return ip_client(request.headers, request.client) if request is not None else None


@app.middleware("http")
async def limiter_requetes(request: Request, call_next):
    if not requetes_ip.autoriser(_ip_requete(request)):
        return JSONResponse({"detail": "Trop de requêtes, réessaie dans une minute."}, status_code=429)
    return await call_next(request)


def deviner_bloque(ip, code):
    """
    Anti-devinette : chaque essai d un code de soiree inexistant compte. Au-dela
    de RATES_PAR_IP par minute, cette adresse ne recoit plus que « n existe pas »
    (y compris pour un code qui existe) : parcourir les 456 976 codes a 4 lettres
    prendrait des semaines au lieu de quelques heures.
    Redemander le MEME code ne devine rien et ne compte qu une fois : apres un
    redemarrage du serveur, vingt telephones sur le meme wifi relisaient leur
    soiree oubliee, et toute la maison etait bloquee pendant une minute.
    """
    if rates_ip.plein(ip):
        return True
    soiree = soiree_de(code)
    if ip is not None and not soiree_existe(soiree) and rates_codes.autoriser((ip, soiree)):
        rates_ip.autoriser(ip)
    return False


def admettre_connexion(ws, code):
    """Controle a l ouverture d une WebSocket. Rend (admise, ip)."""
    ip = ip_client(ws.headers, ws.client)
    if not origine_autorisee(ws.headers.get("origin")):
        journal.warning("WebSocket refusee : origine %r", ws.headers.get("origin"))
        return False, ip
    if not ouvertures_ip.autoriser(ip) or deviner_bloque(ip, code):
        return False, ip
    if not connexions_ip.entrer(ip):
        return False, ip
    return True, ip

# =============================================================
# ORIGINES AUTORISEES
# Seules les pages du site (GitHub Pages) et un poste de dev (localhost,
# fichier ouvert en local : origine "null") peuvent appeler le serveur depuis
# un navigateur. Sans ca, n importe quel site pouvait faire ouvrir des
# connexions a ses visiteurs. Un client hors navigateur n envoie pas d Origin
# (ou en invente une) : ce controle ne remplace pas les limites ci-dessus.
# Autre domaine : variable d environnement ORIGINES_AUTORISEES (separees par
# des virgules) sur Render.
# =============================================================
ORIGINES_AUTORISEES = [o.strip().rstrip("/") for o in os.environ.get(
    "ORIGINES_AUTORISEES", "https://ozaxe.github.io,null").split(",") if o.strip()]
ORIGINES_LOCALES = r"https?://(localhost|127\.0\.0\.1)(:\d+)?"


def origine_autorisee(origine):
    """Une connexion sans en-tete Origin (client hors navigateur) est acceptee."""
    if origine is None:
        return True
    origine = origine.rstrip("/")
    return origine in ORIGINES_AUTORISEES or re.fullmatch(ORIGINES_LOCALES, origine) is not None


app.add_middleware(
    CORSMiddleware,
    allow_origins=ORIGINES_AUTORISEES,
    allow_origin_regex=ORIGINES_LOCALES,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


journal = logging.getLogger("serveur")

# =============================================================
# PRESENCE DES JOUEURS
# Un telephone verrouille ne ferme pas toujours sa connexion : elle reste
# "ouverte" sans que plus rien ne passe. Le serveur croyait le joueur la, et
# si c etait son tour la partie restait figee. Les clients envoient donc un
# battement de coeur ({"type": "ping"}) toutes les quelques secondes ; un
# client qui en a deja envoye et qui se tait plus de DELAI_SILENCE secondes
# est traite comme parti (sa place est gardee, il la reprend en revenant).
# Les anciens clients, qui n envoient pas de battement, ne sont pas concernes.
# =============================================================
DELAI_SILENCE = 25
# Un salon dont tout le monde est parti est garde un moment : un groupe dont
# tous les telephones se verrouillent en meme temps retrouve sa partie.
DELAI_SALON_VIDE = 900
# Un salon cree (/creer-salon, /rouvrir, /nouvelle-table) ou personne ne s est
# jamais assis n avait aucune liberation programmee : il restait en memoire
# jusqu au redemarrage. Le veilleur le retire apres ce delai, sauf si la
# soiree est encore ouverte quelque part (accueil, Enquete).
DELAI_SALON_ABANDONNE = 900
NETTOYAGE_TOUTES_LES = 60       # secondes entre deux passages du nettoyage
# Plafond global : le serveur gratuit de Render a peu de memoire. Au-dela,
# plus aucun salon n est cree (les tables existantes continuent).
SALONS_MAX = 2000
# Taille maximale d un message recu (en caracteres). Les clients n envoient
# que de petites actions (quelques centaines d octets au plus) : au-dela,
# c est un client fou ou malveillant, sa connexion est fermee (code 1009).
# Uvicorn coupe deja au niveau du protocole avec --ws-max-size (render.yaml).
TAILLE_MAX_MESSAGE = 16 * 1024
# Debit maximal par connexion : au-dela, les messages sont ignores ; une
# inondation continue (REFUS_AVANT_COUPURE refus d affilee) ferme la connexion.
DEBIT_MESSAGES = 20         # par seconde, en continu
RAFALE_MESSAGES = 40
REFUS_AVANT_COUPURE = 200

_veilleur = None

# Affichee sur la page d accueil du serveur : permet de verifier qu un
# deploiement est bien en ligne.
VERSION = "2026-11-18 royaumes"


# =============================================================
# UTILITAIRES
# =============================================================

# =============================================================
# SOIREES ET TABLES
# Une soiree a un code de 4 lettres ("ABCD"), qui est aussi celui de sa
# table 1. Ses autres tables sont "ABCD-2" ... "ABCD-9" : chacune est un
# salon a part entiere (son jeu, ses joueurs, ses reconnexions). Les couches
# (l Enquete) sont rattachees a la SOIREE et couvrent toutes ses tables.
# Un prenom n est qu a une table a la fois.
# =============================================================
TABLES_MAX = 9
# Places au plus a une table (joueurs et spectateurs, places gardees comprises).
# Chaque jeu verifie en plus son propre maximum au lancement ; ce plafond
# empeche d entasser des connexions sans fin dans une salle d attente.
PLACES_MAX = 20


# Forme d un code de table : 4 lettres majuscules, suivies de -2 a -9 pour
# les tables supplementaires. Tout le reste est refuse a l entree : avant,
# n importe quelle chaine (longue, minuscules...) creait un salon en memoire.
CODE_TABLE = re.compile(r"[A-Z]{4}(-[2-9])?")


def normaliser_code(code):
    """Le code en majuscules s il a la bonne forme, sinon None."""
    code = (code or "").strip().upper()
    return code if CODE_TABLE.fullmatch(code) else None


def nettoyer_prenom(nom):
    """Prenom affichable : sans caracteres de controle, espaces reduits, 24 caracteres."""
    nom = "".join(c if unicodedata.category(c) != "Cc" else (" " if c.isspace() else "")
                  for c in (nom or ""))
    return " ".join(nom.split())[:24]


def soiree_de(code):
    return code.split("-", 1)[0]


def numero_table(code):
    _, _, n = code.partition("-")
    return int(n) if n.isdigit() else 1


def code_table(soiree, numero):
    return soiree if numero == 1 else f"{soiree}-{numero}"


def tables_de(soiree):
    """Codes des tables existantes de la soiree, dans l ordre."""
    return sorted((c for c in salons if soiree_de(c) == soiree), key=numero_table)


def soiree_existe(soiree):
    return soiree in couches or any(soiree_de(c) == soiree for c in salons)


def generer_code():
    """
    Genere un code de soiree unique a 4 lettres. Tirage cryptographique
    (secrets) : random (Mersenne Twister) se predit apres assez de tirages
    observes, on aurait pu deviner les codes des autres soirees en
    appelant /creer-salon a la chaine.
    """
    while True:
        code = "".join(secrets.choice(string.ascii_uppercase) for _ in range(4))
        # Un code dont la soiree vit encore (une table, ou une couche en cours
        # comme l Enquete, meme si tous ses salons ont ete liberes) n est pas libre.
        if not soiree_existe(code):
            return code


def nouveau_salon():
    return {"joueurs": [], "etat": None, "jeu": None, "cree": time.time()}


def salons_pleins():
    return len(salons) >= SALONS_MAX


def refus_plein():
    journal.warning("Plafond de %d salons atteint", SALONS_MAX)
    return JSONResponse({"detail": "Serveur complet, réessaie plus tard."}, status_code=503)


def lire_message(brut):
    """
    Decode un message recu : un objet JSON, sinon None (ignore). Un JSON trop
    imbrique ([[[[...]]]]) leve RecursionError et non ValueError : il coupait
    la connexion au lieu d etre simplement ignore.
    """
    try:
        message = json.loads(brut)
    except (ValueError, RecursionError):
        return None
    return message if isinstance(message, dict) else None


async def fermer(ws, code=1000):
    try:
        await asyncio.wait_for(ws.close(code), 3)
    except Exception:
        pass


# =============================================================
# ENDPOINT WEBSOCKET PRINCIPAL
# C est la porte d entree de toutes les connexions.
# Chaque joueur se connecte ici et y reste connecte.
# =============================================================

@app.websocket("/ws/{code_salon}/{nom_joueur}")
async def websocket_endpoint(ws: WebSocket, code_salon: str, nom_joueur: str):
    """
    Gere la connexion d un joueur.
    code_salon : le code a 4 lettres du salon
    nom_joueur : le prenom du joueur
    """
    code_salon = normaliser_code(code_salon)
    if code_salon is None:
        await ws.close(4004)        # refus avant l ouverture (HTTP 403)
        return
    admise, ip = admettre_connexion(ws, code_salon)
    if not admise:
        await ws.close(1013)
        return
    try:
        await connexion_table(ws, code_salon, nom_joueur)
    finally:
        connexions_ip.sortir(ip)


async def connexion_table(ws, code_salon, nom_joueur):
    if code_salon not in salons and salons_pleins():
        refus_plein()
        await ws.close(1013)
        return
    await ws.accept()
    demarrer_veilleur()
    nom_joueur = nettoyer_prenom(nom_joueur) or "Joueur"

    # On recupere ou cree le salon
    if code_salon not in salons:
        salons[code_salon] = nouveau_salon()
    salon = salons[code_salon]

    async with verrou(salon):
        # Le salon a pu etre libere pendant qu on attendait le verrou.
        if salons.get(code_salon) is not salon:
            salons[code_salon] = salon
        joueur = await arrivee(code_salon, salon, ws, nom_joueur)
    if joueur is None:
        await fermer(ws, 4005)
        return

    try:
        # Boucle principale : on ecoute les messages de ce joueur
        debit = Debit(DEBIT_MESSAGES, RAFALE_MESSAGES)
        async for message_brut in ws.iter_text():
            if len(message_brut) > TAILLE_MAX_MESSAGE:
                journal.warning("Message trop gros (%d) dans le salon %s", len(message_brut), code_salon)
                await fermer(ws, 1009)
                break
            if not debit.accepter():
                if debit.refus_de_suite >= REFUS_AVANT_COUPURE:
                    journal.warning("Inondation de messages dans le salon %s", code_salon)
                    await fermer(ws, 1008)
                    break
                continue
            message = lire_message(message_brut)
            if message is None:
                continue
            joueur["vu"] = time.time()
            type_msg = message.get("type")
            # Battement de coeur : on repond tout de suite, sans verrou.
            if type_msg == "ping":
                joueur["battement"] = True
                if joueur.get("ws") is ws:
                    try:
                        await asyncio.wait_for(ws.send_text('{"type":"pong"}'), DELAI_ENVOI)
                    except Exception:
                        pass
                continue
            salon = salons.get(code_salon)
            if salon is not None and joueur not in salon["joueurs"]:
                # Retire de la salle d attente pendant son silence : on ferme,
                # son client se reconnecte et reprend une place proprement.
                asyncio.ensure_future(fermer(ws, 4003))
                break
            if salon is None or joueur.get("ws") is not ws:
                # Place reprise par une connexion plus recente : celle-ci
                # n a plus voix au chapitre.
                continue
            async with verrou(salon):
                if joueur.get("parti"):
                    # Declare parti (silence trop long) mais il parle de
                    # nouveau : il reprend sa place avant d agir.
                    await revenir(code_salon, salon, joueur)
                try:
                    if type_msg == "resync":
                        await envoyer_instantane(code_salon, joueur, complet=False)
                        await grande_soiree_table(code_salon, joueur)
                    else:
                        await traiter_message(code_salon, joueur, message)
                except Exception:
                    # Une action qui plante ne doit plus couper la connexion du
                    # joueur (il se retrouvait "parti" au milieu de son tour).
                    journal.exception("Erreur sur %r dans le salon %s", type_msg, code_salon)

    except WebSocketDisconnect:
        pass
    except Exception:
        # Connexion deja fermee de notre cote (vieil onglet remplace, joueur
        # muet ecarte) : Starlette leve alors une autre exception. Rien a faire
        # de plus que le nettoyage ci-dessous.
        pass

    finally:
        # ATTENTION : iter_text() de Starlette attrape lui-meme
        # WebSocketDisconnect et se contente de terminer la boucle. Le bloc
        # "except" ci-dessus ne s executait donc jamais, et le nettoyage non
        # plus : joueurs fantomes dans les salons, "joueur_parti" jamais
        # envoye, salons vides jamais liberes. D ou ce finally.
        salon = salons.get(code_salon)
        if salon is not None:
            async with verrou(salon):
                await depart(code_salon, joueur, ws)


async def arrivee(code_salon, salon, ws, nom_joueur):
    """Un joueur se connecte : nouvelle place, ou retour a la sienne."""
    jeton = ws.query_params.get("jeton")

    # La page d ou il vient (?page=kinito). S il arrive d un AUTRE jeu que
    # celui de la table et que plus personne n est actif dans cette partie
    # (tout le monde l a quittee), elle est abandonnee : on la clot, la table
    # repasse en salle d attente pour le nouveau jeu. Sans ca, il etait remis
    # a sa place dans l ancien jeu et renvoye vers son ancienne page.
    page = ws.query_params.get("page")
    if page in JEUX and salon.get("etat") is not None and salon.get("jeu") != page:
        actifs = [j for j in salon["joueurs"] if not j.get("parti") and not meme_prenom(j["nom"], nom_joueur)]
        if not actifs and not _soiree_tient(code_salon):
            await terminer_jeu(code_salon, "abandonne")
    if page in JEUX and salon.get("etat") is None:
        salon["choix"] = page          # le jeu qui attend en salle d attente (affiche sur l accueil)

    # Un joueur qui revient reprend SA place (meme index, meme siege) au lieu
    # d en occuper une nouvelle. D abord par son jeton...
    joueur = None
    if jeton:
        for j in salon["joueurs"]:
            if j.get("jeton") == jeton:
                joueur = j
                break
    # ... puis par son prenom. Sans jeton (bouton Quitter, autre navigateur,
    # appli installee au lieu de Safari, lien retape...), il etait AJOUTE
    # comme nouveau joueur : on le retrouvait en double a la table, son
    # ancienne place tenue par un fantome dont le tour bloquait la partie.
    # A une table de soiree, un prenom deja assis, c est la meme personne.
    if joueur is None:
        for j in salon["joueurs"]:
            if meme_prenom(j["nom"], nom_joueur):
                joueur = j
                break

    # Les clients a battement de coeur le disent des la connexion : sans ca,
    # un telephone qui se reconnectait puis se verrouillait avant son premier
    # battement n etait jamais declare parti.
    bat = ws.query_params.get("bat") == "1"

    if joueur is not None:
        ancien_ws = joueur.get("ws")
        joueur["ws"] = ws
        if ancien_ws is not None and ancien_ws is not ws:
            # Un vieil onglet tenait encore la place : on le previent (pour
            # qu il ne se reconnecte pas tout seul et ne reprenne pas la
            # place a son tour), puis on le ferme.
            try:
                await asyncio.wait_for(ancien_ws.send_text('{"type":"remplace"}'), 1)
            except Exception:
                pass
            asyncio.ensure_future(fermer(ancien_ws, 4002))
        await revenir(code_salon, salon, joueur, annoncer=False)
        joueur["battement"] = bat
        retour = True
    else:
        if len(salon["joueurs"]) >= PLACES_MAX:
            # Table pleine : refus annonce avec le message d erreur habituel.
            try:
                await asyncio.wait_for(ws.send_text(json.dumps({
                    "type": "erreur",
                    "message": f"Table complète ({PLACES_MAX} places). Ouvre une autre table.",
                })), 1)
            except Exception:
                pass
            return None
        joueur = {
            "nom": nom_joueur,
            "ws": ws,
            "index": len(salon["joueurs"]),
            "jeton": secrets.token_hex(16),
            "parti": False,
            "vu": time.time(),
            "battement": bat,
        }
        salon["joueurs"].append(joueur)
        retour = False
        arrivee_en_partie(salon, joueur)
        relancer_minuteur(code_salon, salon)

    annuler_liberation(salon)
    liberer_autres_tables(code_salon, joueur["nom"])

    # On informe tout le monde qu un joueur a rejoint (ou est revenu)
    await diffuser(code_salon, {
        "type": "joueur_rejoint",
        "nom": joueur["nom"],
        "retour": retour,
        "joueurs": [j["nom"] for j in salon["joueurs"]],
    })
    await envoyer_indices(code_salon)
    await envoyer_instantane(code_salon, joueur, complet=True, nouveau=not retour)
    await votes.montrer(salon, joueur)
    await grande_soiree_table(code_salon, joueur)
    return joueur


def liberer_autres_tables(code_salon, nom):
    """
    Un prenom n est qu a une table de la soiree a la fois : en s asseyant ici,
    il quitte l autre (sa place y est liberee comme pour un depart). Une
    connexion encore ouverte la-bas (autre telephone) est prevenue qu elle a
    ete remplacee, comme pour un onglet en double. Le depart est traite a
    part, sous le verrou de l AUTRE table.
    """
    for code in tables_de(soiree_de(code_salon)):
        if code == code_salon:
            continue
        autre = salons.get(code)
        for j in list(autre["joueurs"]) if autre else []:
            if meme_prenom(j["nom"], nom) and not j.get("parti"):
                asyncio.ensure_future(_quitter_table(code, autre, j))


async def _quitter_table(code, salon, joueur):
    ws = joueur.get("ws")
    if ws is not None:
        try:
            await asyncio.wait_for(ws.send_text('{"type":"remplace"}'), 1)
        except Exception:
            pass
    async with verrou(salon):
        if salons.get(code) is salon:
            await depart(code, joueur, ws)
    if ws is not None:
        asyncio.ensure_future(fermer(ws, 4002))


def arrivee_en_partie(salon, joueur):
    """Un nouveau venu en pleine partie : on lui fait une place si le jeu le permet."""
    # Arrivee en pleine partie : on agrandit le plateau pour que le
    # nouveau venu entre vraiment dans le tour, au lieu de rester
    # spectateur avec un index hors bornes. Ajouter en fin de liste ne
    # decale l index de personne.
    jeu = JEUX.get(salon.get("jeu"))
    if salon.get("etat") is not None and jeu is not None and jeu.arrivee is not None:
        jeu.arrivee(salon, joueur)


def _kinito_arrivee(salon, joueur):
    etat_courant = salon["etat"]
    etat_courant["nb_joueurs"] = len(salon["joueurs"])
    etat_courant["partis"].append(False)
    etat_courant["message"] = joueur["nom"] + " rejoint la partie."
    kinito_reprendre(etat_courant)


def _buckshot_arrivee(salon, joueur):
    # Un arrivant ne regarde pas les manches qui restent : on lui fait
    # une place tout de suite, verre vide
    # (il sera le chargeur de la prochaine manche) et sans objet jusqu a
    # la prochaine distribution. Au-dela de 8 presents, il regarde.
    if bt_asseoir(salon):
        bt_revenu(salon)      # la main etait peut-etre restee a un absent


def _picolopoly_arrivee(salon, joueur):
    # Picolopoly : une partie dure une heure, on fait une place a
    # l arrivant (argent de depart, case Depart) tant qu on reste a 8.
    if salon["etat"]["phase"] != "fin":
        asseoir_spectateurs(salon, PP_JOUEURS_MAX, pp_ajouter_joueur)


def _casino_arrivee(salon, joueur):
    # Casino : on s assoit a tout moment avec ses jetons de depart, et on
    # joue des le coup suivant.
    asseoir_spectateurs(salon, CS_JOUEURS_MAX, lambda etat, nom: cs_ajouter_joueur(etat, nom, time.time()))


def _mime_arrivee(salon, joueur):
    # Le Mime du comptoir : un retardataire renforce l equipe la moins nombreuse.
    if salon["etat"]["phase"] != "fin":
        asseoir_spectateurs(salon, MM_JOUEURS_MAX, mm_ajouter_joueur)


def _justepinte_arrivee(salon, joueur=None):
    # Des questions separees : le retardataire repond des celle en cours.
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, JP_JOUEURS_MAX, lambda etat, nom: jp_ajouter_joueur(etat, nom, time.time()))


def _quidenous_arrivee(salon, joueur=None):
    # Des cartes separees : le retardataire vote des celle en cours.
    return salon["etat"]["phase"] != "fin" and asseoir_spectateurs(
        salon, QN_JOUEURS_MAX, lambda etat, nom: qn_ajouter_joueur(etat, nom, time.time()))


def relancer_minuteur(code_salon, salon):
    """
    Le minuteur d un jeu s arrete quand plus personne n est a table, et c est
    le retour d un joueur de la partie qui le relance. Si le premier a revenir
    n en fait pas partie (spectateur, nouveau venu), rien ne le relancait : il
    regardait une partie figee. A appeler a chaque arrivee.
    """
    suivre_inactif(code_salon)
    jeu = JEUX.get(salon.get("jeu"))
    if salon.get("etat") is None or jeu is None or jeu.programmer is None:
        return
    if all(salon.get(cle) is None or salon[cle].done() for cle in jeu.minuteurs):
        jeu.programmer(code_salon)


async def revenir(code_salon, salon, joueur, annoncer=True):
    """Le joueur reprend sa place (apres une coupure ou un silence)."""
    etait_parti = joueur.get("parti")
    joueur["parti"] = False
    joueur["vu"] = time.time()
    annuler_liberation(salon)
    etat = salon.get("etat")
    if not etait_parti or etat is None:
        return
    jeu = JEUX.get(salon.get("jeu"))
    if jeu is not None and jeu.joueur_revenu is not None:
        jeu.joueur_revenu(code_salon, salon, joueur["index"])
    relancer_minuteur(code_salon, salon)
    if jeu is not None and jeu.etat_public is not None:
        # Les autres le voient revenu, et le temps qu on lui rend. Sinon il
        # restait grise chez eux jusqu au coup suivant (et impossible a
        # designer dans Qui de nous ?), avec un chrono deja a zero.
        # Lui recoit tout avec son instantane.
        message = jeu.etat_public(etat, time.time())
        for j in list(salon["joueurs"]):
            if j is not joueur and not j.get("parti"):
                await envoyer(j, message)
    if salon.get("jeu") == "kinito":
        # Le retour a pu relancer une partie en attente (kinito_reprendre) :
        # toute la table doit le voir, pas seulement le revenant. Sinon les
        # autres restaient sur « Il ne reste plus assez de joueurs », le
        # revenant note parti, et personne n avait la main.
        await diffuser(code_salon, construire_etat_public(code_salon))
    elif salon.get("jeu") in ("buckshot", "beerbattle"):
        # Pareil ici : le tour a pu passer a un present (bt_debloquer,
        # bb_debloquer). Leur etat public se construit a partir du salon.
        message = bt_etat_public(salon) if salon["jeu"] == "buckshot" else bb_etat_public(salon)
        for j in list(salon["joueurs"]):
            if j is not joueur:
                await envoyer(j, message)
    if annoncer:
        await diffuser(code_salon, {
            "type": "joueur_rejoint",
            "nom": joueur["nom"],
            "retour": True,
            "joueurs": [j["nom"] for j in salon["joueurs"]],
        })
        await envoyer_instantane(code_salon, joueur, complet=True)
        await grande_soiree_table(code_salon, joueur)


async def envoyer_instantane(code_salon, joueur, complet=True, nouveau=False):
    """
    Remet un joueur dans la partie en cours : tout ce qu il a pu manquer
    pendant son absence, y compris ce qui n est envoye qu a lui (ses des, sa
    main, la demande de reagir...). Sans ces messages prives, un joueur qui
    revenait au moment ou c etait a lui d agir ne voyait rien a faire, et la
    table l attendait indefiniment.
    complet : renvoie aussi le message de debut de partie (le client
    reconstruit la table) ; inutile pour un simple "resync" au reveil.
    nouveau : la table a pu s agrandir, tout le monde doit le voir.
    """
    salon = salons.get(code_salon)
    if not salon or salon.get("etat") is None:
        return
    jeu = JEUX.get(salon.get("jeu"))
    if jeu is not None:
        await jeu.instantane(code_salon, joueur, complet, nouveau)


async def _kinito_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    noms = [j["nom"] for j in salon["joueurs"]]
    if complet:
        await envoyer(joueur, {"type": "partie_demarree", "jeu": "kinito", "joueurs": noms})
    if nouveau:
        await diffuser(code_salon, construire_etat_public(code_salon))
    else:
        await envoyer(joueur, construire_etat_public(code_salon))
    phase = etat["phase"]
    if phase == "annonce" and etat["joueur_courant"] == idx:
        # Il avait lance : on lui redonne son score (secret).
        await envoyer(joueur, {
            "type": "ton_score",
            "score": etat["score_reel"],
            "scores_possibles": SCORES_ANNONCABLES,
            "premiere_annonce": etat["premiere_annonce"],
        })
    elif phase == "reaction" and kinito_reacteur(etat) == idx:
        nom_annonceur = noms[etat["joueur_courant"]]
        await envoyer(joueur, {
            "type": "annonce",
            "annonceur": nom_annonceur,
            "reacteur": joueur["nom"],
            "index_reacteur": idx,
            "score_annonce": etat["score_annonce"],
        })
        await envoyer(joueur, {
            "type": "a_toi_de_reagir",
            "annonceur": nom_annonceur,
            "premiere_annonce": etat["premiere_annonce"],
        })
    elif phase == "resultat" and etat.get("dernier_resultat"):
        # Sans le panneau de resultat, il n avait pas de bouton
        # "Nouvelle manche" et ne voyait plus rien se passer.
        await envoyer(joueur, etat["dernier_resultat"])


async def _beerbattle_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    noms = [j["nom"] for j in salon["joueurs"]]
    # BeerBattle ne renvoyait RIEN a la reconnexion : le client restait
    # sur l etat d avant la coupure. Et si c etait le tour du revenant,
    # personne d autre ne jouait -- donc plus aucune diffusion pour le
    # reveiller : la partie etait figee pour de bon.
    if complet:
        await envoyer(joueur, {"type": "bb_demarree", "joueurs": noms})
    if nouveau:         # un arrivant agrandit la table : tout le monde doit le voir
        await diffuser(code_salon, bb_etat_public(salon))
    else:
        await envoyer(joueur, bb_etat_public(salon))
    # Sa main est secrete : elle part sur sa seule connexion. Un arrivant qui
    # n a pas pu s asseoir (bb_asseoir) n a pas de main.
    if idx < etat["nb_joueurs"]:
        await envoyer(joueur, {"type": "bb_ta_main", "main": etat["mains"][idx], "mon_index": idx})
        # S il s etait coupe en plein ramassage, il lui faut aussi le
        # contenu de sa case pour pouvoir finir son tour.
        if etat["phase"] == "jeu" and etat["joueur_courant"] == idx and etat["action_faite"]:
            pos = etat["positions"][idx]
            if pos:
                await envoyer(joueur, {
                    "type": "bb_carte_case",
                    "carte": etat["plateau"][pos["ligne"]][pos["colonne"]],
                })
    if etat["phase"] == "fini" and etat.get("gagnant_nom"):
        await envoyer(joueur, {"type": "bb_victoire", "gagnant": etat["gagnant_nom"]})


async def _buckshot_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    idx = joueur["index"]
    noms = [j["nom"] for j in salon["joueurs"]]
    if complet:
        await envoyer(joueur, {"type": "bt_demarree", "joueurs": noms})
    await envoyer(joueur, {"type": "bt_mon_index", "index": idx})
    # A tout le monde : un arrivant agrandit la table pour les autres aussi.
    if nouveau:
        await diffuser(code_salon, bt_etat_public(salon))
    else:
        await envoyer(joueur, bt_etat_public(salon))


async def _picolopoly_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    noms = [j["nom"] for j in salon["joueurs"]]
    # Retour ou arrivee : le plateau a lui seul, l etat a tous (la table a
    # pu s agrandir). Son delai lui a deja ete rendu par _pp_revenu ; le
    # refaire ici laissait gagner du temps en rechargeant la page.
    if complet:
        await envoyer(joueur, {"type": "pp_demarree", "joueurs": noms, "plateau": PP_CASES})
    if complet or nouveau:
        await pp_publier(code_salon, [])
    else:
        await envoyer(joueur, pp_etat_public(etat, time.time()))


async def _menteur_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    noms = [j["nom"] for j in salon["joueurs"]]
    # Sa main est secrete : elle ne part que vers lui. Un arrivant en
    # pleine partie regarde (pas de main) jusqu a la donne suivante (mt_asseoir).
    if complet:
        await envoyer(joueur, {"type": "mt_demarree", "joueurs": noms})
    await envoyer(joueur, mt_etat_public(etat, time.time()))
    main = mt_main(etat, idx)
    if main is not None:
        await envoyer(joueur, main)


async def _undercover_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    noms = [j["nom"] for j in salon["joueurs"]]
    # Son mot est secret : il ne part que vers lui. Un arrivant s assoit
    # au tour suivant (uc_asseoir) ; d ici la il regarde, sans mot.
    if complet:
        await envoyer(joueur, {"type": "uc_demarree", "joueurs": noms})
    if nouveau:
        await uc_publier(code_salon, [])     # la table a pu s agrandir
        return
    await envoyer(joueur, uc_etat_public(etat, time.time()))
    mot = uc_mot(etat, joueur["index"])
    if mot is not None:
        await envoyer(joueur, mot)


async def _telephone_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    noms = [j["nom"] for j in salon["joueurs"]]
    # Sa tache (la seule contribution precedente) ne part que vers lui ; un
    # arrivant apres la premiere etape regarde, et vote a la revelation.
    if complet:
        await envoyer(joueur, {"type": "td_demarree", "joueurs": noms})
    if nouveau:
        await td_publier(code_salon, [])
    else:
        await envoyer(joueur, td_etat_public(etat, time.time()))
    tache = td_tache(etat, joueur["index"], time.time())
    if tache is not None:
        await envoyer(joueur, tache)
    galerie = td_galerie(etat)
    if galerie is not None:
        await envoyer(joueur, galerie)


async def _conquete_instantane(code_salon, joueur, complet, nouveau):
    # Tout est public : la carte et le catalogue (sw_demarree), puis l etat.
    # La page ne reconstruit son plateau que si la carte ou les joueurs changent.
    etat = salons[code_salon]["etat"]
    if nouveau:         # un arrivant agrandit la table : tout le monde doit le voir
        await diffuser(code_salon, sw_catalogue(etat))
        await sw_publier(code_salon, [])
        return
    await envoyer(joueur, sw_catalogue(etat))
    await envoyer(joueur, sw_etat_public(etat, time.time()))


async def _justepinte_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    # Sa reponse reste secrete jusqu a la revelation : elle ne revient qu a
    # lui (page rechargee).
    if complet:
        await envoyer(joueur, {"type": "jp_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await jp_publier(code_salon, [])
    else:
        await envoyer(joueur, jp_etat_public(etat, time.time()))
    rep = jp_reponse(etat, joueur["index"])
    if rep is not None:
        await envoyer(joueur, rep)


async def _quidenous_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    # Son vote reste secret jusqu a la revelation : il ne revient qu a lui
    # (page rechargee).
    if complet:
        await envoyer(joueur, {"type": "qn_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    # Un arrivant agrandit la table : tout le monde doit le voir.
    if nouveau:
        await qn_publier(code_salon, [])
    else:
        await envoyer(joueur, qn_etat_public(etat, time.time()))
    vote = qn_vote(etat, joueur["index"])
    if vote is not None:
        await envoyer(joueur, vote)


async def _mime_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    # Le mot a faire deviner ne part que vers celui dont c est le tour. Un
    # retardataire a deja rejoint une equipe (_mime_arrivee) : toute la table le voit.
    if complet:
        await envoyer(joueur, {"type": "mm_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    if nouveau:
        await mm_publier(code_salon, [])
    else:
        await envoyer(joueur, mm_etat_public(etat, time.time()))
    mot = mm_mot(etat, joueur["index"])
    if mot is not None:
        await envoyer(joueur, mot)


async def _loupgarou_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    # Son role (et sa meute, ses visions...) ne part que vers lui. Un arrivant
    # apres la premiere nuit regarde en fantome jusqu a la partie suivante.
    if complet:
        await envoyer(joueur, {"type": "lg_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    if nouveau:
        await lg_publier(code_salon, [])     # la table a pu s agrandir
        return
    await envoyer(joueur, lg_etat_public(etat, time.time()))
    vue = lg_vue(etat, joueur["index"])
    if vue is not None:
        await envoyer(joueur, vue)


async def _pichenette_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    # Les visees et la formation de son equipe ne partent que vers lui et ses
    # coequipiers. Un arrivant attend au bord du terrain (pf_asseoir).
    if complet:
        await envoyer(joueur, {"type": "pf_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    await envoyer(joueur, pf_catalogue())
    if nouveau:
        await pf_publier(code_salon, [])
        return
    await envoyer(joueur, pf_etat_public(etat, time.time()))
    vue = pf_vue(etat, joueur["index"])
    if vue is not None:
        await envoyer(joueur, vue)


async def _tournee_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    # Son score de mini-jeu reste secret jusqu aux resultats : il ne revient
    # qu a lui (page rechargee).
    if complet:
        await envoyer(joueur, {"type": "tr_demarree", "joueurs": [j["nom"] for j in salon["joueurs"]]})
    if complet:
        # Un retour concerne toute la table : sans l etat, les autres le
        # voyaient toujours absent (« Rejouer » restait grise a deux).
        await tr_publier(code_salon, [])
    else:
        await envoyer(joueur, tr_etat_public(etat, time.time()))
    sc = tr_score(etat, joueur["index"])
    if sc is not None:
        await envoyer(joueur, sc)
    await tr_rattraper(salon, joueur)


async def _casino_instantane(code_salon, joueur, complet, nouveau):
    salon = salons[code_salon]
    etat = salon["etat"]
    idx = joueur["index"]
    noms = [j["nom"] for j in salon["joueurs"]]
    # Une arrivee ou un retour concerne toute la table. Sans l etat, les autres
    # voyaient toujours le revenant absent : seul au hall, le poker restait
    # bloque (« Il faut etre 2 au moins ») alors qu ils etaient deux.
    if complet:
        await envoyer(joueur, {"type": "cs_demarree", "joueurs": noms})
    if complet or nouveau:
        await cs_publier(code_salon, [])
    else:
        await envoyer(joueur, cs_etat_public(etat, time.time(), idx))
        main = cs_main_poker(etat, idx)
        if main is not None:
            await envoyer(joueur, main)


async def depart(code_salon, joueur, ws):
    """
    La connexion ws de ce joueur est terminee (ou muette depuis trop
    longtemps). A appeler sous le verrou du salon.
    """
    salon = salons.get(code_salon)
    # Si la place a deja ete reprise par une connexion plus recente, ou deja
    # traitee, on ne touche a rien.
    if (not salon or joueur not in salon["joueurs"]
            or joueur.get("ws") is not ws or joueur.get("parti")):
        return
    index_parti = joueur["index"]

    if salon.get("etat") is None:
        # --- Salle d attente : on retire vraiment et on renumerote,
        # pour que la liste reste compacte et les index justes.
        salon["joueurs"].remove(joueur)
        joueur["parti"] = True
        await diffuser(code_salon, {
            "type": "joueur_parti",
            "nom": joueur["nom"],
            "joueurs": [j["nom"] for j in salon["joueurs"]],
        })
        if salon["joueurs"]:
            await envoyer_indices(code_salon)
    else:
        # --- En pleine partie : on garde la place dans la liste pour
        # ne decaler l index de personne, on la marque vide, et le
        # tour de jeu la sautera.
        joueur["parti"] = True
        await diffuser(code_salon, {
            "type": "joueur_parti",
            "nom": joueur["nom"],
            "joueurs": [j["nom"] for j in salon["joueurs"]],
        })
        jeu = JEUX.get(salon.get("jeu"))
        if jeu is not None and jeu.joueur_parti is not None:
            await jeu.joueur_parti(code_salon, index_parti)
        suivre_inactif(code_salon)
    await votes.verifier(code_salon)
    await grande_soiree_table(code_salon)

    # Plus personne de connecte : le salon sera libere s il le reste.
    if personne_a_table(salon):
        programmer_liberation(code_salon)


def annuler_liberation(salon):
    t = salon.pop("liberation", None)
    if t is not None and not t.done():
        t.cancel()


def programmer_liberation(code_salon):
    """
    Libere le salon s il reste sans personne DELAI_SALON_VIDE secondes.
    Avant, il etait supprime des que le dernier joueur se deconnectait : si
    tous les telephones se verrouillaient en meme temps, la partie etait
    perdue et chacun revenait dans un salon vide.
    """
    salon = salons.get(code_salon)
    if salon is None:
        return
    annuler_liberation(salon)

    async def liberer():
        await asyncio.sleep(DELAI_SALON_VIDE)
        if salons.get(code_salon) is salon and personne_a_table(salon):
            arreter_minuteurs(salon)
            # Les couches de la soiree (l Enquete) survivent au salon : elles
            # restent attachees au code, qui ne sera pas redonne.
            salons.pop(code_salon, None)

    salon["liberation"] = asyncio.ensure_future(liberer())


def demarrer_veilleur():
    global _veilleur
    if _veilleur is None or _veilleur.done():
        _veilleur = asyncio.ensure_future(veilleur())


async def veilleur():
    """Repere les joueurs muets (telephone en veille) et les traite comme partis."""
    dernier_nettoyage = time.time()
    while True:
        await asyncio.sleep(1)
        if time.time() - dernier_nettoyage >= NETTOYAGE_TOUTES_LES:
            dernier_nettoyage = time.time()
            try:
                nettoyer()
            except Exception:
                journal.exception("Erreur du nettoyage")
        try:
            maintenant = time.time()
            for code, salon in list(salons.items()):
                for j in list(salon["joueurs"]):
                    if (j.get("battement") and not j.get("parti")
                            and maintenant - j.get("vu", maintenant) > DELAI_SILENCE):
                        ws = j.get("ws")
                        async with verrou(salon):
                            await depart(code, j, ws)
                        if ws is not None:
                            asyncio.ensure_future(fermer(ws, 4001))
        except Exception:
            journal.exception("Erreur du veilleur")


def soiree_ouverte_ailleurs(soiree, maintenant):
    """Quelqu un a la soiree ouverte sans etre assis : Enquete, ou accueil recent."""
    if abonnes_soirees.get(soiree):
        return True
    return any(maintenant - v["vu"] <= 2 * PRESENCE_ACCUEIL
               for v in presences_accueil.get(soiree, {}).values())


def nettoyer(maintenant=None):
    """
    Passage periodique (veilleur) : retire ce qui ne se liberait jamais.
    - salons crees mais jamais rejoints (aucune liberation programmee) ;
    - verrous de soiree et presences de l accueil des soirees disparues ;
    - compteurs des limites par adresse devenus inutiles.
    """
    maintenant = time.time() if maintenant is None else maintenant
    for code, salon in list(salons.items()):
        liberation = salon.get("liberation")
        if (not salon["joueurs"] and (liberation is None or liberation.done())
                and maintenant - salon.get("cree", maintenant) > DELAI_SALON_ABANDONNE
                and not soiree_ouverte_ailleurs(soiree_de(code), maintenant)
                and not verrou(salon).locked()):
            arreter_minuteurs(salon)
            salons.pop(code, None)
    for soiree, vus in list(presences_accueil.items()):
        for k in [k for k, v in vus.items() if maintenant - v["vu"] > 4 * PRESENCE_ACCUEIL]:
            del vus[k]
        if not vus:
            del presences_accueil[soiree]
    for soiree, v in list(_verrous_soirees.items()):
        if not v.locked() and not soiree_existe(soiree) and not abonnes_soirees.get(soiree):
            del _verrous_soirees[soiree]
    for limite in (ouvertures_ip, requetes_ip, creations_ip, rates_ip, rates_codes):
        limite.purger()
    profils.verifier_tables(_table_active)
    ranger_albums()


def ranger_albums():
    """Les comptes d un jeu sans fin (Kinito) tombent apres coup : l album prend le classement a jour."""
    for soiree in list(albums.courants):
        albums.classer(soiree, profils.classement_soiree(soiree))
    albums.ranger()


# =============================================================
# TRAITEMENT DES MESSAGES
# Chaque action d un joueur arrive ici.
# =============================================================

async def traiter_message(code_salon, joueur, message):
    """
    Aiguille chaque message vers la bonne fonction de traitement.
    Le "type" du message indique quelle action le joueur veut faire :
    - le message de demarrage d un jeu passe par lancer_jeu (regle unique
      de lancement et de changement de jeu) ;
    - une action d un jeu ne compte que si CE jeu est en cours (sinon etat
      vaut None ou appartient a un autre jeu, et l action plantait) ;
    - "<prefixe>_..." d une couche (l Enquete) va a la couche, quel que soit
      le jeu en cours ;
    - quelques messages d un jeu valent aussi sans partie (hors_partie : les
      cartes ecrites en salle d attente de Qui de nous ?) ;
    - "retour_salon" ramene tout le monde en salle d attente.
    """
    type_msg = message.get("type")
    salon = salons[code_salon]
    if not isinstance(type_msg, str):
        return
    if type_msg in ("retour_salon", "vote_proposer") and _soiree_tient(code_salon):
        await envoyer(joueur, {"type": "vote_refus" if type_msg == "vote_proposer" else "erreur", "message": SOIREE_TIENT})
        return
    if type_msg == "retour_salon":
        if salon.get("etat") is not None:
            await terminer_jeu(code_salon, "retour")
            await diffuser(code_salon, {"type": "salon_retour",
                                        "joueurs": [j["nom"] for j in salon["joueurs"]]})
        return
    if type_msg == "gs_objet" and salon.get("etat") is not None and _soiree_tient(code_salon):
        # Un objet propre au jeu, en pleine partie : il agit sur la table, dont on tient le verrou.
        await regie.jouer_objet(soiree_de(code_salon), couches[soiree_de(code_salon)]["gs"].etat, code_salon, joueur, message)
        suivre_inactif(code_salon, joueur)
        return
    if type_msg.split("_", 1)[0] in TYPES_COUCHES:
        await couche_action(soiree_de(code_salon), joueur["nom"], {**message, "_table": code_salon})
        return
    if type_msg in ("vote_proposer", "vote_voter"):
        await votes.traiter(code_salon, joueur, message)
        return
    for nom, jeu in JEUX.items():
        if type_msg == jeu.demarrage:
            await lancer_jeu(code_salon, nom, message, joueur)
            return
        if type_msg in jeu.hors_partie:
            await jeu.hors_partie[type_msg](code_salon, joueur, message)
            return
        if jeu.possede(type_msg):
            if salon.get("etat") is not None and salon.get("jeu") == nom:
                await jeu.traiter(code_salon, joueur, message)
                suivre_inactif(code_salon, joueur)
            return


# =============================================================
# REGISTRE DES JEUX
# Chaque jeu se declare UNE fois ici, avec la meme interface. Le reste du
# serveur (aiguillage des messages, arrivees, departs, retours, reprise
# apres coupure, liberation du salon) passe par ce registre au lieu de
# chaines de "if jeu == ...". Ajouter un jeu = ajouter une entree.
# =============================================================

class Jeu:
    def __init__(self, nom, titre, page, demarrage, possede, demarrer, traiter, instantane,
                 joueur_parti=None, joueur_revenu=None, arrivee=None,
                 peut_relancer=None, minuteurs=(), programmer=None, etat_public=None,
                 min_joueurs=2, max_joueurs=8, hors_partie=None):
        self.nom = nom
        self.titre = titre
        self.page = page                    # page du site qui joue ce jeu
        self.demarrage = demarrage          # type du message qui lance une partie
        self.possede = possede              # (type_msg) -> ce message est une action du jeu
        self.demarrer = demarrer            # async (code, message)
        self.traiter = traiter              # async (code, joueur, message)
        self.instantane = instantane        # async (code, joueur, complet, nouveau)
        self.joueur_parti = joueur_parti    # async (code, index)
        self.joueur_revenu = joueur_revenu  # (code, salon, index)
        self.arrivee = arrivee              # (salon, joueur) : nouveau venu en pleine partie
        # Relancer le MEME jeu alors qu il occupe le salon : seulement s il
        # est fini (sinon un double clic remettait tout a zero).
        self.peut_relancer = peut_relancer or (lambda etat: False)
        self.minuteurs = minuteurs          # cles des minuteurs dans le salon
        self.programmer = programmer        # (code) : rearme le minuteur (voir relancer_minuteur)
        self.etat_public = etat_public      # (etat, maintenant) : envoye aux autres quand un joueur revient
        self.min_joueurs = min_joueurs
        self.max_joueurs = max_joueurs
        self.hors_partie = hors_partie or {}   # type -> async (code, joueur, message) : permis sans partie en cours


ACTIONS_KINITO = ("lancer", "annoncer", "reaction", "abandonner", "nouvelle_manche", "pari")


async def _kinito_traiter(code_salon, joueur, message):
    t = message["type"]
    if t == "lancer":
        await kinito_lancer(code_salon, joueur)
    elif t == "annoncer":
        await kinito_annoncer(code_salon, joueur, message.get("score"))
    elif t == "reaction":
        await kinito_reaction(code_salon, joueur, message.get("choix"), message.get("score_cite"))
    elif t == "abandonner":
        await kinito_abandonner(code_salon, joueur)
    elif t == "nouvelle_manche":
        await kinito_nouvelle_manche(code_salon, joueur)
    elif t == "pari":
        await kinito_parier(code_salon, joueur, message.get("choix"))


def _kinito_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < len(etat.get("partis", [])):
        etat["partis"][idx] = False
        kinito_reprendre(etat)


async def _bb_traiter(code_salon, joueur, m):
    t = m["type"]
    if t == "bb_placer":
        await bb_placer(code_salon, salons, diffuser, joueur, m.get("ligne"), m.get("colonne"))
    elif t == "bb_deplacer":
        await bb_deplacer(code_salon, salons, diffuser, joueur, m.get("ligne"), m.get("colonne"), m.get("via_carte"), m.get("index_carte"))
    elif t == "bb_attaquer":
        await bb_attaquer(code_salon, salons, diffuser, joueur, m.get("cible"), m.get("index_carte"), m.get("type_attaque"))
    elif t == "bb_as_deplacer":
        await bb_as_deplacer_frapper(code_salon, salons, diffuser, joueur, m.get("ligne"), m.get("colonne"), m.get("cible"), m.get("index_carte"))
    elif t == "bb_poser_arme":
        await bb_poser_arme(code_salon, salons, diffuser, joueur, m.get("index_carte"))
    elif t == "bb_dame":
        await bb_dame(code_salon, salons, diffuser, joueur, m.get("cible"), m.get("index_carte"))
    elif t == "bb_ne_rien_faire":
        await bb_ne_rien_faire(code_salon, salons, diffuser, joueur)
    elif t == "bb_parier":
        await bb_parier(code_salon, salons, diffuser, joueur, m.get("cible"))
    elif t == "bb_ramasser":
        await bb_ramasser(code_salon, salons, diffuser, joueur, m.get("decision"), m.get("index_echange"))


def _bb_revenu(code_salon, salon, idx):
    bb_revenu(code_salon, salon)


def _bb_arrivee(salon, joueur):
    bb_asseoir(salon)
    # Un spectateur s assoit devant une partie que tous ses joueurs ont
    # quittee : le delai qui l arrete se met en route.
    code = next((c for c, s in salons.items() if s is salon), None)
    if code is not None:
        bb_programmer_seul(code)


def _bt_revenu(code_salon, salon, idx):
    bt_revenu(salon)


async def _bt_traiter(code_salon, joueur, m):
    t = m["type"]
    if t == "bt_composer":
        await bt_composer(code_salon, salons, diffuser, joueur, m.get("total"), m.get("reel"))
    elif t == "bt_jouer_objet":
        await bt_jouer_objet(code_salon, salons, diffuser, joueur, m.get("cible"))
    elif t == "bt_tirer":
        await bt_tirer(code_salon, salons, diffuser, joueur, m.get("cible"))


def _pp_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < len(etat.get("partis", [])):
        etat["partis"][idx] = False
        etat["version"] += 1
        pp_rearmer(etat, idx)


def _mt_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        mt_joueur_revenu(etat, idx, time.time())
        mt_programmer(code_salon)


async def _mt_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        mt_joueur_parti(etat, index, time.time())
        await mt_publier(code_salon, [])


def _uc_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        uc_joueur_revenu(etat, idx, time.time())
        uc_programmer(code_salon)


async def _uc_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        uc_joueur_parti(etat, index, time.time())
        await uc_publier(code_salon, [])


def _jp_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        jp_joueur_revenu(etat, idx, time.time())
        jp_programmer(code_salon)


async def _jp_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        jp_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if _justepinte_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await jp_publier(code_salon, [])


def _qn_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        qn_joueur_revenu(etat, idx, time.time())
        qn_programmer(code_salon)


async def _qn_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        qn_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if _quidenous_arrivee(salons[code_salon]):
            await envoyer_indices(code_salon)
        await qn_publier(code_salon, [])


def _mm_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        mm_joueur_revenu(etat, idx, time.time())
        mm_programmer(code_salon)


async def _mm_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        mm_joueur_parti(etat, index, time.time())
        await mm_publier(code_salon, [])


def _pf_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        pf_joueur_revenu(etat, idx, time.time())
        pf_programmer(code_salon)


async def _pf_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        pf_joueur_parti(etat, index, time.time())
        await pf_publier(code_salon, [])


def _lg_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        lg_joueur_revenu(etat, idx, time.time())
        lg_programmer(code_salon)


async def _lg_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        lg_joueur_parti(etat, index, time.time())
        await lg_publier(code_salon, [])


def _tr_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        tr_joueur_revenu(etat, idx, time.time())
        tr_programmer(code_salon)


async def _tr_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        tr_joueur_parti(etat, index, time.time())
        await tr_publier(code_salon, [])


def _cs_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        cs_joueur_revenu(etat, idx, time.time())
        cs_programmer(code_salon)


async def _cs_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        evenements = cs_joueur_parti(etat, index, time.time())
        # Une place se libere : le premier spectateur s assoit.
        if asseoir_spectateurs(salons[code_salon], CS_JOUEURS_MAX, lambda etat, nom: cs_ajouter_joueur(etat, nom, time.time())):
            await envoyer_indices(code_salon)
        await cs_publier(code_salon, evenements)


def _sw_revenu(code_salon, salon, idx):
    etat = salon["etat"]
    if idx < etat["nb_joueurs"]:
        sw_joueur_revenu(etat, idx, time.time())
        sw_programmer(code_salon)


async def _sw_parti(code_salon, index):
    etat = salons[code_salon]["etat"]
    if index < etat["nb_joueurs"]:
        sw_joueur_parti(etat, index, time.time())
        await sw_publier(code_salon, [])


def _prefixe(p):
    return lambda t: t.startswith(p)


JEUX = {
    "kinito": Jeu(
        "kinito", "Kinito", "kinito-3d-jeu.html", "demarrer",
        lambda t: t in ACTIONS_KINITO,
        demarrer_kinito, _kinito_traiter, _kinito_instantane,
        joueur_parti=kinito_joueur_parti, joueur_revenu=_kinito_revenu, arrivee=_kinito_arrivee,
        minuteurs=("inactif",),
        min_joueurs=2, max_joueurs=KN_JOUEURS_MAX),
    "beerbattle": Jeu(
        "beerbattle", "BeerBattle", "beerbattle-3d-jeu.html", "bb_demarrer", _prefixe("bb_"),
        lambda code, m: bb_demarrer(code, salons, diffuser, m), _bb_traiter, _beerbattle_instantane,
        joueur_parti=bb_joueur_parti, joueur_revenu=_bb_revenu, arrivee=_bb_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fini", minuteurs=("bb_seul", "inactif"),
        min_joueurs=3, max_joueurs=BB_JOUEURS_MAX),
    "buckshot": Jeu(
        "buckshot", "Buckshot", "buckshot-3d-jeu.html", "bt_demarrer", _prefixe("bt_"),
        lambda code, m: bt_demarrer(code, salons, diffuser, m), _bt_traiter, _buckshot_instantane,
        joueur_parti=bt_joueur_parti, joueur_revenu=_bt_revenu, arrivee=_buckshot_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("inactif",),
        min_joueurs=2, max_joueurs=BT_JOUEURS_MAX),
    "picolopoly": Jeu(
        "picolopoly", "Picopoly", "picolopoly-3d-jeu.html", "pp_demarrer", _prefixe("pp_"),
        lambda code, m: pp_demarrer(code, m.get("difficulte"), m.get("duree")), pp_traiter, _picolopoly_instantane,
        joueur_parti=pp_joueur_parti, joueur_revenu=_pp_revenu, arrivee=_picolopoly_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("pp_minuteur",),
        programmer=pp_programmer,
        min_joueurs=PP_JOUEURS_MIN, max_joueurs=PP_JOUEURS_MAX),
    "menteur": Jeu(
        "menteur", "Cal 12", "menteur-3d-jeu.html", "mt_demarrer", _prefixe("mt_"),
        lambda code, m: mt_demarrer(code, m.get("mode"), m.get("doses")), mt_traiter, _menteur_instantane,
        joueur_parti=_mt_parti, joueur_revenu=_mt_revenu,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("mt_minuteur",),
        programmer=mt_programmer, etat_public=mt_etat_public,
        min_joueurs=MT_JOUEURS_MIN, max_joueurs=MT_JOUEURS_MAX),
    "casino": Jeu(
        "casino", "Casino", "casino-3d-jeu.html", "cs_demarrer", _prefixe("cs_"),
        lambda code, m: cs_demarrer(code, m.get("intensite"), m.get("mode")), cs_traiter, _casino_instantane,
        joueur_parti=_cs_parti, joueur_revenu=_cs_revenu, arrivee=_casino_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin",
        minuteurs=("cs_minuteur",),
        programmer=cs_programmer,
        min_joueurs=CS_JOUEURS_MIN, max_joueurs=CS_JOUEURS_MAX),
    "undercover": Jeu(
        "undercover", "Undercover", "undercover-3d-jeu.html", "uc_demarrer", _prefixe("uc_"),
        uc_demarrer, uc_traiter, _undercover_instantane,
        joueur_parti=_uc_parti, joueur_revenu=_uc_revenu, arrivee=uc_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("uc_minuteur",),
        programmer=uc_programmer, etat_public=uc_etat_public,
        min_joueurs=UC_JOUEURS_MIN, max_joueurs=UC_JOUEURS_MAX),
    "telephone": Jeu(
        "telephone", "Gribouillophone", "telephone-jeu.html", "td_demarrer", _prefixe("td_"),
        td_demarrer, td_traiter, _telephone_instantane,
        joueur_parti=_td_parti, joueur_revenu=_td_revenu, arrivee=td_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("td_minuteur",),
        programmer=td_programmer, etat_public=td_etat_public,
        min_joueurs=TD_JOUEURS_MIN, max_joueurs=TD_JOUEURS_MAX),
    "conquete": Jeu(
        "conquete", "Royaumes", "conquete-3d-jeu.html", "sw_demarrer", _prefixe("sw_"),
        sw_demarrer, sw_traiter, _conquete_instantane,
        joueur_parti=_sw_parti, joueur_revenu=_sw_revenu, arrivee=sw_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("sw_minuteur",),
        programmer=sw_programmer, etat_public=sw_etat_public,
        min_joueurs=SW_JOUEURS_MIN, max_joueurs=SW_JOUEURS_MAX),
    "justepinte": Jeu(
        "justepinte", "Le Juste Pinte", "justepinte-3d-jeu.html", "jp_demarrer", _prefixe("jp_"),
        jp_demarrer, jp_traiter, _justepinte_instantane,
        joueur_parti=_jp_parti, joueur_revenu=_jp_revenu, arrivee=_justepinte_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("jp_minuteur",),
        programmer=jp_programmer, etat_public=jp_etat_public,
        min_joueurs=JP_JOUEURS_MIN, max_joueurs=JP_JOUEURS_MAX),
    "quidenous": Jeu(
        "quidenous", "Qui de nous ?", "quidenous-3d-jeu.html", "qn_demarrer", _prefixe("qn_"),
        qn_demarrer, qn_traiter, _quidenous_instantane,
        joueur_parti=_qn_parti, joueur_revenu=_qn_revenu, arrivee=_quidenous_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("qn_minuteur",),
        programmer=qn_programmer, etat_public=qn_etat_public,
        min_joueurs=QN_JOUEURS_MIN, max_joueurs=QN_JOUEURS_MAX, hors_partie={"qn_cartes": qn_ecrire_cartes}),
    "tournee": Jeu(
        "tournee", "La Tournée", "tournee-3d-jeu.html", "tr_demarrer", _prefixe("tr_"),
        tr_demarrer, tr_traiter, _tournee_instantane,
        joueur_parti=_tr_parti, joueur_revenu=_tr_revenu, arrivee=tr_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("tr_minuteur",),
        programmer=tr_programmer,
        min_joueurs=TR_JOUEURS_MIN, max_joueurs=TR_JOUEURS_MAX),
    "loupgarou": Jeu(
        "loupgarou", "Loup-Garou", "loupgarou-3d-jeu.html", "lg_demarrer", _prefixe("lg_"),
        lg_demarrer, lg_traiter, _loupgarou_instantane,
        joueur_parti=_lg_parti, joueur_revenu=_lg_revenu, arrivee=lg_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("lg_minuteur",),
        programmer=lg_programmer, etat_public=lg_etat_public,
        min_joueurs=LG_JOUEURS_MIN, max_joueurs=LG_JOUEURS_MAX),
    "pichenette": Jeu(
        "pichenette", "Pichenette FC", "pichenette-3d-jeu.html", "pf_demarrer", _prefixe("pf_"),
        pf_demarrer, pf_traiter, _pichenette_instantane,
        joueur_parti=_pf_parti, joueur_revenu=_pf_revenu, arrivee=pf_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("pf_minuteur",),
        programmer=pf_programmer, etat_public=pf_etat_public,
        min_joueurs=PF_JOUEURS_MIN, max_joueurs=PF_JOUEURS_MAX),
    "mime": Jeu(
        "mime", "Le Mime du comptoir", "mime-3d-jeu.html", "mm_demarrer", _prefixe("mm_"),
        mm_demarrer, mm_traiter, _mime_instantane,
        joueur_parti=_mm_parti, joueur_revenu=_mm_revenu, arrivee=_mime_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("mm_minuteur",),
        programmer=mm_programmer, etat_public=mm_etat_public,
        min_joueurs=MM_JOUEURS_MIN, max_joueurs=MM_JOUEURS_MAX),
    "baratin": Jeu(
        "baratin", "Le Baratin", "baratin-3d-jeu.html", "ba_demarrer", _prefixe("ba_"),
        ba_demarrer, ba_traiter, ba_instantane,
        joueur_parti=ba_parti, joueur_revenu=ba_revenu, arrivee=ba_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("ba_minuteur",),
        programmer=ba_programmer, etat_public=ba_etat_public,
        min_joueurs=BA_JOUEURS_MIN, max_joueurs=BA_JOUEURS_MAX),
    "bombe": Jeu(
        "bombe", "La Bombe", "bombe-3d-jeu.html", "bo_demarrer", _prefixe("bo_"),
        bo_demarrer, bo_traiter, bo_instantane,
        joueur_parti=bo_parti, joueur_revenu=bo_revenu, arrivee=bo_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("bo_minuteur",),
        programmer=bo_programmer, etat_public=bo_etat_public,
        min_joueurs=BO_JOUEURS_MIN, max_joueurs=BO_JOUEURS_MAX),
    "encheres": Jeu(
        "encheres", "Les Enchères", "encheres-3d-jeu.html", "en_demarrer", _prefixe("en_"),
        encheres.en_demarrer, encheres.en_traiter, encheres.en_instantane,
        joueur_parti=encheres.en_parti, joueur_revenu=encheres.en_revenu, arrivee=encheres.en_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("en_minuteur",),
        programmer=encheres.en_programmer, etat_public=encheres.en_etat_public,
        min_joueurs=encheres.EN_JOUEURS_MIN, max_joueurs=encheres.EN_JOUEURS_MAX),
    "petitbac": Jeu(
        "petitbac", "Le Petit Bac du comptoir", "petitbac-3d-jeu.html", "pb_demarrer", _prefixe("pb_"),
        pb_demarrer, pb_traiter, pb_instantane,
        joueur_parti=pb_parti, joueur_revenu=pb_revenu, arrivee=pb_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("pb_minuteur",),
        programmer=pb_programmer, etat_public=pb_etat_public,
        min_joueurs=PB_JOUEURS_MIN, max_joueurs=PB_JOUEURS_MAX),
    "pacte": Jeu(
        "pacte", "Le Pacte", "pacte-3d-jeu.html", "pa_demarrer", _prefixe("pa_"),
        pa_demarrer, pa_traiter, pa_instantane,
        joueur_parti=pa_parti, joueur_revenu=pa_revenu, arrivee=pa_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("pa_minuteur",),
        programmer=pa_programmer, etat_public=pa_etat_public,
        min_joueurs=PA_JOUEURS_MIN, max_joueurs=PA_JOUEURS_MAX),
    "eclair": Jeu(
        "eclair", "Les Épreuves éclair", "eclair-3d-jeu.html", "ec_demarrer", _prefixe("ec_"),
        ec_demarrer, ec_traiter, ec_instantane,
        joueur_parti=ec_parti, joueur_revenu=ec_revenu, arrivee=ec_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("ec_minuteur",),
        programmer=ec_programmer, etat_public=ec_etat_public,
        min_joueurs=EC_JOUEURS_MIN, max_joueurs=EC_JOUEURS_MAX),
    "bourse": Jeu(
        "bourse", "La Bourse du comptoir", "bourse-3d-jeu.html", "br_demarrer", _prefixe("br_"),
        br_demarrer, br_traiter, br_instantane,
        joueur_parti=br_parti, joueur_revenu=br_revenu, arrivee=br_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("br_minuteur",),
        programmer=br_programmer, etat_public=br_etat_public,
        min_joueurs=BR_JOUEURS_MIN, max_joueurs=BR_JOUEURS_MAX),
    "poste": Jeu(
        "poste", "Le Poste-frontière", "poste-3d-jeu.html", "po_demarrer", _prefixe("po_"),
        poste.po_demarrer, poste.po_traiter, poste.po_instantane,
        joueur_parti=poste.po_parti, joueur_revenu=poste.po_revenu, arrivee=poste.po_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("po_minuteur",),
        programmer=poste.po_programmer, etat_public=poste.po_etat_public,
        min_joueurs=poste.PO_JOUEURS_MIN, max_joueurs=poste.PO_JOUEURS_MAX),
    "casse": Jeu(
        "casse", "Le Casse", "casse-3d-jeu.html", "ca_demarrer", _prefixe("ca_"),
        casse.ca_demarrer, casse.ca_traiter, casse.ca_instantane,
        joueur_parti=casse.ca_parti, joueur_revenu=casse.ca_revenu, arrivee=casse.ca_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("ca_minuteur",),
        programmer=casse.ca_programmer, etat_public=casse.ca_etat_public,
        min_joueurs=casse.CA_JOUEURS_MIN, max_joueurs=casse.CA_JOUEURS_MAX),
    "blackout": Jeu(
        "blackout", "Black-out", "blackout-3d-jeu.html", "bl_demarrer", _prefixe("bl_"),
        bl_demarrer, bl_traiter, bl_instantane,
        joueur_parti=bl_parti, joueur_revenu=bl_revenu, arrivee=bl_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("bl_minuteur",),
        programmer=bl_programmer, etat_public=bl_etat_public,
        min_joueurs=BL_JOUEURS_MIN, max_joueurs=BL_JOUEURS_MAX),
    "patrons": Jeu(
        "patrons", "Les Patrons de bar", "patrons-3d-jeu.html", "lp_demarrer", _prefixe("lp_"),
        lp_demarrer, lp_traiter, lp_instantane,
        joueur_parti=lp_parti, joueur_revenu=lp_revenu, arrivee=lp_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("lp_minuteur",),
        programmer=lp_programmer, etat_public=lp_etat_public,
        min_joueurs=LP_JOUEURS_MIN, max_joueurs=LP_JOUEURS_MAX),
    "comptoirs": Jeu(
        "comptoirs", "La Guerre des comptoirs", "comptoirs-3d-jeu.html", "gc_demarrer", _prefixe("gc_"),
        comptoirs.gc_demarrer, comptoirs.gc_traiter, comptoirs.gc_instantane,
        joueur_parti=comptoirs.gc_parti, joueur_revenu=comptoirs.gc_revenu, arrivee=comptoirs.gc_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("gc_minuteur",),
        programmer=comptoirs.gc_programmer, etat_public=comptoirs.gc_etat_public,
        min_joueurs=comptoirs.GC_JOUEURS_MIN, max_joueurs=comptoirs.GC_JOUEURS_MAX),
    "faussaire": Jeu(
        "faussaire", "Le Faussaire", "faussaire-3d-jeu.html", "fa_demarrer", _prefixe("fa_"),
        faussaire.fa_demarrer, faussaire.fa_traiter, faussaire.fa_instantane,
        joueur_parti=faussaire.fa_parti, joueur_revenu=faussaire.fa_revenu, arrivee=faussaire.fa_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("fa_minuteur",),
        programmer=faussaire.fa_programmer, etat_public=faussaire.fa_etat_public,
        min_joueurs=faussaire.FA_JOUEURS_MIN, max_joueurs=faussaire.FA_JOUEURS_MAX),
    "curseur": Jeu(
        "curseur", "Le Curseur", "curseur-3d-jeu.html", "cu_demarrer", _prefixe("cu_"),
        curseur.cu_demarrer, curseur.cu_traiter, curseur.cu_instantane,
        joueur_parti=curseur.cu_parti, joueur_revenu=curseur.cu_revenu, arrivee=curseur.cu_asseoir,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("cu_minuteur",),
        programmer=curseur.cu_programmer, etat_public=curseur.cu_etat_public,
        min_joueurs=curseur.CU_JOUEURS_MIN, max_joueurs=curseur.CU_JOUEURS_MAX),
    "coupdefeu": Jeu(
        "coupdefeu", "Le Coup de feu", "coupdefeu-3d-jeu.html", "cf_demarrer", _prefixe("cf_"),
        coupdefeu.cf_demarrer, coupdefeu.cf_traiter, coupdefeu.cf_instantane,
        joueur_parti=coupdefeu.cf_parti, joueur_revenu=coupdefeu.cf_revenu, arrivee=coupdefeu.cf_arrivee,
        peut_relancer=lambda etat: etat.get("phase") == "fin", minuteurs=("cf_minuteur",),
        programmer=coupdefeu.cf_programmer, etat_public=coupdefeu.cf_etat_public,
        min_joueurs=coupdefeu.CF_JOUEURS_MIN, max_joueurs=coupdefeu.CF_JOUEURS_MAX),
}


def arreter_minuteurs(salon):
    for jeu in JEUX.values():
        for cle in jeu.minuteurs:
            m = salon.get(cle)
            if m is not None and not m.done():
                m.cancel()
            salon[cle] = None


async def terminer_jeu(code_salon, raison):
    """
    Le jeu en cours s arrete (remplace par un autre, ou retour en salle
    d attente). Les couches en sont prevenues, les minuteurs coupes, et les
    places laissees vides sont retirees : la suite repart des seuls presents.
    """
    salon = salons[code_salon]
    nom = salon.get("jeu")
    if salon.get("etat") is None:
        return
    await signaler(code_salon, nom, "fin_jeu", details={"raison": raison})
    arreter_minuteurs(salon)
    salon["etat"] = None
    salon["jeu"] = None
    salon["choix"] = None
    salon["joueurs"] = [j for j in salon["joueurs"] if not j.get("parti")]
    await envoyer_indices(code_salon)      # renumerote : on est en salle d attente


votes = Votes(JEUX, terminer_jeu)      # le vote pour le jeu suivant (vote.py)


async def lancer_jeu(code_salon, nom, message, joueur=None, grande_soiree=False):
    """
    Regle UNIQUE de lancement, la meme pour tous les jeux :
    - salle d attente : le jeu demarre ;
    - le MEME jeu occupe le salon : relance seulement s il est fini (un double
      clic ou un vieil onglet ne remet pas tout a zero) ;
    - un AUTRE jeu occupe le salon : il est remplace. Avant, selon le jeu,
      c etait permis, refuse sans un mot, ou permis seulement si l ancien
      etait fini : avec le meme code toute la soiree, on restait bloque.
    Le nombre de joueurs est verifie AVANT de remplacer : un lancement refuse
    ne doit pas detruire la partie en cours.
    Remplacer une partie pas finie exige "remplacer": true, que la page
    n envoie qu apres avoir fait confirmer le joueur. Sans ca, un joueur qui
    rame (sa page n a pas encore recu la partie, ou n a pas pu verifier
    qu une partie tournait) remplacait une partie d une demi-heure pour tout
    le monde sans qu on lui demande rien.
    """
    salon = salons[code_salon]
    jeu = JEUX[nom]
    etat = salon.get("etat")
    if not grande_soiree and _soiree_tient(code_salon):
        # Pendant une Grande Soiree, elle seule lance les jeux de cette table.
        if joueur is not None:
            await envoyer(joueur, {"type": "erreur", "message": SOIREE_TIENT})
        return
    if etat is not None:
        if salon.get("jeu") == nom:
            if not jeu.peut_relancer(etat):
                return
        else:
            ancien = JEUX.get(salon.get("jeu"))
            fini = ancien is not None and ancien.peut_relancer(etat)
            if not fini and message.get("remplacer") is not True:
                actifs = [j["nom"] for j in salon["joueurs"] if not j.get("parti")]
                texte = (f"Une partie de {ancien.titre if ancien else 'un autre jeu'} est en cours à ta table"
                         + (" (" + ", ".join(actifs) + ")" if actifs else "")
                         + f" : {jeu.titre} n'a pas été lancé. Rejoins la partie depuis l'accueil.")
                refus = {"type": "erreur", "message": texte, "partie_en_cours": salon.get("jeu")}
                if joueur is not None:
                    await envoyer(joueur, refus)
                else:
                    await diffuser(code_salon, refus)
                return
        # Aussi pour « Rejouer » : refuse apres avoir retire les absents, le jeu laissait
        # a l ecran de fin deux joueurs sous le meme numero des qu un absent revenait.
        presents = sum(1 for j in salon["joueurs"] if not j.get("parti"))
        if not (jeu.min_joueurs <= presents <= jeu.max_joueurs):
            borne = (f"de {jeu.min_joueurs} à {jeu.max_joueurs} joueurs"
                     if jeu.max_joueurs < 99 else f"a partir de {jeu.min_joueurs} joueurs")
            await diffuser(code_salon, {"type": "erreur",
                                        "message": f"{jeu.titre} se joue {borne} ({presents} présents)."})
            return
        if salon.get("jeu") != nom:
            await terminer_jeu(code_salon, "remplace")
    avant = salon.get("etat")
    if joueur is not None:
        # Qui a lance (l hote du Gribouillophone) ; les autres jeux l ignorent.
        message = {**message, "_par": joueur.get("nom")}
    niveau = None if grande_soiree else message.get("niveau")
    doses = doses_du_niveau(nom, niveau, sum(1 for j in salon["joueurs"] if not j.get("parti")))
    if doses is not None and "doses" not in message:
        message = {**message, "doses": doses}
    await jeu.demarrer(code_salon, message)
    if salon.get("etat") is not None and salon.get("etat") is not avant and salon.get("jeu") == nom:
        salon["debut_jeu"] = time.time()
        noter_joue(salon, nom)
        await votes.annuler(code_salon)
        suivre_inactif(code_salon)
        # Les pages des AUTRES jeux ne comprennent pas le message de debut de
        # ce jeu : celui-ci leur dit lequel tourne et ou le rejoindre.
        await diffuser(code_salon, {"type": "salon_jeu", "jeu": nom, "titre": jeu.titre, "page": jeu.page,
                                    # Le niveau de gorgees de la table : chaque page le garde pour la suite.
                                    **({"niveau": niveau} if isinstance(niveau, str) and niveau in NIVEAUX else {})})


# =============================================================
# PROFILS, POINTS ET AMIS
# Tout est dans profils.py (moteur) et profils_routes.py (routes HTTP). Ici :
# ce qu ils ont besoin de savoir des salons. `signaler` leur passe les
# resultats, comme aux couches.
# =============================================================
profils = Profils()
albums = Albums()           # l album de chaque soiree (album.py)


def _table_active(table, jeu):
    salon = salons.get(table)
    return salon is not None and salon.get("jeu") == jeu and not personne_a_table(salon)


def _soiree_ouverte(code):
    code = normaliser_code(code) if isinstance(code, str) else None
    return soiree_de(code) if code and soiree_existe(soiree_de(code)) else None


def _ou_est(soiree, nom):
    """La table d un joueur et le jeu qui y tourne ; None si la soiree n existe plus."""
    if not soiree_existe(soiree):
        return None
    for code in tables_de(soiree):
        salon = salons[code]
        if any(meme_prenom(j["nom"], nom) and not j.get("parti") for j in salon["joueurs"]):
            return {"table": code, "jeu": salon.get("jeu") or salon.get("choix")}
    return {"table": None, "jeu": None}


app.include_router(creer_routes(profils, _ip_requete, nettoyer_prenom, _soiree_ouverte, _ou_est))


# =============================================================
# SIGNALEMENTS « Ça bugue » ET « Trop long »
# Tout est dans signalements.py ; ici, ce qu il a besoin de savoir des salons.
# =============================================================
signalements = Signalements()
TITRES_PARALLELES = {"enquete": "L'Enquête", "bingo": "Le Bingo"}


def _titre_jeu(jeu):
    return JEUX[jeu].titre if jeu in JEUX else TITRES_PARALLELES.get(jeu)


def _contexte_signalement(table, jeu):
    """Ou en est la partie au moment de l appui. {} pour l Enquete, le Bingo ou une salle d attente."""
    salon = salons.get(table)
    if salon is None or salon.get("jeu") != jeu or salon.get("etat") is None:
        return {}
    debut = salon.get("debut_jeu")
    phase = salon["etat"].get("phase")
    return {"partie": debut, "depuis": round(time.time() - debut) if debut else None,
            "phase": phase if isinstance(phase, str) else None,
            "joueurs": sum(1 for j in salon["joueurs"] if not j.get("parti"))}


def _signalement_en_cours(table, partie):
    salon = salons.get(table)
    return (salon is not None and salon.get("etat") is not None and salon.get("debut_jeu") == partie
            and not _partie_finie(salon))


app.include_router(routes_signalements(
    signalements, _ip_requete, nettoyer_prenom, normaliser_code, _titre_jeu, _contexte_signalement,
    _signalement_en_cours, lambda: (stock, base_muette)))


# =============================================================
# COUCHES PARALLELES (l Enquete...) ET SAUVEGARDE
# Voir couches.py. Les couches vivent a cote des salons, attachees au code :
# un salon libere (tout le monde parti un moment) ne les efface pas.
# =============================================================

couches = {}            # code de SOIREE -> {prefixe: Couche}
_minuteurs_couches = {}  # (code, prefixe) -> tache
stock = None
sauvegarde = None


def _noms_presents(soiree):
    """Les presents de TOUTES les tables de la soiree."""
    noms = []
    for code in tables_de(soiree):
        # Sans les bots : l Enquete ne doit pas en faire des suspects.
        noms += [j["nom"] for j in salons[code]["joueurs"] if not j.get("parti") and not j.get("bot")]
    return noms


def _partie_finie(salon):
    """Vrai si le jeu de la table est termine (ecran de fin, avant « Rejouer »)."""
    jeu = JEUX.get(salon.get("jeu"))
    return bool(jeu and salon.get("etat") is not None and jeu.peut_relancer(salon["etat"]))


def avec_bots(salon):
    """Vrai si un bot a joue cette partie, meme parti depuis : elle ne rapporte aucun point."""
    return any(j.get("bot") for j in salon["joueurs"])


def _tables(soiree):
    return [{"code": c, "numero": numero_table(c), "jeu": salons[c].get("jeu"),
             "attente": salons[c].get("choix") if salons[c].get("etat") is None else None,
             "fini": _partie_finie(salons[c]),
             "bots": avec_bots(salons[c]),
             "joueurs": [j["nom"] for j in salons[c]["joueurs"] if not j.get("parti")]}
            for c in tables_de(soiree)]


# --- Connexions « soiree » (/ws-soiree) ---
# Distinctes des places aux tables : la page de l Enquete s ouvre par-dessus
# un jeu sans lui prendre sa connexion. Un prenom = une connexion soiree
# (la plus recente gagne, l ancienne est prevenue comme pour un onglet en
# double). Les couches parlent aux joueurs par ici.
# Une connexion par prenom ET par page (?page=bingo) : l Enquete et le Bingo
# ouverts en meme temps ne s ejectent pas ; le meme prenom deux fois sur la
# meme page, si (onglet en double).
abonnes_soirees = {}    # soiree -> {cle du prenom + "|" + page: {"nom", "cle", "page", "ws"}}
_verrous_soirees = {}


def cle_prenom(nom):
    return " ".join(nom.split()).casefold()


def verrou_soiree(soiree):
    """Un verrou par soiree pour les couches (pris APRES celui d une table, jamais avant)."""
    v = _verrous_soirees.get(soiree)
    if v is None:
        v = _verrous_soirees[soiree] = asyncio.Lock()
    return v


def _abonnes(soiree):
    """Les prenoms ayant au moins une connexion soiree ouverte (une fois chacun)."""
    vus = {}
    for a in abonnes_soirees.get(soiree, {}).values():
        vus.setdefault(a["cle"], a["nom"])
    return list(vus.values())


async def diffuser_soiree(soiree, message):
    for a in list(abonnes_soirees.get(soiree, {}).values()):
        await envoyer(a, message)


async def envoyer_nom(soiree, nom, message):
    """A toutes les connexions soiree de ce prenom (une par page ouverte)."""
    k = cle_prenom(nom)
    for a in [a for a in abonnes_soirees.get(soiree, {}).values() if a["cle"] == k]:
        await envoyer(a, message)


async def alerter_tables(soiree, noms, alerte):
    """
    Une couche previent des joueurs a leur place a TABLE, par-dessus leur jeu :
    leur page de l Enquete ou du Bingo n est souvent pas ouverte (« soiree_alerte »).
    """
    cles = {cle_prenom(n) for n in noms}
    for code in tables_de(soiree):
        for j in list(salons[code]["joueurs"]) if code in salons else []:
            if cle_prenom(j["nom"]) in cles and not j.get("bot"):
                await envoyer(j, alerte)


def _contexte(soiree, couche):
    return Contexte(
        soiree,
        diffuser=lambda m: diffuser_soiree(soiree, m),
        envoyer_nom=lambda nom, m: envoyer_nom(soiree, nom, m),
        noms_presents=lambda: _noms_presents(soiree),
        abonnes=lambda: _abonnes(soiree),
        tables=lambda: _tables(soiree),
        sauvegarder=lambda: _sauvegarder_couche(soiree, couche),
        maintenant=time.time,
        couche=lambda prefixe: couches.get(soiree, {}).get(prefixe),
        gorgees_ailleurs=lambda nom, t: _gorgees_ailleurs(soiree, couche, nom, t),
        presents=lambda: [p["nom"] for p in presents_soiree(soiree, _tables(soiree))],
        alerter=lambda noms, alerte: alerter_tables(soiree, noms, alerte),
        regie=regie,
        raconter=lambda etat, evenements: albums.grande_soiree(soiree, etat, evenements),
    )


# --- Grande Soiree (couche « gs ») : elle tient une table et y lance les jeux ---
SOIREE_TIENT = "La Grande Soirée est en cours à cette table : c'est elle qui enchaîne les jeux."


def _soiree_tient(code_salon):
    return soiree_qui_tient(couches.get(soiree_de(code_salon), {}), code_salon)


async def _dire_grande_soiree(soiree, methode, *args):
    """Previent la Grande Soiree, s il y en a une (sous le verrou de la table, jamais sous celui de la soiree)."""
    if "gs" not in couches.get(soiree, {}):
        return
    async with verrou_soiree(soiree):
        couche = couches.get(soiree, {}).get("gs")
        if couche is not None:
            await _appeler_couche(soiree, couche, getattr(couche, methode), *args)


async def grande_soiree_table(code_salon, joueur=None):
    """Une arrivee, un retour ou un depart a cette table. joueur : celui qui doit recevoir l etat."""
    await _dire_grande_soiree(soiree_de(code_salon), "table_change", code_salon, joueur)


regie = Regie(JEUX, lancer_jeu, terminer_jeu, _dire_grande_soiree)


def _gorgees_ailleurs(soiree, couche, nom, maintenant):
    """Plafond commun : gorgees bues dans l heure dans les autres couches de la soiree."""
    total = 0
    for autre in list(couches.get(soiree, {}).values()):
        if autre is not couche:
            try:
                total += autre.gorgees_heure(nom, maintenant) or 0
            except Exception:
                journal.exception("Compteur de gorgees de la couche %s", autre.prefixe)
    return total


def _cle_couche(code_salon, prefixe):
    return f"couche:{code_salon}:{prefixe}"


def _sauvegarder_couche(code_salon, couche):
    if sauvegarde is None:
        return
    def produire():
        if couche.terminee():
            return None
        return {"type": couche.prefixe, "donnees": couche.exporter()}
    sauvegarde.marquer(_cle_couche(code_salon, couche.prefixe), produire)


def _apres_couche(code_salon, couche):
    """Apres chaque appel a une couche : sauvegarde, minuteur, nettoyage."""
    _sauvegarder_couche(code_salon, couche)
    cle = (code_salon, couche.prefixe)
    ancien = _minuteurs_couches.pop(cle, None)
    if ancien is not None and not ancien.done() and ancien is not asyncio.current_task():
        ancien.cancel()
    if couche.terminee():
        par_code = couches.get(code_salon, {})
        if par_code.get(couche.prefixe) is couche:
            del par_code[couche.prefixe]
        if not par_code:
            couches.pop(code_salon, None)
        return
    echeance = couche.prochaine_echeance()
    if echeance is not None:
        _minuteurs_couches[cle] = asyncio.ensure_future(_minuteur_couche(code_salon, couche, echeance))


async def _minuteur_couche(code_salon, couche, echeance):
    await asyncio.sleep(max(0.0, echeance - time.time()) + 0.05)
    if couches.get(code_salon, {}).get(couche.prefixe) is not couche:
        return
    async with verrou_soiree(code_salon):
        if couches.get(code_salon, {}).get(couche.prefixe) is couche:
            await _appeler_couche(code_salon, couche, couche.echeance)


async def _appeler_couche(code_salon, couche, methode, *args):
    """Une couche ne fait jamais planter un jeu : ses erreurs sont journalisees."""
    try:
        await methode(_contexte(code_salon, couche), *args)
    except Exception:
        journal.exception("Erreur de la couche %s dans le salon %s", couche.prefixe, code_salon)
    _apres_couche(code_salon, couche)


async def couche_action(code_salon, nom, message):
    """Un message "<prefixe>_..." d un joueur (code_salon : code de la SOIREE)."""
    async with verrou_soiree(code_salon):
        await _couche_action(code_salon, nom, message)


async def _couche_action(code_salon, nom, message):
    avant = sorted(couches.get(code_salon, {}))
    await _couche_action_brute(code_salon, nom, message)
    apres = sorted(couches.get(code_salon, {}))
    if apres != avant:
        # Une couche vient d etre creee ou de se terminer : tous les abonnes
        # de la soiree doivent le savoir, pas seulement celui qui a agi.
        await diffuser_soiree(code_salon, {"type": "soiree_couches", "soiree": code_salon, "couches": apres})


async def _couche_action_brute(code_salon, nom, message):
    prefixe = message["type"].split("_", 1)[0]
    couche = couches.get(code_salon, {}).get(prefixe)
    if couche is None:
        # Pas encore de couche de ce type dans la soiree : seule sa classe
        # decide si ce message en cree une (ex. l hote lance l Enquete).
        classe = TYPES_COUCHES[prefixe]
        if base_muette and prefixe == "rcp":
            # Un tirage existe peut-etre deja dans la base : n en creer aucun par-dessus.
            await envoyer_nom(code_salon, nom, {
                "type": "rcp_erreur",
                "message": "Le serveur n'a pas encore retrouvé ses sauvegardes : réessaie dans une minute."})
            return
        try:
            couche = await classe.creer(code_salon, nom, message)
        except Exception:
            journal.exception("Creation de la couche %s ratee dans %s", prefixe, code_salon)
            couche = None
        if couche is None:
            return
        couches.setdefault(code_salon, {})[prefixe] = couche
    await _appeler_couche(code_salon, couche, couche.action, nom, message)


async def couches_arrivee(soiree, nom):
    """Un joueur ouvre sa connexion soiree : chaque couche lui envoie ce qu il doit voir."""
    async with verrou_soiree(soiree):
        await diffuser_soiree_nom(soiree, nom)
        for couche in list(couches.get(soiree, {}).values()):
            await _appeler_couche(soiree, couche, couche.arrivee, nom)


async def diffuser_soiree_nom(soiree, nom):
    await envoyer_nom(soiree, nom, {"type": "soiree_couches", "soiree": soiree,
                                    "couches": sorted(couches.get(soiree, {}))})


async def signaler(code_salon, jeu, type_evt, gagnants=(), perdants=(), details=None):
    """
    Point d entree UNIQUE par lequel les jeux annoncent leurs resultats aux
    couches (fin de manche, victoire, fin de jeu). Les jeux ne savent pas
    qui ecoute ; sans couche active, ca ne fait rien. Les couches sont celles
    de la soiree : une victoire a n importe quelle table compte.
    """
    table = code_salon
    code_salon = soiree_de(code_salon)
    salon = salons.get(table)
    if salon is not None:
        await annoncer_resultat(table, salon, jeu, type_evt, gagnants, perdants, details or {})
    try:
        profils.resultat(table, salon, jeu, type_evt, gagnants, perdants, details or {})
    except Exception:
        journal.exception("Points de la table %s", table)
    try:
        albums.evenement(table, salon, jeu, type_evt, gagnants, perdants, details)
        albums.classer(code_salon, profils.classement_soiree(code_salon))
    except Exception:
        journal.exception("Album de la table %s", table)
    if not couches.get(code_salon):
        return
    async with verrou_soiree(code_salon):
        await _signaler(code_salon, salon, table, jeu, type_evt, gagnants, perdants, details)


# Les jeux (jeux/*.py) annoncent leurs resultats par cette fonction.
brancher_signal(signaler)


async def annoncer_resultat(table, salon, jeu, type_evt, gagnants, perdants, details):
    """
    Annonce a la table qui a perdu (et gagne), pour l animation de defaite
    sur les telephones (commun/soiree.js). Un seul message pour tous les jeux :
    - perdants donnes par le jeu (Kinito : le perdant de la manche) ;
    - fin de partie (victoire) : tous ceux qui ne gagnent pas ;
    - Buckshot : ceux qui boivent le plus sur la manche.
    """
    presents = [j["nom"] for j in salon["joueurs"] if not j.get("parti")]
    gorgees = {}
    notes = {}
    perdus = list(perdants)
    if not perdus and type_evt == "victoire" and gagnants:
        g = {cle_prenom(n) for n in gagnants}
        perdus = [n for n in presents if cle_prenom(n) not in g]
    if not perdus and jeu == "buckshot" and type_evt == "manche":
        par = {n: v for n, v in (details.get("gorgees") or {}).items() if v}
        if par:
            pire = max(par.values())
            perdus = [n for n, v in par.items() if v == pire]
            gorgees = par
    if jeu == "kinito" and perdus:
        paris = details.get("paris") or []
        gorgees = {perdus[0]: details.get("gorgees")}      # None : cul sec
        gorgees.update({p["nom"]: 1 for p in paris if not p["gagne"]})
        notes = {p["nom"]: "donne 1 gorgée" for p in paris if p["gagne"]}
    elif jeu != "buckshot" and isinstance(details.get("gorgees"), dict):
        # Gorgees a boire maintenant, par prenom (Undercover : les perdants).
        gorgees = {n: v for n, v in details["gorgees"].items() if v is None or (isinstance(v, int) and v > 0)}
    if not perdus:
        return
    # Le temps que la page joue sa revelation (les des du Kinito), en ms.
    plus = {"delai": details["delai"]} if details.get("delai") else {}
    if notes:
        plus["notes"] = notes      # a cote du prenom de ceux qui ne boivent pas
    try:
        # « joueurs » : toute la table, pour que l ecran de resultat (le meme
        # chez tous) liste aussi ceux qui ne boivent pas.
        await diffuser(table, {"type": "table_resultat", "jeu": jeu, "evt": type_evt, "gagnants": list(gagnants),
                               "perdants": perdus, "gorgees": gorgees, "joueurs": presents, **plus})
    except Exception:
        journal.exception("Annonce du resultat a la table %s", table)


async def _signaler(code_salon, salon, table, jeu, type_evt, gagnants, perdants, details):
    evenement = {
        "jeu": jeu, "type": type_evt, "table": table,
        "joueurs": [j["nom"] for j in salon["joueurs"] if not j.get("parti")] if salon else [],
        "gagnants": list(gagnants), "perdants": list(perdants),
        "details": details or {},
        "bots": bool(salon) and avec_bots(salon),
    }
    for couche in list(couches.get(code_salon, {}).values()):
        await _appeler_couche(code_salon, couche, couche.evenement_jeu, evenement)


# Vrai tant que la base prevue (DATABASE_URL) n a pas pu etre relue : des soirees
# sauvegardees (le tirage des recipients) existent peut-etre sans qu on les voie.
base_muette = False
_reprise_base = None
REESSAI_BASE = 10           # secondes entre deux essais


async def demarrage(stockage=None):
    """Au lancement du serveur : ouvre le stockage et recharge les couches en cours."""
    global stock, sauvegarde, base_muette, _reprise_base
    prevue = stockage is None and bool(os.environ.get("DATABASE_URL", "").strip())
    stock = stockage if stockage is not None else await creer_stockage()
    sauvegarde = Sauvegarde(stock)
    signalements.brancher(sauvegarde)
    if _reprise_base is not None:
        _reprise_base.cancel()
        _reprise_base = None
    lues = await _recharger_couches(stock)
    base_muette = (not await profils.charger(stock, sauvegarde) or not await albums.charger(stock, sauvegarde, prevue)
                   or lues is None or (prevue and not stock.durable))
    if base_muette:
        _reprise_base = asyncio.ensure_future(_retrouver_base())


async def _recharger_couches(source):
    """
    Importe les couches sauvegardees, sans toucher a celles deja en memoire.
    Rend les soirees retrouvees, ou None si la base n a pas repondu.
    """
    try:
        lignes = await source.lister("couche:")
    except Exception:
        journal.exception("Lecture des couches sauvegardees impossible")
        return None
    retrouvees = set()
    for cle, valeur in lignes:
        try:
            _, code, prefixe = cle.split(":", 2)
            classe = TYPES_COUCHES.get(prefixe)
            if classe is None or prefixe in couches.get(code, {}):
                continue
            couche = classe.importer(code, valeur["donnees"])
            couches.setdefault(code, {})[prefixe] = couche
            _apres_couche(code, couche)
            retrouvees.add(code)
        except Exception:
            journal.exception("Couche sauvegardee illisible : %s", cle)
    return retrouvees


async def _retrouver_base():
    """
    La base n a pas repondu au demarrage (Neon en veille, coupure) : on reessaie
    jusqu a la retrouver. Avant, le serveur restait en memoire jusqu a son
    prochain redemarrage, et un tirage deja fait semblait ne plus exister.
    """
    global stock, base_muette
    while base_muette:
        await asyncio.sleep(REESSAI_BASE)
        source = stock if stock.durable else await creer_stockage()
        if not source.durable:
            continue
        retrouvees = await _recharger_couches(source)
        if (retrouvees is None or not await profils.charger(source, sauvegarde)
                or not await albums.charger(source, sauvegarde, True)):
            if source is not stock:
                await source.fermer()
            continue
        stock = sauvegarde.stockage = source
        base_muette = False
        signalements.brancher(sauvegarde)
        for code, par_code in list(couches.items()):
            for couche in par_code.values():
                _sauvegarder_couche(code, couche)
        # Les pages deja ouvertes voient reapparaitre leur Enquete, Bingo ou tirage.
        for code in retrouvees:
            for nom in _abonnes(code):
                await couches_arrivee(code, nom)


async def arret():
    """A l arret (redeploiement) : la derniere sauvegarde part avant de couper."""
    if _reprise_base is not None:
        _reprise_base.cancel()
    if sauvegarde is not None:
        profils.tout_solder()       # Kinito, Buckshot, Casino : les comptes en cours
        ranger_albums()
        await sauvegarde.vider()
    if stock is not None:
        await stock.fermer()


async def abonner(soiree, nom, ws, page=""):
    """Ouvre la connexion soiree d un joueur (sur la meme page, la plus recente remplace l ancienne)."""
    k = cle_prenom(nom) + "|" + page
    entree = {"nom": nom, "cle": cle_prenom(nom), "page": page, "k": k, "ws": ws, "parti": False}
    ancien = abonnes_soirees.setdefault(soiree, {}).get(k)
    abonnes_soirees[soiree][k] = entree
    if ancien is not None and ancien["ws"] is not ws:
        try:
            await asyncio.wait_for(ancien["ws"].send_text('{"type":"remplace"}'), 1)
        except Exception:
            pass
        asyncio.ensure_future(fermer(ancien["ws"], 4002))
    await couches_arrivee(soiree, nom)
    return entree


def desabonner(soiree, entree):
    par_nom = abonnes_soirees.get(soiree, {})
    k = entree["k"]
    if par_nom.get(k) is entree:
        del par_nom[k]
    if not par_nom:
        abonnes_soirees.pop(soiree, None)


@app.websocket("/ws-soiree/{code}/{nom_joueur}")
async def websocket_soiree(ws: WebSocket, code: str, nom_joueur: str, page: str = ""):
    """
    Connexion « soiree » d un joueur : celle des couches paralleles (l Enquete),
    a cote de sa place a une table. Messages "<prefixe>_..." et battements de
    coeur ; rien d autre.
    """
    code = normaliser_code(code)
    if code is None:
        await ws.close(4004)
        return
    admise, ip = admettre_connexion(ws, code)
    if not admise:
        await ws.close(1013)
        return
    try:
        await connexion_soiree(ws, code, nom_joueur, page if PAGE_SOIREE.fullmatch(page or "") else "")
    finally:
        connexions_ip.sortir(ip)


PAGE_SOIREE = re.compile(r"[a-z]{0,12}")


async def connexion_soiree(ws, code, nom_joueur, page=""):
    await ws.accept()
    soiree = soiree_de(code)
    nom = nettoyer_prenom(nom_joueur) or "Joueur"
    entree = await abonner(soiree, nom, ws, page)
    try:
        debit = Debit(DEBIT_MESSAGES, RAFALE_MESSAGES)
        async for brut in ws.iter_text():
            if len(brut) > TAILLE_MAX_MESSAGE:
                journal.warning("Message trop gros (%d) dans la soiree %s", len(brut), soiree)
                await fermer(ws, 1009)
                break
            if not debit.accepter():
                if debit.refus_de_suite >= REFUS_AVANT_COUPURE:
                    journal.warning("Inondation de messages dans la soiree %s", soiree)
                    await fermer(ws, 1008)
                    break
                continue
            message = lire_message(brut)
            if message is None or not isinstance(message.get("type"), str):
                continue
            if message["type"] == "ping":
                try:
                    await asyncio.wait_for(ws.send_text('{"type":"pong"}'), DELAI_ENVOI)
                except Exception:
                    pass
                continue
            if abonnes_soirees.get(soiree, {}).get(entree["k"]) is not entree:
                continue        # remplacee par une connexion plus recente
            if message["type"].split("_", 1)[0] in TYPES_COUCHES:
                try:
                    await couche_action(soiree, nom, {k: v for k, v in message.items() if k != "_table"})
                except Exception:
                    journal.exception("Erreur couche %r dans la soiree %s", message["type"], soiree)
            elif message["type"] == "soiree_etat":
                await couches_arrivee(soiree, nom)
    except Exception:
        pass
    finally:
        desabonner(soiree, entree)


# =============================================================
# ENDPOINT HTTP : creer un salon
# Les joueurs font une requete HTTP pour obtenir un code de salon.
# =============================================================

# =============================================================
# BOTS (mode test du pseudo Admin01)
# Un pseudo de test assis a une table peut y ajouter des bots : des joueurs
# que le serveur fait jouer tout seuls. Pour les jeux, ce sont des joueurs
# comme les autres (une place, un index) ; leur « connexion » est un faux
# WebSocket qui reveille leur boucle de reflexion a chaque message. Les
# decisions sont dans bots.py (un cerveau par jeu). Un jeu sans cerveau :
# le bot reste assis sans jouer (les minuteurs du jeu jouent pour lui).
# =============================================================
PSEUDOS_TEST = ("admin01",)
BOT_TICK = 1.5            # le bot revoit la table au moins toutes les 1,5 s
BOT_PAUSE_ERREUR = 3.0    # apres un refus du jeu, il ne reessaie pas tout de suite


def est_pseudo_test(nom):
    return " ".join((nom or "").split()).casefold() in PSEUDOS_TEST


class WsBot:
    """La connexion d un bot : garde ses messages et reveille sa boucle."""
    query_params = {}

    def __init__(self):
        self.reveil = asyncio.Event()
        self.recus = []

    async def send_text(self, texte):
        try:
            self.recus.append(json.loads(texte))
        except ValueError:
            return
        del self.recus[:-200]
        self.reveil.set()

    async def close(self, code=1000):
        pass


def humain_test_assis(salon, par):
    return any(meme_prenom(j["nom"], par) and not j.get("parti") and not j.get("bot")
               for j in salon["joueurs"])


def prenom_bot(code_salon):
    """Un prenom de bot libre dans toute la soiree (un prenom = une table)."""
    pris = {" ".join(j["nom"].split()).casefold()
            for c in tables_de(soiree_de(code_salon)) for j in salons[c]["joueurs"]}
    libres = [p for p in bots.PRENOMS if ("bot " + p).casefold() not in pris]
    if libres:
        return "Bot " + random.choice(libres)
    k = 2
    while f"bot {k}" in pris:
        k += 1
    return f"Bot {k}"


async def ajouter_bot(code_salon):
    """A appeler sous le verrou du salon. Rend le bot, ou None (table pleine)."""
    salon = salons[code_salon]
    if len(salon["joueurs"]) >= PLACES_MAX:
        return None
    ws = WsBot()
    joueur = {
        "nom": prenom_bot(code_salon),
        "ws": ws,
        "index": len(salon["joueurs"]),
        "jeton": secrets.token_hex(16),
        "parti": False,
        "vu": time.time(),
        "battement": False,
        "bot": True,
    }
    salon["joueurs"].append(joueur)
    arrivee_en_partie(salon, joueur)
    await diffuser(code_salon, {
        "type": "joueur_rejoint",
        "nom": joueur["nom"],
        "retour": False,
        "joueurs": [j["nom"] for j in salon["joueurs"]],
    })
    await envoyer_indices(code_salon)
    await envoyer_instantane(code_salon, joueur, complet=True, nouveau=True)
    await grande_soiree_table(code_salon, joueur)
    joueur["tache"] = asyncio.ensure_future(vie_bot(code_salon, salon, joueur))
    return joueur


async def retirer_bot(code_salon, joueur):
    """A appeler sous le verrou du salon : le bot quitte la table comme un joueur."""
    joueur["retire"] = True
    await depart(code_salon, joueur, joueur.get("ws"))
    t = joueur.get("tache")
    if t is not None and not t.done() and t is not asyncio.current_task():
        t.cancel()


async def vie_bot(code_salon, salon, joueur):
    """La boucle d un bot : il regarde la table, reflechit, joue."""
    ws = joueur["ws"]
    mem = {"vus": []}

    def toujours_la():
        return (salons.get(code_salon) is salon and joueur in salon["joueurs"]
                and not joueur.get("parti") and not joueur.get("retire"))

    def reflechir():
        jeu = salon.get("jeu")
        etat = salon.get("etat")
        observer = bots.OBSERVATEURS.get(jeu)
        for m in ws.recus:
            if m.get("type") == "erreur":
                mem["erreur"] = time.time()
            if observer is not None:
                observer(mem, m)
        mem["vus"] = ws.recus
        ws.recus = []
        cerveau = bots.CERVEAUX.get(jeu)
        if etat is None or cerveau is None or personne_a_table(salon):
            return None
        if time.time() - mem.get("erreur", 0) < BOT_PAUSE_ERREUR:
            return None
        try:
            return cerveau(etat, joueur["index"], mem)
        except Exception:
            journal.exception("Bot %s (%s) : erreur de reflexion", joueur["nom"], jeu)
            mem["erreur"] = time.time()
            return None

    while toujours_la():
        try:
            await asyncio.wait_for(ws.reveil.wait(), BOT_TICK)
        except asyncio.TimeoutError:
            pass
        ws.reveil.clear()
        if not toujours_la():
            return
        action = reflechir()
        if not action:
            continue
        delai = max(0.0, float(action.get("_delai", 1.0)))
        # Mini-jeux : pendant qu il « joue », le bot montre ou il en est (_pendant, voir bots.py).
        pas = max(1, int(delai / 1.3)) if "_pendant" in action else 1
        for k in range(1, pas + 1):
            await asyncio.sleep(delai / pas)
            if not toujours_la():
                return
            if k < pas:
                async with verrou(salon):
                    vu = action["_pendant"](k / pas)
                    if vu and toujours_la() and salon.get("etat") is not None:
                        await traiter_message(code_salon, joueur, vu)
        if not toujours_la():
            return
        async with verrou(salon):
            if not toujours_la():
                return
            # L etat a pu changer pendant la reflexion : on revoit la table.
            action = reflechir()
            if not action:
                continue
            action = {k: v for k, v in action.items() if not k.startswith("_")}
            joueur["actions"] = joueur.get("actions", 0) + 1
            try:
                await traiter_message(code_salon, joueur, action)
            except Exception:
                journal.exception("Bot %s : action %r refusee", joueur["nom"], action.get("type"))
                mem["erreur"] = time.time()


def _salon_test(code, par):
    """Le salon si un pseudo de test y est assis, sinon une reponse d erreur."""
    code = (code or "").upper()
    salon = salons.get(code)
    if salon is None or not est_pseudo_test(par) or not humain_test_assis(salon, par):
        return None, JSONResponse({"detail": "Réservé au mode test, assis à cette table."}, status_code=403)
    return salon, None


def _liste_bots(salon):
    return {"bots": [j["nom"] for j in salon["joueurs"] if j.get("bot") and not j.get("parti")],
            "bots_jeux": sorted(bots.CERVEAUX), "jeu": salon.get("jeu")}


@app.get("/salon/{code}/bots/ajouter")
async def route_ajouter_bot(code: str, par: str = ""):
    salon, refus = _salon_test(code, par)
    if refus:
        return refus
    async with verrou(salon):
        if salons.get(code.upper()) is not salon:
            return JSONResponse({"detail": "Table fermée."}, status_code=404)
        bot = await ajouter_bot(code.upper())
    if bot is None:
        return JSONResponse({"detail": f"Table complète ({PLACES_MAX} places)."}, status_code=409)
    return {"ajoute": bot["nom"], **_liste_bots(salon)}


@app.get("/salon/{code}/bots/retirer")
async def route_retirer_bot(code: str, par: str = "", nom: str = ""):
    salon, refus = _salon_test(code, par)
    if refus:
        return refus
    async with verrou(salon):
        for j in list(salon["joueurs"]):
            if j.get("bot") and not j.get("parti") and meme_prenom(j["nom"], nom):
                await retirer_bot(code.upper(), j)
                break
    return _liste_bots(salon)


@app.get("/creer-salon")
async def creer_salon(request: Request = None):
    """Cree un nouveau salon vide et retourne son code."""
    if not creations_ip.autoriser(_ip_requete(request)):
        return JSONResponse({"detail": "Trop de soirées créées, réessaie dans une minute."}, status_code=429)
    if salons_pleins():
        return refus_plein()
    code = generer_code()
    salons[code] = nouveau_salon()
    return {"code": code}


@app.get("/salon/{code}")
async def info_salon(code: str, request: Request = None):
    """Retourne les infos d une table (pour verifier qu elle existe)."""
    code = code.upper()
    if deviner_bloque(_ip_requete(request), code):
        return {"existe": False}
    if code not in salons and not (code == soiree_de(code) and soiree_existe(code)):
        return {"existe": False}
    salon = salons.get(code) or nouveau_salon()
    jeu = JEUX.get(salon["jeu"])
    return {
        "existe": True,
        "joueurs": [j["nom"] for j in salon["joueurs"]],
        "jeu": salon["jeu"],
        "page": jeu.page if jeu else None,
        # Depuis combien de secondes le jeu tourne, et s il est fini : la
        # confirmation de remplacement le dit (« en cours depuis 32 min »).
        "depuis": round(time.time() - salon["debut_jeu"]) if salon.get("etat") is not None and salon.get("debut_jeu") else None,
        "fini": _partie_finie(salon),
        "couches": sorted(couches.get(soiree_de(code), {})),
        "bots": [j["nom"] for j in salon["joueurs"] if j.get("bot") and not j.get("parti")],
        "bots_jeux": sorted(bots.CERVEAUX),
    }


# --- Qui est dans la soiree ---
# L accueil n a pas de connexion permanente : il relit l etat de la soiree
# toutes les quelques secondes en donnant son prenom (?nom=), ce qui le
# compte present. S y ajoutent les joueurs assis aux tables et ceux qui ont
# l Enquete ouverte (connexion soiree).
presences_accueil = {}    # soiree -> {cle du prenom: {"nom", "vu", "arrive"}}
PRESENCE_ACCUEIL = 30     # secondes sans nouvelles avant de ne plus compter


def presents_soiree(soiree, tables):
    maintenant = time.time()
    vus = presences_accueil.get(soiree, {})
    for k in [k for k, v in vus.items() if maintenant - v["vu"] > 4 * PRESENCE_ACCUEIL]:
        del vus[k]
    out = {}
    codes = {t["code"] for t in tables}
    for t in tables:
        for nom in t["joueurs"]:
            out.setdefault(cle_prenom(nom), {"nom": nom, "ou": "Table " + str(t["numero"]) + (" · " + t["titre"] if t.get("titre") else ""),
                                             "table": t["code"]})
    for a in abonnes_soirees.get(soiree, {}).values():
        out.setdefault(cle_prenom(a["nom"]), {"nom": a["nom"], "ou": {"bingo": "Bingo", "tirage": "Tirage 🎁"}.get(a.get("page"), "Enquête"),
                                              "table": None})
    for k, v in vus.items():
        if maintenant - v["vu"] <= PRESENCE_ACCUEIL:
            # Sur l accueil : sa table (en salle d attente) si elle existe encore
            table = v.get("table") if v.get("table") in codes else None
            out.setdefault(k, {"nom": v["nom"], "ou": "Accueil", "table": table})
    return sorted(out.values(), key=lambda x: x["nom"].casefold())


def _couches_en_cours(soiree):
    """Les couches lancees et pas finies (les onglets 🔍 / 🎯 des jeux ne montrent qu elles)."""
    out = []
    for prefixe, couche in sorted(couches.get(soiree, {}).items()):
        try:
            if couche.en_cours():
                out.append(prefixe)
        except Exception:
            journal.exception("Couche %s : en_cours()", prefixe)
    return out


def _couches_finies(soiree):
    """Les couches finies depuis peu : prefixe -> {"id", "texte"} (leur onglet reste dans les jeux, avec le resultat)."""
    out = {}
    for prefixe, couche in list(couches.get(soiree, {}).items()):
        fin = couche.fin_recente(time.time())
        if fin:
            out[prefixe] = fin
    return out


@app.get("/soiree/{code}")
async def info_soiree(code: str, nom: str = "", table: str = "", request: Request = None):
    """La soiree : ses tables (jeu, joueurs presents), ses couches et qui est la."""
    code = soiree_de(code.upper())
    if deviner_bloque(_ip_requete(request), code) or not soiree_existe(code):
        return {"existe": False}
    nom = nettoyer_prenom(nom)
    if nom:
        vus = presences_accueil.setdefault(code, {})
        k = cle_prenom(nom)
        vus[k] = {"nom": nom, "vu": time.time(), "arrive": vus.get(k, {}).get("arrive", time.time()),
                  "table": table.upper() if soiree_de(table.upper()) == code else None}
    tables = []
    for t in _tables(code):
        jeu = JEUX.get(t["jeu"])
        t["titre"] = jeu.titre if jeu else None
        t["page"] = jeu.page if jeu else None
        tables.append(t)
    return {"existe": True, "code": code, "tables": tables, "couches": sorted(couches.get(code, {})),
            "couches_en_cours": _couches_en_cours(code),
            "couches_finies": _couches_finies(code),
            "presents": presents_soiree(code, tables),
            "jeux": {nom_jeu: [j.min_joueurs, j.max_joueurs] for nom_jeu, j in JEUX.items()},
            "badges": _badges_soiree(code), "grande_soiree": _resume_grande_soiree(code),
            "album": albums.lien(code)}


def _resume_grande_soiree(soiree):
    couche = couches.get(soiree, {}).get("gs")
    return couche.resume() if couche is not None else None


def _badges_soiree(soiree):
    """Metiers choisis au tirage des recipients (couche « rcp »), par prenom : purement visuels."""
    couche = couches.get(soiree, {}).get("rcp")
    try:
        return couche.badges() if couche is not None else {}
    except Exception:
        journal.exception("Badges de la soiree %s", soiree)
        return {}


@app.get("/album/{ident}")
async def lire_album(ident: str):
    """La page de l album (album.html). « attente » : la base ne repond pas encore, la page reessaie."""
    try:
        a = await albums.lire(ident)
    except Exception:
        journal.exception("Lecture d un album")
        return {"existe": False, "attente": True}
    if a is None:
        return {"existe": False}
    return {"existe": True, **vue_album(a, lambda jeu: JEUX[jeu].titre if jeu in JEUX else jeu)}


@app.get("/soiree/{code}/rouvrir")
async def rouvrir_soiree(code: str, request: Request = None):
    """
    Une soiree que le serveur ne connait plus (il a redemarre : les salons
    vivent en memoire) est rouverte sous le meme code, tables vides. Le code
    et le QR deja partages restent valables.
    """
    code = soiree_de(code.upper())
    if not (len(code) == 4 and code.isalpha() and code.isupper()):
        return {"existe": False}
    if not soiree_existe(code):
        if not creations_ip.autoriser(_ip_requete(request)):
            return JSONResponse({"detail": "Trop de soirées rouvertes, réessaie dans une minute."}, status_code=429)
        if salons_pleins():
            return refus_plein()
        salons[code] = nouveau_salon()
        return {"existe": True, "rouverte": True}
    return {"existe": True, "rouverte": False}


@app.get("/soiree/{code}/nouvelle-table")
async def nouvelle_table(code: str, request: Request = None):
    """Ouvre la prochaine table libre de la soiree (ABCD-2, ABCD-3...)."""
    # Meme controle que rouvrir : un code de travers (minuscules, trop long)
    # ne doit pas creer de table fantome a cote de la vraie soiree.
    code = soiree_de(code.upper())
    if not (len(code) == 4 and code.isalpha()):
        return {"existe": False}
    if not creations_ip.autoriser(_ip_requete(request)):
        return JSONResponse({"detail": "Trop de tables ouvertes, réessaie dans une minute."}, status_code=429)
    if salons_pleins():
        return refus_plein()
    if not soiree_existe(code):
        await rouvrir_soiree(code)
    if code not in salons:
        salons[code] = nouveau_salon()      # la table 1 avait ete liberee
        return {"existe": True, "code": code}
    for n in range(2, TABLES_MAX + 1):
        c = code_table(code, n)
        if c not in salons:
            salons[c] = nouveau_salon()
            return {"existe": True, "code": c}
    return {"existe": True, "code": None, "message": f"{TABLES_MAX} tables au plus par soirée."}


@app.get("/")
async def racine():
    """Page d accueil du serveur (pour verifier qu il tourne)."""
    return {
        "status": "Le serveur tourne",
        "salons_actifs": len(salons),
        "version": VERSION,
        "stockage": "postgres" if getattr(stock, "durable", False) else "memoire",
    }
