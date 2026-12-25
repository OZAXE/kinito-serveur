"""
Fabrique bombe_mots.txt.xz, la liste des mots acceptes par La Bombe.

Source : le dictionnaire orthographique francais de Grammalecte (Olivier R., licence MPL 2.0),
au format Hunspell, tel que publie sur npm :
    npm pack dictionary-fr && tar xzf dictionary-fr-*.tgz
    python tests/bombe_dictionnaire.py package/index.dic package/index.aff
Toutes les formes sont deployees (pluriels, feminins, conjugaisons), puis reduites comme une
reponse de joueur : minuscules sans accents, sans tiret ni apostrophe. Les noms propres
(ecrits avec une majuscule) sont laisses de cote. A relancer seulement pour changer de version.
"""
import lzma
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from bombe_mots import FICHIER, LONGUEUR_MAX, LONGUEUR_MIN, reduire  # noqa: E402


def drapeaux(texte):
    return [texte[i:i + 2] for i in range(0, len(texte), 2)]


def lire_affixes(chemin):
    """drapeau -> [(a enlever, a ajouter, drapeaux suivants, condition)] pour les suffixes."""
    regles = {}
    for ligne in open(chemin, encoding="utf-8"):
        m = ligne.split()
        if len(m) < 5 or m[0] != "SFX":
            continue
        ajout, _, suite = m[3].partition("/")
        regles.setdefault(m[1], []).append(("" if m[2] == "0" else m[2], "" if ajout == "0" else ajout,
                                            drapeaux(suite), re.compile(m[4] + "$")))
    return regles


def formes(mot, flags, regles, niveau=0):
    yield mot
    if niveau == 2:
        return
    for f in flags:
        for enleve, ajout, suite, condition in regles.get(f, ()):
            if mot.endswith(enleve) and condition.search(mot):
                yield from formes(mot[:len(mot) - len(enleve)] + ajout, suite, regles, niveau + 1)


def principal(dic, aff):
    regles = lire_affixes(aff)
    mots = set()
    with open(dic, encoding="utf-8") as f:
        next(f)
        for ligne in f:
            entree = ligne.split("\t")[0].split(" ")[0].strip()
            mot, _, flags = entree.partition("/")
            if mot != mot.lower():
                continue
            for forme in formes(mot, drapeaux(flags), regles):
                if re.search(r"[^\w'’-]|[\d_]", forme):
                    continue
                court = reduire(forme)
                if LONGUEUR_MIN <= len(court) <= LONGUEUR_MAX and court.isascii() and court.isalpha():
                    mots.add(court)
    texte = ("\n" + "\n".join(sorted(mots)) + "\n").encode("ascii")
    with open(FICHIER, "wb") as f:
        f.write(lzma.compress(texte, preset=9 | lzma.PRESET_EXTREME))
    print(len(mots), "mots,", len(texte), "octets,", os.path.getsize(FICHIER), "octets compresses")


if __name__ == "__main__":
    principal(sys.argv[1], sys.argv[2])
