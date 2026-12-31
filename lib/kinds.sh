# shellcheck shell=bash
# kinds.sh: more kinds of settings for set_value, own_setting and undo_value of lib.sh.  Source it after lib.sh.
#   <kind>_get id  prints the person's own value; 1 = not set by the person, 2 = does not exist here
#   <kind>_set id value      <kind>_unset id
# In an id the parts are separated by "|".

# Dconf key without its schema (extensions installed in the home folder): set_value dkey /org/... "'text'"
dkey_get()   { local v; command -v dconf >/dev/null || return 2; v=$(DCONF_PROFILE=$(_dkey_own) dconf read "$1" 2>/dev/null) || :; [ -n "$v" ] || return 1; printf '%s' "$v"; }
dkey_set()   { with_bus dconf write "$1" "$2"; }
dkey_unset() { with_bus dconf reset "$1"; }
_dkey_own()  { [ -s "$O_TMP/own" ] || printf 'user-db:user\n' > "$O_TMP/own"; printf '%s' "$O_TMP/own"; }

# A GNOME extension that is installed: set_value gext UUID on
_gext_list() { gsettings get org.gnome.shell "$1" 2>/dev/null; }
_gext_put()  { # wanted list; an own value that is the same as the default goes away again
  with_bus gsettings reset org.gnome.shell enabled-extensions
  [ "$(_gext_list enabled-extensions)" = "$1" ] || with_bus gsettings set org.gnome.shell enabled-extensions "$1"
}
gext_get() {
  [ -d "$O_DATA/gnome-shell/extensions/$1" ] || [ -d "/usr/share/gnome-shell/extensions/$1" ] || return 2
  [[ $(_gext_list disabled-extensions) != *"'$1'"* ]] || return 2
  [[ $(_gext_list enabled-extensions) == *"'$1'"* ]] || return 1
  printf on
}
gext_set()   { local l; l=$(_gext_list enabled-extensions); case $l in *"'$1'"*) ;; '@as []'|'[]') _gext_put "['$1']";; *) _gext_put "${l%]}, '$1']";; esac; }
gext_unset() { local l; l=$(_gext_list enabled-extensions); l=${l//", '$1'"/}; l=${l//"'$1', "/}; l=${l//"'$1'"/}; [ "$l" != '[]' ] || l='@as []'; _gext_put "$l"; }

# Xfce: set_value xfce "channel|/property|type" value       type ints or doubles: a list, its values in one line
# (terminal.sh has a simpler kind called xfconf; this one also knows lists, and values that come from the distribution)
_xq() { with_bus xfconf-query "$@" 2>/dev/null; }
_xdef() { # channel property -> what the distribution set, asked once from a second xfconf with an empty home
  local f="$O_TMP/xfconf.$1"
  [ -e "$f" ] || XDG_CONFIG_HOME=$O_TMP dbus-run-session -- xfconf-query -c "$1" -l -v > "$f" 2>/dev/null || :
  sed -n "s|^$2  *||p" "$f"
}
xfce_get() {
  local c p t v; IFS='|' read -r c p t <<< "$1"; command -v xfconf-query >/dev/null || return 2
  v=$(_xq -c "$c" -p "$p") || return 1
  [ -z "$v" ] || [ "$v" != "$(_xdef "$c" "$p")" ] || return 1
  case $t in *s) v=${v#*:}; v=${v//$'\n'/ }; v=${v#"${v%%[! ]*}"};; esac
  printf '%s' "$v"
}
xfce_set() {
  local c p t a=() x; IFS='|' read -r c p t <<< "$1"
  case $t in
    *s) for x in $2; do a+=(-t "${t%s}" -s "$x"); done; _xq -c "$c" -p "$p" -r; _xq -c "$c" -p "$p" -n -a "${a[@]}";;
    *)  _xq -c "$c" -p "$p" -n -t "$t" -s "$2";;
  esac
}
xfce_unset() { local c p t; IFS='|' read -r c p t <<< "$1"; _xq -c "$c" -p "$p" -r; }

# KDE.  Files are read by us (kreadconfig mixes in the defaults), and written by KDE's own tools so that open programs follow.
_kv=''; for _kv in 6 5 ''; do if [ -z "$_kv" ] || command -v "kwriteconfig$_kv" >/dev/null; then break; fi; done
_kq() { # KDE's tools stop without a display; over ssh they need none
  if [ -z "${WAYLAND_DISPLAY:-}${DISPLAY:-}" ]; then with_bus env QT_QPA_PLATFORM=offscreen "$@"; else with_bus "$@"; fi
}
_kini() { # file section key -> the value in the person's own file
  local h='' l; [ -r "$O_CONFIG/$1" ] || return 1
  while IFS= read -r l || [ -n "$l" ]; do
    case $l in '['*']') h=$l;; "$3="*|"$3["*"]="*) if [ "$h" = "[$2]" ]; then printf '%s' "${l#*=}"; return 0; fi;; esac
  done < "$O_CONFIG/$1"; return 1
}
_kwrite() { # file section key value | --delete
  local f=$1 g=$2 k=$3 v=$4 a=(); [ -n "$_kv" ] || return 1
  while [[ $g == *']['* ]]; do a+=(--group "${g%%\]\[*}"); g=${g#*\]\[}; done; a+=(--group "$g")
  if [ "$_kv" = 6 ]; then a+=(--notify); fi
  if [ "$v" = --delete ]; then
    _kq "kwriteconfig$_kv" --file "$f" "${a[@]}" --key "$k" --delete ''; [ -s "$O_CONFIG/$f" ] || rm -f -- "$O_CONFIG/$f"
  else _kq "kwriteconfig$_kv" --file "$f" "${a[@]}" --key "$k" "$v"; fi
}
#   any key: set_value kconfig "kwinrc|org.kde.kdecoration2|ButtonsOnLeft" XIA        nested sections: "file|A][B][C|key"
kconfig_get()   { local f g k; IFS='|' read -r f g k <<< "$1"; [ -n "$_kv" ] || return 2; _kini "$f" "$g" "$k"; }
kconfig_set()   { local f g k; IFS='|' read -r f g k <<< "$1"; _kwrite "$f" "$g" "$k" "$2"; }
kconfig_unset() { local f g k; IFS='|' read -r f g k <<< "$1"; _kwrite "$f" "$g" "$k" --delete; }
#   colours: set_value kde colours Orion     (the file color-schemes/Orion.colors has to be there first)
#   also: icons, pointer ("name size"), style (Plasma), gtk
kde_get() {
  local v; [ -n "$_kv" ] || return 2
  case $1 in
    colours) _kini kdeglobals General ColorScheme;;
    icons)   _kini kdeglobals Icons Theme;;
    pointer) v=$(_kini kcminputrc Mouse cursorTheme) || return 1; printf '%s %s' "$v" "$(_kini kcminputrc Mouse cursorSize || :)";;
    style)   _kini plasmarc Theme name;;
    gtk)     v=$(_kq gdbus call --session --timeout 5 -d org.kde.GtkConfig -o /GtkConfig -m org.kde.GtkConfig.gtkTheme 2>/dev/null) || return 2; v=${v#"('"}; printf '%s' "${v%"',)"}";;
  esac
}
kde_set() {
  case $1 in
    colours) _kq plasma-apply-colorscheme "$2";;
    icons)   local p; for p in /usr/lib/*/libexec/plasma-changeicons /usr/libexec/plasma-changeicons /usr/lib/plasma-changeicons /usr/lib/libexec/plasma-changeicons ''; do [ -x "$p" ] && break; done
             if [ -n "$p" ]; then _kq "$p" "$2"; else _kwrite kdeglobals Icons Theme "$2"; fi;;
    pointer) if [ -n "${2##* }" ] && _kq plasma-apply-cursortheme "${2% *}" --size "${2##* }"; then :; else _kq plasma-apply-cursortheme "${2% *}"; fi
             if [ -n "${2##* }" ]; then [ "$(_kini kcminputrc Mouse cursorSize || :)" = "${2##* }" ] || _kwrite kcminputrc Mouse cursorSize "${2##* }"; else _kdrop kcminputrc 'Mouse|cursorSize'; fi;;
    style)   _kq plasma-apply-desktoptheme "$2";;
    gtk)     _kq gdbus call --session --timeout 5 -d org.kde.GtkConfig -o /GtkConfig -m org.kde.GtkConfig.setGtkTheme "$2";;
  esac
}
kde_unset() { # KDE's default on the screen first, then out of the file.  The other way round the tools say "is set already" and do nothing
  case $1 in
    colours) _kq plasma-apply-colorscheme "$(_kdef kdeglobals General ColorScheme BreezeLight)"; _kdrop kdeglobals 'General|ColorScheme' 'General|ColorSchemeHash' 'Colors:*' 'ColorEffects:*' 'WM';;
    icons)   kde_set icons "$(_kdef kdeglobals Icons Theme breeze)"; _kdrop kdeglobals 'Icons|Theme';;
    pointer) _kq plasma-apply-cursortheme "$(_kdef kcminputrc Mouse cursorTheme breeze_cursors)"; _kdrop kcminputrc 'Mouse|cursorTheme' 'Mouse|cursorSize';;
    style)   _kq plasma-apply-desktoptheme "$(_kdef plasmarc Theme name default)"; if pgrep -u "$EUID" -x plasmashell >/dev/null; then sleep 1.5; fi; _kdrop plasmarc 'Theme|name';;
  esac
}
_kdef() { # file section key fallback -> what counts without a value of the person: the distribution's choice, kept in kdedefaults
  local v; v=$(XDG_CONFIG_HOME=$O_TMP XDG_CONFIG_DIRS="$O_CONFIG/kdedefaults:${XDG_CONFIG_DIRS:-/etc/xdg}" "kreadconfig$_kv" --file "$1" --group "$2" --key "$3" 2>/dev/null) || :
  printf '%s' "${v:-$4}"
}
_kdrop() { # file, then "section|key" or a whole section, with * for any end.  KDE's own shape: no empty sections, one blank line between them
  local f="$O_CONFIG/$1" l s h='' body='' out='' gone=''; shift; [ -f "$f" ] || return 0
  while IFS= read -r l || [ -n "$l" ]; do
    [ -n "$l" ] || continue
    case $l in
      '['*']') if [ -n "$body" ]; then out+="${out:+$'\n'}$h$body"; fi; h=$l$'\n' body='' gone='' s=${l#\[}; s=${s%\]}
        # shellcheck disable=SC2053
        for l; do if [[ $l != *'|'* ]] && [[ $s == $l ]]; then gone=1; fi; done;;
      *) for s; do if [[ $s == *'|'* ]] && [ "$h" = "[${s%|*}]"$'\n' ]; then case $l in "${s#*|}="*|"${s#*|}["*) continue 2;; esac; fi; done
        [ -n "$gone" ] || body+=$l$'\n';;
    esac
  done < "$f"
  if [ -n "$body" ]; then out+="${out:+$'\n'}$h$body"; fi
  if [ -n "$out" ]; then printf '%s' "$out" > "$f.orion-tmp" && cat "$f.orion-tmp" > "$f"; rm -f -- "$f.orion-tmp"; else rm -f -- "$f"; fi
}

# The Plasma desktop itself, through its own script interface; it has to be running
#   set_value plasma wallpaper /path/picture.png       set_value plasma panels "dock bottom none 0"
_kjs() { local v; v=$(_kq dbus-send --session --print-reply=literal --reply-timeout=8000 --dest=org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript string:"$1" 2>/dev/null) || return 1; printf '%s' "${v#"${v%%[![:space:]]*}"}"; }
plasma_get() {
  local v; command -v dbus-send >/dev/null && command -v plasmashell >/dev/null || return 2
  case $1 in
    wallpaper) v=$(_kjs 'print(JSON.stringify(desktops().map(function(d){var o={id:d.id,plugin:d.wallpaperPlugin,keys:{}};d.currentConfigGroup=["Wallpaper",d.wallpaperPlugin,"General"];d.configKeys.forEach(function(k){o.keys[k]=d.readConfig(k);});return o;})));');;
    panels)    v=$(_kjs 'print(JSON.stringify(panels().map(function(p){var o={id:p.id};["location","alignment","lengthMode","height","hiding","floating","offset","minimumLength","maximumLength"].forEach(function(k){if(p[k]!==undefined)o[k]=p[k];});return o;})));');;
  esac || return 2
  case $v in '['*) printf '%s' "$v";; *) return 2;; esac
}
plasma_set() {
  case "$1 $2" in
    "wallpaper ["*) _kjs "var s=$2;"'s.forEach(function(q){var d=desktopById(q.id);if(!d)return;d.wallpaperPlugin=q.plugin;d.currentConfigGroup=["Wallpaper",q.plugin,"General"];d.configKeys.forEach(function(k){if(!(k in q.keys))d.writeConfig(k,"");});for(var k in q.keys)d.writeConfig(k,q.keys[k]);d.reloadConfig();});';;
    "wallpaper "*)  _kq plasma-apply-wallpaperimage "$2";;
    "panels ["*)    _kjs "var s=$2;"'s.forEach(function(q){var p=panelById(q.id);if(!p)return;for(var k in q)if(k!="id")p[k]=q[k];});';;
    "panels dock "*)
      local place hide high; read -r _ place hide high <<< "$2"
      _kjs "var want={place:\"$place\",hide:\"$hide\",high:$high};"'var a=panels(),p=a.filter(function(p){return p.widgets("org.kde.plasma.icontasks").length+p.widgets("org.kde.plasma.taskmanager").length;})[0]||a[0];if(p){p.location=want.place;p.alignment="center";p.hiding=want.hide;if(p.floating!==undefined)p.floating=true;p.height=want.high||Math.max(44,Math.min(60,Math.round(screenGeometry(p.screen).height/14)));if(p.lengthMode!==undefined)p.lengthMode="fit";}';;
  esac
}
plasma_unset() { return 0; }

# LXQt's desktop picture.  pcmanfm-qt keeps its settings in memory and writes all of them when it is closed in the normal way:
#      a value that only changes in the file comes back.  So a running one is told, too.        set_value lxqt wallpaper "zoom /path/picture.png"
_lq_file() { REPLY=$O_CONFIG/pcmanfm-qt/lxqt/settings.conf; }
_lq_read() { # file -> "mode picture"
  awk '/^\[/ {on = ($0 == "[Desktop]")} on && /^Wallpaper=/ {w = substr($0, 11)} on && /^WallpaperMode=/ {m = substr($0, 15)} END {if (w == "") exit 1; print (m == "" ? "stretch" : m) " " w}' "$1" 2>/dev/null
}
_lq_tell() { # "mode picture" to the running program
  pgrep -u "$EUID" -x pcmanfm-qt >/dev/null || return 1
  QT_QPA_PLATFORM=offscreen with_bus timeout 60 pcmanfm-qt --profile lxqt --set-wallpaper "${1#* }" --wallpaper-mode "${1%% *}" >/dev/null 2>&1
}
_lq_drop() { local t; _lq_file; [ -f "$REPLY" ] || return 0; t=$(awk '/^\[/ {on = ($0 == "[Desktop]")} !(on && /^Wallpaper(Mode)?=/)' "$REPLY") || return 1; printf '%s\n' "$t" > "$REPLY"; }
lxqt_get() { command -v pcmanfm-qt >/dev/null || return 2; _lq_file; _lq_read "$REPLY" || return 1; }
lxqt_set() {
  local v=$2 t; if _lq_tell "$v"; then return 0; fi
  _lq_drop; _lq_file; mkdir -p "${REPLY%/*}"; [ -f "$REPLY" ] || : > "$REPLY"; grep -qx '\[Desktop\]' "$REPLY" || printf '[Desktop]\n' >> "$REPLY"
  t=$(W="Wallpaper=${v#* }" M="WallpaperMode=${v%% *}" awk '{print} $0 == "[Desktop]" {print ENVIRON["W"]; print ENVIRON["M"]}' "$REPLY") && printf '%s\n' "$t" > "$REPLY"
}
lxqt_unset() { # LXQt's own picture first on the screen, then out of the file
  local f v; for f in /etc/xdg/pcmanfm-qt/lxqt/settings.conf /usr/share/pcmanfm-qt/lxqt/settings.conf; do if v=$(_lq_read "$f"); then _lq_tell "$v" || :; break; fi; done; _lq_drop
}
