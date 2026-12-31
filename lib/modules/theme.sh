# shellcheck shell=bash
# GTK, Qt, icons, cursor, font and window frames.
# look.theme = system goes back to the old theme.
theme_about() { echo "The dark look: programs, menus, icons and pointer"; }
theme_fits()  { command -v gsettings >/dev/null || { echo "there is no desktop on this system"; return 1; }; }
theme_needs() { echo "apt:dconf-cli dnf:dconf pacman:dconf apk:dconf zypper:dconf"; }
theme_apply() {
  local place
  put_link "$ORION_HOME/theme/Orion" "$HOME/.themes/Orion"; put_link "$ORION_HOME/theme/icons/Orion" "$HOME/.icons/Orion"
  for place in gtk-update-icon-cache gtk4-update-icon-cache; do
    if command -v "$place" >/dev/null; then quiet "$place" -f -q "$HOME/.icons/Orion" || :; break; fi
  done
  choice look.size; if [ "$REPLY" != 100 ]; then set_gsetting org.gnome.desktop.interface text-scaling-factor "$(printf '%d.%02d' $((REPLY / 100)) $((REPLY % 100)))"; fi
  if [ ! -e "$HOME/.face" ] || [ -n "${F_how["$HOME/.face"]+x}" ] || cmp -s "$HOME/.face" /etc/skel/.face; then put_file "$ORION_HOME/system/greeter/user.png" "$HOME/.face"; fi

  choice look.theme; if [ "$REPLY" != orion ]; then return 0; fi
  desk; if [ "$SYS_DESKTOP" = kde ]; then return 0; fi  # Plasma writes these settings itself: lib/modules/desktop.sh
  set_gsetting org.gnome.desktop.interface font-name 'Orion Sans 10.5'
  set_gsetting org.gnome.desktop.interface monospace-font-name 'Orion Mono 11'
  set_value look user Orion
  if [ "$O_REPAIR" = 1 ] && [ "$O_DRY" != 1 ]; then quiet look_set user Orion || :; fi
  if command -v labwc >/dev/null; then
    frame_block look <<'X'
  <theme>
    <name>Orion</name>
    <font place="ActiveWindow"><name>Orion Sans</name><size>10</size><weight>Medium</weight><slant>Normal</slant></font>
    <font place="InactiveWindow"><name>Orion Sans</name><size>10</size><weight>Medium</weight><slant>Normal</slant></font>
    <font place="MenuHeader"><name>Orion Sans</name><size>10</size><weight>Medium</weight><slant>Normal</slant></font>
    <font place="MenuItem"><name>Orion Sans</name><size>10</size><weight>Normal</weight><slant>Normal</slant></font>
    <font place="OnScreenDisplay"><name>Orion Sans</name><size>10</size><weight>Normal</weight><slant>Normal</slant></font>
  </theme>
X
  fi
  if x11_session; then _x11_look; fi
}
_x11_look() { # Raspberry Pi's X11 session keeps the look in two files of its own
  local k v place font='' f="$O_CONFIG/lxsession/$REPLY/desktop.conf" s="/etc/xdg/lxsession/$REPLY/desktop.conf"
  while IFS='|' read -r k v; do set_ini_key -s "$s" "$f" GTK "$k" "$v"; done <<'X'
sNet/ThemeName|Orion
sNet/IconThemeName|Orion
sGtk/FontName|Orion Sans 10.5
sGtk/CursorThemeName|Orion
iGtk/CursorThemeSize|24
sGtk/ColorScheme|selected_bg_color:#24374b\nselected_fg_color:#f4f4f5\nbar_bg_color:#0c0c0f\nbar_fg_color:#f4f4f5\n
X
  for place in ActiveWindow:Medium InactiveWindow:Medium MenuHeader:Medium MenuItem:Normal ActiveOnScreenDisplay:Normal InactiveOnScreenDisplay:Normal; do
    font+="    <font place=\"${place%:*}\"><name>Orion Sans</name><size>10</size><weight>${place#*:}</weight><slant>Normal</slant></font>$NL"
  done
  printf '  <theme>\n    <name>Orion</name>\n%s  </theme>\n' "$font" | box_block look
}
theme_live() {
  reload_windows
  if [ -n "${DISPLAY:-}" ] && pgrep -u "$EUID" -x lxsession >/dev/null; then quiet with_bus gdbus call --session --timeout 5 -d org.lxde.SessionManager -o /org/lxde/SessionManager -m org.lxde.SessionManager.ReloadSettingsDaemon || :; fi
}
theme_check() {
  local now; choice look.theme; if [ "$REPLY" != orion ]; then return 0; fi
  now=$(gsettings get org.gnome.desktop.interface gtk-theme 2>/dev/null) || return 0
  [ "$now" = "'Orion'" ] || { echo "the theme is ${now:-not set} instead of Orion"; return 1; }
  [ -e "$HOME/.themes/Orion/index.theme" ] || { echo "the theme files are not there"; return 1; }
}
