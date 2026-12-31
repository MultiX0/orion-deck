# shellcheck shell=bash
# An Anker 533 as the supply of a Raspberry Pi 5: it is asked for 5.3 V instead of 5 V, so the machine never runs low.
powerbank_about() { echo "Steady power from an Anker 533 power bank, and the speed for it (asks for password)"; }
powerbank_board() { echo 5; }
powerbank_ask()   { cat <<'X'
Lower the speed and use the power bank method?
A Raspberry Pi 5 needs a steady 5 V. The Anker 533 (A1256) drops to about 4.7 V under load. Then the Pi warns about low voltage, gets slow or switches off. Yes changes two things:

1. The processor runs at 1500 MHz at most, in place of 2400. Heavy programs get slower, and it needs much less power.
2. At every start the Pi asks the power bank for 5.3 V. It never asks for more, and only a bank that says it is an Anker 533.

It needs a cable with data wires and one restart. On a wall charger, or with another power bank, choose No.

You can change both later in the settings, on the page Power.
X
}
powerbank_off()   { :; }
powerbank_needs() { echo "apt:gcc apt:libc6-dev"; }
powerbank_fits() {
  if ! grep -qs '^Raspberry Pi 5 ' /proc/device-tree/model || ! command -v rpi-eeprom-config >/dev/null; then echo "only a Raspberry Pi 5 can do this"; return 1; fi
}
powerbank_apply() { root_files || return 1; set_value root powerbank on; set_value root speed 1500; }
powerbank_live() {
  if [[ $("$O_ROOT" status 2>/dev/null) == *'"restart": "needed"'* ]]; then say "The power bank is asked for more after the next restart."; fi
}
