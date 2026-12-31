# shellcheck shell=bash
# On-screen keyboard, off by default. See bin/orion-osk.
keyboard_about() { echo "The on-screen keyboard, off until you switch it on"; }
keyboard_fits()  { [ -x /usr/bin/squeekboard ] || { echo "there is no on-screen keyboard here that could get in the way"; return 1; }; }
keyboard_apply() {
  put_link "$ORION_HOME/bin/orion-osk" "$O_BIN/orion-osk"
  own_file "$O_CONFIG/autostart/squeekboard.desktop"
  own_setting gsetting "org.gnome.desktop.a11y.applications screen-keyboard-enabled"
  own_setting gsetting "sm.puri.Squeekboard scale-in-horizontal-screen-orientation"; own_setting gsetting "sm.puri.Squeekboard scale-in-vertical-screen-orientation"
  if [ "$O_DRY" != 1 ] && ! grep -qs '^X-Orion-Keyboard=' "$O_CONFIG/autostart/squeekboard.desktop"; then quiet with_bus "$ORION_HOME/bin/orion-osk" off || warn "The on-screen keyboard could not be switched off."; fi
}
keyboard_check() { grep -qs '^X-Orion-Keyboard=' "$O_CONFIG/autostart/squeekboard.desktop" || { echo "the choice for the on-screen keyboard is missing"; return 1; }; }
