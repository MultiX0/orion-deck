# shellcheck shell=bash
# What stands in Orion's prompt, for bash and zsh: the star, the folder, and only when there is something to say also
# the git branch, a virtual environment, how long the last command took and the code it failed with.
# Everything is done inside the shell; the mark for changes in a git folder is the only program that is started.
#
#   __orion_build code microseconds     fills __orion_line and __orion_title
#
# The shell's own file has first: __orion_o and __orion_c, which stand around signs that take no room on the line,
# __orion_percent, how a % is written in the prompt of this shell, and __orion_first command..., which sets __orion_x to the
# first sign of what the command says, to nothing when it says nothing, and to "slow" when a quarter of a second was not enough.

case ${LC_ALL:-${LC_CTYPE:-${LANG:-}}} in
  *[Uu][Tt][Ff]8*|*[Uu][Tt][Ff]-8*) __orion_star='✦' __orion_dots='…' __orion_dot='•' __orion_end='›';;
  *) __orion_star='*' __orion_dots='..' __orion_dot='*' __orion_end='>';;
esac
case $TERM in linux|vt[0-9]*|ansi|cons*) __orion_star='*' __orion_end='>';; esac
__orion_paint() { __orion_ink="$__orion_o"$'\e['"$1m$__orion_c"; }
__orion_paint 97; __orion_white=$__orion_ink; __orion_paint 36; __orion_accent=$__orion_ink; __orion_paint 31; __orion_bad=$__orion_ink; __orion_paint 0; __orion_plain=$__orion_ink
case ${COLORTERM:-} in truecolor|24bit) __orion_paint '38;2;154;154;163';; *) __orion_paint 90;; esac; __orion_muted=$__orion_ink
unset -f __orion_paint; __orion_wait=0 __orion_slow=''

__orion_git() { # -> __orion_branch and __orion_mark
  local d=$PWD g h x; __orion_branch='' __orion_mark='' __orion_x=''
  while [ ! -e "$d/.git" ]; do case $d in */*) d=${d%/*};; *) return 0;; esac; done
  g=$d/.git
  if [ -f "$g" ]; then IFS= read -r x < "$g" 2>/dev/null || return 0; x=${x#gitdir: }; case $x in /*) g=$x;; *) g=$d/$x;; esac; fi
  { IFS= read -r h < "$g/HEAD"; } 2>/dev/null || return 0
  case $h in
    'ref: refs/heads/.invalid') h=$(git -C "$d" symbolic-ref --short HEAD 2>/dev/null) || return 0;;
    'ref: '*) h=${h#ref: }; h=${h#refs/heads/};;
    *) h=${h:0:7};;
  esac
  __orion_branch=${h//[[:cntrl:]]/}
  if [ -d "$g/rebase-merge" ] || [ -d "$g/rebase-apply" ]; then __orion_branch+=' rebase'; elif [ -f "$g/MERGE_HEAD" ]; then __orion_branch+=' merge'; fi
  if [ "$__orion_slow" = "$d" ] && [ "${SECONDS%.*}" -lt "$__orion_wait" ]; then return 0; fi
  __orion_slow=''
  # A very large folder must not hold up the prompt: then it goes on without the mark, and asks again a minute later.
  __orion_first git --no-optional-locks -C "$d" -c core.fsmonitor=false status --porcelain
  case $__orion_x in slow) __orion_slow=$d __orion_wait=$((${SECONDS%.*} + 60));; ?*) __orion_mark=" $__orion_dot";; esac
}

__orion_build() {
  local code=$1 took=$(($2 / 1000000)) after='' before='' fail='' folder='' room=0 n=4 t='' who='' width=${COLUMNS:-80}
  [ "$width" -gt 0 ] || width=80
  if [ "${__orion_wide-$width}" != "$width" ]; then __orion_wide=$width; orion_star "$__orion_stars" "$width"; fi
  # who and where: only what is out of the ordinary
  if [ "$EUID" = 0 ]; then who=root; fi
  if [ -n "${SSH_CONNECTION:-}" ]; then t=${HOSTNAME:-${HOST:-}}; t=${t%%.*}; fi
  if [ -n "${debian_chroot:-}" ]; then t="($debian_chroot)${t:+ $t}"; fi
  if [ -n "$who" ]; then before+="$__orion_bad$who "; n=$((n + ${#who} + 1)); fi
  if [ -n "$t" ]; then before+="$__orion_muted$t "; n=$((n + ${#t} + 1)); fi
  # what the last command left behind
  if [ "$code" != 0 ]; then fail=$code; n=$((n + ${#fail} + 1)); fi
  t=''; if [ "$took" -ge 3600 ]; then printf -v t '%dh %02dm' $((took / 3600)) $((took % 3600 / 60)); elif [ "$took" -ge 60 ]; then printf -v t '%dm %02ds' $((took / 60)) $((took % 60)); elif [ "$took" -ge 3 ]; then t=${took}s; fi
  if [ -n "$t" ]; then after="$__orion_muted$t "; n=$((n + ${#t} + 1)); fi
  # git and Python: left out when the line would become too long for a narrow window
  t=''; if [ -n "${VIRTUAL_ENV:-}" ]; then t=${VIRTUAL_ENV_PROMPT:-${VIRTUAL_ENV##*/}}; t=${t//[() ]/}; t=${t//[[:cntrl:]]/}; fi
  if [ -n "$t" ] && [ $((width - n - ${#t})) -ge 40 ]; then n=$((n + ${#t} + 1)) after="$__orion_muted${t//[%]/$__orion_percent} $after"; fi
  __orion_git; t=$__orion_branch; if [ ${#t} -gt 32 ]; then t=${t:0:31}$__orion_dots; fi; t+=$__orion_mark
  if [ -n "$t" ] && [ $((width - n - ${#t})) -ge 36 ]; then n=$((n + ${#t} + 1)) after="$__orion_muted${t//[%]/$__orion_percent} $after"; fi
  # the folder: as much of its end as leaves room to type
  case $PWD in "$HOME") folder='~';; "$HOME"/*) folder='~'${PWD#"$HOME"};; *) folder=$PWD;; esac
  folder=${folder//[[:cntrl:]]/?}; __orion_title=$folder
  room=$((width - n - (width > 72 ? 36 : width / 2))); if [ "$room" -lt 8 ]; then room=8; fi
  if [ ${#folder} -gt "$room" ]; then
    t=${folder##*/} folder=${folder%/*}
    while who=${folder##*/}; [ -n "$who" ] && [ $((${#t} + ${#who} + 3)) -le "$room" ]; do
      t=$who/$t; case $folder in */*) folder=${folder%/*};; *) break;; esac
    done
    folder=$__orion_dots/$t; if [ ${#folder} -gt "$room" ]; then folder=${t:0:room-1}$__orion_dots; fi
  fi
  if [ "$EUID" = 0 ]; then t="$__orion_bad#"; else t="$__orion_muted$__orion_end"; fi
  __orion_line="$__orion_white$__orion_star $before$__orion_accent${folder//[%]/$__orion_percent} $after${fail:+$__orion_bad$fail }$t$__orion_plain "
  t=${HOSTNAME:-${HOST:-}}; t=${t%%.*}
  if [ "$__orion_title" = '~' ]; then who=${USER:-${LOGNAME:-}}; __orion_title=${who:+$who@}$t; elif [ -n "${SSH_CONNECTION:-}" ]; then __orion_title+=" on $t"; fi
}
