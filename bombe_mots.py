"""
Les mots et les syllabes de La Bombe.

  - bombe_mots.txt.xz : toutes les formes du dictionnaire orthographique francais de
    Grammalecte (Olivier R., grammalecte.net, licence MPL 2.0 : https://mozilla.org/MPL/2.0/),
    deployees et mises sans accents par tests/bombe_dictionnaire.py.
  - bombe_syllabes.json : les syllabes par difficulte, avec quelques mots courants chacune,
    montres apres l explosion.

Les mots restent en memoire dans un seul bloc trie (5 Mo) ou l on cherche par
dichotomie : un ensemble Python en prendrait dix fois plus, trop pour Render.
"""
import json
import lzma
import os
import random
import unicodedata

_ICI = os.path.dirname(os.path.abspath(__file__))
FICHIER = os.path.join(_ICI, "bombe_mots.txt.xz")
LONGUEUR_MIN = 3
LONGUEUR_MAX = 30
SAISIE_MAX = 40         # ce qu un telephone peut envoyer

# Absents du dictionnaire, mais on les dira forcement a une soiree.
EN_PLUS = {m + p for p in ("", "s") for m in (
    "covid", "tiktok", "beerpong", "chouille", "wesh", "frero", "crush", "blindtest", "before", "streamer", "mezcal",
    "limoncello", "cointreau", "suze", "picon", "daiquiri", "cosmopolitan", "monaco", "cubi", "zythologue")}
_bloc = None            # b"\nabaissa\nabaissai\n...\n", lu a la premiere partie


def reduire(texte):
    """« Cœur-à-cœur » -> « coeuracoeur » : minuscules, ni accents, ni tirets, ni apostrophes, ni espaces."""
    texte = texte.lower().replace("œ", "oe").replace("æ", "ae")
    texte = unicodedata.normalize("NFD", texte)
    return "".join(c for c in texte if not unicodedata.combining(c) and c not in " -‐‑–'’ʼ.\u00a0")


def lisible(texte):
    """Ce que la table voit d une saisie : lettres, tirets et apostrophes, sans accents empiles."""
    texte = unicodedata.normalize("NFC", " ".join(texte[:SAISIE_MAX].split()).lower())
    return "".join(c for c in texte if c.isalnum() or c in " -'’")


def bloc():
    global _bloc
    if _bloc is None:
        with open(FICHIER, "rb") as f:
            _bloc = lzma.decompress(f.read())
    return _bloc


def existe(mot):
    """mot : deja reduit."""
    if not (LONGUEUR_MIN <= len(mot) <= LONGUEUR_MAX and mot.isascii() and mot.isalpha()):
        return False
    if mot in EN_PLUS:
        return True
    b, vise = bloc(), mot.encode("ascii")
    bas, haut = 0, len(b) - 1        # b[bas] et b[haut] sont des sauts de ligne
    while bas < haut:
        debut = b.rfind(b"\n", bas, (bas + haut) // 2 + 1)
        fin = b.find(b"\n", debut + 1)
        lu = b[debut + 1:fin]
        if lu == vise:
            return True
        if lu < vise:
            bas = fin
        else:
            haut = debut
    return False


def un_mot(syllabe, sauf=()):
    """Un mot au hasard qui contient la syllabe (pour les bots), ou None."""
    b, s = bloc(), syllabe.lower().encode("ascii")
    depart = random.randrange(len(b))
    for debut, limite in ((depart, len(b)), (0, depart)):
        k = b.find(s, debut, limite)
        while k >= 0:
            g, d = b.rfind(b"\n", 0, k), b.find(b"\n", k)
            mot = b[g + 1:d].decode("ascii")
            if len(mot) > len(syllabe) and mot not in sauf:
                return mot
            k = b.find(s, d, limite)
    return None


def _syllabes():
    with open(os.path.join(_ICI, "bombe_syllabes.json"), encoding="utf-8") as f:
        return {k: v for k, v in json.load(f).items() if not k.startswith("_")}


SYLLABES = _syllabes()
EXEMPLES = {s: mots for paquet in SYLLABES.values() for s, mots in paquet.items()}
