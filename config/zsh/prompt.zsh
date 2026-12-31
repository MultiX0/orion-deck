# Orion in zsh: the same quiet prompt as in bash, and calm colours for ls, grep, less and manual pages.
# ~/.zshrc reads this file.  Set PROMPT yourself below that block, and this one steps aside.
if [[ ! -o interactive || ${TERM:-dumb} == dumb ]]; then return 0; fi
typeset -g __orion_dir=${${(%):-%x}:A:h:h}/shell
if [[ :$PATH: != *:$HOME/.local/bin:* ]]; then path=($HOME/.local/bin $path); fi           # new since you signed in
source $__orion_dir/colors.sh
if [[ -n ${LS_COLORS-} ]] && ! zstyle -m ':completion:*' list-colors '*'; then zstyle ':completion:*' list-colors ${(s.:.)LS_COLORS}; fi
if (( ! $+aliases[ls] && ! $+functions[ls] )); then alias ls='ls --color=auto'; fi         # bash has these two from the system
if (( ! $+aliases[grep] && ! $+functions[grep] )); then alias grep='grep --color=auto'; fi

if (( $+functions[starship_precmd] || $+functions[_omp_precmd] || $+functions[p10k] || $+functions[_p9k_precmd] || $+functions[powerline_precmd] )); then return 0; fi     # another prompt is in charge

typeset -g __orion_o='%{' __orion_c='%}' __orion_percent='%%' __orion_began='' __orion_names=1
source $__orion_dir/prompt.sh
zmodload zsh/datetime 2> /dev/null
__orion_first() {
  emulate -L zsh; local fd from=${EPOCHREALTIME:-0}
  exec {fd}< <(exec "$@" 2> /dev/null); IFS= read -r -u $fd -k 1 -t 0.25 __orion_x; exec {fd}<&-
  if [[ -z $__orion_x ]] && (( ${EPOCHREALTIME:-0} - from > .24 )); then __orion_x=slow; fi
}
__orion_preexec() { __orion_began=${EPOCHREALTIME:-$SECONDS}; }
__orion_precmd() {
  local code=$? show=0 us=0
  emulate -L zsh
  if [[ $PROMPT == *'${__orion_line}'* ]]; then
    if [[ -n $__orion_began ]]; then                                                       # empty when only Enter was pressed
      us=$(( (${EPOCHREALTIME:-$SECONDS} - __orion_began) * 1000000 )); us=${us%.*}
      case $code in 130|146|148) ;; *) show=$code;; esac                                   # stopped with Ctrl C or put aside with Ctrl Z is no failure
    fi
    __orion_build $show $us
    if [[ -n $__orion_names ]]; then print -rn -- $'\e]0;'$__orion_title$'\a'${__orion_cursor-}; fi
  fi
  __orion_began=''
}
case $TERM in linux|vt[0-9]*|ansi|cons*) __orion_names='';; esac                            # can the window have a title?
export VIRTUAL_ENV_DISABLE_PROMPT=1
autoload -Uz add-zsh-hook; add-zsh-hook precmd __orion_precmd; add-zsh-hook preexec __orion_preexec
setopt prompt_subst; PROMPT='${__orion_line}'
