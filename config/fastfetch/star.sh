# shellcheck shell=sh
# orion_star FOLDER WIDTH: sets ORION_STAR to the star that suits this terminal, for fastfetch.  Works in sh, bash and zsh.
#   star-fine      smooth edges, for terminals that draw the newer block signs themselves
#   star           the older block signs, which every typeface has
#   star-console   whole and half blocks, all that the text console has
#   ...-small      for narrow windows
#   star-sign      one letter, for very narrow windows and for the few programs that leave gaps between the block signs
orion_star() {
  case ${TERM:-dumb} in
    linux|vt[0-9]*|ansi|cons*|dumb) ORION_STAR=star-console;;
    foot*|xterm-kitty|wezterm|xterm-ghostty) ORION_STAR=star-fine;;
    *) ORION_STAR=star
      if [ -z "${TMUX:-}${STY:-}" ]; then
        if [ "${VTE_VERSION:-0}" -ge 6400 ]; then ORION_STAR=star-fine  # the terminals of Raspberry Pi OS, GNOME, Xfce, MATE
        elif [ -n "${XTERM_VERSION:-}" ] || { [ -n "${COLORFGBG:-}" ] && [ -z "${KONSOLE_VERSION:-}" ]; }; then ORION_STAR=star-sign; fi
      fi;;
  esac 2>/dev/null
  case $ORION_STAR in star|star-fine) if [ "$2" -lt 52 ]; then ORION_STAR=star-sign; elif [ "$2" -lt 68 ]; then ORION_STAR=$ORION_STAR-small; fi;; esac
  ORION_STAR=$1/$ORION_STAR.txt; export ORION_STAR
}
