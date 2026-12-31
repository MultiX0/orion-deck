# shellcheck shell=bash
# Installs Orion Sans, Orion Mono and Orion Display.
fonts_about() { echo "Orion Sans, Orion Mono and Orion Display"; }
fonts_apply() {
  put_tree "$ORION_HOME/fonts" "$O_DATA/fonts/orion"
  if orion_changed && command -v fc-cache >/dev/null; then quiet fc-cache "$O_DATA/fonts" || :; fi
}
fonts_live()  { if command -v fc-cache >/dev/null; then quiet fc-cache "$O_DATA/fonts" || :; fi; }
fonts_check() { [ -f "$O_DATA/fonts/orion/OrionSans-Regular.otf" ] || { echo "the font files are not there"; return 1; }; }
