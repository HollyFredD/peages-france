#!/usr/bin/env bash
# Vérifie les sources du manifest et reconstruit les exports + web/data.json.
#
# Exécuté en utilisateur applicatif (jamais root) :
#   - par /usr/local/sbin/peages-refresh (timer hebdomadaire) ;
#   - par peages-update.sh --rebuild-only (après un git pull).
#
# Reconstruction sûre : pipeline + geo écrivent dans un dossier de staging,
# puis data/exports est basculé atomiquement. En cas d'échec, les anciennes
# données restent servies par l'API et le site.
#
# Usage :
#   peages-refresh.sh                 # check-updates + collecte + rebuild
#   peages-refresh.sh --rebuild-only  # collecte + rebuild sans check-updates

set -euo pipefail

APP_DIR="${APP_DIR:-$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)}"
cd "$APP_DIR"

PEAGES="$APP_DIR/.venv/bin/peages"
PY="$APP_DIR/.venv/bin/python"
STAGING="$APP_DIR/.data-staging"
BACKUP="$APP_DIR/.data-prev"

REBUILD_ONLY=0
for arg in "$@"; do
  case "$arg" in
    --rebuild-only) REBUILD_ONLY=1 ;;
    *) echo "Argument inconnu : $arg" >&2; exit 2 ;;
  esac
done

log() { printf '[%s] %s\n' "$(date '+%F %T')" "$*"; }

[[ -x "$PEAGES" ]] || { log "ERREUR : $PEAGES introuvable."; exit 1; }

# 1) Les sources distantes ont-elles changé depuis le manifest ?
#    check-updates télécharge chaque document pour comparer son SHA-256.
if [[ "$REBUILD_ONLY" -eq 0 ]]; then
  log "Vérification des sources distantes (check-updates)..."
  if ! "$PEAGES" check-updates; then
    # Une source peut être inaccessible depuis ce réseau (ex. challenge
    # Cloudflare sur autoroutes.sanef.com) ou avoir réellement changé.
    # Dans les deux cas, on continue avec les documents locaux : collect-all
    # ci-dessous vérifie leur checksum contre le manifest avant tout rebuild.
    log "ATTENTION : check-updates signale une source modifiée ou inaccessible (détail ci-dessus)."
    log "Poursuite avec les documents locaux validés par le manifest."
  fi
fi

# 2) S'assurer que les documents bruts locaux correspondent au manifest.
log "Vérification des documents locaux (collect-all)..."
if ! "$PEAGES" collect-all; then
  log "Documents locaux absents ou obsolètes : retéléchargement forcé..."
  if ! "$PEAGES" collect-all --force; then
    log "ERREUR : impossible de collecter des sources valides, données existantes conservées."
    exit 1
  fi
fi

# 3) Reconstruction dans un dossier de staging.
log "Parsing, validation et génération des exports (staging)..."
rm -rf "$STAGING"
mkdir -p "$STAGING"
"$PEAGES" pipeline --out "$STAGING"
"$PEAGES" geo --exports "$STAGING" --out "$STAGING"

# 4) Bascule atomique des exports, puis génération de web/data.json.
mkdir -p "$APP_DIR/data"
rm -rf "$BACKUP"
if [[ -d "$APP_DIR/data/exports" ]]; then
  mv "$APP_DIR/data/exports" "$BACKUP"
fi
mv "$STAGING" "$APP_DIR/data/exports"

if ! "$PY" scripts/build_web_data.py; then
  log "ERREUR build_web_data.py : restauration des exports précédents."
  rm -rf "$APP_DIR/data/exports"
  if [[ -d "$BACKUP" ]]; then
    mv "$BACKUP" "$APP_DIR/data/exports"
    "$PY" scripts/build_web_data.py || true
  fi
  exit 1
fi
rm -rf "$BACKUP"

log "OK : exports et web/data.json reconstruits."
