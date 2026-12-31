# shellcheck shell=bash
# Colours and font for the installed terminal emulators.
# If a terminal has profiles, only the default one is changed.
# See terminal.size and terminal.opacity.
terminal_about() { echo "Colours, typeface and spacing of the terminal programs you have"; }
terminal_fits()  {
  local p; for p in lxterminal foot kitty alacritty wezterm xfce4-terminal mate-terminal gnome-terminal ptyxis kgx tilix konsole qterminal xterm; do
    if command -v "$p" > /dev/null; then return 0; fi
  done
  echo "none of the terminal programs it knows is here"; return 1
}
mod_terminal()  { terminal_apply; }
live_terminal() { terminal_live; }
TERMINAL_COLORS=(09090b cf9a9a 9dbfab cdb98a 7cb8ce b6a8c8 a8ccd8 d4d4d8 71717a e0b4b4 b7d3c2 e0cfa6 a3cfe0 cdc2dc c6e0e9 f4f4f5)

terminal_apply() {
  local size opacity part moved=0
  choice look.theme; if [ "$REPLY" != orion ]; then return 0; fi
  choice terminal.size; size=$REPLY; choice terminal.opacity; opacity=$REPLY
  recall terminal_choice; if [ -n "$REPLY" ] && [ "$REPLY" != "$size $opacity" ]; then moved=1; fi
  part=1.0; if [ "$opacity" -lt 100 ]; then part=0.$opacity; part=${part%0}; fi
  _terminal_lxterminal; _terminal_foot; _terminal_kitty; _terminal_alacritty; _terminal_wezterm; _terminal_xterm
  _terminal_xfce; _terminal_mate; _terminal_gnome; _terminal_ptyxis; _terminal_kgx; _terminal_tilix; _terminal_konsole; _terminal_qterminal
  remember terminal_choice "$size $opacity"
}
_terminal_here() { command -v "$1" > /dev/null || [ -d "$2" ]; }
_terminal_list() { local c; REPLY=''; for c in "${TERMINAL_COLORS[@]}"; do REPLY+="${REPLY:+$3}$1#$c$2"; done; }
_terminal_rgb()  { REPLY="$((16#${1:0:2})),$((16#${1:2:2})),$((16#${1:4:2}))"; }
_terminal_size() { if [ "$moved" = 1 ]; then O_REPAIR=1 "$@"; else "$@"; fi; }

_terminal_lxterminal() { # Raspberry Pi OS. All 16 colours and the word Custom have to be there, otherwise the program takes its own
  local f=$O_CONFIG/lxterminal/lxterminal.conf i back='rgb(9,9,11)'
  _terminal_here lxterminal "${f%/*}" || return 0
  if [ "$opacity" -lt 100 ]; then back="rgba(9,9,11,$part)"; fi
  _terminal_lx() { set_ini_key -s /usr/share/lxterminal/lxterminal.conf "$f" general "$1" "$2"; }
  _terminal_size _terminal_lx fontname "Orion Mono $size"; _terminal_size _terminal_lx bgcolor "$back"
  _terminal_lx fgcolor 'rgb(228,228,231)'; _terminal_lx color_preset Custom
  for i in "${!TERMINAL_COLORS[@]}"; do _terminal_rgb "${TERMINAL_COLORS[i]}"; _terminal_lx "palette_color_$i" "rgb($REPLY)"; done
}

_terminal_foot() {
  local f=$O_CONFIG/foot/foot.ini main='' look=colors i v
  _terminal_here foot "${f%/*}" || return 0
  if grep -qs '^[[:space:]]*\[main\]' "$f"; then main=main; fi
  v=$(foot --version 2>/dev/null) || v=''; v=${v#*version: }; v=${v%%[ -]*}; v=${v#*.}; v=${v%%.*}
  if [ "${v:-0}" -ge 26 ] 2>/dev/null; then look=colors-dark; fi
  _terminal_size set_ini_key "$f" "$main" font "Orion Mono:size=$size"; set_ini_key "$f" "$main" pad 10x8
  if [ "${v:-0}" -ge 23 ] 2>/dev/null; then set_ini_key "$f" $look cursor '09090b a8ccd8'; else set_ini_key "$f" cursor color '09090b a8ccd8'; fi
  _terminal_size set_ini_key "$f" $look alpha "$part"; set_ini_key "$f" $look foreground e4e4e7; set_ini_key "$f" $look background 09090b
  set_ini_key "$f" $look selection-foreground f4f4f5; set_ini_key "$f" $look selection-background 1a2535
  for i in 0 1 2 3 4 5 6 7; do set_ini_key "$f" $look "regular$i" "${TERMINAL_COLORS[i]}"; set_ini_key "$f" $look "bright$i" "${TERMINAL_COLORS[i + 8]}"; done
}

_terminal_kitty() { # the last word in kitty.conf counts, so the block stands at the end
  _terminal_here kitty "$O_CONFIG/kitty" || return 0
  put_block "$O_CONFIG/kitty/kitty.conf" kitty <<X
include $ORION_HOME/config/kitty/orion.conf
font_family        Orion Mono
bold_font          auto
italic_font        auto
bold_italic_font   auto
font_size          $size
background_opacity $part
X
}

_terminal_alacritty() { # imported files are read first: what a person has set in alacritty.toml stays in force
  local f=$O_CONFIG/alacritty/alacritty.toml v section=general
  _terminal_here alacritty "${f%/*}" || return 0
  sed -e "s/^size = .*/size = $size/" -e "s/^opacity = .*/opacity = $part/" "$ORION_HOME/config/alacritty/orion.toml" | put_text "${f%/*}/orion.toml"
  v=$(alacritty --version 2>/dev/null) || v=''; v=${v#* }; v=${v#*.}; v=${v%%.*}
  if [ "${v:-99}" -lt 14 ] 2>/dev/null; then section=''; fi
  if grep -qs '^[[:space:]]*import[[:space:]]*=' "$f" && ! grep -q 'alacritty/orion.toml' "$f"; then
    warn "Alacritty reads other files already. For the Orion look add \"${f%/*}/orion.toml\" to the line import in $f"; return 0
  fi
  set_ini_key "$f" "$section" import "[\"${f%/*}/orion.toml\"]"
}

_terminal_wezterm() { # its settings are a program: one that is there already is not changed
  local d=$O_CONFIG/wezterm f
  _terminal_here wezterm "$d" || return 0
  put_file "$ORION_HOME/config/wezterm/Orion.toml" "$d/colors/Orion.toml"
  for f in "$HOME/.wezterm.lua" "$d/wezterm.lua"; do
    if [ -e "$f" ] && [ -z "${F_how["$f"]+x}" ]; then warn "WezTerm has settings of your own. For the Orion colours add this line there:  config.color_scheme = 'Orion'"; return 0; fi
  done
  sed -e "s/^config.font_size = .*/config.font_size = $size/" -e "s/^config.window_background_opacity = .*/config.window_background_opacity = $part/" "$ORION_HOME/config/wezterm/wezterm.lua" | put_text "$d/wezterm.lua"
}

_terminal_xterm() { # X11 sessions load .Xresources; where nobody does, as under Wayland, xterm looks into .Xdefaults
  local f; command -v xterm > /dev/null || return 0
  for f in "$HOME/.Xresources" "$HOME/.Xdefaults"; do sed "s/^XTerm\*faceSize: .*/XTerm*faceSize: $size/" "$ORION_HOME/config/xterm/orion.Xresources" | put_block -c '!' "$f" xterm; done
}

# Xfce keeps its settings in a small service. A kind of setting for lib.sh:  set_value xfconf "channel /name" value
xfconf_name()  { echo "the setting ${1#* } of Xfce"; }
xfconf_get()   { local v; v=$(with_bus xfconf-query -c "${1% *}" -p "${1#* }" 2>/dev/null) || return 1; printf '%s' "$v"; }
xfconf_set()   { local t=string; case $2 in true|false) t=bool;; 0.[0-9]*|1.0*) t=double;; esac; with_bus xfconf-query -c "${1% *}" -p "${1#* }" -n -t "$t" -s "$2"; }
xfconf_unset() { with_bus xfconf-query -c "${1% *}" -p "${1#* }" -r; }
_terminal_xfce() {
  local f=$O_CONFIG/xfce4/terminal/terminalrc v old=1 mode=SOLID dark=1.000000; command -v xfce4-terminal > /dev/null || return 0
  if [ "$opacity" -lt 100 ]; then mode=TRANSPARENT dark=0.${opacity}0000; fi
  v=$(xfce4-terminal --version 2>/dev/null | head -n 1) || v=''; v=${v#* }; case ${v%% *} in 0.*|1.0.*) ;; *) old=0;; esac
  if [ "$old" = 0 ] && ! command -v xfconf-query > /dev/null; then warn "The colours of the Xfce terminal need the program xfconf-query, package xfconf."; return 0; fi
  _terminal_xf() { # NameInTheFile name-in-the-service value     before version 1.1 it was a file
    local w=$3; if [ "$old" = 0 ]; then set_value xfconf "xfce4-terminal /$2" "$w"; return 0; fi
    case $w in true|false) w=${w^^};; esac; set_ini_key "$f" Configuration "$1" "$w"
  }
  _terminal_list '' '' ';'; _terminal_xf ColorPalette color-palette "$REPLY"; _terminal_xf ColorUseTheme color-use-theme false
  _terminal_xf ColorForeground color-foreground '#e4e4e7'; _terminal_xf ColorBackground color-background '#09090b'
  _terminal_xf ColorCursor color-cursor '#a8ccd8'; _terminal_xf ColorCursorForeground color-cursor-foreground '#09090b'; _terminal_xf ColorCursorUseDefault color-cursor-use-default false
  _terminal_xf ColorSelection color-selection '#f4f4f5'; _terminal_xf ColorSelectionBackground color-selection-background '#1a2535'; _terminal_xf ColorSelectionUseDefault color-selection-use-default false
  _terminal_size _terminal_xf FontName font-name "Orion Mono $size"; _terminal_size _terminal_xf FontUseSystem font-use-system false
  _terminal_size _terminal_xf BackgroundMode background-mode "TERMINAL_BACKGROUND_$mode"; _terminal_size _terminal_xf BackgroundDarkness background-darkness "$dark"
}

_terminal_mate() {
  local p s c list=''; command -v mate-terminal > /dev/null || return 0
  p=$(gsettings get org.mate.terminal.global default-profile 2>/dev/null) || return 0; p=${p//\'/}; s=org.mate.terminal.profile:/org/mate/terminal/profiles/${p:-default}/
  for c in "${TERMINAL_COLORS[@]}"; do c=${c^^}; list+="${list:+:}#${c:0:2}${c:0:2}${c:2:2}${c:2:2}${c:4:2}${c:4:2}"; done
  set_gsetting "$s" palette "$list"; set_gsetting "$s" use-theme-colors false
  set_gsetting "$s" foreground-color '#E4E4E4E4E7E7'; set_gsetting "$s" background-color '#090909090B0B'; set_gsetting "$s" bold-color-same-as-fg true
  _terminal_size set_gsetting "$s" use-system-font false; _terminal_size set_gsetting "$s" font "Orion Mono $size"
  _terminal_size set_gsetting "$s" background-type "$(if [ "$opacity" -lt 100 ]; then echo transparent; else echo solid; fi)"; _terminal_size set_gsetting "$s" background-darkness "$part"
}

_terminal_profile() { # schema with path: the settings that the terminals of GNOME and Tilix share
  local s=$1; _terminal_list "'" "'" ', '; set_gsetting "$s" palette "[$REPLY]"; set_gsetting "$s" use-theme-colors false
  set_gsetting "$s" foreground-color '#e4e4e7'; set_gsetting "$s" background-color '#09090b'
  set_gsetting "$s" cursor-colors-set true; set_gsetting "$s" cursor-background-color '#a8ccd8'; set_gsetting "$s" cursor-foreground-color '#09090b'
  set_gsetting "$s" highlight-colors-set true; set_gsetting "$s" highlight-background-color '#1a2535'; set_gsetting "$s" highlight-foreground-color '#f4f4f5'
  _terminal_size set_gsetting "$s" use-system-font false; _terminal_size set_gsetting "$s" font "Orion Mono $size"
  _terminal_size set_gsetting "$s" background-transparency-percent $((100 - opacity))  # Tilix, and GNOME's in some distributions; elsewhere it does not exist and is left out
}
_terminal_gnome() {
  local p s=org.gnome.Terminal.Legacy.Profile:/org/gnome/terminal/legacy/profiles:/; command -v gnome-terminal > /dev/null || return 0
  p=$(gsettings get org.gnome.Terminal.ProfilesList default 2>/dev/null) || return 0; p=${p//\'/}; [ -n "$p" ] || return 0
  _terminal_profile "$s:$p/"; _terminal_size set_gsetting "$s:$p/" use-transparent-background "$(if [ "$opacity" -lt 100 ]; then echo true; else echo false; fi)"
}
_terminal_tilix() {
  local p; command -v tilix > /dev/null || return 0
  p=$(gsettings get com.gexperts.Tilix.ProfilesList default 2>/dev/null) || return 0; p=${p//\'/}; [ -n "$p" ] || return 0
  _terminal_profile "com.gexperts.Tilix.Profile:/com/gexperts/Tilix/profiles/$p/"
}
_terminal_ptyxis() {
  local p s; command -v ptyxis > /dev/null || return 0
  put_file "$ORION_HOME/config/ptyxis/orion.palette" "$O_DATA/org.gnome.Ptyxis/palettes/orion.palette"
  _terminal_size set_gsetting org.gnome.Ptyxis use-system-font false; _terminal_size set_gsetting org.gnome.Ptyxis font-name "Orion Mono $size"
  p=$(gsettings get org.gnome.Ptyxis default-profile-uuid 2>/dev/null) || return 0; p=${p//\'/}
  [ -n "$p" ] || { warn "Ptyxis was never opened, so it has no profile yet. Open it once and start this again for its colours."; return 0; }
  s=org.gnome.Ptyxis.Profile:/org/gnome/Ptyxis/Profiles/$p/; set_gsetting "$s" palette orion; _terminal_size set_gsetting "$s" opacity "$part"
}
_terminal_kgx() { # GNOME Console: its colours come from a short list of its own, only the typeface can be set
  command -v kgx > /dev/null || return 0
  _terminal_size set_gsetting org.gnome.Console use-system-font false; _terminal_size set_gsetting org.gnome.Console custom-font "Orion Mono $size"
}

_terminal_konsole() { # a profile of its own that builds on the one used until now
  local d=$O_DATA/konsole f=$O_CONFIG/konsolerc p
  _terminal_here konsole "$d" || return 0
  sed "s/^Opacity=.*/Opacity=$part/" "$ORION_HOME/config/konsole/Orion.colorscheme" | put_text "$d/Orion.colorscheme"
  p=$(sed -n '/^\[Desktop Entry\]/,/^\[/ s/^DefaultProfile=//p' "$f" 2>/dev/null | head -n 1) || p=''
  recall konsole_profile; if [ -n "$p" ] && [ "$p" != Orion.profile ]; then remember konsole_profile "$p"; else p=$REPLY; fi
  if [ -n "$p" ] && [ -f "$d/$p" ]; then p=$d/$p; else p=FALLBACK/; fi
  sed -e "s/^Font=Orion Mono,[0-9]*/Font=Orion Mono,$size/" -e "s|^Parent=.*|Parent=$p|" "$ORION_HOME/config/konsole/Orion.profile" | put_text "$d/Orion.profile"
  set_ini_key "$f" 'Desktop Entry' DefaultProfile Orion.profile
}
_terminal_qterminal() { # LXQt
  local d=$O_CONFIG/qterminal.org f; f=$d/qterminal.ini
  _terminal_here qterminal "$d" || return 0
  put_file "$ORION_HOME/config/qterminal/Orion.colorscheme" "$d/color-schemes/Orion.colorscheme"
  set_ini_key "$f" General colorScheme Orion; set_ini_key "$f" General TerminalMargin 8
  _terminal_size set_ini_key "$f" General fontFamily 'Orion Mono'; _terminal_size set_ini_key "$f" General fontSize "$size"
  _terminal_size set_ini_key "$f" General TerminalTransparency $((100 - opacity))
}

terminal_live() { # programs that watch their settings change at once; the others show the new look in the next window
  local run=${XDG_RUNTIME_DIR:-/run/user/$EUID}
  # All windows of lxterminal are one process that read its settings when it began, and new windows ask it over this socket.
  # Without the socket the next window begins a new one. The open windows go on as they are.
  rm -f -- "$run"/.lxterminal-socket*
  pkill -USR1 -u "$EUID" -x kitty || :
  if [ -n "${DISPLAY:-}" ] && [ -f "$HOME/.Xresources" ] && command -v xrdb > /dev/null && xrdb -query 2>/dev/null | grep -q .; then quiet xrdb -merge -nocpp "$HOME/.Xresources" || :; fi
}
terminal_check() {
  local f=$O_CONFIG/lxterminal/lxterminal.conf
  choice look.theme; if [ "$REPLY" != orion ] || ! command -v lxterminal > /dev/null; then return 0; fi
  if ! grep -qs '^color_preset=Custom' "$f" || ! grep -qs '^palette_color_15=' "$f"; then echo "the colours of the terminal are not set"; return 1; fi
}
