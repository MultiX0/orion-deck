# shellcheck shell=bash
# Boot splash. The root work is in lib/root/orion-root.
_root_part() { # boot|login|console    0, or the reason why this system has no such thing
  local s; s=$(python3 -I "$ORION_HOME/lib/root/orion-root" status 2>/dev/null) || { echo "this system could not be asked"; return 1; }
  if [[ $s == *"\"$1\": \"not here\""* ]]; then echo "this system starts without one"; return 1; fi
}
boot_about() { echo "The star while the machine starts (asks for password)"; }
boot_fits()  { _root_part boot; }
boot_apply() { root_files || return 1; set_value root boot on; set_value root rainbow off; }
