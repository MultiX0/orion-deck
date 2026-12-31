# shellcheck shell=bash
# fastfetch and neofetch with the Orion logo.
# Without fastfetch, neofetch is a small script that draws the logo itself.
fetch_about() { echo "The star with a few facts about this computer: in a new terminal, and for the words fastfetch and neofetch"; }
fetch_needs() { # Debian before 13 and Ubuntu before 25.04 do not have it, there the star comes without it
  # shellcheck source=/dev/null
  . /etc/os-release 2>/dev/null; local old=99
  case ${ID:-} in debian|raspbian) old=13;; ubuntu) old=25;; esac
  if [ "$old" = 99 ] || [ "${VERSION_ID%%.*}" -ge "$old" ] 2>/dev/null || [ -z "${VERSION_ID:-}" ]; then echo "apt:fastfetch dnf:fastfetch pacman:fastfetch apk:fastfetch zypper:fastfetch"; fi
}
mod_fetch()  { fetch_apply; }

fetch_apply() {
  local place word=''
  case $ORION_HOME in "$HOME"/*) place="\$HOME/${ORION_HOME#"$HOME"/}";; *) place=$ORION_HOME;; esac
  sed "s|\\\$HOME/.local/share/orion/|${place//[&|\\]/\\&}/|" "$ORION_HOME/config/fastfetch/config.jsonc" | put_text "$O_CONFIG/fastfetch/config.jsonc"
  printf -v place '%q' "$ORION_HOME/config/fastfetch"
  sed "s|^stars=.*|stars=${place//[&|\\]/\\&}|" "$ORION_HOME/config/neofetch/neofetch" | put_text -m 755 "$O_BIN/neofetch"
  if command -v neowofetch > /dev/null || [ -x /usr/bin/neofetch ]; then _fetch_neofetch; fi
  choice terminal.greeting; if [ "$REPLY" = true ]; then word=greet; fi
  prompt_lines fetch config/shell/fetch.sh config/shell/fetch.sh config/fish/fetch.fish "$word"
}
_fetch_neofetch() { # the real neofetch and its successor neowofetch; ${c1} is how they write "our colour from here on"
  local d=$O_CONFIG/neofetch
  { printf '%s' "\${c1}"; cat -- "$ORION_HOME/config/fastfetch/star.txt"; } | put_text "$d/orion-star.txt"
  set_ini_key "$d/config.conf" '' image_backend '"ascii"'; set_ini_key "$d/config.conf" '' image_source "\"$d/orion-star.txt\""; set_ini_key "$d/config.conf" '' ascii_colors '(15)'
}
fetch_check() { if [ ! -x "$O_BIN/neofetch" ] || [ ! -f "$O_CONFIG/fastfetch/config.jsonc" ]; then echo "the star for the terminal is not there"; return 1; fi; }
