# shellcheck shell=bash
# Dock, launcher and quick settings.
shell_about() { echo "The dock, the launcher and quick settings"; }
shell_fits()  { own_dock || { echo "this desktop keeps its own dock and menu"; return 1; }; }
shell_needs() {
  echo "apt:python3-gi apt:python3-cairo apt:gir1.2-gtk-3.0 apt:libgtk-layer-shell0 apt:librsvg2-common" \
       "dnf:python3-gobject dnf:python3-cairo dnf:gtk3 dnf:gtk-layer-shell dnf:librsvg2" \
       "pacman:python-gobject pacman:python-cairo pacman:gtk3 pacman:gtk-layer-shell pacman:librsvg" \
       "apk:py3-gobject3 apk:py3-cairo apk:gtk+3.0 apk:gtk-layer-shell apk:librsvg" \
       "zypper:python3-gobject zypper:python3-cairo zypper:typelib-1_0-Gtk-3_0 zypper:libgtk-layer-shell0 zypper:gdk-pixbuf-loader-rsvg"
}
shell_apply() {
  local now; now=$(git -C "$ORION_HOME" rev-parse HEAD 2>/dev/null) || now=$(cat -- "$ORION_HOME/VERSION")
  recall shell_version; if [ "$REPLY" != "$now" ]; then O_RENEW+=' shell'; remember shell_version "$now"; fi
  command_line "$ORION_HOME/shell/bin/orion-shell"
  put_text -r "$O_CONFIG/autostart/orion-shell.desktop" <<X
[Desktop Entry]
Type=Application
Name=Orion
Comment=The dock, the launcher and the cards of Orion
Exec=${REPLY//%/%%}
Icon=start-here
NoDisplay=true
X-GNOME-Autostart-enabled=true
X
}
shell_live() {
  local do=$ORION_HOME/shell/bin/orion-do
  in_session || return 0
  if [ -f "$O_CONFIG/autostart/orion-shell.desktop" ]; then start_detached "$ORION_HOME/bin/orion" dock restart
  elif [ -x "$do" ]; then "$do" quit 2>/dev/null || :; fi
}
shell_remove() { # it has to be gone before its notes are removed, also one that is only just starting
  local n ours='bin/orion dock restart|shell/bin/orion-shell|orion_shell\.main'
  for ((n = 0; n < 40; n++)); do
    pgrep -u "$EUID" -f "$ours" > /dev/null || return 0
    if ((n % 4 == 0)); then "$ORION_HOME/shell/bin/orion-do" quit 2>/dev/null || :; fi
    sleep .25
  done
  pkill -u "$EUID" -f "$ours" || :
}
shell_check() {
  [ -f "$O_CONFIG/autostart/orion-shell.desktop" ] || { echo "the dock does not start with the session"; return 1; }
}
