#!/usr/bin/env bash
# Met à jour peages-france dans le CT.
# Symlinké en /usr/local/bin/update et /usr/local/bin/peages-update par l'installeur.
#
# Usage interactif :
#   update                     # menu whiptail (système + app, app, données, quitter)
#   update --full              # système + app + données
#   update --app-only          # dépôt + dépendances + données
#   update --data-only         # vérification des sources + reconstruction seule
#   update --no-ui             # sortie texte
#
# Mode automatique (cron, ssh exec) : détecté via tty, fallback texte.

set -euo pipefail

APP_USER="peages"
APP_DIR="/opt/peages-france"
REPO_BRANCH="${REPO_BRANCH:-main}"
SERVICE_NAME="peages-api"
APP_PORT="${APP_PORT:-8080}"
API_PORT="${API_PORT:-8001}"
LOCK_FILE="/var/lock/peages-update.lock"

MODE=""
NO_UI=0
for arg in "$@"; do
  case "$arg" in
    --app-only) MODE="app" ;;
    --full)     MODE="full" ;;
    --data-only) MODE="data" ;;
    --no-ui)    NO_UI=1 ;;
    *) echo "Argument inconnu : $arg" >&2; exit 2 ;;
  esac
done

[[ -t 0 && -t 1 ]] || NO_UI=1

SCRIPT_DIR=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)
# shellcheck disable=SC1091
source "$SCRIPT_DIR/lib/theme.sh"

BACKTITLE="peages-france Updater · github.com/HollyFredD/peages-france"

[[ "$(id -u)" -eq 0 ]] || { echo "À exécuter en root."; exit 1; }

if [[ "$NO_UI" -eq 0 ]] && ! command -v whiptail >/dev/null; then
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq whiptail 2>/dev/null || NO_UI=1
fi

exec 9>"$LOCK_FILE"
if ! flock -xn 9; then
  if [[ "$NO_UI" -eq 1 ]]; then
    echo "[!] Une autre mise à jour est déjà en cours (lock $LOCK_FILE)."
  else
    whiptail --title " Verrouillé " --backtitle "$BACKTITLE" \
      --msgbox "Une autre mise à jour est déjà en cours.\n\nLock : $LOCK_FILE" 9 60
  fi
  exit 1
fi

# ============================================================================
# Menu (mode UI sans flag)
# ============================================================================

if [[ "$NO_UI" -eq 0 && -z "$MODE" ]]; then
  show_logo "Tarifs de péages · Updater"
  sleep 1

  CURRENT_SHA=$(runuser -u "$APP_USER" -- git -C "$APP_DIR" rev-parse --short HEAD 2>/dev/null || echo "?")
  SERVICE_STATE=$(systemctl is-active "$SERVICE_NAME" 2>/dev/null || echo "?")

  CHOICE=$(whiptail --title " Mise à jour peages-france " --backtitle "$BACKTITLE" \
    --menu "Version déployée : ${CURRENT_SHA}    Service : ${SERVICE_STATE}\n\nQue veux-tu mettre à jour ?" \
    19 78 4 \
    "1" "Application + système Debian (apt upgrade + git + rebuild)" \
    "2" "Application uniquement (git + pip + rebuild des données)   " \
    "3" "Données uniquement (check-updates + pipeline + site web)    " \
    "4" "Annuler                                                    " \
    3>&1 1>&2 2>&3) || exit 0

  case "$CHOICE" in
    1) MODE="full" ;;
    2) MODE="app" ;;
    3) MODE="data" ;;
    4) exit 0 ;;
  esac
fi

[[ -z "$MODE" ]] && MODE="full"

# ============================================================================
# Exécution
# ============================================================================

LOGFILE=$(mktemp)
SHAFILE=$(mktemp)
ERRFLAG=$(mktemp)
trap 'rm -f "$LOGFILE" "$SHAFILE" "$ERRFLAG"' EXIT

PREV_SHA=""
NEW_SHA=""

run_app() {
  runuser -u "$APP_USER" -- env HOME="$(getent passwd "$APP_USER" | cut -d: -f6)" "$@"
}

api_ok() {
  for _ in $(seq 1 20); do
    if curl -fsS --max-time 2 "http://127.0.0.1:${API_PORT}/version" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}

rollback() {
  if [[ -n "$PREV_SHA" ]]; then
    run_app git -C "$APP_DIR" reset --hard "$PREV_SHA" >>"$LOGFILE" 2>&1 || true
    run_app "$APP_DIR/.venv/bin/pip" install --quiet -e "$APP_DIR" >>"$LOGFILE" 2>&1 || true
  fi
  systemctl restart "$SERVICE_NAME" >>"$LOGFILE" 2>&1 || true
  echo "FAIL" > "$ERRFLAG"
  printf '%s\n%s\n' "$PREV_SHA" "$PREV_SHA" > "$SHAFILE"
}

do_update() {
  PREV_SHA=$(run_app git -C "$APP_DIR" rev-parse HEAD 2>/dev/null || true)

  if [[ "$MODE" == "data" ]]; then
    progress 20 "Vérification des sources et reconstruction des données..."
    if ! /usr/local/sbin/peages-refresh >>"$LOGFILE" 2>&1; then
      progress 90 "Échec du refresh (données précédentes conservées)."
      echo "FAIL" > "$ERRFLAG"
      printf '%s\n%s\n' "$PREV_SHA" "$PREV_SHA" > "$SHAFILE"
      progress 100 "Terminé avec erreur."
      sleep 0.4
      return 1
    fi
    printf '%s\n%s\n' "$PREV_SHA" "$PREV_SHA" > "$SHAFILE"
    progress 100 "Données reconstruites."
    sleep 0.4
    return 0
  fi

  if [[ "$MODE" == "full" ]]; then
    progress 5  "apt update..."
    DEBIAN_FRONTEND=noninteractive apt-get update -qq >>"$LOGFILE" 2>&1
    progress 20 "apt upgrade..."
    DEBIAN_FRONTEND=noninteractive apt-get upgrade -y -qq >>"$LOGFILE" 2>&1
    progress 40 "apt autoremove..."
    DEBIAN_FRONTEND=noninteractive apt-get autoremove -y -qq >>"$LOGFILE" 2>&1
  fi

  progress 50 "Récupération de la dernière version (git fetch)..."
  if ! run_app git -C "$APP_DIR" fetch --depth 1 origin "$REPO_BRANCH" >>"$LOGFILE" 2>&1; then
    rollback
    progress 100 "Rollback effectué."
    sleep 0.4
    return 1
  fi
  NEW_SHA=$(run_app git -C "$APP_DIR" rev-parse FETCH_HEAD)
  if ! run_app git -C "$APP_DIR" reset --hard "$NEW_SHA" >>"$LOGFILE" 2>&1; then
    rollback
    progress 100 "Rollback effectué."
    sleep 0.4
    return 1
  fi

  # Réglages système (nginx, service API, timer, logrotate, commande update)
  # de la version qu'on vient de tirer.
  export APP_USER APP_DIR APP_PORT API_PORT
  # shellcheck disable=SC1091
  source "$APP_DIR/proxmox/lib/system.sh"
  if ! {
    install_nginx_site &&
    install_api_service &&
    install_refresh_timer &&
    install_logrotate &&
    install_update_command
  } >>"$LOGFILE" 2>&1; then
    rollback
    progress 100 "Rollback effectué."
    sleep 0.4
    return 1
  fi
  systemctl reload nginx >>"$LOGFILE" 2>&1 || systemctl restart nginx >>"$LOGFILE" 2>&1 || true

  if [[ "$PREV_SHA" != "$NEW_SHA" ]]; then
    if ! run_app "$APP_DIR/.venv/bin/pip" install --quiet -e "$APP_DIR" >>"$LOGFILE" 2>&1; then
      progress 65 "Échec pip install, retour à ${PREV_SHA:0:7}..."
      rollback
      progress 100 "Rollback effectué."
      sleep 0.4
      return 1
    fi
  fi

  progress 75 "Redémarrage du service ${SERVICE_NAME}..."
  systemctl restart "$SERVICE_NAME" >>"$LOGFILE" 2>&1
  if ! api_ok; then
    progress 80 "Le service ne répond pas, retour à ${PREV_SHA:0:7}..."
    rollback
    progress 100 "Rollback effectué."
    sleep 0.4
    return 1
  fi

  progress 88 "Reconstruction des exports et du site web..."
  if run_app "$APP_DIR/proxmox/peages-refresh.sh" --rebuild-only >>"$LOGFILE" 2>&1; then
    systemctl restart "$SERVICE_NAME" >>"$LOGFILE" 2>&1 || true
    api_ok || true
  else
    progress 92 "Rebuild données en échec (anciennes données conservées)."
  fi

  printf '%s\n%s\n' "$PREV_SHA" "$NEW_SHA" > "$SHAFILE"
  progress 100 "Terminé."
  sleep 0.4
}

if [[ "$NO_UI" -eq 1 ]]; then
  progress() { echo "[*] $2"; }
  set +e
  do_update
  rc=$?
  set -e
  PREV_SHA=$(sed -n 1p "$SHAFILE" 2>/dev/null || true)
  NEW_SHA=$(sed -n 2p "$SHAFILE" 2>/dev/null || true)
  if [[ "$rc" -ne 0 || -s "$ERRFLAG" ]]; then
    echo "[!] Échec de la mise à jour, rollback effectué vers ${PREV_SHA:0:7}." >&2
    tail -n 20 "$LOGFILE" >&2
    exit 1
  fi
  if [[ "$MODE" == "data" ]]; then
    echo "[+] Données vérifiées et reconstruites."
  elif [[ "$PREV_SHA" == "$NEW_SHA" ]]; then
    echo "[+] Déjà à jour (${NEW_SHA:0:7}), données reconstruites."
  else
    echo "[+] Mis à jour : ${PREV_SHA:0:7} → ${NEW_SHA:0:7}"
    run_app git -C "$APP_DIR" log --oneline "${PREV_SHA}..${NEW_SHA}" | sed 's/^/    /'
  fi
  exit 0
fi

progress() { printf 'XXX\n%s\n%s\nXXX\n' "$1" "$2"; }

set +e
do_update | whiptail --gauge "Mise à jour en cours..." 8 70 0 \
  --backtitle "$BACKTITLE" --title " Mise à jour "
set -e

if [[ ! -s "$SHAFILE" ]]; then
  TAIL=$(tail -n 20 "$LOGFILE" 2>/dev/null | tr -d '\r' | sed 's/[^[:print:][:space:]]//g')
  whiptail --title " Erreur " --backtitle "$BACKTITLE" \
    --msgbox "Échec de la mise à jour.\n\nDernières lignes du log :\n${TAIL:-(vide)}" 18 78
  exit 1
fi

PREV_SHA=$(sed -n 1p "$SHAFILE")
NEW_SHA=$(sed -n 2p "$SHAFILE")

if [[ -s "$ERRFLAG" ]]; then
  TAIL=$(tail -n 20 "$LOGFILE" 2>/dev/null | tr -d '\r' | sed 's/[^[:print:][:space:]]//g')
  whiptail --title " Rollback " --backtitle "$BACKTITLE" \
    --msgbox "La mise à jour a échoué.\n\nDernières lignes du log :\n${TAIL:-(vide)}" 18 78
  exit 1
fi

show_logo "Tarifs de péages · Updater"
echo
if [[ "$MODE" == "data" ]]; then
  echo -e "  ${C_GREEN}✓${C_END} ${C_BOLD}Données reconstruites${C_END}"
elif [[ "$PREV_SHA" == "$NEW_SHA" ]]; then
  echo -e "  ${C_GREEN}✓${C_END} ${C_BOLD}Déjà à jour${C_END} ${C_DIM}(${NEW_SHA:0:7})${C_END} — données reconstruites"
else
  CHANGES=$(run_app git -C "$APP_DIR" log --oneline "${PREV_SHA}..${NEW_SHA}" 2>/dev/null | head -10)
  echo -e "  ${C_GREEN}✓${C_END} ${C_BOLD}Mise à jour appliquée${C_END}"
  echo
  echo -e "  ${C_DIM}Avant${C_END}    : ${PREV_SHA:0:7}"
  echo -e "  ${C_DIM}Après${C_END}    : ${C_CYAN}${NEW_SHA:0:7}${C_END}"
  echo -e "  ${C_DIM}Service${C_END}  : ${C_GREEN}redémarré${C_END}"
  echo
  echo -e "  ${C_BOLD}Commits déployés :${C_END}"
  printf '%s\n' "$CHANGES" | awk '{print "    " $0}'
fi
echo
