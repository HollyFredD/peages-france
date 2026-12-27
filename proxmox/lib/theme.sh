#!/usr/bin/env bash
# shellcheck disable=SC2034
# Thème partagé (couleurs ANSI + logo) pour les scripts proxmox/*.sh
# exécutés depuis le dépôt cloné (peages-update.sh, peages-refresh.sh).
#
# peages.sh ne peut pas sourcer ce fichier : il tourne en curl|bash sur
# l'hôte Proxmox, avant que le moindre fichier du dépôt ne soit récupéré.
# Il garde donc une copie locale de ce bloc — à répercuter ici si tu changes
# le thème.

C_MAGENTA=$'\033[1;35m'
C_CYAN=$'\033[1;36m'
C_GREEN=$'\033[1;32m'
C_YELLOW=$'\033[1;33m'
C_RED=$'\033[1;31m'
C_DIM=$'\033[2m'
C_BOLD=$'\033[1m'
C_END=$'\033[0m'

# Pas de NEWT_COLORS custom : on utilise la palette compilée par défaut
# de whiptail (bleu/blanc/jaune façon Debian installer), testée sur
# tous les terminaux. Les palettes custom cassent sur les terminaux
# avec un thème non-standard (Solarized, Gruvbox, console Proxmox, etc.).
unset NEWT_COLORS

LOGO_LINES=(
' ____  _____    _    ____ _____ ____  '
'|  _ \| ____|  / \  / ___| ____/ ___| '
'| |_) |  _|   / _ \| |  _|  _| \___ \ '
'|  __/| |___ / ___ \ |_| | |___ ___) |'
'|_|   |_____/_/   \_\____|_____|____/ '
)

# show_logo <sous-titre>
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
