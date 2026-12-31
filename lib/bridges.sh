# shellcheck shell=bash
# bridges.sh: what Orion's other programs switch, in a form lib.sh can write down and undo.  Source it after lib.sh.
# A kind of setting is three functions: <kind>_get id (prints it; 1 = not set, 2 = does not exist here), _set id value, _unset id;
# <kind>_name id gives it a name for people.
#   set_value look user Orion         GTK, Qt, X11 programs, window frames and pointer of this user (lib/orion-theme.sh)
#   root_files                        the files for the whole machine (lib/root/install-root), again only when one is new; 3 = not there
#   set_value root boot on            boot, login, console, powerbank on; rainbow off; speed 1500 (orion-root)
#   undo_value root files             takes the whole root part away in one step, its switches included

look_name()  { echo "the look of the programs"; }
look_get()   { cat -- "$O_STATE/theme/name" 2>/dev/null; }
look_set() {
  local d; for d in "$O_CONFIG"/{labwc/environment.d,xsettingsd,qt5ct,qt6ct,gtk-4.0} "$HOME/.icons/default"; do make_dir "$d" || return 1; done
  if [ ! -e "$O_STATE/theme" ] && [ "$(gsettings get org.gnome.desktop.interface gtk-theme 2>/dev/null)" = "'$2'" ]; then
    with_bus gsettings reset org.gnome.desktop.interface gtk-theme; sleep .3
  fi
  bash "$ORION_HOME/lib/orion-theme.sh" apply "$2"
}
look_unset() { bash "$ORION_HOME/lib/orion-theme.sh" restore; }

O_ROOT=${O_ROOT:-/usr/local/lib/orion/orion-root}
root_get() { # works without a password
  local s on=on; [ -x "$O_ROOT" ] || return 1
  if [ "$1" = files ]; then recall root_files other; printf '%s' "$REPLY"; return 0; fi
  if [ "$1" = rainbow ]; then on=off; fi
  s=$("$O_ROOT" status) || return 2
  if [ "$1" = speed ]; then
    s=${s#*'"speed": "'}; s=${s%%'"'*}; case $s in "not here") return 2;; off) return 1;; *) printf '%s' "$s"; return 0;; esac
  fi
  case $s in *"\"$1\": \"not here\""*) return 2;; *"\"$1\": \"$on\""*|*"\"$1\": \"hidden\""*) printf '%s' "$on";; *) return 1;; esac
}
root_name() { case $1 in files) echo "the part for the whole machine";; boot) echo "the start screen";; login) echo "the login screen";; console) echo "the text console";; powerbank) echo "the power bank";; speed) echo "the speed of the processor";; *) echo "the $1 picture";; esac; }
_o_root_may() { # asks for the password once, where a wrong one is seen; after a "no" it does not ask again
  if [ -n "${O_ROOT_NO:-}" ]; then return 1; fi
  if [ -n "$O_TTY" ]; then as_root true 2>&"$O_TTY"; else as_root true; fi || { O_ROOT_NO=1; warn "Without the password the parts for the whole machine stay as they are."; return 1; }
}
root_set() {
  _o_root_may || return 3
  if [ "$1" != files ]; then as_root "$O_ROOT" "$1" "$2"; return; fi
  if [ "$2" != other ]; then
    as_root "$ORION_HOME/lib/root/install-root" || return 1
    as_root "$O_ROOT" renew || warn "The start screen or the power bank stays as it was before."
  fi
  remember root_files "$2"
}
root_unset() {
  _o_root_may || return 3
  case $1 in files) as_root "$ORION_HOME/lib/root/install-root" --remove;; rainbow) as_root "$O_ROOT" rainbow on;; *) as_root "$O_ROOT" "$1" off;; esac
}
root_files() {
  local sum; sum=$(cd -- "$ORION_HOME" && find lib/root system theme fonts -type f ! -name '*.pyc' -print0 | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c 1-16) || return 1
  set_value root files "$sum"; [ "$O_DRY" = 1 ] || [ -x "$O_ROOT" ] || return 3
}
