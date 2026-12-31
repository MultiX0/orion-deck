#!/bin/bash
# orion-theme.sh   apply NAME [ICONS [CURSOR [SIZE]]] | restore
# The look of GTK 2, 3 and 4, Qt 5 and 6, X11 programs and the pointer, for one user, without root; also over ssh and without a
# session. It keeps what was there before and gives it back, also when other programs changed the same files in between.
# The window frames have their own place: lib/modules/theme.sh.
OT_STATE="${XDG_STATE_HOME:-$HOME/.local/state}/orion/theme"
OT_IFACE=/org/gnome/desktop/interface/
OT_KEYS="gtk-theme icon-theme cursor-theme cursor-size font-name monospace-font-name color-scheme"
OT_FILES=".config/labwc/themerc-override .config/labwc/environment.d/50-orion.env
.config/xsettingsd/xsettingsd.conf .config/qt5ct/qt5ct.conf .config/qt6ct/qt6ct.conf
.config/gtk-4.0/gtk.css .gtkrc-2.0 .icons/default/index.theme"

_ot_session() {
  export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}"
  if [ -S "$XDG_RUNTIME_DIR/bus" ]; then OT_BUS=; else OT_BUS="dbus-run-session --"; fi
  [ -e "$OT_STATE/name" ] || [ ! -e "$OT_STATE/name.old" ] || mv "$OT_STATE/name.old" "$OT_STATE/name"
}
_ot_get() { gsettings get org.gnome.desktop.interface "$1"; }
_ot_val() { sed -n "s/^$1=//p"; }
_ot_uservals() {
  local p; p=$(mktemp); echo 'user-db:user' > "$p"
  DCONF_PROFILE="$p" dconf dump $OT_IFACE | grep -E "^($(echo $OT_KEYS | tr ' ' '|'))="; rm -f "$p"
}
_ot_live() {
  local me p d; me=$(id -u)
  for d in qt5ct qt6ct; do [ -d ".config/$d" ] && : > ".config/$d/.orion" && rm -f ".config/$d/.orion"; done  # open Qt programs watch the folder
  pkill -HUP -u "$me" -x xsettingsd  # X11 programs, GTK2
  p=$(pgrep -n -u "$me" -x labwc) && kill -HUP "$p"  # = labwc --reconfigure
  # the start button keeps its old picture: restart the bar, lwrespawn brings it back in 1.5 s
  [ "$1" = "$(_ot_get icon-theme)" ] || { pgrep -u "$me" -f 'lwrespawn /usr/bin/wf-panel-pi' >/dev/null && pkill -u "$me" -x wf-panel-pi; }
  return 0
}
_ot_ini() {
  if grep -q "^$2=" "$1"; then sed -i --follow-symlinks "s|^$2=.*|$2=$3|" "$1"; else sed -i --follow-symlinks "0,/^\[Appearance\]/s|^\[Appearance\]|&\n$2=$3|" "$1"; fi
}
_ot_xs() {
  local v="$3"; case $v in *[!0-9]*|'') v="\"$v\"";; esac
  if grep -q "^$2 " "$1"; then
    K="$2" V="$v" awk '$1==ENVIRON["K"]{print ENVIRON["K"]" "ENVIRON["V"]; next}{print}' "$1" > "$1.new" && cat "$1.new" > "$1"; rm -f "$1.new"
  else printf '%s %s\n' "$2" "$v" >> "$1"; fi
}
_ot_same() { cmp -s "$1" "$OT_STATE/after/$1" || { [ ! -e "$1" ] && [ ! -e "$OT_STATE/after/$1" ]; }; }
_ot_undo() {
  local f=$1 m=$2 a=$OT_STATE/after/$1 old=$OT_STATE/orig/$1
  if _ot_same "$f"; then [ -e "$old" ] && cat "$old" > "$m"
  elif [ ! -e "$f" ]; then return 1
  elif [ ! -e "$a" ]; then cat "$f" > "$m"
  else
    [ -e "$old" ] || case $f in *xsettingsd.conf) old=/etc/xsettingsd/xsettingsd.conf;; *qt?ct.conf) old=/etc/xdg/${f#.config/};; *) old=/dev/null;; esac
    awk 'function key(l){ return match(l,/^[^ =]+/) ? substr(l,RSTART,RLENGTH) : l }
         FILENAME==ARGV[1]{a[$0]=1; next}  FILENAME==ARGV[2]{o[$0]=1; ok[key($0)]=$0; next}
         ($0 in a) && !($0 in o) { if (key($0) in ok) print ok[key($0)]; next }  {print}' "$a" "$old" "$f" > "$m"
  fi
}

orion_theme_apply() {
  local name=$1 icons=${2:-$1} cursor=${3:-$1} csize=${4:-24} t f x q d m real before font k v cur
  for t in "$HOME/.themes/$name" "$HOME/.local/share/themes/$name" "/usr/local/share/themes/$name" "/usr/share/themes/$name" ""; do [ -d "$t" ] && break; done
  [ -n "$t" ] || { echo "theme $name is not installed" >&2; return 1; }
  real=$(readlink -f "$t")
  for x in "$HOME/.icons/$cursor" "/usr/share/icons/$cursor" ""; do [ -d "$x/cursors" ] && break; done
  [ -n "$x" ] || cursor=PiXtrix  # a name without cursors/ gives the ugly X11 default
  _ot_session; cd "$HOME" || return 1; before=$(_ot_get icon-theme); font=$(_ot_get font-name | tr -d "'")

  if [ ! -e "$OT_STATE/name" ]; then
    d=$(dirname "${OT_STATE#"$HOME"/}"); f=; while [ "$d" != . ]; do [ -d "$d" ] || f="$f$d "; d=$(dirname "$d"); done
    mkdir -p "$OT_STATE/orig" "$OT_STATE/after"; printf '%s\n' $f > "$OT_STATE/dirs"; _ot_uservals > "$OT_STATE/dconf"
    for f in $OT_FILES; do
      d=$(dirname "$f"); [ -e "$f" ] && mkdir -p "$OT_STATE/orig/$d" && cp -pL "$f" "$OT_STATE/orig/$f"
      while [ "$d" != . ]; do [ -d "$d" ] || echo "$d" >> "$OT_STATE/dirs"; d=$(dirname "$d"); done
    done
  else
    m=$(mktemp)
    for f in $OT_FILES; do
      _ot_same "$f" && continue
      if _ot_undo "$f" "$m"; then mkdir -p "$OT_STATE/orig/$(dirname "$f")"; cat "$m" > "$OT_STATE/orig/$f"; else rm -f "$OT_STATE/orig/$f"; fi
    done; rm -f "$m"; v=$(_ot_uservals)
    for k in $OT_KEYS; do
      cur=$(printf '%s\n' "$v" | _ot_val "$k"); [ "$cur" = "$(_ot_val "$k" < "$OT_STATE/dconf.after")" ] && continue
      case "$k=$cur" in "gtk-theme='PiXtrix'"|gtk-theme=*tPiX*) ;; *) sed -i "/^$k=/d" "$OT_STATE/dconf"; [ -z "$cur" ] || echo "$k=$cur" >> "$OT_STATE/dconf";; esac
    done
  fi
  for f in $OT_FILES; do mkdir -p "$(dirname "$f")"; done

  f=.config/labwc/themerc-override; [ -s "$f" ] && : > "$f"
  printf 'XCURSOR_THEME=%s\nXCURSOR_SIZE=%s\n' "$cursor" "$csize" > .config/labwc/environment.d/50-orion.env
  printf '[Icon Theme]\nInherits=%s\n' "$cursor" > .icons/default/index.theme

  # X11 programs and GTK2
  f=.config/xsettingsd/xsettingsd.conf; [ -s "$f" ] || cp /etc/xsettingsd/xsettingsd.conf "$f"
  _ot_xs "$f" Net/ThemeName "$name"; _ot_xs "$f" Net/IconThemeName "$icons"; _ot_xs "$f" Gtk/FontName "$font"
  _ot_xs "$f" Gtk/CursorThemeName "$cursor"; _ot_xs "$f" Gtk/CursorThemeSize "$csize"
  x=$(sed -n 's/^gtk-color-scheme *= *"\(.*\)" *$/\1/p' "$t/gtk-2.0/gtkrc" 2>/dev/null | head -1); [ -n "$x" ] && _ot_xs "$f" Gtk/ColorScheme "$x"
  printf 'gtk-theme-name="%s"\ngtk-icon-theme-name="%s"\ngtk-cursor-theme-name="%s"\ngtk-font-name="%s"\n' "$name" "$icons" "$cursor" "$font" > .gtkrc-2.0

  # Qt5 and Qt6: Fusion with our palette, no GTK2 and no XWayland needed
  q=$(readlink -f "$real/../qt/colors/$name.conf")
  for f in qt5ct qt6ct; do
    [ -s .config/$f/$f.conf ] || cp /etc/xdg/$f/$f.conf .config/$f/$f.conf 2>/dev/null || continue
    _ot_ini .config/$f/$f.conf icon_theme "$icons"
    [ -f "$q" ] && { _ot_ini .config/$f/$f.conf style Fusion; _ot_ini .config/$f/$f.conf custom_palette true; _ot_ini .config/$f/$f.conf color_scheme_path "$q"; }
  done

  # libadwaita programs ignore theme names; they read this file when they start
  x=$(readlink -f "$real/../libadwaita/gtk.css"); [ -f "$x" ] && printf '@import url("file://%s");\n' "$x" > .config/gtk-4.0/gtk.css

  # GTK3, GTK4, bar, desktop, dark mode for libadwaita and browsers: one transaction, live
  printf "[/]\ncolor-scheme='prefer-dark'\nicon-theme='%s'\ncursor-theme='%s'\ncursor-size=%s\ngtk-theme='%s'\n" "$icons" "$cursor" "$csize" "$name" | $OT_BUS dconf load $OT_IFACE 2>/dev/null

  _ot_uservals > "$OT_STATE/dconf.after"; rm -rf "$OT_STATE/after"
  for f in $OT_FILES; do [ -e "$f" ] && mkdir -p "$OT_STATE/after/$(dirname "$f")" && cp -pL "$f" "$OT_STATE/after/$f"; done
  echo "$name" > "$OT_STATE/name"; _ot_live "$before"
}

orion_theme_restore() {
  _ot_session
  [ -e "$OT_STATE/name" ] || { echo "nothing to restore" >&2; return 1; }
  cd "$HOME" || return 1
  local f k v cur m d dirs before now set='[/]' reset=
  before=$(_ot_get icon-theme); m=$(mktemp)
  mv "$OT_STATE/name" "$OT_STATE/name.old"
  for f in $OT_FILES; do
    if _ot_undo "$f" "$m"; then
      [ -e "$f" ] || { mkdir -p "$(dirname "$f")"; cp -p "$OT_STATE/orig/$f" "$f"; }; cmp -s "$m" "$f" || cat "$m" > "$f"
    else rm -f "$f"; fi
  done
  now=$(_ot_uservals)
  for k in $OT_KEYS; do
    v=$(_ot_val "$k" < "$OT_STATE/dconf"); cur=$(printf '%s\n' "$now" | _ot_val "$k")
    # no longer our value: the user chose it, keep it (gtk-theme 'PiXtrix' alone is only the Control Centre's side effect)
    [ "$cur" = "$(_ot_val "$k" < "$OT_STATE/dconf.after")" ] || [ "$k=$cur" = "gtk-theme='PiXtrix'" ] || continue
    if [ -n "$v" ]; then set="$set
$k=$v"; else reset="$reset $k"; fi
  done
  [ "$set" = '[/]' ] || printf '%s\n' "$set" | $OT_BUS dconf load $OT_IFACE 2>/dev/null
  [ -z "$reset" ] || $OT_BUS sh -c 'i=$1; shift; for k; do dconf reset "$i$k"; done' _ $OT_IFACE $reset 2>/dev/null
  dirs=$(sort -ru "$OT_STATE/dirs"); rm -rf "$OT_STATE"; rm -f "$m"
  _ot_live "$before"
  for d in $dirs; do rmdir "$d" 2>/dev/null; done
  return 0
}
case ${1:-} in apply) shift; orion_theme_apply "$@";; restore) orion_theme_restore;; esac
