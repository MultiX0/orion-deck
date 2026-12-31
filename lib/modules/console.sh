# shellcheck shell=bash
# Text console colours and login message.
console_about() { echo "Colours of the text console (asks for password)"; }
console_fits()  { _root_part console; }
console_apply() { root_files || return 1; set_value root console on; }
