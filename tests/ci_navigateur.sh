#!/usr/bin/env bash
# Tests navigateur enchaînés pour la CI (.github/workflows/tests.yml), utilisable aussi en local.
# Usage : bash tests/ci_navigateur.sh <dossier du site table-de-jeu> [test ...]
# Lance le serveur d'essai (127.0.0.1:8000) et le site (localhost:8765), joue chaque test,
# puis donne la liste des échecs. Code de sortie 1 si au moins un test échoue.
set -u -o pipefail
SITE_DIR=$(cd "${1:?dossier du site table-de-jeu}" && pwd); shift
cd "$(dirname "$0")/.."

# Tests au délai de silence normal (12 s), puis ceux qui demandent DELAI_SILENCE=30 ENQ_RAPIDE=1.
NORMAUX="presents_navigateur profils_navigateur salon_navigateur mode_test_navigateur menteur_annonces_navigateur beerbattle_navigateur singe_navigateur solo_navigateur undercover_navigateur conquete_navigateur telephone_navigateur telephone_modes_navigateur justepinte_navigateur quidenous_navigateur mime_navigateur tournee_navigateur loupgarou_navigateur pichenette_navigateur pichenette_objets_navigateur casino_navigateur navigateur"
NORMAUX="$NORMAUX a_toi_navigateur echanges_navigateur"
NORMAUX="$NORMAUX alertes_navigateur"
NORMAUX="$NORMAUX kinito_buckshot_navigateur"
NORMAUX="$NORMAUX retardataires_navigateur"
LENTS="soiree_navigateur enquete_navigateur"
LG_LENT="loupgarou_roles_navigateur"
# Sur sa propre ligne : la liste ci-dessus entre en conflit à chaque test ajouté par un autre chantier.
NORMAUX="$NORMAUX tournee_duel_navigateur"
NORMAUX="$NORMAUX tournee_ensemble_navigateur"
NORMAUX="$NORMAUX suivre_navigateur"
NORMAUX="$NORMAUX blocages_tables_navigateur"
NORMAUX="$NORMAUX blocages_navigateur"
NORMAUX="$NORMAUX direct_navigateur"
NORMAUX="$NORMAUX objets_parole_navigateur"
NORMAUX="$NORMAUX doses_navigateur"
NORMAUX="$NORMAUX objets_jeu_navigateur"
NORMAUX="$NORMAUX baratin_navigateur"
NORMAUX="$NORMAUX bombe_navigateur"
NORMAUX="$NORMAUX encheres_navigateur"
NORMAUX="$NORMAUX petitbac_navigateur"
NORMAUX="$NORMAUX pacte_navigateur"
NORMAUX="$NORMAUX eclair_navigateur"
NORMAUX="$NORMAUX bourse_navigateur"
NORMAUX="$NORMAUX poste_navigateur"
NORMAUX="$NORMAUX casse_navigateur"
NORMAUX="$NORMAUX blackout_navigateur"
NORMAUX="$NORMAUX patrons_navigateur"
NORMAUX="$NORMAUX comptoirs_navigateur"
NORMAUX="$NORMAUX faussaire_navigateur"
NORMAUX="$NORMAUX curseur_navigateur"
NORMAUX="$NORMAUX coupdefeu_navigateur"
NORMAUX="$NORMAUX tables_pleines_navigateur"
NORMAUX="$NORMAUX album_navigateur"
NORMAUX="$NORMAUX signaler_navigateur"
GS_LENT="grande_soiree_navigateur"
if [ $# -gt 0 ]; then CHOIX=" $* "; else CHOIX=""; fi
# Un nom inconnu ne doit pas passer pour un test réussi.
for t in $CHOIX; do
  [[ " $NORMAUX $LENTS $LG_LENT $GS_LENT " == *" $t "* ]] || { echo "Test inconnu de ci_navigateur.sh : $t"; exit 1; }
done
garde() { [ -z "$CHOIX" ] || [[ "$CHOIX" == *" $1 "* ]]; }

python -m http.server 8765 --directory "$SITE_DIR" > /tmp/site.log 2>&1 &
SITE_PID=$!
SRV_PID=""
arreter() { [ -n "$SRV_PID" ] && kill "$SRV_PID" 2>/dev/null; wait "$SRV_PID" 2>/dev/null; SRV_PID=""; }
trap 'arreter; kill $SITE_PID 2>/dev/null' EXIT

demarrer() {
  arreter
  env "$@" python tests/serveur_essai.py > /tmp/serveur.log 2>&1 &
  SRV_PID=$!
  for _ in $(seq 60); do curl -s -o /dev/null --max-time 2 http://127.0.0.1:8000/salon/ESSAI && return 0; sleep 1; done
  echo "Le serveur d'essai ne démarre pas :"; cat /tmp/serveur.log; exit 1
}

ECHECS=()
jouer() {
  garde "$1" || return 0
  echo "::group::$1"
  local debut=$SECONDS
  if timeout 900 node "tests/$1.js" 2>&1 | tee /tmp/essai.log; then echo "-> $1 OK ($((SECONDS - debut)) s)"
  else echo "-> $1 ÉCHEC ($((SECONDS - debut)) s)"; ECHECS+=("$1"); fi
  echo "::endgroup::"
  # Sur GitHub, la cause de l'échec s'affiche sur la page de la vérification, sans ouvrir le journal.
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ] && [[ " ${ECHECS[*]:-} " == *" $1 "* ]]; then
    local cause; cause=$(grep -E "ÉCHEC|ECHEC|Error|délai dépassé" /tmp/essai.log | head -5)
    [ -n "$cause" ] || cause=$(tail -5 /tmp/essai.log)
    echo "::error title=$1 en échec::$(echo "$cause" | head -1)"
    { echo "### ❌ $1"; echo '```'; echo "$cause"; echo '```'; } >> "$GITHUB_STEP_SUMMARY"
  fi
}

phase() {  # phase "<tests>" VAR=valeur... : démarre le serveur seulement si un test de la phase est choisi
  local tests=$1; shift
  local un=""; for t in $tests; do garde "$t" && un=1; done
  [ -z "$un" ] && return 0
  demarrer "$@"
  for t in $tests; do jouer "$t"; done
}
phase "$NORMAUX" DELAI_SILENCE=12 GS_REJOUER_MIN=1000000 GS_SANS_CHOIX=1   # objets_parole arrête chaque jeu au bout d'une minute
phase "$LENTS" DELAI_SILENCE=30 ENQ_RAPIDE=1
phase "$LG_LENT" DELAI_SILENCE=30 LG_NUIT=240
# Un jeu que l'hôte écourte s'arrête au bout de 3 s, même au milieu d'une manche.
phase "$GS_LENT" DELAI_SILENCE=30 GS_ARRET_MAX=3 GS_FIN_JEU=2 GS_PODIUM=60 GS_VOLS=60

if [ ${#ECHECS[@]} -gt 0 ]; then echo "Échecs : ${ECHECS[*]}"; exit 1; fi
echo "Tous les tests navigateur passent."
