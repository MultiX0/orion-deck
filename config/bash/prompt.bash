# shellcheck shell=bash disable=SC2016,SC2128,SC2178
# (SC2016: ${__orion_line} stands in PS1 as a text, SC2128 and SC2178: PROMPT_COMMAND can be a line or a list)
# Orion in bash: a quiet prompt with the star, and calm colours for ls, grep, less and manual pages.
# ~/.bashrc reads this file.  Set PS1 yourself below that block, and this prompt steps aside.
case $- in *i*) ;; *) return 0;; esac
if [ "${TERM:-dumb}" = dumb ] || ((BASH_VERSINFO[0] * 100 + BASH_VERSINFO[1] < 404)); then return 0; fi
__orion_dir=${BASH_SOURCE[0]%/bash/*}/shell
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) PATH=$HOME/.local/bin:$PATH;; esac
# shellcheck source=../shell/colors.sh
. "$__orion_dir/colors.sh"

if declare -F starship_precmd _omp_hook _p9k_precmd __powerline_ps1 _update_ps1 > /dev/null; then return 0; fi
case ${PROMPT_COMMAND[*]-}$PS1 in *starship*|*_omp_*|*oh-my-posh*|*powerline*) return 0;; esac

__orion_o=$'\001' __orion_c=$'\002' __orion_percent=%
# shellcheck source=../shell/prompt.sh
. "$__orion_dir/prompt.sh"
# The $( ) keeps $! as it is, because that belongs to your own jobs in the background.
__orion_first() { __orion_x=$(c=''; IFS= read -r -n 1 -t .25 c < <(exec "$@" 2>/dev/null); if [ $? -gt 128 ]; then echo slow; else printf %s "$c"; fi); }

__orion_prompt() { # runs before every prompt; the code of the last command goes through it unchanged
  local code=$? show=0 us=0 now
  if [[ $PS1 != *'${__orion_line}'* ]]; then __orion_began=''; return "$code"; fi
  if [ -n "$__orion_began" ]; then
    now=${EPOCHREALTIME-${SECONDS}000000}; us=$((${now//[^0-9]/} - __orion_began)); __orion_began=''
    case $code in 130|146|148) ;; *) show=$code;; esac
  fi
  __orion_build "$show" "$us"
  if [ -n "$__orion_names" ]; then __orion_line="$__orion_o"$'\e]0;'"$__orion_title"$'\a'"${__orion_cursor-}$__orion_c$__orion_line"; fi
  return "$code"
}

case $TERM in linux|vt[0-9]*|ansi|cons*) __orion_names='';; *) __orion_names=1;; esac
__orion_began='' __orion_none='' VIRTUAL_ENV_DISABLE_PROMPT=1
# These two are read anew before every prompt and before every command.
{
  PS1='${__orion_line}'
  # Bash shows PS0 after Enter was pressed and before the command starts. This one is empty, it only notes the time.
  if [[ ${PS0-} != *__orion_began* ]]; then
    if [ -n "${EPOCHREALTIME-}" ]; then PS0="${PS0-}"'${__orion_none:$((__orion_began=${EPOCHREALTIME//[^0-9]/}, 0)):0}'
    else PS0="${PS0-}"'${__orion_none:$((__orion_began=${SECONDS}000000, 0)):0}'; fi
  fi
}
if [ -z "${PROMPT_COMMAND+x}" ]; then PROMPT_COMMAND=__orion_prompt
elif [[ ${PROMPT_COMMAND[*]} == *__orion_prompt* ]]; then :
elif [[ ${PROMPT_COMMAND@a} == *a* ]]; then PROMPT_COMMAND=(__orion_prompt "${PROMPT_COMMAND[@]}")
else PROMPT_COMMAND="__orion_prompt${PROMPT_COMMAND:+$'\n'$PROMPT_COMMAND}"; fi
