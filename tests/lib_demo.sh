#!/usr/bin/env bash
# shellcheck disable=SC1091,SC2317
# lib_demo.sh: a small installer built on lib.sh, only for test_lib.sh.  It has the same kinds of steps as the real one.
#   PKG=<package folder> lib_demo.sh install|uninstall|menu [modules...]
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=../lib/lib.sh
. "$here/../lib/lib.sh"
ALL="look shell terminal keyboard dock${MORE:+ $MORE}"; if [ -n "${GONE:-}" ]; then ALL="look shell keyboard dock"; fi        # GONE: a version without the part "terminal"

mod_look() {
  put_tree "$PKG/theme" "$O_DATA/themes/Orion"
  put_tree "$PKG/fonts" "$O_DATA/fonts/orion"
  put_file "$PKG/themerc" "$O_CONFIG/labwc/themerc-override"
  if [ -n "${GSET:-}" ]; then
    set_gsetting org.gnome.desktop.interface gtk-theme Orion
    set_gsetting org.gnome.desktop.interface icon-theme Orion
    set_gsetting org.gnome.desktop.interface cursor-size 32
    set_gsetting org.not.here key value
  fi
}
mod_shell() {
  put_block "$HOME/.bashrc" shell < "$PKG/bashrc-block"
  if [ -f "$HOME/.zshrc" ] || [ -L "$HOME/.zshrc" ]; then put_block "$HOME/.zshrc" shell < "$PKG/bashrc-block"; fi
  put_file "$PKG/fastfetch.jsonc" "$O_CONFIG/fastfetch/config.jsonc"
}
mod_terminal() {
  local k v
  while IFS='=' read -r k v; do set_ini_key -s "${SEED:-/none}" "$O_CONFIG/lxterminal/lxterminal.conf" general "$k" "$v"; done < "$PKG/terminal.keys"
  set_ini_key "$O_CONFIG/libfm/libfm.conf" ui big_icon_size 64
  set_ini_key "$O_CONFIG/top.conf" '' first 1
}
mod_keyboard() { put_file "$PKG/squeekboard.desktop" "$O_CONFIG/autostart/squeekboard.desktop"; }
mod_dock() {
  put_tree "$PKG/app" "$O_DATA/orion/app"
  put_link "$O_DATA/orion/app/orion" "$O_BIN/orion"
  put_block "$O_CONFIG/labwc/autostart" dock <<< 'orion-shell &'
  user_dir PICTURES Pictures; make_dir "$REPLY/Orion"
  put_block -b '</menu>' -c '<!--|-->' "$O_CONFIG/labwc/menu.xml" menu <<< '<item label="Orion settings"/>'
}

mod_program() { # what the settings window, the wallpaper chooser and the keyboard button change later, and a file that two tools write
  own_file "$O_CONFIG/orion/orion.json"; own_file "$O_CONFIG/owned.conf"
  own_ini_key -s "$PKG/items-template" "$O_CONFIG/pcmanfm/items.conf" '*' wallpaper; own_ini_key -s "$PKG/items-template" "$O_CONFIG/pcmanfm/items.conf" '*' mode
  own_ini_key "$O_CONFIG/wf-panel-pi/wf-panel-pi.ini" panel offset; own_ini_key "$O_CONFIG/new.ini" group key
  put_block -s "$PKG/rc-template" -b '</openbox_config>' -c '<!--|-->' "$O_CONFIG/labwc/rc.xml" keys <<< '<keyboard/>'
  if [ -n "${GSET:-}" ]; then own_setting gsetting "org.gnome.desktop.a11y.applications screen-keyboard-enabled"; own_setting gsetting "org.gnome.desktop.interface font-name"; fi
}
mod_xml() { put_block -s "$PKG/rc-template" -b '</openbox_config>' -c '<!--|-->' "$O_CONFIG/labwc/rc.xml" rc < "$PKG/rc-block"; }
mod_run() { start_detached sleep 6; }                                   # like the dock: goes on after the installer
mod_pipe() { # text that is made while it is put there, and two blocks of two parts in one file
  local k; for k in F11 F12; do echo "<keyboard><keybind key=\"$k\"/></keyboard>"; done | O_REPAIR=1 put_block -s "$PKG/rc-template" -b '</openbox_config>' -c '<!--|-->' "$O_CONFIG/labwc/rc.xml" pipe
  while IFS= read -r k; do set_ini_key "$O_CONFIG/pipe.ini" group "$k" 1; done < <(printf 'a\nb\n'); sort "$PKG/terminal.keys" | while IFS='=' read -r k _; do set_ini_key "$O_CONFIG/pipe.ini" group "$k" 2; done
  if [ -n "${COPY:-}" ]; then ( put_file "$PKG/themerc" "$O_CONFIG/in-a-copy" ) || echo "refused"; k=$(put_link /x "$O_CONFIG/in-a-copy") || echo "refused"; ( echo x | put_block "$O_CONFIG/in-a-copy" x ) || echo "refused"; fi
}
changed() { local m; if [ -n "${SHOW:-}" ]; then for m in $ALL; do if orion_changed "$m"; then echo "changed $m"; fi; done; fi; }

main() {
  local action=${1:-install} m wanted
  shift || :
  orion_open "$action"
  if [ "$O_NONE" = 1 ]; then say "Orion is not installed for $USER, there is nothing to undo."; return 0; fi
  case $action in
    uninstall) restore "$@" || { orion_report; exit 1; }; changed; orion_report; return 0;;
    menu) ask_many "What should be set up?" "look|on|Colours and icons|GTK theme, icons, pointer" "shell|on|Terminal prompt|bash and zsh" "terminal|on|Terminal colours|lxterminal" "keyboard|on|On-screen keyboard|off until you ask for it" "dock|off|Dock and launcher|the app bar"
          wanted=$REPLY; echo "chosen: $wanted"; ask_one "Where should the dock be?" bottom "bottom|Bottom" "left|Left" "right|Right" "top|Top"; echo "place: $REPLY"
          if ask_yes "Start now?"; then echo "start: yes"; else echo "start: no"; fi; return 0;;
  esac
  wanted=${*:-$ALL}
  for m in $wanted; do orion_module "$m"; "mod_$m"; done
  orion_sweep; changed
  remember modules "$wanted"
  orion_close; orion_report
}
main "$@"; exit
