#!/usr/bin/env bash
# peages.sh — installateur peages-france pour Proxmox VE (interface whiptail).
#
# Usage (sur l'hôte Proxmox, repo public) :
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/HollyFredD/peages-france/main/proxmox/peages.sh)"
#
# Mode non-interactif (tests / déploiement automatisé via SSH) :
#   CTID=101 CT_HOSTNAME=homelab-lxc-peages ROOT_PASSWORD=... \
#   NET_MODE=static STATIC_IP=192.168.0.30/24 STATIC_GW=192.168.0.254 \
#   NAMESERVER="192.168.0.13 192.168.0.14" INSTALL_FILE=/root/peages-install.sh \
#   bash peages.sh --non-interactive
#
# Variables surchargeables : CTID, CT_HOSTNAME, ROOT_PASSWORD, NET_MODE,
# STATIC_IP, STATIC_GW, NAMESERVER, STORAGE, TEMPLATE_STORAGE, DISK_GB,
# CORES, RAM_MB, SWAP_MB, BRIDGE, REPO_BRANCH, INSTALL_FILE.

set -euo pipefail

# ============================================================================
# Constantes
# ============================================================================

REPO_OWNER="HollyFredD"
REPO_NAME="peages-france"
REPO_BRANCH="${REPO_BRANCH:-main}"
REPO_RAW="https://raw.githubusercontent.com/${REPO_OWNER}/${REPO_NAME}/${REPO_BRANCH}"

HOSTNAME_DEFAULT="${CT_HOSTNAME:-peages}"
DISK_GB="${DISK_GB:-8}"
CORES="${CORES:-1}"
RAM_MB="${RAM_MB:-1024}"
SWAP_MB="${SWAP_MB:-512}"
BRIDGE="${BRIDGE:-vmbr0}"
STORAGE="${STORAGE:-local-lvm}"
TEMPLATE_STORAGE="${TEMPLATE_STORAGE:-local}"
TPLDIR="${TPLDIR:-/var/lib/vz/template/cache}"
TEMPLATE_FILE="${TEMPLATE_FILE:-}"
TEMPLATE_URL="${TEMPLATE_URL:-}"
DEBIAN_VERSION="13"
UNPRIVILEGED="1"

APP_PORT="8080"   # site statique nginx + API montée sous /api/
API_PORT="8001"   # uvicorn, écoute 127.0.0.1 uniquement

BACKTITLE="peages-france Installer · github.com/${REPO_OWNER}/${REPO_NAME}"

NON_INTERACTIVE=0
for arg in "$@"; do
  case "$arg" in
    --non-interactive) NON_INTERACTIVE=1 ;;
    *) echo "Argument inconnu : $arg" >&2; exit 2 ;;
  esac
done
[[ "${NON_INTERACTIVE:-0}" -eq 1 || -t 0 ]] || NON_INTERACTIVE=1

# ============================================================================
# Thème ANSI + NEWT
#
# Copie autonome de proxmox/lib/theme.sh : ce script tourne en curl|bash sur
# l'hôte Proxmox, avant qu'aucun fichier du dépôt ne soit récupéré. À
# répercuter dans lib/theme.sh si tu changes ce bloc.
# ============================================================================

C_MAGENTA=$'\033[1;35m'
C_CYAN=$'\033[1;36m'
C_GREEN=$'\033[1;32m'
C_RED=$'\033[1;31m'
C_DIM=$'\033[2m'
C_BOLD=$'\033[1m'
C_END=$'\033[0m'

unset NEWT_COLORS

LOGO_LINES=(
' ____  _____    _    ____ _____ ____  '
'|  _ \| ____|  / \  / ___| ____/ ___| '
'| |_) |  _|   / _ \| |  _|  _| \___ \ '
'|  __/| |___ / ___ \ |_| | |___ ___) |'
'|_|   |_____/_/   \_\____|_____|____/ '
)

show_logo() {
  local subtitle="$1"
  local cols logo_w pad sub_pad line
  cols=$(tput cols 2>/dev/null || echo 80)
  logo_w=38
  pad=$(( (cols - logo_w) / 2 )); (( pad < 0 )) && pad=0
  clear
  echo
  for line in "${LOGO_LINES[@]}"; do
    printf '%*s%s%s%s\n' "$pad" '' "$C_MAGENTA" "$line" "$C_END"
  done
  echo
  sub_pad=$(( (cols - ${#subtitle}) / 2 )); (( sub_pad < 0 )) && sub_pad=0
  printf '%*s%s%s%s\n' "$sub_pad" '' "$C_DIM" "$subtitle" "$C_END"
  echo
}

fatal() {
  if [[ "$NON_INTERACTIVE" -eq 1 ]]; then
    echo "Erreur : $1" >&2
    exit 1
  fi
  whiptail --title " Erreur " --backtitle "$BACKTITLE" --msgbox "$1" 16 78
  show_logo "Tarifs de péages · Proxmox Installer"
  echo -e "  ${C_RED}✗${C_END} ${C_BOLD}Installation annulée.${C_END}\n"
  exit 1
}

# ============================================================================
# Préflight
# ============================================================================

[[ "$(id -u)" -eq 0 ]] || { echo "À exécuter en root sur l'hôte Proxmox." >&2; exit 1; }

for cmd in pct pveam pvesh pvesm; do
  command -v "$cmd" >/dev/null \
    || { echo "$cmd introuvable — exécutez ce script sur un nœud Proxmox." >&2; exit 1; }
done

if [[ "$NON_INTERACTIVE" -eq 0 ]] && ! command -v whiptail >/dev/null; then
  echo "Installation de whiptail (dépendance UI)..."
  DEBIAN_FRONTEND=noninteractive apt-get update -qq
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq whiptail
fi

if [[ "$NON_INTERACTIVE" -eq 0 ]]; then
  show_logo "Tarifs de péages · Proxmox Installer"
  sleep 1
  whiptail --title " Bienvenue " --backtitle "$BACKTITLE" --msgbox \
"Cet assistant va créer un container LXC Debian ${DEBIAN_VERSION} non privilégié et y installer peages-france :

  • site web statique (carte des péages, calcul de trajet) ;
  • API FastAPI en lecture sur les exports Parquet ;
  • pipeline complet (collecte, parsing, validation, géocodage, site) ;
  • refresh hebdomadaire (timer systemd) et commande de mise à jour.

Étapes :
  • Récupération du template Debian
  • Création + démarrage du container
  • Installation des paquets, du pipeline et des services

Durée estimée : 4 à 8 minutes selon la connexion." 20 72
fi

# ============================================================================
# Vérifications préalables
# ============================================================================

if [[ "$NON_INTERACTIVE" -eq 0 ]]; then
  (
    echo XXX; echo 10;  echo "Storage '$STORAGE'..."; echo XXX
    pvesm status --storage "$STORAGE" >/dev/null 2>&1 || echo "STORAGE_FAIL" >/tmp/.peages-pre
    echo XXX; echo 50;  echo "Bridge '$BRIDGE'..."; echo XXX
    ip link show "$BRIDGE" >/dev/null 2>&1 || echo "BRIDGE_FAIL" >>/tmp/.peages-pre
    echo XXX; echo 90;  echo "Index des templates Proxmox..."; echo XXX
    pveam update >/dev/null 2>&1 || true
    echo XXX; echo 100; echo "Vérifications terminées."; echo XXX
    sleep 0.4
  ) | whiptail --gauge "Vérifications préalables..." 8 70 0 \
      --backtitle "$BACKTITLE" --title " Vérifications "
else
  pvesm status --storage "$STORAGE" >/dev/null 2>&1 || echo "STORAGE_FAIL" >/tmp/.peages-pre
  ip link show "$BRIDGE" >/dev/null 2>&1 || echo "BRIDGE_FAIL" >>/tmp/.peages-pre
  pveam update >/dev/null 2>&1 || true
fi

if [[ -f /tmp/.peages-pre ]]; then
  pre=$(cat /tmp/.peages-pre); rm -f /tmp/.peages-pre
  if [[ "$pre" == *"STORAGE_FAIL"* ]]; then
    available=$(pvesm status 2>/dev/null | awk 'NR>1 {print "  • "$1" ("$2")"}')
    fatal "Storage '$STORAGE' introuvable.

Disponibles :
${available}

Surchargez STORAGE=<nom> (ou éditez la variable en tête du script)."
  fi
  if [[ "$pre" == *"BRIDGE_FAIL"* ]]; then
    bridges=$(ip -br link show type bridge 2>/dev/null | awk '{print "  • "$1}')
    fatal "Bridge réseau '$BRIDGE' introuvable.

Disponibles :
${bridges:-  (aucun)}

Surchargez BRIDGE=<nom> (ou éditez la variable en tête du script)."
  fi
fi

# ============================================================================
# Sélection / téléchargement du template
# ============================================================================

HOST_ARCH=$(dpkg --print-architecture 2>/dev/null || uname -m)
case "$HOST_ARCH" in
  amd64|x86_64) TPL_ARCH="amd64" ;;
  arm64|aarch64) TPL_ARCH="arm64" ;;
  *) TPL_ARCH="$HOST_ARCH" ;;
esac

TEMPLATE=$(pveam available --section system 2>/dev/null \
  | awk -v ver="debian-${DEBIAN_VERSION}-standard" -v arch="$TPL_ARCH" \
      '$2 ~ ver && $2 ~ arch {print $2}' \
  | sort -V | tail -n 1)
if [[ -z "$TEMPLATE" ]]; then
  # Repli : template déjà présent sur le storage (même si l'index distant est HS).
  TEMPLATE=$(pveam list "$TEMPLATE_STORAGE" 2>/dev/null \
    | awk -v ver="debian-${DEBIAN_VERSION}-standard" -v arch="$TPL_ARCH" \
        '$1 ~ ver && $1 ~ arch {sub(".*/", "", $1); print $1}' \
    | sort -V | tail -n 1)
fi
[[ -n "$TEMPLATE" ]] || fatal "Aucun template debian-${DEBIAN_VERSION}-standard (${TPL_ARCH}) trouvé (index ni cache local)."

# ============================================================================
# Wizard (ou valeurs d'environnement en non-interactif)
# ============================================================================

if [[ "$NON_INTERACTIVE" -eq 1 ]]; then
  CTID="${CTID:-$(pvesh get /cluster/nextid 2>/dev/null || echo 200)}"
  CT_HOSTNAME="$HOSTNAME_DEFAULT"
  ROOT_PASSWORD="${ROOT_PASSWORD:-}"
  NET_MODE="${NET_MODE:-dhcp}"
  STATIC_IP="${STATIC_IP:-}"
  STATIC_GW="${STATIC_GW:-}"
  NAMESERVER="${NAMESERVER:-}"
  if [[ -z "$ROOT_PASSWORD" ]]; then
    ROOT_PASSWORD=$(openssl rand -base64 12 2>/dev/null | tr -d '/+=' | cut -c1-14 || echo "peages-$(date +%s)")
  fi
  if ! [[ "$CTID" =~ ^[0-9]+$ ]] || (( CTID < 100 )); then
    fatal "CTID invalide : '$CTID' (entier ≥ 100 attendu)."
  fi
  if pct status "$CTID" &>/dev/null; then
    fatal "Le CT $CTID existe déjà. Choisissez un autre CTID ou détruisez-le."
  fi
  if [[ ! "$CT_HOSTNAME" =~ ^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$ ]]; then
    fatal "Hostname invalide : '$CT_HOSTNAME'."
  fi
else
  # --- CTID ---
  CTID_DEFAULT=$(pvesh get /cluster/nextid 2>/dev/null || echo "200")
  while :; do
    CTID=$(whiptail --title " Identifiant du container " --backtitle "$BACKTITLE" \
      --inputbox "Identifiant numérique unique du CT (≥ 100).

  • Le prochain ID libre est suggéré ci-dessous
  • Doit ne pas déjà exister sur ce nœud" 12 70 "$CTID_DEFAULT" 3>&1 1>&2 2>&3) \
      || fatal "Annulé par l'utilisateur."
    if ! [[ "$CTID" =~ ^[0-9]+$ ]] || (( CTID < 100 )); then
      whiptail --title " ID invalide " --backtitle "$BACKTITLE" \
        --msgbox "L'ID doit être un nombre entier ≥ 100." 8 50
      continue
    fi
    if pct status "$CTID" &>/dev/null; then
      whiptail --title " ID déjà utilisé " --backtitle "$BACKTITLE" \
        --msgbox "Le CT $CTID existe déjà.

Pour le supprimer :
  pct stop $CTID && pct destroy $CTID

Ou choisis un autre ID." 12 60
      continue
    fi
    break
  done

  # --- Hostname ---
  while :; do
    CT_HOSTNAME=$(whiptail --title " Nom du container " --backtitle "$BACKTITLE" \
      --inputbox "Nom (hostname) du container LXC.

  • Visible dans l'interface Proxmox et utilisé en interne
  • Lettres, chiffres et tirets uniquement (max 63 caractères)" \
      13 70 "$HOSTNAME_DEFAULT" 3>&1 1>&2 2>&3) \
      || fatal "Annulé par l'utilisateur."
    if [[ ! "$CT_HOSTNAME" =~ ^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$ ]]; then
      whiptail --title " Nom invalide " --backtitle "$BACKTITLE" \
        --msgbox "Le hostname doit :
  • commencer et finir par une lettre ou un chiffre
  • ne contenir que des lettres, chiffres ou tirets
  • faire entre 1 et 63 caractères" 12 60
      continue
    fi
    break
  done

  # --- Mot de passe root ---
  while :; do
    ROOT_PASSWORD=$(whiptail --title " Mot de passe root du CT " --backtitle "$BACKTITLE" \
      --passwordbox "Mot de passe pour root du container (5 caractères minimum).

Tu en auras besoin pour 'pct enter $CTID' ou la console Proxmox." \
      11 70 3>&1 1>&2 2>&3) || fatal "Annulé par l'utilisateur."
    if (( ${#ROOT_PASSWORD} < 5 )); then
      whiptail --title " Trop court " --backtitle "$BACKTITLE" \
        --msgbox "Minimum 5 caractères (contrainte Proxmox)." 8 50
      continue
    fi
    ROOT_PASSWORD2=$(whiptail --title " Confirmation " --backtitle "$BACKTITLE" \
      --passwordbox "Re-saisis le mot de passe pour confirmer." 9 70 3>&1 1>&2 2>&3) \
      || fatal "Annulé par l'utilisateur."
    if [[ "$ROOT_PASSWORD" != "$ROOT_PASSWORD2" ]]; then
      whiptail --title " Discordance " --backtitle "$BACKTITLE" \
        --msgbox "Les deux mots de passe ne correspondent pas." 8 50
      continue
    fi
    break
  done

  # --- Réseau ---
  NET_MODE=$(whiptail --title " Configuration réseau " --backtitle "$BACKTITLE" \
    --menu "Choisis le mode d'attribution de l'adresse IP :" \
    13 70 2 \
    "dhcp"   "Attribution automatique (recommandé pour un LAN domestique)" \
    "static" "Adresse IP fixe configurée manuellement" \
    3>&1 1>&2 2>&3) || fatal "Annulé par l'utilisateur."

  NAMESERVER=""
  STATIC_IP=""
  STATIC_GW=""
  if [[ "$NET_MODE" == "static" ]]; then
    while :; do
      STATIC_IP=$(whiptail --title " IP / CIDR " --backtitle "$BACKTITLE" \
        --inputbox "Adresse IP avec préfixe CIDR.

Exemple : 192.168.1.50/24" 11 70 "" 3>&1 1>&2 2>&3) \
        || fatal "Annulé par l'utilisateur."
      if [[ "$STATIC_IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+/[0-9]+$ ]]; then break; fi
      whiptail --title " Format invalide " --backtitle "$BACKTITLE" \
        --msgbox "Format attendu : x.x.x.x/yy (ex : 192.168.1.50/24)" 8 60
    done
    while :; do
      STATIC_GW=$(whiptail --title " Passerelle " --backtitle "$BACKTITLE" \
        --inputbox "Adresse IP de la passerelle réseau.

Exemple : 192.168.1.1" 11 70 "" 3>&1 1>&2 2>&3) \
        || fatal "Annulé par l'utilisateur."
      if [[ "$STATIC_GW" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then break; fi
      whiptail --title " Format invalide " --backtitle "$BACKTITLE" \
        --msgbox "Format attendu : x.x.x.x (ex : 192.168.1.1)" 8 60
    done
    NAMESERVER=$(whiptail --title " DNS (optionnel) " --backtitle "$BACKTITLE" \
      --inputbox "Serveur(s) DNS du container (séparés par une espace).

Laisse vide pour hériter de la configuration de l'hôte Proxmox." \
      11 70 "" 3>&1 1>&2 2>&3) || fatal "Annulé par l'utilisateur."
  fi
fi

# --- Validation réseau / construction de net0 ---
if [[ "$NET_MODE" == "static" ]]; then
  if [[ ! "$STATIC_IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+/[0-9]+$ ]]; then
    fatal "STATIC_IP invalide : '$STATIC_IP' (format x.x.x.x/yy attendu)."
  fi
  if [[ ! "$STATIC_GW" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    fatal "STATIC_GW invalide : '$STATIC_GW'."
  fi
  NET0="name=eth0,bridge=${BRIDGE},ip=${STATIC_IP},gw=${STATIC_GW},firewall=1"
  NET_DESC="${STATIC_IP} via ${STATIC_GW}"
elif [[ "$NET_MODE" == "dhcp" ]]; then
  NET0="name=eth0,bridge=${BRIDGE},ip=dhcp,firewall=1"
  NET_DESC="DHCP"
else
  fatal "NET_MODE invalide : '$NET_MODE' (dhcp ou static)."
fi

# --- Récapitulatif ---
DNS_DESC="${NAMESERVER:-hérité de l hôte}"
RECAP=$(cat <<EOF
Vérifie la configuration avant de lancer la création :

  Container ID    : $CTID
  Hostname        : $CT_HOSTNAME
  Template        : $TEMPLATE (Debian $DEBIAN_VERSION)
  CPU             : $CORES vCPU
  RAM             : $RAM_MB MB (+ swap $SWAP_MB MB)
  Disque          : $DISK_GB GB sur $STORAGE
  Réseau          : $NET_DESC sur $BRIDGE
  DNS             : $DNS_DESC
  Privilégié      : non (unprivileged=1)
  Site / API      : port $APP_PORT (nginx) / 127.0.0.1:$API_PORT (uvicorn)

Lancer la création maintenant ?
EOF
)
if [[ "$NON_INTERACTIVE" -eq 0 ]]; then
  whiptail --title " Récapitulatif " --backtitle "$BACKTITLE" \
    --yesno "$RECAP" 24 72 || fatal "Annulé par l'utilisateur."
else
  echo "$RECAP"
fi

# ============================================================================
# Exécution
# ============================================================================

LOGFILE=$(mktemp)
ERRFLAG=$(mktemp)
trap 'rm -f "$LOGFILE" "$ERRFLAG"' EXIT

step() {
  if [[ "$NON_INTERACTIVE" -eq 1 ]]; then
    echo "[$1%] $2"
  else
    printf 'XXX\n%s\n%s\nXXX\n' "$1" "$2"
  fi
}

run_install() {
  set -e

  step 0 "Préparation du template..."
  TPSPEC=""
  TPFILE=""
  TPLOG=""

  template_from_storage() {
    if ! pveam list "$TEMPLATE_STORAGE" >/dev/null 2>&1; then
      TPLOG="storage $TEMPLATE_STORAGE inaccessible"
      return 1
    fi
    if pveam list "$TEMPLATE_STORAGE" 2>/dev/null | grep -qF "$TEMPLATE"; then
      TPSPEC="${TEMPLATE_STORAGE}:vztmpl/${TEMPLATE}"
      TPLOG="déjà présent sur $TEMPLATE_STORAGE"
      return 0
    fi
    TPLOG="téléchargement en ligne via pveam ($TEMPLATE_STORAGE)"
    if pveam download "$TEMPLATE_STORAGE" "$TEMPLATE" >>"$LOGFILE" 2>&1 \
        && pveam list "$TEMPLATE_STORAGE" 2>/dev/null | grep -qF "$TEMPLATE"; then
      TPSPEC="${TEMPLATE_STORAGE}:vztmpl/${TEMPLATE}"
      return 0
    fi
    return 1
  }

  if template_from_storage; then
    : # template prêt sur le storage
  else
    # Repli : template déjà présent sur un autre storage vztmpl.
    found_spec=""
    while IFS= read -r st; do
      [[ -z "$st" || "$st" == "$TEMPLATE_STORAGE" ]] && continue
      found_spec=$(pveam list "$st" 2>/dev/null \
        | awk -v ver="debian-${DEBIAN_VERSION}-standard" -v arch="$TPL_ARCH" \
            '$1 ~ ver && $1 ~ arch {print $1}' | sort -V | tail -n 1 || true)
      if [[ -n "$found_spec" ]]; then
        TPSPEC="$found_spec"
        TPLOG="trouvé sur $st"
        break
      fi
    done < <(pvesm status 2>/dev/null | awk 'NR>1 {print $1}')
  fi

  if [[ -z "$TPSPEC" ]]; then
    # Repli final : fichier absolu (0 dépendance au storage vztmpl).
    mkdir -p "$TPLDIR"
    if [[ -n "$TEMPLATE_FILE" && -f "$TEMPLATE_FILE" ]]; then
      TPFILE="$TEMPLATE_FILE"; TPLOG="fichier local (TEMPLATE_FILE)"
    elif [[ -f "$TPLDIR/$TEMPLATE" ]]; then
      TPFILE="$TPLDIR/$TEMPLATE"; TPLOG="déjà dans $TPLDIR"
    elif [[ -n "$TEMPLATE_URL" ]]; then
      step 6 "Téléchargement depuis TEMPLATE_URL..."
      curl -fsSLk --retry 2 "$TEMPLATE_URL" -o "$TPLDIR/$TEMPLATE" >>"$LOGFILE" 2>&1 || true
      [[ -f "$TPLDIR/$TEMPLATE" ]] && { TPFILE="$TPLDIR/$TEMPLATE"; TPLOG="TEMPLATE_URL"; }
    else
      step 6 "Téléchargement du template Debian (miroir officiel)..."
      curl -fsSLk --retry 2 "https://download.proxmox.com/images/system/${TEMPLATE}" \
        -o "$TPLDIR/$TEMPLATE" >>"$LOGFILE" 2>&1 || true
      [[ -f "$TPLDIR/$TEMPLATE" ]] && { TPFILE="$TPLDIR/$TEMPLATE"; TPLOG="miroir officiel"; }
    fi
    if [[ -z "$TPFILE" || ! -f "$TPFILE" ]] || \
       grep -aq '<!DOCTYPE\|<html\|Not Found\|404' "$TPFILE" 2>/dev/null || \
       (( $(stat -c%s "$TPFILE" 2>/dev/null || echo 0) < 1024 )); then
      echo "TEMPLATE_UNAVAILABLE" > "$ERRFLAG"
      echo "TEMPLATE_UNAVAILABLE: impossible de récupérer $TEMPLATE (storage $TEMPLATE_STORAGE, autres storages, miroir)." >>"$LOGFILE"
      return 1
    fi
    TPSPEC="$TPFILE"
  fi
  step 8 "Template : $TPSPEC ($TPLOG)..."

  step 12 "Création du container $CTID..."
  PCT_ARGS=(
    "$CTID" "$TPSPEC"
    --hostname "$CT_HOSTNAME"
    --cores "$CORES"
    --memory "$RAM_MB"
    --swap "$SWAP_MB"
    --rootfs "${STORAGE}:${DISK_GB}"
    --net0 "$NET0"
    --features "nesting=1"
    --unprivileged "$UNPRIVILEGED"
    --onboot 1
    --password "$ROOT_PASSWORD"
  )
  [[ -n "$NAMESERVER" ]] && PCT_ARGS+=(--nameserver "$NAMESERVER")
  pct create "${PCT_ARGS[@]}" >>"$LOGFILE" 2>&1

  step 20 "Démarrage du container..."
  pct start "$CTID" >>"$LOGFILE" 2>&1
  sleep 3

  step 26 "Attente de la connectivité réseau..."
  for _ in {1..30}; do
    if pct exec "$CTID" -- ping -c1 -W2 deb.debian.org &>/dev/null; then break; fi
    sleep 2
  done

  step 32 "Transfert du script d'installation..."
  TMP_INSTALL=$(mktemp)
  if [[ -n "${INSTALL_FILE:-}" && -f "${INSTALL_FILE}" ]]; then
    cp "$INSTALL_FILE" "$TMP_INSTALL"
  else
    curl -fsSL "${REPO_RAW}/proxmox/peages-install.sh" -o "$TMP_INSTALL" >>"$LOGFILE" 2>&1
  fi
  pct push "$CTID" "$TMP_INSTALL" /tmp/peages-install.sh --perms 700 >>"$LOGFILE" 2>&1
  rm -f "$TMP_INSTALL"

  step 36 "Installation des paquets et du pipeline dans le container..."
  set +e
  pct exec "$CTID" -- env PEAGES_REPO_BRANCH="$REPO_BRANCH" \
    APP_PORT="$APP_PORT" API_PORT="$API_PORT" \
    bash /tmp/peages-install.sh 2>>"$LOGFILE" | \
  while IFS= read -r line; do
    if [[ "$line" == PEAGES_PROGRESS:* ]]; then
      p=${line#PEAGES_PROGRESS:}; msg=${p#*:}; p=${p%%:*}
      step "$p" "$msg"
    else
      echo "$line" >>"$LOGFILE"
    fi
  done
  pipe_status=("${PIPESTATUS[@]}")
  set -e
  if [[ "${pipe_status[0]}" -ne 0 ]]; then
    echo "FAIL" > "$ERRFLAG"
    return 1
  fi
  pct exec "$CTID" -- rm -f /tmp/peages-install.sh >>"$LOGFILE" 2>&1 || true

  step 100 "Installation terminée."
  sleep 0.5
}

if [[ "$NON_INTERACTIVE" -eq 1 ]]; then
  set +e
  ( run_install )
  rc=$?
  set -e
else
  set +e
  run_install | whiptail --gauge "Initialisation..." 8 70 0 \
    --backtitle "$BACKTITLE" --title " Installation en cours "
  rc=${PIPESTATUS[0]}
  set -e
fi
if [[ "$rc" -ne 0 && ! -s "$ERRFLAG" ]]; then
  echo "FAIL" > "$ERRFLAG"
fi

if [[ -s "$ERRFLAG" ]]; then
  TAIL=$(tail -n 30 "$LOGFILE" 2>/dev/null | tr -d '\r' | sed 's/[^[:print:][:space:]]//g')
  FLAG=$(cat "$ERRFLAG")
  if [[ "$FLAG" == TEMPLATE_UNAVAILABLE* ]]; then
    fatal "Impossible de récupérer un template Debian sur ce nœud.

Détails :
${TAIL:-(log vide)}

Le container $CTID n'a pas été créé."
  fi
  fatal "Échec d'une étape d'installation.

Dernières lignes du log :
${TAIL:-(log vide)}

Le container $CTID existe peut-être encore. Pour le détruire :
  pct stop $CTID && pct destroy $CTID"
fi

# ============================================================================
# Splash final
# ============================================================================

IP=$(pct exec "$CTID" -- hostname -I 2>/dev/null | awk '{print $1}')

if [[ "$NON_INTERACTIVE" -eq 0 ]]; then
  show_logo "Tarifs de péages · Proxmox Installer"
fi
echo
echo -e "  ${C_GREEN}✓${C_END} ${C_BOLD}peages-france installé avec succès${C_END}"
echo
echo -e "  ${C_DIM}Container ID${C_END}    : ${C_BOLD}$CTID${C_END}"
echo -e "  ${C_DIM}Hostname${C_END}        : ${C_BOLD}$CT_HOSTNAME${C_END}"
echo -e "  ${C_DIM}Adresse IP${C_END}      : ${C_CYAN}${IP:-en attente}${C_END}"
echo -e "  ${C_DIM}Site web${C_END}        : ${C_CYAN}http://${IP:-<IP>}:${APP_PORT}${C_END}"
echo -e "  ${C_DIM}API${C_END}             : ${C_CYAN}http://${IP:-<IP>}:${APP_PORT}/api/version${C_END} ${C_DIM}(docs : /docs)${C_END}"
echo
echo -e "  ${C_BOLD}Prochaines étapes :${C_END}"
echo -e "    1. ${C_BOLD}pct enter $CTID${C_END}     ${C_DIM}# entrer dans le container${C_END}"
echo -e "    2. ${C_BOLD}pct exec $CTID -- peages-update --data-only${C_END}  ${C_DIM}# reconstruire les données${C_END}"
echo -e "    3. ${C_BOLD}pct exec $CTID -- peages-update${C_END}               ${C_DIM}# menu de mise à jour${C_END}"
echo -e "    4. ${C_BOLD}pct exec $CTID -- journalctl -u peages-refresh${C_END}  ${C_DIM}# logs du refresh hebdo${C_END}"
echo
echo -e "  ${C_DIM}Mise à jour future :${C_END} ${C_BOLD}pct exec $CTID -- peages-update${C_END}"
echo
