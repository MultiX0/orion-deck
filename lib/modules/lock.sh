# shellcheck shell=bash
# Lock screen colours for swaylock.
lock_about() { echo "The lock screen in the same look"; }
lock_fits()  { command -v swaylock >/dev/null || { echo "swaylock is not here"; return 1; }; }
lock_apply() { put_file "$ORION_HOME/config/swaylock/config" "$O_CONFIG/swaylock/config"; }
