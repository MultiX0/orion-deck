# shellcheck shell=bash
# parts.sh: small helpers for the parts in lib/modules.  Source it after lib.sh.
#   choice dock.position            -> REPLY, the choice from ~/.config/orion/orion.json, or its default
#   put_text [-m mode] [-r] target  a file whose text is made here, on the input
#   py config get dock.style       one of the shell's own Python modules
#   programs                        the command "orion", the settings and the chooser in the menu: there whatever else was chosen
#   xml "text"                      -> REPLY, safe inside an XML attribute in double quotes
#   command_line program words...   -> REPLY, for rc.xml and .desktop files: with quotes where they are needed
#   labwc_file                      -> REPLY, the user's rc.xml, and SEED, what it starts from when it is not there yet
#   frame_block name < text         one block in rc.xml, always as we want it: other tools rewrite this file as well
#   x11_session                     true where Raspberry Pi OS has its X11 session, too: REPLY its name, BOX its file for openbox
#   box_block name < text           the same block for openbox, the window manager of that session
#   in_session                      true inside, or beside, a running graphical session of this user

shopt -s lastpipe

declare -gA O_CHOICE=()
py() { PYTHONPATH="$ORION_HOME/shell" PYTHONDONTWRITEBYTECODE=1 python3 -m "orion_shell.$1" "${@:2}"; }
O_TEXTS=0
choice() {
  local k v
  if [ "${#O_CHOICE[@]}" = 0 ]; then
    while IFS=$T read -r k v; do O_CHOICE[$k]=$v; done < <(py config lines 2>> "$O_LOG")
    [ "${#O_CHOICE[@]}" -gt 0 ] || die "Python 3 is needed and did not answer. On Raspberry Pi OS, Debian and Ubuntu:  sudo apt install python3"
  fi
  [ -n "${O_CHOICE[$1]+x}" ] || die "There is no choice called $1."
  REPLY=${O_CHOICE[$1]}
}
put_text() {
  local -a how=(); while [[ ${1:-} == -* ]]; do if [ "$1" = -m ]; then how+=(-m "$2"); shift 2; else how+=("$1"); shift; fi; done
  O_TEXTS=$((O_TEXTS + 1)); cat > "$O_TMP/text.$O_TEXTS"; put_file "${how[@]}" "$O_TMP/text.$O_TEXTS" "$1"
}
programs() {
  local f text; put_link "$ORION_HOME/bin/orion" "$O_BIN/orion"; command_line "$ORION_HOME/bin/orion"; local run="Exec=${REPLY//%/%%}"
  for f in "$ORION_HOME"/config/applications/*.desktop; do
    if [ -f "$f" ]; then text=$(cat -- "$f"); printf '%s\n' "${text//"Exec=orion"/"$run"}" | put_text -r "$O_DATA/applications/${f##*/}"; fi
  done
}
xml() { REPLY=${1//&/&amp;}; REPLY=${REPLY//</&lt;}; REPLY=${REPLY//>/&gt;}; REPLY=${REPLY//\"/&quot;}; }
command_line() {
  local w out=''
  for w; do if [[ $w == *[!A-Za-z0-9_./:=@%+,-]* ]]; then w="'${w//\'/\'\\\'\'}'"; fi; out+="${out:+ }$w"; done; REPLY=$out
}
labwc_merges() { [ -f /usr/bin/labwc-pi ] && grep -q 'labwc.* -m' /usr/bin/labwc-pi; }  # "labwc -m": the user's file adds to the system's
labwc_file() {
  REPLY=$O_CONFIG/labwc/rc.xml SEED=$ORION_HOME/config/labwc/rc.xml
  if ! labwc_merges && [ -f /etc/xdg/labwc/rc.xml ]; then SEED=/etc/xdg/labwc/rc.xml; fi
}
frame_block() { labwc_file; O_REPAIR=1 put_block -s "$SEED" -b '</openbox_config>' -c '<!--|-->' "$REPLY" "$1"; }
x11_session() {
  local s; for s in rpd-x:rpd-rc.xml LXDE-pi:lxde-pi-rc.xml; do
    if [ -f "/etc/xdg/lxsession/${s%:*}/desktop.conf" ] && [ -f "/etc/xdg/openbox/${s#*:}" ]; then REPLY=${s%:*} BOX=${s#*:}; return 0; fi
  done; return 1
}
box_block() { x11_session || return 0; O_REPAIR=1 put_block -s "/etc/xdg/openbox/$BOX" -b '</openbox_config>' -c '<!--|-->' "$O_CONFIG/openbox/$BOX" "$1"; }
in_session() { [ -S "${XDG_RUNTIME_DIR:-/run/user/$EUID}/bus" ] && [ -n "$(find "${XDG_RUNTIME_DIR:-/run/user/$EUID}" -maxdepth 1 -name 'wayland-*' -type s -print -quit 2>/dev/null)${DISPLAY:-}" ]; }
reload_windows() { local p; if p=$(pgrep -n -u "$EUID" -x labwc); then kill -HUP "$p"; elif p=$(pgrep -n -u "$EUID" -x openbox); then kill -USR2 "$p"; fi; }
