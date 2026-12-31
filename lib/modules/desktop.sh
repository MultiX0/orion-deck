# shellcheck shell=bash disable=SC2153,SC2154
# Other desktops: GNOME, KDE Plasma, Xfce, MATE, Cinnamon, LXQt, LXDE, sway, Hyprland.
# shellcheck source=../detect.sh disable=SC1091
. "$HERE/lib/detect.sh"
# shellcheck source=../kinds.sh disable=SC1091
. "$HERE/lib/kinds.sh"
OD_SANS='Orion Sans' OD_MONO='Orion Mono' OD_BG=#0f0f12 OD_FG=#e6e6ea OD_BAR=#0c0c0f OD_ACCENT=#a8ccd8 OD_SELECT=#24374b

desk() { # SYS_DESKTOP and all the others, asked once in a run; _fits runs in a copy of the shell, so the answer waits in a file
  if [ -n "${SYS_DESKTOP:-}" ]; then return 0; fi
  if [ -s "$O_TMP/desk" ]; then . "$O_TMP/desk"; return 0; fi
  orion_detect; if [ -n "$SYS_CONFIG_DIRS" ]; then export XDG_CONFIG_DIRS=$SYS_CONFIG_DIRS; fi
  local v; for v in "${!SYS_@}"; do printf '%s=%q\n' "$v" "${!v}"; done > "$O_TMP/desk"
}
own_dock() { desk; [ "$SYS_DOCK" = layer ] || [ "$SYS_DOCK" = x11 ]; }  # can our dock run here?  GNOME, KDE and Cinnamon keep theirs

desktop_about() { echo "The colours and the dock of GNOME, KDE, Xfce and other desktops"; }
desktop_fits()  { desk; case $SYS_DESKTOP in gnome|budgie|phosh|kde|xfce|mate|cinnamon|lxqt|lxde|openbox|sway|hyprland) ;; *) echo "this desktop needs nothing more"; return 1;; esac; }
desktop_apply() {
  desk; choice look.theme; if [ "$REPLY" != orion ]; then return 0; fi
  case $SYS_DESKTOP in gnome|budgie|phosh) _desktop_gnome;; *) "_desktop_$SYS_DESKTOP";; esac
}

_desktop_rgb() { local c=${1#\#}; REPLY=$(awk -v r=$((16#${c:0:2})) -v g=$((16#${c:2:2})) -v b=$((16#${c:4:2})) 'BEGIN{printf "%.4f %.4f %.4f", r/255, g/255, b/255}'); }
_desktop_settings() { local k v; while IFS='|' read -r k v; do if [ -n "$k" ]; then set_gsetting "$1" "$k" "$v"; fi; done; }

_desktop_gnome() {
  local u=dash-to-dock@micxgx.gmail.com k v place size hide seen
  set_gsetting org.gnome.desktop.interface accent-color slate  # from GNOME 47; lib.sh leaves it out where it does not exist
  choice dock.enabled; if [ "$REPLY" = false ]; then return 0; fi
  if [ ! -d /usr/share/gnome-shell/extensions/ubuntu-dock@ubuntu.com ] || [ "$SYS_SESSION" = gnome ]; then  # Ubuntu has a dock; its second session "gnome" does not use it
    seen=0; gext_get "$u" >/dev/null || seen=$?
    if [ "$seen" = 2 ]; then warn "GNOME has no dock of its own. Install the extension Dash to Dock and start this again, then Orion gives it its look."; return 0; fi
    set_value gext "$u" on
  fi
  choice dock.position; place=${REPLY^^}; choice dock.size; size=$REPLY; if [ "$size" = 0 ]; then size=40; fi; choice dock.opacity; v=$REPLY
  choice dock.hide; hide=$REPLY; k=/org/gnome/shell/extensions/dash-to-dock  # the same keys for Ubuntu's dock
  set_value dkey $k/background-opacity "$(printf '0.%02d' $((v > 99 ? 99 : v)))"
  while read -r k v; do set_value dkey "/org/gnome/shell/extensions/dash-to-dock/$k" "$v"; done << X
dock-position '$place'
extend-height false
dock-fixed $([ "$hide" = covered ] || [ "$hide" = always ] && echo false || echo true)
intellihide $([ "$hide" = covered ] && echo true || echo false)
always-center-icons true
dash-max-icon-size $size
show-apps-at-top true
running-indicator-style 'DOTS'
transparency-mode 'FIXED'
custom-background-color true
background-color '$OD_BAR'
custom-theme-shrink false
disable-overview-on-startup true
X
}

_desktop_kde() { # Plasma writes the GTK settings files itself: theme.sh leaves them alone here, and the theme goes in through Plasma
  local f g place hide=none
  put_file "$ORION_HOME/theme/kde/Orion.colors" "$O_DATA/color-schemes/Orion.colors"
  make_dir "$O_DATA/icons"; put_link "$ORION_HOME/theme/icons/Orion" "$O_DATA/icons/Orion"
  put_block -c '/*|*/' "$O_CONFIG/gtk-4.0/gtk.css" look < "$ORION_HOME/theme/libadwaita/gtk.css"  # a block, because Plasma adds a line of its own to this file
  # style before colours: the undo goes backwards, and an open panel follows only when the colours are back before the style
  set_value kde style breeze-dark; set_value kde colours Orion; set_value kde icons Orion; set_value kde pointer 'Orion 24'; set_value kde gtk Orion
  if [ "$_kv" = 5 ]; then f="$OD_SANS,10.5,-1,5,50,0,0,0,0,0" g=50; else f="$OD_SANS,10.5,-1,5,400,0,0,0,0,0,0,0,0,0,0,1" g=400; fi
  set_value kconfig 'kdeglobals|General|font' "$f"; set_value kconfig 'kdeglobals|General|menuFont' "$f"; set_value kconfig 'kdeglobals|General|toolBarFont' "$f"
  set_value kconfig 'kdeglobals|General|smallestReadableFont' "${f/,10.5,/,9,}"; f=${f/#$OD_SANS/$OD_MONO}; set_value kconfig 'kdeglobals|General|fixed' "${f/,10.5,/,11,}"
  set_value kconfig 'kdeglobals|WM|activeFont' "$OD_SANS,10,-1,5,$([ "$g" = 50 ] && echo '57,0,0,0,0,0' || echo '500,0,0,0,0,0,0,0,0,0,0,1')"
  if ! plasma_get panels >/dev/null; then orion_incomplete; warn "Plasma is not running for $USER. Start this again inside the desktop, then the dock follows."; return 0; fi
  choice dock.enabled; if [ "$REPLY" = false ]; then return 0; fi
  choice dock.position; place=$REPLY; choice dock.hide; case $REPLY in covered) hide=dodgewindows;; always) hide=autohide;; esac
  choice dock.size; set_value plasma panels "dock $place $hide $((REPLY > 0 ? REPLY + 16 : 0))"
}

_desktop_xfce() {
  local n p x=xsettings place; _desktop_xfce_runs || { orion_incomplete; warn "Xfce is not running for $USER. Start this again inside the desktop."; return 0; }
  set_value xfce "$x|/Net/ThemeName|string" Orion; set_value xfce "$x|/Net/IconThemeName|string" Orion
  set_value xfce "$x|/Gtk/CursorThemeName|string" Orion; set_value xfce "$x|/Gtk/CursorThemeSize|int" 24
  set_value xfce "$x|/Gtk/FontName|string" "$OD_SANS 10.5"; set_value xfce "$x|/Gtk/MonospaceFontName|string" "$OD_MONO 11"
  set_value xfce 'xfwm4|/general/title_font|string' "$OD_SANS Medium 10"  # its theme "Default" takes the colours of the GTK theme
  if [ -d "$HOME/.themes/Orion/xfwm4" ]; then set_value xfce 'xfwm4|/general/theme|string' Orion; fi
  set_value xfce 'xfce4-panel|/panels/dark-mode|bool' true; _desktop_rgb "$OD_BAR"; p=$REPLY
  choice dock.enabled; if [ "$REPLY" = true ]; then choice dock.position; place=$REPLY; else place=none; fi
  for n in $(_xq -c xfce4-panel -p /panels | tail -n +3); do
    set_value xfce "xfce4-panel|/panels/panel-$n/background-style|uint" 1; set_value xfce "xfce4-panel|/panels/panel-$n/background-rgba|doubles" "$p 0.92"
    x=$(_xq -c xfce4-panel -p "/panels/panel-$n/position") || x=''
    if [ "$place" = bottom ] && [[ $x =~ ^p=(4|8|10|12)\; ]]; then set_value xfce "xfce4-panel|/panels/panel-$n/autohide-behavior|uint" 2; fi
  done
  while read -r n p; do case $p in applicationsmenu|whiskermenu) set_value xfce "xfce4-panel|$n/button-icon|string" start-here; esac; done < <(_xq -c xfce4-panel -l -v | grep -E '^/plugins/plugin-[0-9]+ ')
}
_desktop_xfce_runs() { command -v xfconf-query >/dev/null && _xq -c xsettings -l >/dev/null; }

_desktop_mate() {
  local t p=org.mate.panel.toplevel.background
  _desktop_settings org.mate.interface << X
gtk-theme|Orion
icon-theme|Orion
font-name|$OD_SANS 10.5
document-font-name|$OD_SANS 10.5
monospace-font-name|$OD_MONO 11
X
  set_gsetting org.mate.peripherals-mouse cursor-theme Orion; set_gsetting org.mate.peripherals-mouse cursor-size 24
  set_gsetting org.mate.Marco.general titlebar-font "$OD_SANS Medium 10"
  if [ -d "$HOME/.themes/Orion/metacity-1" ]; then set_gsetting org.mate.Marco.general theme Orion; fi
  for t in $(gsettings get org.mate.panel toplevel-id-list 2>/dev/null | tr -d "[],'@as"); do
    set_gsetting "$p:/org/mate/panel/toplevels/$t/background/" type color; set_gsetting "$p:/org/mate/panel/toplevels/$t/background/" color 'rgba(12,12,15,0.92)'
  done
}

_desktop_cinnamon() {
  _desktop_settings org.cinnamon.desktop.interface << X
gtk-theme|Orion
icon-theme|Orion
cursor-theme|Orion
cursor-size|24
font-name|$OD_SANS 10.5
X
  set_gsetting org.cinnamon.desktop.wm.preferences titlebar-font "$OD_SANS Medium 10"
}

_desktop_gtk_files() { # X11 without a program that hands out the settings: GTK reads only these files there
  local v f; for v in 3.0 4.0; do f=$O_CONFIG/gtk-$v/settings.ini
    set_ini_key "$f" Settings gtk-theme-name Orion; set_ini_key "$f" Settings gtk-icon-theme-name Orion; set_ini_key "$f" Settings gtk-font-name "$OD_SANS 10.5"
    set_ini_key "$f" Settings gtk-cursor-theme-name Orion; set_ini_key "$f" Settings gtk-cursor-theme-size 24; set_ini_key "$f" Settings gtk-application-prefer-dark-theme true
  done
}
_desktop_openbox() { _desktop_gtk_files; }

_desktop_lxqt() {
  local f="$O_CONFIG/lxqt/lxqt.conf" s=/usr/share/lxqt n k v; _desktop_gtk_files
  while IFS='|' read -r n k v; do set_ini_key -s "$s/lxqt.conf" "$f" "$n" "$k" "$v"; done << X
General|theme|dark
General|icon_theme|Orion
General|palette_override|true
Palette|window_color|$OD_BG
Palette|base_color|#111115
Palette|highlight_color|$OD_SELECT
Palette|window_text_color|$OD_FG
Palette|text_color|#f4f4f5
Palette|highlighted_text_color|#f4f4f5
Palette|link_color|$OD_ACCENT
Palette|link_visited_color|#7cb8ce
Qt|font|"$OD_SANS,10.5,-1,5,50,0,0,0,0,0"
Qt|style|Fusion
X
  f=$O_CONFIG/lxqt/session.conf; set_ini_key -s "$s/session.conf" "$f" Mouse cursor_theme Orion; set_ini_key "$f" Mouse cursor_size 24
}

_desktop_lxde() {
  local f="$O_CONFIG/lxsession/LXDE/desktop.conf" k v
  while IFS='|' read -r k v; do set_ini_key -s /etc/xdg/lxsession/LXDE/desktop.conf "$f" GTK "$k" "$v"; done << X
sNet/ThemeName|Orion
sNet/IconThemeName|Orion
sGtk/FontName|$OD_SANS 10.5
sGtk/CursorThemeName|Orion
iGtk/CursorThemeSize|24
X
}

_desktop_sway() {
  local f="$O_CONFIG/sway/config"
  put_block "$O_CONFIG/sway/orion.conf" look << X
seat * xcursor_theme Orion 24
font pango:$OD_SANS 10
default_border pixel 1
client.focused          #46647a $OD_SELECT #f4f4f5 $OD_ACCENT #46647a
client.focused_inactive #26262d #16161c $OD_FG #26262d #26262d
client.unfocused        #26262d $OD_BAR #9a9aa3 #26262d #26262d
X
  if [ -e "$f" ]; then put_block "$f" look <<< "include $O_CONFIG/sway/orion.conf"
  else put_block "$f" look <<< "include /etc/sway/config${NL}include $O_CONFIG/sway/orion.conf"; fi
}

_desktop_hyprland() { # up to 0.54 only hyprland.conf; 0.55 and 0.56 take hyprland.lua when it exists; from 0.57 only Lua
  local d="$O_CONFIG/hypr" v lua=0; v=$(Hyprland --version 2>/dev/null | grep -oEm1 '[0-9]+\.[0-9]+' | head -n 1) || v=0.0; v=${v#*.}
  if [ -e "$d/hyprland.lua" ] || [ "${v:-0}" -ge 57 ]; then lua=1; fi
  if [ "$lua" = 1 ] && [ -e "$d/hyprland.lua" ]; then
    put_block -c '--' "$d/orion.lua" look << 'X'
hl.config({ general = { border_size = 1, col = { active_border = "rgba(a8ccd888)", inactive_border = "rgba(26262dff)" } }, decoration = { rounding = 12 } })
hl.env("XCURSOR_THEME", "Orion"); hl.env("XCURSOR_SIZE", "24")
X
    put_block -c '--' "$d/hyprland.lua" look <<< 'pcall(require, "orion")'
  elif [ "$lua" = 0 ] && [ -e "$d/hyprland.conf" ]; then
    put_block "$d/orion.conf" look << 'X'
general { border_size = 1
  col.active_border = rgba(a8ccd888)
  col.inactive_border = rgba(26262dff) }
decoration { rounding = 12 }
env = XCURSOR_THEME,Orion
env = XCURSOR_SIZE,24
X
    put_block "$d/hyprland.conf" look <<< "source = $d/orion.conf"
  fi
}

desktop_live() {
  desk; case $SYS_DESKTOP in
    lxde) if [ -n "$SYS_X" ]; then DISPLAY=$SYS_X quiet with_bus gdbus call --session --timeout 5 -d org.lxde.SessionManager -o /org/lxde/SessionManager -m org.lxde.SessionManager.ReloadSettingsDaemon || :; fi;;
    sway) quiet swaymsg reload || :;;
  esac
}

_desktop_xfce_screens() { # one line for every screen and workspace.  Xfce 4.20 has no entries for them until somebody changes the picture, so they are named here
  local n o i; { _xq -c xfce4-desktop -l | sed -nE 's#^(/backdrop/screen[0-9]+/monitor[^/]+/workspace[0-9]+)/.*#\1#p'
    n=$(_xq -c xfwm4 -p /general/workspace_count) || n=4
    if [ -n "$SYS_X" ]; then DISPLAY=$SYS_X xrandr --listmonitors 2>/dev/null | awk 'NR > 1 {print $NF}' | while IFS= read -r o; do for ((i = 0; i < n; i++)); do echo "/backdrop/screen0/monitor$o/workspace$i"; done; done; fi; } | sort -u
}
own_picture() { # to be called by the wallpaper part before the first own picture: what the desktop shows now is written down, the undo brings it back
  local s; desk  # GNOME, MATE, Cinnamon and pcmanfm: lib/modules/wallpapers.sh does it already
  case $SYS_DESKTOP in
    kde)  own_setting plasma wallpaper;;
    lxqt) own_setting lxqt wallpaper;;
    xfce) while IFS= read -r s; do own_setting xfce "xfce4-desktop|$s/last-image|string"; own_setting xfce "xfce4-desktop|$s/image-style|int"; done < <(_desktop_xfce_screens);;
  esac
}
