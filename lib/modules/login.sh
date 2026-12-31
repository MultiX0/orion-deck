# shellcheck shell=bash
# The login screen.
login_about() { echo "The login screen (asks for password)"; }
login_fits()  { _root_part login; }
login_apply() { root_files || return 1; set_value root login on; }
