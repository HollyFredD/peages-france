#!/usr/bin/env bash
# Installe peages-france dans un CT Debian fraîchement créé (12 ou 13).
# Émet des marqueurs PEAGES_PROGRESS:<pct>:<msg> sur stdout
# pour que l'installateur hôte (peages.sh) alimente sa gauge whiptail.

set -euo pipefail

REPO_URL="${PEAGES_REPO_URL:-https://github.com/HollyFredD/peages-france.git}"
REPO_BRANCH="${PEAGES_REPO_BRANCH:-main}"
APP_USER="peages"
APP_DIR="/opt/peages-france"
APP_PORT="${APP_PORT:-8080}"
API_PORT="${API_PORT:-8001}"

export DEBIAN_FRONTEND=noninteractive
export LANG=C.UTF-8

progress() { printf 'PEAGES_PROGRESS:%s:%s\n' "$1" "$2"; }

[[ "$(id -u)" -eq 0 ]] || { echo "À exécuter en root."; exit 1; }

progress 5 "Mise à jour de l'index apt..."
apt-get update -qq >/dev/null

progress 12 "Mise à niveau du système..."
apt-get upgrade -y -qq >/dev/null

progress 22 "Installation des dépendances système (Python, nginx, git, cron)..."
apt-get install -y -qq \
  python3 python3-venv python3-pip \
  git curl ca-certificates \
  nginx cron logrotate tzdata locales whiptail >/dev/null

progress 30 "Configuration des locales fr_FR.UTF-8..."
sed -i 's/^# *\(fr_FR.UTF-8\)/\1/' /etc/locale.gen 2>/dev/null || true
sed -i 's/^# *\(en_US.UTF-8\)/\1/' /etc/locale.gen 2>/dev/null || true
locale-gen >/dev/null 2>&1 || true

progress 33 "Configuration du fuseau horaire (Europe/Paris)..."
ln -sf /usr/share/zoneinfo/Europe/Paris /etc/localtime
dpkg-reconfigure -f noninteractive tzdata >/dev/null 2>&1 || true

if ! id "$APP_USER" &>/dev/null; then
  progress 36 "Création de l'utilisateur ${APP_USER}..."
  useradd --system --create-home --shell /bin/bash "$APP_USER"
fi
APP_HOME=$(getent passwd "$APP_USER" | cut -d: -f6)

run_app() {
  runuser -u "$APP_USER" -- env HOME="$APP_HOME" "$@"
}

progress 40 "Clonage du dépôt dans ${APP_DIR}..."
if [[ -d "$APP_DIR/.git" ]]; then
  run_app git -C "$APP_DIR" fetch --depth 1 origin "$REPO_BRANCH" >/dev/null 2>&1
  run_app git -C "$APP_DIR" reset --hard FETCH_HEAD >/dev/null 2>&1
else
  rm -rf "$APP_DIR"
  mkdir -p "$APP_DIR"
  chown "$APP_USER:$APP_USER" "$APP_DIR"
  run_app git clone --depth 1 --branch "$REPO_BRANCH" "$REPO_URL" "$APP_DIR" >/dev/null 2>&1
fi

progress 48 "Création du virtualenv Python..."
if [[ ! -x "$APP_DIR/.venv/bin/python" ]]; then
  run_app python3 -m venv "$APP_DIR/.venv"
fi
progress 54 "Installation des dépendances Python (peut prendre 1-2 min)..."
run_app "$APP_DIR/.venv/bin/pip" install --quiet --upgrade pip
run_app "$APP_DIR/.venv/bin/pip" install --quiet -e "$APP_DIR"

# Build initial du pipeline complet (sources -> exports -> gares -> site web).
progress 66 "Téléchargement des sources (grilles tarifaires + référentiel)..."
cd "$APP_DIR"
run_app "$APP_DIR/.venv/bin/peages" collect-all

progress 74 "Parsing, validation et export des tarifs..."
run_app "$APP_DIR/.venv/bin/peages" pipeline

progress 81 "Géocodage des gares (référentiel ministériel)..."
run_app "$APP_DIR/.venv/bin/peages" geo

progress 87 "Génération du site web (web/data.json)..."
run_app "$APP_DIR/.venv/bin/python" scripts/build_web_data.py

export APP_USER APP_DIR APP_PORT API_PORT
# shellcheck disable=SC1091
source "$APP_DIR/proxmox/lib/system.sh"

progress 92 "Configuration de nginx (site statique + /api/)..."
install_nginx_site
systemctl enable --now nginx >/dev/null 2>&1
systemctl reload nginx >/dev/null 2>&1 || systemctl restart nginx >/dev/null 2>&1

progress 95 "Création du service systemd peages-api..."
install_api_service
systemctl enable --now peages-api.service >/dev/null 2>&1

progress 97 "Configuration du refresh hebdomadaire (timer) et logrotate..."
install_refresh_timer
systemctl enable --now peages-refresh.timer >/dev/null 2>&1 || true
install_logrotate

progress 99 "Installation de la commande 'update'..."
install_update_command

# Vérifie que l'API répond (les exports sont déjà en place).
for _ in $(seq 1 15); do
  if curl -fsS --max-time 2 "http://127.0.0.1:${API_PORT}/version" >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
curl -fsS --max-time 3 "http://127.0.0.1:${API_PORT}/version" >/dev/null

progress 100 "Installation terminée."
