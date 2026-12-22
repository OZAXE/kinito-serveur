"""
Le serveur démarre-t-il comme sur Render ? Lance la commande exacte de render.yaml
(startCommand), sans base de données, puis vérifie GET / et la création d'un salon.
Usage : python tests/demarrage_essai.py
"""
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
DELAI = 30


def lire(url):
    with urllib.request.urlopen(url, timeout=5) as reponse:
        return json.loads(reponse.read())


def main():
    with open(os.path.join(RACINE, "render.yaml"), encoding="utf-8") as f:
        commande = re.search(r'startCommand:\s*"(.+)"', f.read()).group(1)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    # « python -m uvicorn » : le même programme, trouvé aussi sous Windows.
    mots = [sys.executable, "-m"] + shlex.split(commande.replace("$PORT", str(port)))
    # DATABASE_URL vide : jamais la vraie base. PYTHONUTF8 : accents du journal sous Windows.
    env = dict(os.environ, DATABASE_URL="", PYTHONUTF8="1")
    base = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryFile() as journal:
        serveur = subprocess.Popen(mots, cwd=RACINE, env=env, stdout=journal, stderr=journal)
        try:
            erreur, accueil, fin = "aucune réponse", None, time.time() + DELAI
            while accueil is None and serveur.poll() is None and time.time() < fin:
                try:
                    accueil = lire(base + "/")
                except OSError as e:
                    erreur = e
                    time.sleep(0.2)
            assert accueil is not None, f"le serveur ne répond pas ({erreur})"
            assert accueil.get("status") == "Le serveur tourne", f"accueil inattendu : {accueil}"
            code = lire(base + "/creer-salon").get("code", "")
            assert re.fullmatch(r"[A-Z]{4}", code), f"code de salon inattendu : {code!r}"
            assert serveur.poll() is None, "le serveur s'est arrêté après avoir répondu"
        except Exception as e:
            journal.seek(0)
            print(journal.read().decode("utf-8", "replace")[-3000:])
            print("ÉCHEC :", e)
            return 1
        finally:
            serveur.terminate()
            serveur.wait(10)
    print("OK : le serveur démarre et crée un salon")
    return 0


if __name__ == "__main__":
    sys.exit(main())
