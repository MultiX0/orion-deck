# shellcheck shell=bash
# For bash and zsh: chooses the star for fastfetch, and with the word "greet" shows it once in a new terminal window.
# Not in the terminals of editors, not in tmux, not in a shell inside a shell: only when a terminal program itself started this one.
case $- in *i*) ;; *) return 0;; esac
if [ "${TERM:-dumb}" = dumb ]; then return 0; fi
if [ -n "${ZSH_VERSION-}" ]; then eval '__orion_stars=${${(%):-%x}:A:h:h}/fastfetch'; else __orion_stars=${BASH_SOURCE[0]%/shell/*}/fastfetch; fi
# shellcheck source=../fastfetch/star.sh
. "$__orion_stars/star.sh" 2>/dev/null || return 0

if [ -z "${COLUMNS:-}" ]; then shopt -s checkwinsize; (:); fi  # bash learns the size of the window from this
__orion_wide=${COLUMNS:-80}; orion_star "$__orion_stars" "$__orion_wide"

if [ "${1:-}" = greet ] && [ -z "${TMUX:-}${STY:-}" ] && [ -z "${__p9k_instant_prompt_active-}" ] && [ -t 0 ] && [ -t 1 ]; then
  __orion_x=''; { IFS= read -r __orion_x < "/proc/$PPID/comm"; } 2>/dev/null
  case $__orion_x in  # the kernel keeps 15 letters of a name
    lxterminal|xfce4-terminal|mate-terminal|gnome-terminal-|ptyxis-agent|kgx|tilix|terminator|konsole|qterminal|foot|footclient|kitty|alacritty|wezterm-gui|ghostty|xterm|urxvt*|st|zutty|cool-retro-term|sshd|sshd-session)
      if [ "${LINES:-24}" -lt 15 ]; then :
      elif command -v fastfetch > /dev/null; then fastfetch
      else ORION_STARS=$__orion_stars sh "$__orion_stars/../neofetch/neofetch" greet; fi;;
  esac
  unset __orion_x
fi
