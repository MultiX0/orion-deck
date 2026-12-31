# shellcheck shell=bash disable=SC2015,SC2088
# File functions for the installer. Source it from bash 4.4 or newer.
#
# Every change is written to the manifest and the old file is copied first, so it can be undone or repeated.
# The copy is the file as it would be without Orion. If somebody edits the file later, the copy is updated too.
#
#   orion_open install
#   orion_module look
#   make_dir <folder>
#   put_file [-m mode] [-r] <source> <target>
#   put_link <text> <path>
#   put_tree <source> <target>
#   put_block [-t] [-c '#'] <file> <name> < text
#   set_ini_key [-s template] <file> <section> <key> <value>
#   set_gsetting <schema> <key> <value>
#   set_value <kind> <id> <value>
#   own_file, own_ini_key, own_setting    for things Orion's programs change later
#   orion_sweep [module ...]              undo what an older version left behind
#   orion_changed [module]                true if this run changed something
#   orion_incomplete                      the module could not finish, leave its files alone
#   restore [module ...]                  undo everything, or these modules
#   undo_value <kind> <id>
#
# Don't call these inside ( ) or $( ), the manifest entry would be lost.
# Private functions start with _o_, variables with O_, B_, D_, E_, F_, I_, T_ or V_.
#
# O_DRY=1        only print what would happen
# O_YES=1        never ask
# O_SCOPE=system for the root part
# O_WAIT=20      seconds to wait for another run
# O_REPAIR=1     overwrite changed files with the Orion version
# O_HINT         text that tells how to repair
# O_ORIGINALS=1  restore the old files even if they were edited

[ -z "${O_LIB:-}" ] || return 0
O_LIB=1
if [ "${BASH_VERSINFO[0]:-0}" -lt 4 ] || { [ "${BASH_VERSINFO[0]}" -eq 4 ] && [ "${BASH_VERSINFO[1]}" -lt 4 ]; }; then
  echo "Orion needs bash 4.4 or newer, this is ${BASH_VERSION:-another shell}." >&2; exit 1
fi

set -o pipefail
unset CDPATH; umask 022
shopt -u nocasematch nullglob failglob
shopt -s lastpipe

O_DRY=${O_DRY:-0} O_YES=${O_YES:-0} O_SCOPE=${O_SCOPE:-user} O_ORIGINALS=${O_ORIGINALS:-0} O_REPAIR=${O_REPAIR:-0} O_HINT=${O_HINT:-}
O_MODULE=base O_LOG=/dev/null O_TMP='' O_LOCK_FD='' O_TTY='' O_MENU=0 O_SAID='' O_GONE='' O_DID=0 O_FRESH=0 O_SEED='' O_PART='' O_NONE=0 O_CLOSED=0 O_NEVER=999999999 O_COUNT=0 O_LEVEL=0 O_WORDS=''
declare -ga O_WARNED=() O_KEPT=() L=()
declare -gA F_how=() F_orig=() F_after=() F_prev=() F_ship=() F_mod=()
declare -gA E_old=() E_new=() E_flag=() E_mod=()
declare -gA V_old=() V_new=() V_arg=() V_mod=()
declare -gA D_mod=() T_old=() T_after=() T_run=() O_HALF=()
declare -gA O_SEQ=()
declare -gA SEEN=() O_SKIP=() O_AT=() O_TOUCHED=()
T=$'\t' NL=$'\n' O_S=$'\x1f'; readonly T NL O_S

# Words on the screen
O_B='' O_D='' O_W='' O_0=''
if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != dumb ]; then O_B=$'\e[1m' O_D=$'\e[2m' O_W=$'\e[33m' O_0=$'\e[0m'; fi
note() { printf '%(%H:%M:%S)T  %s\n' -1 "$*" >> "$O_LOG" 2>/dev/null || :; }
say()  { printf '%s\n' "$*"; note "$*"; }
head1() { printf '\n%s%s%s\n' "$O_B" "$*" "$O_0"; note "# $*"; }
warn() { note "WARNING $*"; O_WARNED+=("$*"); }
die()  { printf '\n%s%s%s\n' "$O_W" "$*" "$O_0" >&2; note "STOP $*"; O_SAID=1; exit 1; }
_o_plan() { _o_short "$2"; printf '  %-9s %s%s\n' "$1" "$REPLY" "${3:+  $O_D$3$O_0}"; }
_o_did()  { _o_short "$2"; note "$1 $REPLY${3:+ ($3)}"; }
_o_here() { [ "$BASH_SUBSHELL" = "$O_LEVEL" ] || die "${FUNCNAME[1]/#_o_edit_open/${FUNCNAME[2]}} $1: this cannot run inside ( ) or \$( ), its record would be lost."; }
_o_free() { if [ -n "$O_LOCK_FD" ]; then "$@" {O_LOCK_FD}>&-; else "$@"; fi; }

as_root() { # command...   sudo asks in the terminal; without one, in the window that SUDO_ASKPASS names
  if [ "$EUID" = 0 ]; then "$@"; elif [ -z "$O_TTY" ] && [ -n "${SUDO_ASKPASS:-}" ]; then sudo -A "$@"; else sudo "$@"; fi
}
quiet() { if [ "$O_DRY" != 1 ]; then note "> $*"; _o_free "$@" >> "$O_LOG" 2>&1 < /dev/null; fi; }
run() { # "what it does" command...   the same with a line on the screen
  local what=$1 rc=0; shift
  if [ "$O_DRY" = 1 ]; then printf '  %-9s %s  %s%s%s\n' run "$what" "$O_D" "$*" "$O_0"; return 0; fi
  if [ -t 1 ]; then printf '  %s ...' "$what"; fi
  note "> $*"; _o_free "$@" >> "$O_LOG" 2>&1 < /dev/null || rc=$?
  if [ -t 1 ]; then printf '\r\e[K'; fi
  if [ "$rc" = 0 ]; then say "  $what"; return 0; fi
  printf '  %s: did not work (code %s). The last lines were:\n' "$what" "$rc" >&2
  tail -n 8 "$O_LOG" | sed 's/^/    /' >&2; note "failed with $rc: $*"; return "$rc"
}
start_detached() { # a program that goes on after the installer
  if [ "$O_DRY" = 1 ]; then return 0; fi
  ( if [ -n "$O_LOCK_FD" ]; then exec {O_LOCK_FD}<&-; fi; exec setsid "$@" ) < /dev/null >> "$O_LOG" 2>&1 & disown
}
progress() { # 7 32 "Wallpapers"
  local f=$(($1 * 24 / ($2 > 0 ? $2 : 1))) bar
  [ -t 1 ] || return 0
  printf -v bar '%*s' "$f" ''; printf '\r  %s  [%-24s] %s of %s\e[K' "$3" "${bar// /#}" "$1" "$2"
  if [ "$1" -ge "$2" ]; then printf '\n'; fi
}

# Paths
_o_short() { case $1 in "$HOME"/*) REPLY="~/${1#"$HOME"/}";; "$HOME") REPLY='~';; *) REPLY=$1;; esac; }
_o_full()  { case $1 in "~/"*) REPLY="$HOME/${1#"~/"}";; '~') REPLY=$HOME;; *) REPLY=$1;; esac; }
_o_xdg()   { case ${!1:-} in /*) REPLY=${!1%/};; *) REPLY=$2;; esac; }
_o_find_home() { # a usable HOME, or a clear stop
  local pw; [ -n "${USER:-}" ] || USER=$(id -un)
  pw=$(getent passwd "$(id -u)" 2>/dev/null | cut -d: -f6) || pw=''
  [ -n "${HOME:-}" ] || HOME=$pw
  [ "$HOME" = / ] || HOME=${HOME%/}
  case $HOME in
    *"$T"*|*"$NL"*) die "The path of the home folder contains a tab or a line break. That is not supported.";;
    /?*) ;;
    *) die "HOME is \"$HOME\", which is not a home folder. Set it and start again:  export HOME=$pw";;
  esac
  [ -d "$HOME" ] || die "The home folder $HOME does not exist."
  if [ ! -O "$HOME" ] || [ ! -w "$HOME" ]; then die "The home folder $HOME does not belong to $USER. Start this as the person whose desktop it is, without sudo."; fi
  export HOME USER
}
user_dir() { # PICTURES Pictures  ->  REPLY: the real folder, also when it is translated, moved or not there yet
  local v='' f=$O_CONFIG/user-dirs.dirs
  if [ -r "$f" ]; then v=$(sed -n "s/^[[:space:]]*XDG_$1_DIR=\"\(.*\)\"[[:space:]]*\$/\1/p" "$f" | tail -n 1); fi
  # shellcheck disable=SC2016
  case $v in '$HOME'/?*) v=$HOME/${v#'$HOME/'};; /?*) ;; *) v='';; esac
  v=${v%/}; if [ -z "$v" ] || [ "$v" = "$HOME" ]; then v=$HOME/$2; fi
  REPLY=$v
}
remember() { # key value    a choice for the next run
  O_DID=1; [ "$O_DRY" = 1 ] || { { [ ! -f "$O_STATE/choices" ] || grep -v "^$1=" "$O_STATE/choices" || :; printf '%s=%s\n' "$1" "$2"; } > "$O_STATE/choices.new" && mv -f "$O_STATE/choices.new" "$O_STATE/choices"; }
}
recall() { REPLY=$(sed -n "s/^$1=//p" "$O_STATE/choices" 2>/dev/null | tail -n 1) || :; REPLY=${REPLY:-${2:-}}; }

# The manifest
# One line for one fact, only added to while working, the last line wins, a line without the closing dot was cut off.
_o_enc() { local s=$1; s=${s//%/%25}; s=${s//"$T"/%09}; s=${s//"$NL"/%0A}; s=${s//$'\r'/%0D}; REPLY=${s:-%E}; }
_o_dec() { local s=$1; if [ "$s" = %E ]; then REPLY=''; return 0; fi; s=${s//%09/$T}; s=${s//%0A/$NL}; s=${s//%0D/$'\r'}; REPLY=${s//%25/%}; }
_o_line() { local out=$1 i; shift; for i in 1 2 3 4 5 6 7 8; do _o_enc "${!i:-}"; out+=$T$REPLY; done; REPLY="$out$T."; }
_o_book() { O_DID=1; case $1 in S|T) ;; *) O_TOUCHED[$O_MODULE]=1;; esac; [ "$O_DRY" = 1 ] || { _o_line "$@"; printf '%s\n' "$REPLY" >> "$O_STATE/manifest"; } || die "The manifest in $O_STATE cannot be written. Is the disk full?"; }
_o_line_F() { _o_short "$1"; _o_line F "$REPLY" "${F_how[$1]}" "${F_orig[$1]}" "${F_after[$1]}" "${F_prev[$1]}" "${F_ship[$1]}" "${F_mod[$1]}"; }
_o_line_E() { local p a b c; IFS=$T read -r p a b c <<< "$1"; _o_short "$p"; _o_line E "$REPLY" "$a" "$b" "$c" "${E_old[$1]}" "${E_new[$1]}" "${E_flag[$1]}" "${E_mod[$1]}"; }
_o_line_V() { _o_line V "${1%%"$T"*}" "${1#*"$T"}" "${V_old[$1]}" "${V_new[$1]}" "${V_arg[$1]}" "${V_mod[$1]}"; }
_o_number() { if [ -z "${O_SEQ[$1]:-}" ]; then O_COUNT=$((O_COUNT + 1)); O_SEQ[$1]=$O_COUNT; fi; }
_o_book_it() { _o_number "$1$T$2"; O_DID=1 O_TOUCHED[$O_MODULE]=1 O_AT["$1$T$2"]=$O_NEVER; [ "$O_DRY" = 1 ] || { "_o_line_$1" "$2"; printf '%s\n' "$REPLY" >> "$O_STATE/manifest"; } || die "The manifest in $O_STATE cannot be written. Is the disk full?"; }
_o_sure() { [ "$O_REPAIR" != 1 ] && [ "${O_AT["$1$T$2"]:-$O_NEVER}" -lt "$O_CLOSED" ]; }
_o_firm() { [ "$O_DRY" = 1 ] || sync -d -- "$O_STATE/manifest" 2>/dev/null || :; }
_o_del_F() { unset "O_SEQ[F\$T\$1]" "F_how[\$1]" "F_orig[\$1]" "F_after[\$1]" "F_prev[\$1]" "F_ship[\$1]" "F_mod[\$1]"; }
_o_del_E() { unset "O_SEQ[E\$T\$1]" "E_old[\$1]" "E_new[\$1]" "E_flag[\$1]" "E_mod[\$1]"; }
_o_del_V() { unset "O_SEQ[V\$T\$1]" "V_old[\$1]" "V_new[\$1]" "V_arg[\$1]" "V_mod[\$1]"; }
_o_drop_F() { O_TOUCHED[${F_mod[$1]:-base}]=1; _o_short "$1"; _o_book xF "$REPLY"; _o_del_F "$1"; }
_o_drop_E() { O_TOUCHED[${E_mod[$1]:-base}]=1; local p a b c; IFS=$T read -r p a b c <<< "$1"; _o_short "$p"; _o_book xE "$REPLY" "$a" "$b" "$c"; _o_del_E "$1"; }
_o_drop_V() { O_TOUCHED[${V_mod[$1]:-base}]=1; _o_book xV "${1%%"$T"*}" "${1#*"$T"}"; _o_del_V "$1"; }

_o_load() {
  local kind a b c d e f g h dot k n=0; local -a v
  [ -f "$O_STATE/manifest" ] || return 0
  while IFS=$T read -r kind a b c d e f g h dot; do
    n=$((n + 1)); O_COUNT=$n
    if [ "$dot" != . ]; then note "manifest line $n is not complete, ignored"; continue; fi
    v=(); for k in "$a" "$b" "$c" "$d" "$e" "$f" "$g" "$h"; do _o_dec "$k"; v+=("$REPLY"); done
    case $kind in [FEDTBC]|x[FED]) _o_full "${v[0]}"; v[0]=$REPLY;; esac
    k="${v[0]}$T${v[1]}"
    case $kind in
      M)  [ "${v[0]}" = 1 ] || die "This Orion was installed by a newer installer (manifest ${v[0]}). Please update first.";;
      F)  k=${v[0]}; F_how[$k]=${v[1]} F_orig[$k]=${v[2]} F_after[$k]=${v[3]} F_prev[$k]=${v[4]} F_ship[$k]=${v[5]} F_mod[$k]=${v[6]} O_AT["F$T$k"]=$n O_SEQ["F$T$k"]=${O_SEQ["F$T$k"]:-$n};;
      E)  k+="$T${v[2]}$T${v[3]}"; E_old[$k]=${v[4]} E_new[$k]=${v[5]} E_flag[$k]=${v[6]} E_mod[$k]=${v[7]} O_AT["E$T$k"]=$n O_SEQ["E$T$k"]=${O_SEQ["E$T$k"]:-$n};;
      V)  V_old[$k]=${v[2]} V_new[$k]=${v[3]} V_arg[$k]=${v[4]} V_mod[$k]=${v[5]} O_AT["V$T$k"]=$n O_SEQ["V$T$k"]=${O_SEQ["V$T$k"]:-$n};;
      S)  O_AT["said$T${v[0]}"]=1;;
      K)  O_CLOSED=$n;;
      D)  D_mod[${v[0]}]=${v[1]};;
      T)  T_old[${v[0]}]=${v[1]} T_after[${v[0]}]=${v[2]};;
      B)  O_HALF[${v[0]}]=1;;
      C)  unset "O_HALF[\${v[0]}]";;
      xF) _o_del_F "${v[0]}";;
      xE) _o_del_E "$k$T${v[2]}$T${v[3]}";;
      xV) _o_del_V "$k";;
      xD) unset "D_mod[\${v[0]}]";;
    esac
  done < "$O_STATE/manifest"
}
_o_compact() { # the same facts once each, in the order in which they came up, swapped in with one rename
  local k
  { _o_line M 1; printf '%s\n' "$REPLY"
    { for k in "${!F_how[@]}"; do _o_line_F "$k"; printf '%s\t%s\n' "${O_SEQ["F$T$k"]:-0}" "$REPLY"; done
      for k in "${!E_new[@]}"; do _o_line_E "$k"; printf '%s\t%s\n' "${O_SEQ["E$T$k"]:-0}" "$REPLY"; done
      for k in "${!V_new[@]}"; do _o_line_V "$k"; printf '%s\t%s\n' "${O_SEQ["V$T$k"]:-0}" "$REPLY"; done
      for k in "${!D_mod[@]}"; do _o_short "$k"; _o_line D "$REPLY" "${D_mod[$k]}"; printf '0\t%s\n' "$REPLY"; done
      for k in "${!T_old[@]}"; do _o_short "$k"; _o_line T "$REPLY" "${T_old[$k]}" "${T_after[$k]:-}"; printf '0\t%s\n' "$REPLY"; done
      for k in "${!O_AT[@]}"; do if [[ $k == said* ]] && { [ "$O_REPAIR" != 1 ] || [ -z "${SEEN["${k#said"$T"}"]:-}" ]; }; then _o_line S "${k#said"$T"}"; printf '0\t%s\n' "$REPLY"; fi; done
      for k in "${!O_HALF[@]}"; do _o_short "$k"; _o_line B "$REPLY"; printf '0\t%s\n' "$REPLY"; done; } | LC_ALL=C sort -t "$T" -k 1,1n -k 2 | cut -f 2-
    _o_line K; printf '%s\n' "$REPLY"
  } > "$O_STATE/manifest.new" && { sync -d -- "$O_STATE/manifest.new" 2>/dev/null || :; } && mv -f -- "$O_STATE/manifest.new" "$O_STATE/manifest" || warn "The manifest could not be tidied up (disk full?). The old one is still good."
}

# Start and end
orion_open() { # install | uninstall      O_NONE=1 afterwards: there is nothing to uninstall
  local d k first; local -a new=()
  O_ACTION=${1:-install} O_LEVEL=$BASH_SUBSHELL
  trap '_o_leave $?' EXIT; trap 'exit 129' HUP; trap 'exit 130' INT; trap 'exit 143' TERM
  # shellcheck disable=SC2034
  if [ "$O_SCOPE" = system ]; then
    [ "$EUID" -eq 0 ] || die "The system part needs sudo."
    HOME=${HOME:-/root}; O_STATE=${O_STATE:-/var/lib/orion}; O_CONFIG=/etc O_DATA=/usr/share O_BIN=/usr/local/bin
  else
    if [ "$EUID" -eq 0 ] && [ -z "${ORION_ALLOW_ROOT:-}" ]; then die "Please start this without sudo, as the person whose desktop it is. It asks for the password itself where that is needed."; fi
    _o_find_home
    _o_xdg XDG_CONFIG_HOME "$HOME/.config";      O_CONFIG=$REPLY
    _o_xdg XDG_DATA_HOME   "$HOME/.local/share"; O_DATA=$REPLY
    _o_xdg XDG_STATE_HOME  "$HOME/.local/state"; O_STATE=${O_STATE:-$REPLY/orion}
    O_BIN=$HOME/.local/bin
  fi
  for d in sha256sum cksum stat cp mv mktemp readlink sed sort touch tar find xargs; do command -v "$d" >/dev/null || die "The program $d is missing."; done
  O_TMP=$(mktemp -d "${TMPDIR:-/tmp}/orion.XXXXXX") || die "There is no room for temporary files in ${TMPDIR:-/tmp}."
  { exec {O_TTY}<>/dev/tty; } 2>/dev/null || O_TTY=''
  _o_lock
  # shellcheck disable=SC2034
  if [ "$O_ACTION" = uninstall ] && [ ! -f "$O_STATE/manifest" ]; then
    if [ "$O_DRY" != 1 ]; then # an installation that was killed in its first moment leaves this
      d=${O_STATE%/*}; while [ -n "$d" ]; do if [ -d "$d/.orion-new" ] && [ -O "$d/.orion-new" ]; then rm -rf -- "$d/.orion-new"; fi; d=${d%/*}; done
    fi
    if [ "$O_DRY" != 1 ] && [ -d "$O_STATE" ] && [ ! -L "$O_STATE" ]; then rmdir -- "$O_STATE" "${O_STATE%/*}" 2>/dev/null || :; fi
    O_NONE=1; return 0
  fi
  if [ "$O_DRY" = 1 ]; then _o_load; return 0; fi
  # the state folder itself is a change to the home folder too, so it is written down as well
  d=$O_STATE; while [ ! -d "$d" ]; do new=("$d" "${new[@]}"); d=${d%/*}; [ -n "$d" ] || d=/; done
  if [ "${#new[@]}" -gt 0 ]; then
    [ -w "$d" ] || die "The folder $d is not writable for $USER. If it belongs to root by mistake:  sudo chown -R $USER: \"$d\""
    k=$(stat -L -c %y -- "$d"); _o_line M 1; first=$REPLY$NL; _o_short "$d"; _o_line T "$REPLY" "$k"; first+=$REPLY$NL
    for d in "${new[@]}"; do _o_short "$d"; _o_line D "$REPLY" state; first+=$REPLY$NL; done
    d=${new[0]} k=${new[0]%/*}/.orion-new; rm -rf -- "$k"
    ( umask 077; mkdir -p -- "$k${O_STATE#"$d"}" && printf '%s' "$first" > "$k${O_STATE#"$d"}/manifest" ) 2>/dev/null && mv -T -- "$k" "$d" || { rm -rf -- "$k"; die "The folder $O_STATE cannot be made. Is the disk full?"; }
    if [ "$O_SCOPE" = system ]; then chmod 755 "$O_STATE"; fi  # so that a person without sudo can see that there is something
    T_run[${d%/*}]=1 O_FRESH=1
  fi
  [ -s "$O_STATE/manifest" ] || _o_book M 1
  if [ "$O_ACTION" = uninstall ]; then O_LOG=${TMPDIR:-/tmp}/orion-uninstall-$USER.log; : > "$O_LOG" || O_LOG=/dev/null
  else O_LOG=$O_STATE/install.log; { : >> "$O_LOG"; } 2>/dev/null || O_LOG=/dev/null; fi
  _o_load; O_DID=0
  note "---- $(date '+%Y-%m-%d') $O_ACTION, bash $BASH_VERSION, $(uname -srm)"
}
_o_lock() { # one installer at a time: a lock on the home folder itself, so there is no file, and it falls away with the process
  local rc=0 left d=$HOME; command -v flock >/dev/null || return 0
  if [ "$O_SCOPE" = system ]; then d=/etc; fi
  { exec {O_LOCK_FD}< "$d"; } 2>/dev/null || { O_LOCK_FD=''; return 0; }
  # a few seconds of patience: the last helper of a window that was just closed may still hold it
  for ((left = ${O_WAIT:-5}; ; left--)); do
    rc=0; flock -n "$O_LOCK_FD" 2>/dev/null || rc=$?
    if [ "$rc" != 1 ] || [ "$left" -le 0 ]; then break; fi
    sleep 1
  done
  if [ "$rc" = 1 ]; then die "Orion is being installed or updated in another window. Wait until that is finished."; fi
}
orion_module() { O_MODULE=$1; note "== $1"; }
orion_changed() { [ -n "${O_TOUCHED[${1:-$O_MODULE}]:-}" ]; }
orion_close() {
  local d
  if [ "$O_DRY" = 1 ] || [ -n "$O_GONE" ] || [ ! -d "$O_STATE" ]; then return 0; fi
  for d in "${!T_run[@]}"; do if [ -d "$d" ]; then T_after[$d]=$(stat -L -c %y -- "$d"); fi; done
  _o_compact; sync -f -- "$O_STATE" 2>/dev/null || sync || :
  T_run=()
}
_o_leave() {
  local rc=$1; trap - EXIT; trap '' HUP INT TERM
  _o_menu_off; orion_report
  if [ "$rc" -ne 0 ] && [ -z "$O_SAID" ]; then
    if [ "$O_DID" = 0 ]; then printf '\n%sStopped (code %s). Nothing was changed.%s\n' "$O_W" "$rc" "$O_0" >&2
    else printf '\n%sStopped before the end (code %s). Nothing is lost: start the same command again, or undo everything with uninstall.%s\n' "$O_W" "$rc" "$O_0" >&2; fi
    note "left with $rc"
  fi
  if [ "$O_FRESH" = 1 ] && [ "$O_DID" = 0 ]; then _o_drop_state; _o_back_times; fi
  for rc in "$O_TMP" "$O_PART"; do if [ -n "$rc" ] && [ -d "$rc" ]; then rm -rf -- "$rc"; fi; done
  exit "$1"
}
orion_exec() { # hands over to another program: exec runs no traps and keeps open files, so the lock and the folder go first
  orion_report
  if [ "$O_FRESH" = 1 ] && [ "$O_DID" = 0 ]; then _o_drop_state; _o_back_times; else orion_close; fi
  trap - EXIT HUP INT TERM; if [ -n "$O_TMP" ]; then rm -rf -- "$O_TMP"; fi
  if [ -n "$O_LOCK_FD" ]; then exec {O_LOCK_FD}<&-; fi
  exec "$@"
}

# Small steps on files
_o_look() { # path -> REPLY: absent, file:<checksum>, link:<text>, dir or other
  local s
  if [ -L "$1" ]; then s=$(readlink -- "$1"; printf x); REPLY=link:${s%"$NL"x}
  elif [ -f "$1" ]; then s=$(sha256sum 2>/dev/null < "$1") || { REPLY=other; return 0; }; REPLY=file:${s%% *}
  elif [ -d "$1" ]; then REPLY=dir
  elif [ -e "$1" ]; then REPLY=other
  else REPLY=absent; fi
}
_o_mirror() { _o_short "$2"; case $REPLY in "~/"*) REPLY=$O_STATE/$1/home/${REPLY#"~/"};; *) REPLY=$O_STATE/$1/root$REPLY;; esac; }
_o_swap() { if [ -L "$2" ]; then rm -f -- "$2"; fi; mv -f -- "$1" "$2"; }
_o_keep() { # path [folder]   a copy with mode, owner and times
  local b; _o_mirror "${2:-before}" "$1"; b=$REPLY
  mkdir -p -- "${b%/*}" && cp -dp -- "$1" "$b.tmp" && mv -f -- "$b.tmp" "$b" || { rm -f -- "$b.tmp"; die "There is no room to keep a copy of $1. Nothing was changed there."; }
  sync -d "$b" 2>/dev/null || :
}
_o_write() { # source target mode   replaces the file in one step; mode "-" keeps mode, owner and access list of what is there
  local t="${2%/*}/.${2##*/}.orion-tmp" m=$3
  rm -f -- "$t"
  if [ "$m" = - ]; then m=$(stat -c %a -- "$2") && cp -p -- "$2" "$t" && chmod u+w -- "$t" && cat -- "$1" > "$t"
  else ( umask 077; cat -- "$1" > "$t" ); fi && chmod "$m" -- "$t" && _o_swap "$t" "$2" && return 0
  rm -f -- "$t"; die "$2 could not be written. The old file is still in place. Is the disk full?"
}
_o_put_back() { # path   the kept copy returns with its mode and times
  local b t="${1%/*}/.${1##*/}.orion-tmp"; _o_mirror before "$1"; b=$REPLY
  if [ ! -e "$b" ] && [ ! -L "$b" ]; then warn "The kept copy of $1 is not there any more, so that file stays as it is."; return 1; fi
  [ -d "${1%/*}" ] || mkdir -p -- "${1%/*}"
  rm -f -- "$t"
  if cp -dp -- "$b" "$t" && _o_swap "$t" "$1"; then return 0; fi
  rm -f -- "$t"; warn "$1 could not be put back. The copy is $b"; return 1
}
_o_dir_time() { # before something is made or removed in a folder: remember the last time that was not our doing
  local now
  if [ -n "${D_mod[$1]+x}" ] || [ -n "${T_run[$1]+x}" ] || [ "$O_DRY" = 1 ]; then return 0; fi
  now=$(stat -L -c %y -- "$1" 2>/dev/null) || return 0
  if [ -z "${T_old[$1]+x}" ] || [ "$now" != "${T_after[$1]:-}" ]; then T_old[$1]=$now; _o_short "$1"; _o_book T "$REPLY" "$now" "${T_after[$1]:-}"; fi
  T_run[$1]=1
}
orion_incomplete() { O_SKIP[$O_MODULE]=1; }
_o_no_entry() { orion_incomplete; warn "$1 is not writable for $USER, so $2 was left out. If it belongs to root by mistake:  sudo chown -R $USER: \"$1\""; }
make_dir() { # folder [mode]   makes it and what is missing above it, and remembers which ones are ours
  local d=$1 mode=${2:-755} up; local -a new=(); _o_here "$1"
  while [ ! -d "$d" ]; do
    if [ -e "$d" ] || [ -L "$d" ]; then orion_incomplete; warn "$d is in the way: a folder is needed there. That part was left out."; return 1; fi
    new=("$d" "${new[@]}"); d=${d%/*}; [ -n "$d" ] || d=/
  done
  up=$1; while [ -n "${D_mod[$up]+x}" ]; do SEEN["D$T$up"]=1; up=${up%/*}; done
  [ "${#new[@]}" -gt 0 ] || return 0
  if [ ! -w "$d" ]; then _o_no_entry "$d" "${1##*/}"; return 1; fi
  if [ "$O_DRY" = 1 ]; then for d in "${new[@]}"; do if [ -z "${SEEN["D$T$d"]:-}" ]; then _o_plan new "$d/"; SEEN["D$T$d"]=1; fi; done; return 0; fi
  _o_dir_time "$d"
  for d in "${new[@]}"; do
    D_mod[$d]=$O_MODULE; SEEN["D$T$d"]=1; _o_short "$d"; _o_book D "$REPLY" "$O_MODULE"
    mkdir -- "$d" && chmod "$mode" -- "$d" || die "The folder $d cannot be made. Is the disk full?"
  done
}

# Whole files
put_file() { # [-m mode] [-r] source target    -r: program files, our version always wins and a changed one is set aside
  local mode='' win=0 o OPTIND=1
  while getopts m:r o; do case $o in m) mode=$OPTARG;; r) win=1;; *) die "put_file: wrong option";; esac; done; shift $((OPTIND - 1))
  _o_here "$2"; [ -f "$1" ] || die "A file of the package is missing: $1"
  if [ -z "$mode" ]; then if [ -x "$1" ]; then mode=755; else mode=644; fi; fi
  _o_look "$1"; _o_whole "$2" "$REPLY" "$1" "$mode" "$win"
}
put_link() { _o_here "$2"; _o_whole "$2" "link:$1" '' '' 1; }
_o_make() { # target wanted-state source mode
  local t="${1%/*}/.${1##*/}.orion-tmp"
  case $2 in
    link:*) rm -f -- "$t"; ln -s -- "${2#link:}" "$t" && _o_swap "$t" "$1" || die "The link $1 cannot be made.";;
    *) _o_write "$3" "$1" "$4";;
  esac
}
_o_whole() { # target wanted-state source mode win
  local dst=$1 want=$2 src=$3 mode=$4 win=$5 now o n; if [ "$O_REPAIR" = 1 ] && [ "$win" = 0 ]; then win=1; fi
  if [ "${F_how[$dst]:-}" = edit ]; then _o_undo_file "$dst"; fi
  _o_look "$dst"; now=$REPLY
  case $now in dir|other) warn "$dst is not an ordinary file. It was left alone."; return 0;; esac
  if [ -z "${F_how[$dst]+x}" ]; then
    if [ "$now" = "$want" ] && { [ "$win" = 0 ] || [ "$O_DRY" = 1 ]; }; then _o_did "same already" "$dst"; return 0; fi
    if [ "$now" = "$want" ]; then
      F_how[$dst]=whole F_orig[$dst]=absent F_after[$dst]=$want F_prev[$dst]=$want F_ship[$dst]=$want F_mod[$dst]=$O_MODULE; SEEN["F$T$dst"]=1; _o_book_it F "$dst"; return 0
    fi
    if [[ $now == file:* ]] && [ ! -w "$dst" ]; then warn "$dst is write-protected, so it was left alone. To allow it:  chmod u+w \"$dst\""; return 0; fi
    make_dir "${dst%/*}" || return 0
    if [ "$O_DRY" = 1 ]; then if [ "$now" = absent ]; then _o_plan new "$dst"; else _o_plan replace "$dst" "the old one is kept"; fi; return 0; fi
    if [ ! -w "${dst%/*}" ]; then _o_no_entry "${dst%/*}" "${dst##*/}"; return 0; fi
    _o_dir_time "${dst%/*}"
    [ "$now" = absent ] || _o_keep "$dst"
    F_how[$dst]=whole F_orig[$dst]=$now F_after[$dst]=$want F_prev[$dst]=$now F_ship[$dst]=$want F_mod[$dst]=$O_MODULE; SEEN["F$T$dst"]=1
    _o_book_it F "$dst"; _o_firm; _o_make "$dst" "$want" "$src" "$mode"; _o_did "wrote" "$dst" "before: ${now%%:*}"; return 0
  fi
  SEEN["F$T$dst"]=1; make_dir "${dst%/*}" || return 0
  if [ "$now" = "$want" ]; then
    if [ "${F_after[$dst]}" != "$want" ] || [ "${F_mod[$dst]}" != "$O_MODULE" ]; then F_after[$dst]=$want F_ship[$dst]=$want F_mod[$dst]=$O_MODULE; _o_book_it F "$dst"; fi
    return 0
  fi
  if [[ $now == file:* ]] && [ ! -s "$dst" ]; then note "$dst is empty, a power cut perhaps"; now=${F_after[$dst]}; fi
  if [ "$win" = 0 ] && [ "$now" = absent ] && _o_sure F "$dst"; then _o_kept "$dst" "you deleted it, so it stays away" "F$T$dst"; return 0; fi
  if [ "$now" != absent ] && [ "$now" != "${F_after[$dst]}" ] && [ "$win" != half ] && { _o_sure F "$dst" || { [ "$now" != "${F_prev[$dst]}" ] && [ "$now" != "${F_orig[$dst]}" ]; }; }; then
    if [ "$win" = 0 ]; then
      if [ "${F_ship[$dst]}" = "$want" ]; then _o_did "changed by you, left" "$dst"; return 0; fi
      if [ "$O_DRY" = 1 ]; then _o_plan keep "$dst" "changed by you"; return 0; fi
      _o_mirror new "$dst"; o=$REPLY; mkdir -p -- "${o%/*}" && cp -- "$src" "$o" || die "The new version of $dst could not be kept. Is the disk full?"
      F_ship[$dst]=$want; n=${O_AT["F$T$dst"]:-$O_NEVER}; _o_book_it F "$dst"; O_AT["F$T$dst"]=$n
      _o_short "$o"; o=$REPLY; _o_short "$dst"; O_KEPT+=("$REPLY stays as you changed it, the new version is $o"); return 0
    fi
    if [ "$O_DRY" != 1 ]; then _o_keep "$dst" yours; _o_mirror yours "$dst"; _o_short "$REPLY"; o=$REPLY; _o_short "$dst"; O_KEPT+=("$REPLY is the Orion version again, yours is now $o"); fi
    now=${F_after[$dst]}
  fi
  if [ "$O_DRY" = 1 ]; then _o_plan update "$dst"; return 0; fi
  if [ ! -w "${dst%/*}" ]; then _o_no_entry "${dst%/*}" "${dst##*/}"; return 0; fi
  _o_dir_time "${dst%/*}"
  F_prev[$dst]=$now F_after[$dst]=$want F_ship[$dst]=$want F_mod[$dst]=$O_MODULE; _o_book_it F "$dst"; _o_firm
  _o_make "$dst" "$want" "$src" "$mode"; _o_did "updated" "$dst"
}
_o_kept() { # path reason key    says it once, then it is only in the log
  _o_did "left: $2" "$1"; if [ -n "${O_AT["said$T$3"]:-}" ]; then return 0; fi
  O_AT["said$T$3"]=1; _o_short "$1"; O_KEPT+=("$REPLY: $2"); if [ "$O_DRY" != 1 ]; then _o_book S "$3"; fi
}
put_tree() { # [-k] source-folder target-folder    many files with few processes; -k keeps files the person changed, otherwise ours win
  local win=1 src dst line rel to st now d; if [ "$O_REPAIR" = 1 ] && [ "$1" = -k ]; then shift; fi; local -A want=() have=() dirs=(); local -a copy=() plain=() progs=() there=() adopt=()
  if [ "$1" = -k ]; then win=0; shift; fi; _o_here "$2"
  src=${1%/} dst=${2%/}; [ -d "$src" ] || die "A folder of the package is missing: $src"
  while IFS= read -r line; do
    [[ $line != \\* ]] || die "A file name in $src contains a line break or a backslash."
    want[${line#*  ./}]=file:${line%% *}
  done < <(cd -- "$src" && find . -type f -exec sha256sum {} +)
  while IFS= read -r line; do want[${line#./}]=link:$(readlink -- "$src/$line"); done < <(cd -- "$src" && find . -type l)
  for rel in "${!want[@]}"; do if [ -f "$dst/$rel" ] && [ ! -L "$dst/$rel" ]; then there+=("./$rel"); fi; done
  if [ "${#there[@]}" -gt 0 ]; then
    while IFS= read -r line; do have[${line#*  ./}]=file:${line%% *}; done < <(cd -- "$dst" && printf '%s\0' "${there[@]}" | xargs -0 sha256sum)
  fi
  for rel in "${!want[@]}"; do
    to=$dst/$rel st=${want[$rel]} now=${have[$rel]:-}; dirs[${to%/*}]=1
    if [[ $st == link:* ]]; then put_link "${st#link:}" "$to"; continue; fi
    if [ -n "$now" ] && [ "$now" = "$st" ] && [ "${F_after[$to]:-}" = "$st" ] && [ "${F_mod[$to]}" = "$O_MODULE" ]; then SEEN["F$T$to"]=1; continue; fi
    if [ "$win" = 1 ] && [ "$now" = "$st" ] && [ -z "${F_how[$to]+x}" ]; then adopt+=("$rel"); continue; fi
    if [ -z "$now" ] && [ ! -e "$to" ] && [ ! -L "$to" ] && [ -z "${F_how[$to]+x}" ]; then :
    elif [ -n "$now" ] && [ "${F_how[$to]:-}" = whole ] && { [ "$now" = "${F_after[$to]}" ] || [ "$now" = "${F_prev[$to]}" ]; }; then :
    else
      d=$win; if [ -n "${O_HALF[$dst]:-}" ] && [ "${F_how[$to]:-}" = whole ]; then d=half; fi
      if [ -x "$src/$rel" ]; then line=755; else line=644; fi
      _o_whole "$to" "$st" "$src/$rel" "$line" "$d"; continue
    fi
    copy+=("$rel"); if [ -x "$src/$rel" ]; then progs+=("$rel"); else plain+=("$rel"); fi
  done
  while IFS= read -r d; do if [ -n "$d" ]; then make_dir "$d" || return 0; if [ ! -w "$d" ] && [ "$O_DRY" != 1 ]; then _o_no_entry "$d" "$dst"; return 0; fi
    if [ "$win" = 1 ] && [ "$O_DRY" != 1 ]; then while [[ $d/ == "$dst"/* ]]; do if [ -z "${D_mod[$d]+x}" ]; then D_mod[$d]=$O_MODULE; _o_short "$d"; _o_book D "$REPLY" "$O_MODULE"; fi; SEEN["D$T$d"]=1; d=${d%/*}; done; fi
  fi; done < <(printf '%s\n' "${!dirs[@]}" | LC_ALL=C sort)
  [ $((${#copy[@]} + ${#adopt[@]})) -gt 0 ] || return 0
  if [ "$O_DRY" = 1 ]; then for rel in "${copy[@]}" "${adopt[@]}"; do SEEN["F$T$dst/$rel"]=1; done; if [ "${#copy[@]}" -gt 0 ]; then _o_plan copy "$dst/" "${#copy[@]} files"; fi; return 0; fi
  _o_short "$dst"; _o_book B "$REPLY"
  for rel in "${copy[@]}" "${adopt[@]}"; do
    to=$dst/$rel; F_how[$to]=whole F_orig[$to]=${F_orig[$to]:-absent} F_prev[$to]=${F_after[$to]:-absent} F_after[$to]=${want[$rel]} F_ship[$to]=${want[$rel]} F_mod[$to]=$O_MODULE
    SEEN["F$T$to"]=1; _o_number "F$T$to"; _o_line_F "$to"; printf '%s\n' "$REPLY"
  done >> "$O_STATE/manifest" || die "The manifest in $O_STATE cannot be written. Is the disk full?"
  for d in "${!dirs[@]}"; do _o_dir_time "$d"; done; _o_firm
  [ "${#copy[@]}" = 0 ] || (cd -- "$src" && printf './%s\n' "${copy[@]}" | tar -cf - -T -) | tar -C "$dst" -xof - || die "The files for $dst could not be copied. Is the disk full? Start again, it goes on from here."
  if [ "${#plain[@]}" -gt 0 ]; then printf '%s\0' "${plain[@]/#/$dst/}" | xargs -0 chmod 644 --; fi
  if [ "${#progs[@]}" -gt 0 ]; then printf '%s\0' "${progs[@]/#/$dst/}" | xargs -0 chmod 755 --; fi
  _o_short "$dst"; _o_book C "$REPLY"; unset "O_HALF[\$dst]"; _o_did "copied ${#copy[@]} files to" "$dst"
}

# Parts of the person's own files
_o_edit_open() { # file [template] -> O_REAL and its lines in L (each with its line end), and O_NOW, its state; 1 when it has to be left alone
  local p=$1 key d; O_GONE_FILE=0; _o_here "$1"
  if [ -L "$p" ]; then p=$(readlink -f -- "$p") && [ -f "$p" ] || { warn "$1 points to a file that is not there. It was left alone."; return 1; }; fi
  _o_look "$p"; O_NOW=$REPLY O_REAL=$p L=()
  case $O_NOW in dir|other) warn "$1 is not an ordinary file. It was left alone."; return 1;; esac
  if [ "${F_how[$p]:-edit}" != edit ]; then warn "$1 is one of our own files, nothing is put into it."; return 1; fi
  if [ "$O_NOW" != absent ]; then
    if [ ! -w "$p" ]; then warn "$1 is write-protected, so it was left alone. To allow it:  chmod u+w \"$1\""; return 1; fi
    if [ "$(tr -d '\0' < "$p" | wc -c)" != "$(wc -c < "$p")" ]; then warn "$1 is not a text file. It was left alone."; return 1; fi
    mapfile L < "$p"
  fi
  if [ "${#L[@]}" = 0 ] && [ -n "${2:-}" ] && [ -r "$2" ]; then mapfile L < "$2"; fi
  if [ "$O_NOW" = absent ]; then _o_seed; O_SEED=$REPLY; fi
  d=${p%/*}; while [ ! -d "$d" ]; do d=${d%/*}; [ -n "$d" ] || d=/; done
  if [ ! -w "$d" ]; then _o_no_entry "$d" "${p##*/}"; return 1; fi
  if [ -z "${F_how[$p]+x}" ] || [ "$O_NOW" = "${F_after[$p]}" ] || [ "$O_NOW" = "${F_prev[$p]}" ] || [ "$O_DRY" = 1 ]; then return 0; fi
  # somebody else changed this file since: what it is without us is new, too
  if [ "$O_NOW" = absent ] && _o_sure F "$p"; then _o_kept "$p" "you deleted it, so it stays away" "F$T$p"; O_GONE_FILE=1; return 1; fi
  if [ "$O_NOW" = absent ]; then
    for key in "${!E_new[@]}"; do if [ "${key%%"$T"*}" = "$p" ]; then _o_drop_E "$key"; fi; done; F_orig[$p]=absent
  else
    _o_keep_without_us "$p" || return 1
  fi
  F_after[$p]=$O_NOW F_prev[$p]=$O_NOW; _o_book_it F "$p"; _o_did "your changes noticed in" "$p"
}
_o_seed() { printf -v REPLY '%s' "${L[@]}"; REPLY=made:$(printf '%s' "${REPLY//[[:space:]]/}" | cksum); }
_o_keep_without_us() { # path    the kept copy becomes the file as it is now, but without our edits; L stays as it is
  local p=$1 b; local -a now=("${L[@]}"); _o_strip "$p" || return 1
  _o_seed; if [ "$REPLY" = "${F_ship[$p]:-}" ]; then F_orig[$p]=absent; L=("${now[@]}"); return 0; fi
  if [ "${#L[@]}" -gt 0 ] || [ "${F_orig[$p]:-absent}" != absent ]; then
    _o_mirror before "$p"; b=$REPLY; mkdir -p -- "${b%/*}"
    cp -p -- "$p" "$b.tmp" && printf '%s' "${L[@]}" > "$b.tmp" && touch -r "$p" -- "$b.tmp" && mv -f -- "$b.tmp" "$b" || { rm -f -- "$b.tmp"; die "$p was not changed. Is the disk full?"; }
    _o_look "$b"; F_orig[$p]=$REPLY; sync -d -- "$b" 2>/dev/null || :
  else F_orig[$p]=absent; fi
  L=("${now[@]}")
}
_o_edit_close() { # key [1]   writes L back, if it is any different; 1: our block was in there already
  local p=$O_REAL f=$O_TMP/edit new lost=0
  if [ "${2:-0}" = 1 ] && [ -z "${F_how[$p]+x}" ] && [ "$O_DRY" != 1 ]; then lost=1; fi
  if [ "${#L[@]}" -eq 0 ]; then : > "$f"; else printf '%s' "${L[@]}" > "$f"; fi || die "There is no room for temporary files."
  _o_look "$f"; new=$REPLY
  if [ "$new" = "$O_NOW" ] && [ "$lost" = 0 ]; then return 0; fi
  _o_edit_name "$1"; local what=$REPLY
  if [ "$O_DRY" = 1 ]; then if [ "$O_NOW" = absent ]; then _o_plan new "$p" "$what"; else _o_plan edit "$p" "$what"; fi; return 0; fi
  if [ -z "${F_how[$p]+x}" ]; then
    make_dir "${p%/*}" || return 1
    if [ "$lost" = 1 ]; then _o_keep_without_us "$p" || return 1; else [ "$O_NOW" = absent ] || _o_keep "$p"; F_orig[$p]=$O_NOW; fi
    F_how[$p]=edit F_ship[$p]=- F_mod[$p]=$O_MODULE; if [ "$O_NOW" = absent ]; then F_ship[$p]=$O_SEED; fi
  fi
  _o_dir_time "${p%/*}"
  F_prev[$p]=$O_NOW F_after[$p]=$new; _o_book_it F "$p"; _o_firm
  if [ "$O_NOW" = absent ]; then _o_write "$f" "$p" 644; else _o_write "$f" "$p" -; fi
  O_NOW=$new; _o_did "edited" "$p" "$what"
}
_o_edit_name() { local p a b c; IFS=$T read -r p a b c <<< "$1"; case $a in ini) REPLY="[$b] $c";; *) REPLY="$a $b";; esac; }
_o_strip() { # path [one key]    takes our edits out of L; the person's own lines stay, also inside our block and in our section; 1: it would break the file
  local key p a b c pass text=''; local -a was=("${L[@]}")
  for pass in ini block sect; do
    for key in "${!E_new[@]}"; do
      IFS=$T read -r p a b c <<< "$key"
      if [ "$p" != "$1" ] || [ "$a" != "$pass" ] || { [ -n "${2:-}" ] && [ "$key" != "$2" ]; }; then continue; fi
      case $a in ini) _o_unset_ini "$key" "$b" "$c";; block) _o_unset_block "$key" "$b" "$c"; if [[ $c == *'-->' ]]; then text=xml; fi;; sect) _o_unset_sect "$key" "$b";; esac
    done
  done
  if [ -z "$text" ]; then return 0; fi
  printf -v text '%s' "${L[@]}"; if _o_leaves "$text"; then return 0; fi
  printf -v text '%s' "${was[@]}"; if ! _o_leaves "$text"; then return 0; fi
  L=("${was[@]}"); warn "In $1 the lines of Orion cannot be told from yours any more, so it was left alone. Take out what stands between the marks \"orion\" yourself."; return 1
}

_o_marks() { local a=${2%%|*} z=''; if [[ $2 == *'|'* ]]; then z=" ${2#*|}"; fi; B_0="$a >>> orion $1 >>>"; B_1="$B_0  written by the Orion installer, uninstall takes it out" B_2="$a <<< orion $1 <<<$z" B_Z=$z; }
_o_trim() { REPLY=${1#"${1%%[![:space:]]*}"}; REPLY=${REPLY%"${REPLY##*[![:space:]]}"}; }
_o_block_sum() { REPLY=$(printf '%s' "${1//[[:space:]]/}" | cksum); REPLY=" [${REPLY%% *}]"; }
_o_block_is_ours() { local s; printf -v s '%s' "${L[@]:B_FROM+1:B_TO-B_FROM-1}"; _o_block_sum "$s"; [[ ${L[B_FROM]} == *"$REPLY"* ]]; }
_o_find_block() { # name comment -> B_FROM B_TO, or B_BAD=1 when the marks do not make one pair
  local i a=0 z=0; B_FROM=-1 B_TO=-1 B_BAD=0; _o_marks "$1" "$2"
  for i in "${!L[@]}"; do
    if [[ ${L[i]} != *orion* ]]; then continue; fi
    _o_trim "${L[i]}"; if [[ $REPLY == "$B_0"* ]]; then a=$((a + 1)) B_FROM=$i; elif [ "$REPLY" = "$B_2" ]; then z=$((z + 1)) B_TO=$i; fi
  done
  if [ "$a" -gt 1 ] || [ "$a" != "$z" ] || [ "$B_FROM" -gt "$B_TO" ]; then B_BAD=1; fi
}
_o_is_ours() { # line text    is this one of the lines we wrote?  In XML a part of one is enough: tools break lines anew there
  if [[ $B_Z == *'-->'* ]]; then [[ ${2//[[:space:]]/} == *"${1//[[:space:]]/}"* ]]; else [[ $NL$2 == *"$NL${1%"$NL"}$NL"* ]]; fi
}
put_block() { # [-t] [-b line] [-c '#'] [-s template] file name < text    -t: at the top; -b '</openbox_menu>': before this line;
  # -c '<!--|-->' for comments that have an end
  local top=0 com='#' o OPTIND=1 text key i seed='' had=0 before=''; local -a new=() mine=() THEIRS=()
  while getopts tb:c:s: o; do case $o in t) top=1;; b) before=$OPTARG;; c) com=$OPTARG;; s) seed=$OPTARG;; *) die "put_block: wrong option";; esac; done; shift $((OPTIND - 1))
  text=$(cat; printf x); text=${text%x}; if [[ $text != *"$NL" ]]; then text+=$NL; fi
  o=0; _o_edit_open "$1" "$seed" || o=1
  key="$O_REAL${T}block$T$2$T$com"; SEEN["E$T$key"]=1; SEEN["F$T$O_REAL"]=1; [ "$o" = 0 ] || return 0
  _o_find_block "$2" "$com"
  if [ "$B_BAD" = 1 ]; then warn "In $1 one of the two Orion marks is missing, so it was left alone. Delete the other mark too and start again."; return 0; fi
  mapfile mine <<< "${text%"$NL"}"; _o_block_sum "$text"; new=("$B_1$REPLY$B_Z$NL" "${mine[@]}" "$B_2$NL")
  if [ "$B_FROM" -ge 0 ]; then had=1
    if [ -z "${E_new[$key]+x}" ]; then E_new[$key]=$text E_old[$key]=- E_flag[$key]='' E_mod[$key]=''; fi
    if ! _o_block_is_ours; then _o_their_lines "${E_new[$key]}" "$text"; _o_drop_theirs "$1"; fi
    if [ "${#THEIRS[@]}" -gt 0 ]; then new+=("${THEIRS[@]}"); _o_short "$1"; warn "Your own lines inside the Orion block of $REPLY now stand below it."; fi
    L=("${L[@]:0:B_FROM}" "${new[@]}" "${L[@]:B_TO+1}")
    if [ "${E_new[$key]}" != "$text" ] || [ "${E_mod[$key]}" != "$O_MODULE" ]; then E_new[$key]=$text E_mod[$key]=$O_MODULE; _o_book_it E "$key"; fi
  elif [ -n "${E_new[$key]+x}" ] && _o_sure E "$key"; then _o_kept "$O_REAL" "you took the Orion block \"$2\" out, so it stays out" "E$T$key"; return 0
  else
    if [ -n "$before" ]; then
      for ((i = ${#L[@]} - 1; i >= 0; i--)); do
        _o_trim "${L[i]}"; if [ "$REPLY" = "$before" ]; then break; fi
        if [[ $REPLY == *"$before" ]]; then L=("${L[@]:0:i}" "${L[i]%"$before"*}$NL" "$before$NL" "${L[@]:i+1}"); i=$((i + 1)); break; fi
      done
      if [ "$i" -lt 0 ]; then warn "In $1 there is no line \"$before\", so it was left alone."; return 0; fi
    fi
    E_new[$key]=$text E_old[$key]=- E_flag[$key]='' E_mod[$key]=$O_MODULE
    if [ -n "$before" ]; then L=("${L[@]:0:i}" "${new[@]}" "${L[@]:i}"); else i=$((${#L[@]} - 1)); fi
    if [ -n "$before" ]; then :
    elif [ "$top" = 1 ]; then L=("${new[@]}" "${L[@]}")
    else
      if [ "$i" -ge 0 ] && [[ ${L[i]} != *"$NL" ]]; then L[i]+=$NL; E_flag[$key]=n; fi
      L+=("${new[@]}")
    fi
    _o_book_it E "$key"
  fi
  _o_edit_close "$key" "$had" || :
}
_o_leaves() { # text -> LEAF: every innermost element of this XML with the tags around it (parted by O_S), and the remarks; 1 when the tags do not fit together
  local rest=$1 text all close inner name fresh=0 IFS=$O_S tag='<(/?)([A-Za-z_][A-Za-z0-9_.:-]*)(([^<>"'\'']|"[^"]*"|'\''[^'\'']*'\'')*)>'; local -a open=(); LEAF=()
  while [[ $rest == *'<!--'*'-->'* ]]; do text=${rest#*'<!--'}; LEAF+=("<!--${text%%'-->'*}-->"); rest=${rest%%'<!--'*}${text#*'-->'}; done
  while [[ $rest =~ $tag ]]; do
    all=${BASH_REMATCH[0]} close=${BASH_REMATCH[1]} name=${BASH_REMATCH[2]} inner=${BASH_REMATCH[3]}; text=${rest%%"$all"*} rest=${rest#*"$all"}
    if [ -z "$close" ] && [[ $inner != */ ]]; then open+=("$all"); fresh=1; continue; fi
    if [ -n "$close" ]; then
      if [ "${#open[@]}" = 0 ]; then return 1; fi
      inner=${open[-1]#<}; if [ "${inner%%[!A-Za-z0-9_.:-]*}" != "$name" ]; then return 1; fi
      all=${open[-1]}$text$all; unset 'open[-1]'; if [ "$fresh" = 0 ]; then continue; fi
    fi
    LEAF+=("${open[*]}${open[*]:+$O_S}$all"); fresh=0
  done
  [ "${#open[@]}" = 0 ]
}
_o_their_lines() { # our-text [our-text] -> THEIRS: what a person or another program put into our block; in XML with the elements around it, a line alone would mean nothing there
  local i n k s x ours=$NL; local -a way=() out=(); THEIRS=()
  if [[ $B_Z != *'-->'* ]]; then
    for ((i = B_FROM + 1; i < B_TO; i++)); do if ! _o_is_ours "${L[i]}" "$1" && ! _o_is_ours "${L[i]}" "${2:-$1}"; then THEIRS+=("${L[i]}"); fi; done; return 0
  fi
  for s; do _o_leaves "$s" || :; for x in "${LEAF[@]}"; do ours+=${x//[[:space:]]/}$NL; done; done
  printf -v s '%s' "${L[@]:B_FROM+1:B_TO-B_FROM-1}"; _o_leaves "$s" || { note "the block could not be read, so nothing of it is kept: $s"; return 0; }
  for x in "${LEAF[@]}" ''; do
    if [ -n "$x" ] && [[ $ours == *"$NL${x//[[:space:]]/}$NL"* ]]; then continue; fi
    way=(); if [ -n "$x" ]; then mapfile -t -d "$O_S" way < <(printf '%s' "$x"); fi
    n=0; while [ "$n" -lt "${#out[@]}" ] && [ "$n" -lt $((${#way[@]} - 1)) ] && [ "${out[n]}" = "${way[n]}" ]; do n=$((n + 1)); done
    for ((k = ${#out[@]} - 1; k >= n; k--)); do s=${out[k]#<}; printf -v s '%*s</%s>\n' $((2 * k + 2)) '' "${s%%[!A-Za-z0-9_.:-]*}"; THEIRS+=("$s"); done
    for ((k = n; k < ${#way[@]}; k++)); do printf -v s '%*s%s\n' $((2 * k + 2)) '' "${way[k]}"; THEIRS+=("$s"); done
    if [ "${#way[@]}" -gt 0 ]; then out=("${way[@]:0:${#way[@]}-1}"); fi
  done
}
_o_drop_theirs() { if [ "$O_REPAIR" = 1 ] && [ "${#THEIRS[@]}" -gt 0 ]; then note "taken out of our block in $1: ${THEIRS[*]}"; THEIRS=(); fi; }
_o_unset_block() { # key name comment
  local i; local -a out=() THEIRS=()
  _o_find_block "$2" "$3"; if [ "$B_BAD" = 0 ] && [ "$B_FROM" -ge 0 ] && ! _o_block_is_ours; then _o_their_lines "${E_new[$1]}"; _o_drop_theirs "${1%%"$T"*}"; fi
  for i in "${!L[@]}"; do
    if [ "$B_BAD" = 1 ]; then
      _o_trim "${L[i]}"; if [[ $REPLY == "$B_0"* ]] || [ "$REPLY" = "$B_2" ] || _o_is_ours "${L[i]}" "${E_new[$1]}"; then continue; fi
    elif [ "$i" = "$B_FROM" ]; then out+=("${THEIRS[@]}"); continue
    elif [ "$i" -gt "$B_FROM" ] && [ "$i" -le "$B_TO" ]; then continue
    elif [ "${E_flag[$1]}" = n ] && [ "$B_TO" -ge 0 ] && [ "$i" = $((B_TO + 1)) ] && [ "${L[i]}" = "$NL" ]; then continue; fi
    out+=("${L[i]}")
  done
  i=$((${#out[@]} - 1))
  if [ "${E_flag[$1]}" = n ] && [ "$B_BAD" = 0 ] && [ "$i" -ge 0 ] && [ "$i" = $((B_FROM - 1)) ] && [ "$B_TO" = $((${#L[@]} - 1)) ]; then out[i]=${out[i]%"$NL"}; fi
  L=("${out[@]}")
}

_o_find_ini() { # section key -> I_KEY (its line, the last one counts), I_SEC (its section), I_END (where a new key goes)
  local i s k sec='' LC_ALL=C; I_KEY=-1 I_SEC=-1 I_END=-1; if [ -z "$1" ]; then I_SEC=-2 I_END=0; fi
  for i in "${!L[@]}"; do
    s=${L[i]%"$NL"}; s=${s%$'\r'}; s=${s#"${s%%[![:space:]]*}"}; s=${s%"${s##*[![:space:]]}"}
    case $s in ''|'#'*|';'*) continue;; '['*']') sec=${s#\[}; sec=${sec%\]}; if [ "$sec" = "$1" ]; then I_SEC=$i I_END=$((i + 1)); fi; continue;; esac
    if [ "$sec" != "$1" ]; then continue; fi
    I_END=$((i + 1)); k=${s%%=*}; k=${k%"${k##*[![:space:]]}"}
    if [[ $s == *=* ]] && [ "$k" = "$2" ]; then I_KEY=$i; fi
  done
}
_o_ini_value() { local s=${1#*=}; s=${s%"$NL"}; s=${s%$'\r'}; s=${s#"${s%%[![:space:]]*}"}; REPLY=${s%"${s##*[![:space:]]}"}; }
set_ini_key() { # [-s template] file section key value      section '' is the part above the first [section]
  # -s: when the file is not there yet it starts as a copy of this one, for programs that make theirs from a template at the first start
  local key sect raw end='' n gap seed=''
  if [ "$1" = -s ]; then seed=$2; shift 2; fi
  n=0; _o_edit_open "$1" "$seed" || n=1
  key="$O_REAL${T}ini$T${2:--}$T$3" sect="$O_REAL${T}sect$T${2:--}$T-"
  SEEN["E$T$key"]=1; SEEN["E$T$sect"]=1; SEEN["F$T$O_REAL"]=1; [ "$n" = 0 ] || return 0
  _o_find_ini "$2" "$3"; n=$((${#L[@]} - 1))
  if [ "$n" -ge 0 ] && [[ ${L[0]} == *$'\r'"$NL" ]]; then end=$'\r'; fi
  if [ "$I_KEY" -ge 0 ]; then
    raw=${L[I_KEY]}; _o_ini_value "$raw"
    if [ "$REPLY" = "$4" ]; then
      if [ "${E_new[$key]-$4x}" = "$4" ] && [ "${E_mod[$key]}" != "$O_MODULE" ]; then E_mod[$key]=$O_MODULE; _o_book_it E "$key"; fi
      return 0
    fi
    if [ -n "${E_new[$key]+x}" ] && [ "$REPLY" != "${E_new[$key]}" ] && _o_sure E "$key"; then _o_kept "$O_REAL" "$3 stays $REPLY, as you set it" "E$T$key"; return 0; fi
    if [ -z "${E_new[$key]+x}" ] || [ "$REPLY" != "${E_new[$key]}" ]; then E_old[$key]="=$raw"; fi
    gap=${raw#*=}; gap=${gap%"$NL"}; gap=${gap%$'\r'}; gap=${gap%%[![:space:]]*}
    L[I_KEY]="${raw%%=*}=$gap$4$end"; if [[ $raw == *"$NL" ]]; then L[I_KEY]+=$NL; fi
    E_flag[$key]=${E_flag[$key]:-}
  elif [ -n "${E_new[$key]+x}" ] && _o_sure E "$key"; then _o_kept "$O_REAL" "$3 stays out, you removed it" "E$T$key"; return 0
  else
    E_old[$key]=- E_flag[$key]=''
    if [ "$n" -ge 0 ] && [[ ${L[n]} != *"$NL" ]]; then L[n]+=$end$NL; E_flag[$key]=n; fi
    if [ "$I_SEC" = -1 ]; then
      E_old[$sect]=- E_new[$sect]='' E_flag[$sect]='' E_mod[$sect]=$O_MODULE
      if [ "$n" -ge 0 ] && [ -n "${L[n]//[[:space:]]/}" ]; then L+=("$end$NL"); E_flag[$sect]=g; fi
      _o_book_it E "$sect"; L+=("[$2]$end$NL" "$3=$4$end$NL")
    else L=("${L[@]:0:I_END}" "$3=$4$end$NL" "${L[@]:I_END}"); fi
  fi
  E_new[$key]=$4 E_mod[$key]=$O_MODULE; _o_book_it E "$key"
  _o_edit_close "$key" || :
}
_o_unset_ini() { # key section name    only when the value is still ours
  local last sec=$2; if [ "$sec" = - ]; then sec=''; fi
  _o_find_ini "$sec" "$3"; [ "$I_KEY" -ge 0 ] || return 0
  _o_ini_value "${L[I_KEY]}"; [ "${E_flag[$1]}" = own ] || [ "$REPLY" = "${E_new[$1]}" ] || return 0
  if [ "${E_old[$1]}" != - ]; then L[I_KEY]=${E_old[$1]#=}; return 0; fi
  last=${#L[@]}; L=("${L[@]:0:I_KEY}" "${L[@]:I_KEY+1}")
  if [ "${E_flag[$1]}" = n ] && [ "$I_KEY" -gt 0 ] && [ "$I_KEY" = $((last - 1)) ]; then last=$((last - 2)); L[last]=${L[last]%"$NL"}; L[last]=${L[last]%$'\r'}; fi
}
_o_unset_sect() { # key section    a section we made goes when nothing is left in it
  local i s; _o_find_ini "$2" ''; [ "$I_SEC" -ge 0 ] || return 0
  for ((i = I_SEC + 1; i < ${#L[@]}; i++)); do s=${L[i]//[[:space:]]/}; case $s in '') ;; '['*) break;; *) return 0;; esac; done
  i=$I_SEC s=1; if [ "${E_flag[$1]}" = g ] && [ "$i" -gt 0 ] && [ -z "${L[i - 1]//[[:space:]]/}" ]; then i=$((i - 1)) s=2; fi
  L=("${L[@]:0:i}" "${L[@]:i+s}")
}

# Settings
# A kind of setting is three functions: <kind>_get id (prints it; 1 = not set by the person, 2 = does not exist here),
# <kind>_set id value, <kind>_unset id; <kind>_name id can give it a name for people.  gsetting is one kind; the system part can add its own, such as the boot screen.
set_gsetting() { set_value gsetting "$1 $2" "$3"; }
_o_ours_value() { [ "${V_new[$1]}" = own ] || [ "$2" = "${V_new[$1]}" ] || [ "$2" = "=${V_arg[$1]}" ] || [ "$2" = "='${V_arg[$1]}'" ]; }
_o_state_value() { local v rc=0; v=$("$1_get" "$2") || rc=$?; if [ "$rc" = 2 ]; then REPLY=none; elif [ "$rc" = 0 ]; then REPLY="=$v"; else REPLY=-; fi; }
_o_value_name() { if declare -F "$1_name" >/dev/null; then REPLY=$("$1_name" "$2"); else REPLY="the setting $2"; fi; }
set_value() { # kind id value
  local key="$1$T$2" old rc=0 still=0 name seen; _o_here "$2"; seen=${SEEN["V$T$key"]:-}; _o_value_name "$1" "$2"; name=$REPLY
  _o_state_value "$1" "$2"; old=$REPLY
  if [ "$old" = none ]; then note "$2 does not exist here, left out"; return 0; fi
  SEEN["V$T$key"]=1
  if [ -n "${V_new[$key]+x}" ] && _o_ours_value "$key" "$old"; then
    if [ "${V_arg[$key]}" = "$3" ]; then if [ "${V_mod[$key]}" != "$O_MODULE" ]; then V_mod[$key]=$O_MODULE; _o_book_it V "$key"; fi; return 0; fi
    old=${V_old[$key]} still=1
  elif [ "$old" = "=$3" ] || [ "$old" = "='$3'" ]; then note "$2 is $3 already"; if [ -n "${V_new[$key]+x}" ]; then _o_drop_V "$key"; fi; return 0; fi
  if [ -n "${V_new[$key]+x}" ] && [ "$still" = 0 ] && _o_sure V "$key"; then old=${old/#-/at its default}; _o_kept "$name" "it stays ${old#=}, as you set it" "V$T$key"; return 0; fi
  if [ "$O_DRY" = 1 ]; then if [ -z "$seen" ]; then printf '  %-9s %s  %s%s%s\n' set "${name#the setting }" "$O_D" "$3" "$O_0"; fi; return 0; fi
  V_old[$key]=$old V_new[$key]="=$3" V_arg[$key]=$3 V_mod[$key]=$O_MODULE; _o_book_it V "$key"; _o_firm
  _o_state_value "$1" "$2"; old=$REPLY
  _o_free "$1_set" "$2" "$3" >> "$O_LOG" 2>&1 || rc=$?
  _o_state_value "$1" "$2"
  if [ "$rc" != 0 ] || { [ "$REPLY" = "$old" ] && [ "$REPLY" != "=$3" ]; }; then
    [ "$rc" = 3 ] || warn "${name^} could not be changed."; _o_drop_V "$key"; return 0
  fi
  V_new[$key]=$REPLY; _o_book_it V "$key"; note "set $2 to ${REPLY#=} (before: ${V_old[$key]/#-/not set})"
}
undo_value() { if [ -n "${V_new["$1$T$2"]+x}" ]; then _o_undo_value "$1$T$2"; fi; }
_o_undo_value() { # key
  local kind=${1%%"$T"*} id=${1#*"$T"} now rc=0 name; _o_value_name "$kind" "$id"; name=$REPLY
  if ! declare -F "${kind}_get" >/dev/null; then warn "${name^} cannot be undone here: the part of Orion that knows about $kind is missing."; return 0; fi
  _o_state_value "$kind" "$id"; now=$REPLY
  if [ "$now" != none ] && [ "$now" != "${V_old[$1]}" ]; then
    if ! _o_ours_value "$1" "$now"; then now=${now/#-/its default}; O_KEPT+=("$name: you chose ${now#=}")
    elif [ "$O_DRY" = 1 ]; then printf '  %-9s %s  %s%s%s\n' "set back" "${name#the setting }" "$O_D" "${V_old[$1]#=}" "$O_0"
    else
      if [ "${V_old[$1]}" = - ]; then _o_free "${kind}_unset" "$id" >> "$O_LOG" 2>&1 || rc=$?; else _o_free "${kind}_set" "$id" "${V_old[$1]#=}" >> "$O_LOG" 2>&1 || rc=$?; fi
      _o_state_value "$kind" "$id"
      if [ "$rc" != 0 ] || [ "$REPLY" = "$now" ]; then [ "$rc" = 3 ] || warn "${name^} could not be set back."; return 0; fi
      note "set $id back to ${V_old[$1]}"
    fi
  fi
  [ "$O_DRY" = 1 ] || _o_drop_V "$1"
}

with_bus() { # command...   programs that save settings need the session bus; over ssh it can be missing, then a short one of our own does it
  local run=${XDG_RUNTIME_DIR:-/run/user/$EUID}
  if [ -z "${DBUS_SESSION_BUS_ADDRESS:-}" ] && [ -S "$run/bus" ]; then local -x DBUS_SESSION_BUS_ADDRESS=unix:path=$run/bus XDG_RUNTIME_DIR=$run; fi
  if [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ] || ! command -v dbus-run-session >/dev/null; then "$@"; else dbus-run-session -- "$@"; fi
}
_o_gs_path() { # schema -> REPLY, the place of its keys in dconf
  case $1 in *:/*) REPLY=${1#*:}; return 0;; esac
  [ -n "${O_GS_PATHS:-}" ] || O_GS_PATHS=$(gsettings list-schemas --print-paths 2>/dev/null)
  REPLY=$NL$O_GS_PATHS; [[ $REPLY == *"$NL$1 /"* ]] || return 1
  REPLY=${REPLY#*"$NL$1 "}; REPLY=${REPLY%%"$NL"*}
}
_gs_python='import sys
from gi.repository import Gio
name, _, path = sys.argv[1].partition(":")
g = Gio.Settings.new_with_path(name, path) if path else Gio.Settings.new(name)
v = g.get_user_value(sys.argv[2])
print("" if v is None else v.print_(True))'
gsetting_get() { # "schema key"
  local s=${1% *} k=${1##* } v
  command -v gsettings >/dev/null && [ "$(gsettings writable "$s" "$k" 2>/dev/null)" = true ] || return 2
  if command -v dconf >/dev/null && _o_gs_path "$s"; then v=$(dconf read "$REPLY$k" 2>/dev/null) || :
  else v=$(python3 -c "$_gs_python" "$s" "$k" 2>/dev/null) || v=$(gsettings get "$s" "$k" 2>/dev/null) || :; fi
  [ -n "$v" ] || return 1
  printf '%s' "$v"
}
gsetting_set()   { with_bus gsettings set "${1% *}" "${1##* }" "$2"; }
gsetting_unset() { with_bus gsettings reset "${1% *}" "${1##* }"; }

# What Orion's own programs change later
# The settings window, the wallpaper chooser and the keyboard button write without this library.  The installer names
# beforehand what they may change: nothing is changed here, but what is there now is kept, and the undo brings it back
# whatever stands there by then.  Everything else in the same file stays the person's.
own_file() { # path
  local p=$1 now; _o_here "$p"; SEEN["F$T$p"]=1
  if [ "${F_how[$p]:-own}" != own ]; then _o_undo_file "$p"; fi
  make_dir "${p%/*}" || return 0
  if [ -n "${F_how[$p]+x}" ]; then if [ "${F_mod[$p]}" != "$O_MODULE" ]; then F_mod[$p]=$O_MODULE; _o_book_it F "$p"; fi; return 0; fi
  _o_look "$p"; now=$REPLY; case $now in dir|other) warn "$p is not an ordinary file. It was left alone."; return 0;; esac
  _o_note_file "$p" "$now" own -
}
_o_note_file() { # path state how seed    writes down what is there and keeps a copy
  if [ "$O_DRY" = 1 ]; then return 0; fi
  if [ ! -w "${1%/*}" ]; then _o_no_entry "${1%/*}" "${1##*/}"; return 1; fi
  _o_dir_time "${1%/*}"; [ "$2" = absent ] || _o_keep "$1"
  F_how[$1]=$3 F_orig[$1]=$2 F_after[$1]=$2 F_prev[$1]=$2 F_ship[$1]=$4 F_mod[$1]=$O_MODULE; _o_book_it F "$1"; _o_firm
}
own_ini_key() { # [-s template] file section key      the template is the one that program begins with when the file is not there yet
  local key sect seed='' n=0; if [ "$1" = -s ]; then seed=$2; shift 2; fi
  _o_edit_open "$1" "$seed" || n=1
  key="$O_REAL${T}ini$T${2:--}$T$3" sect="$O_REAL${T}sect$T${2:--}$T-"; SEEN["E$T$key"]=1; SEEN["E$T$sect"]=1; SEEN["F$T$O_REAL"]=1
  if [ "$n" = 1 ] || ! make_dir "${O_REAL%/*}" || { [ "${E_flag[$key]:-}" = own ] && [ "${E_mod[$key]}" = "$O_MODULE" ]; }; then return 0; fi
  if [ -z "${F_how[$O_REAL]+x}" ]; then n=-; if [ "$O_NOW" = absent ]; then n=$O_SEED; fi; _o_note_file "$O_REAL" "$O_NOW" edit "$n" || return 0; fi
  if [ "$O_DRY" = 1 ]; then return 0; fi
  if [ -z "${E_new[$key]+x}" ]; then
    _o_find_ini "$2" "$3"; E_old[$key]=-; if [ "$I_KEY" -ge 0 ]; then E_old[$key]="=${L[I_KEY]}"; fi
    if [ "$I_SEC" = -1 ]; then E_old[$sect]=- E_new[$sect]='' E_flag[$sect]='' E_mod[$sect]=$O_MODULE; _o_book_it E "$sect"; fi
  fi
  E_new[$key]='' E_flag[$key]=own E_mod[$key]=$O_MODULE; _o_book_it E "$key"
}
own_setting() { # kind id
  local key="$1$T$2"; _o_here "$2"; _o_state_value "$1" "$2"
  if [ "$REPLY" = none ]; then note "$2 does not exist here, left out"; return 0; fi
  SEEN["V$T$key"]=1; if [ "${V_new[$key]:-}" = own ] && [ "${V_mod[$key]}" = "$O_MODULE" ]; then return 0; fi
  V_old[$key]=${V_old[$key]-$REPLY} V_new[$key]=own V_arg[$key]='' V_mod[$key]=$O_MODULE; _o_book_it V "$key"
}

# Undo
_o_undo_file() { # path
  local p=$1 now key b n=''
  _o_look "$p"; now=$REPLY
  for key in "${!O_HALF[@]}"; do if [[ $p == "$key"/* ]] && [ "$now" != absent ]; then now=${F_after[$p]}; fi; done
  if [ "$O_DRY" = 1 ]; then
    if [ "${F_how[$p]}" = own ] && [ "$now" = "${F_orig[$p]}" ]; then :
    elif [ "$now" != "${F_after[$p]}" ] && [ "${F_how[$p]}" != own ]; then _o_plan look "$p" "you changed it"; elif [ "${F_orig[$p]}" = absent ]; then _o_plan remove "$p"; else _o_plan "put back" "$p"; fi
    return 0
  fi
  if [ "${F_how[$p]}" = edit ]; then
    if [ "$now" != absent ]; then _o_edit_open "$p" || return 0; fi
    if [ "$now" != absent ] && [ "$now" != "${F_orig[$p]}" ]; then
      _o_dir_time "${p%/*}"
      if [ "${F_orig[$p]}" = absent ]; then rm -f -- "$p"; else _o_put_back "$p" || return 0; fi
    fi
    for key in "${!E_new[@]}"; do if [ "${key%%"$T"*}" = "$p" ]; then _o_drop_E "$key"; fi; done
  elif [ "$now" != "${F_orig[$p]}" ]; then
    if [ -d "${p%/*}" ]; then _o_dir_time "${p%/*}"; fi
    if [ "$now" != absent ] && [ "${F_how[$p]}" != own ] && [ "$now" != "${F_after[$p]}" ] && [ "$now" != "${F_prev[$p]}" ]; then
      _o_short "$p"; key=$REPLY
      if [ "$O_ORIGINALS" = 1 ]; then b=$p.with-orion; else b=$p.before-orion; fi
      while [ -e "$b$n" ] || [ -L "$b$n" ]; do n=$((n + 1)); done; b=$b$n
      if [ "$O_ORIGINALS" = 1 ]; then mv -- "$p" "$b" || return 0; now=absent; key+=" is back as it was, your version is ${b##*/}"
      elif [ "${F_orig[$p]}" != absent ]; then _o_mirror before "$p"; if cp -dp -- "$REPLY" "$b"; then key+=", the one from before Orion is ${b##*/}"; fi; fi
      O_KEPT+=("$key")
    else now=absent; fi
    if [ "$now" = absent ]; then
      if [ "${F_orig[$p]}" != absent ]; then _o_put_back "$p" || return 0; else rm -f -- "$p" || { warn "$p could not be removed."; return 0; }; fi
    fi
  fi
  _o_mirror before "$p"; rm -f -- "$REPLY" "${p%/*}/.${p##*/}.orion-tmp"; _o_drop_F "$p"; _o_did "undone" "$p"
}
_o_undo_many() { # path...    the ones we made and nobody changed go together, the rest one by one
  local p line; local -a ask=() gone=(); local -A sum=() dirs=()
  for p; do if [ "${F_how[$p]}" = whole ] && [ "${F_orig[$p]}" = absent ] && [ -f "$p" ] && [ ! -L "$p" ]; then ask+=("$p"); fi; done
  if [ "${#ask[@]}" -gt 9 ] && [ "$O_DRY" != 1 ]; then
    while IFS= read -r line; do if [[ $line != \\* ]]; then sum[${line#*  }]=file:${line%% *}; fi; done < <(printf '%s\0' "${ask[@]}" | xargs -0 sha256sum --)
    for p in "${ask[@]}"; do if [ -n "${sum[$p]:-}" ] && { [ "${sum[$p]}" = "${F_after[$p]}" ] || [ "${sum[$p]}" = "${F_prev[$p]}" ]; }; then gone+=("$p"); dirs[${p%/*}]=1; fi; done
    for p in "${!dirs[@]}"; do _o_dir_time "$p"; done
    if [ "${#gone[@]}" -gt 0 ]; then
      printf '%s\0' "${gone[@]}" | xargs -0 rm -f -- || warn "Some files could not be removed, see $O_LOG"
      for p in "${gone[@]}"; do if [ ! -e "$p" ]; then O_TOUCHED[${F_mod[$p]}]=1; _o_short "$p"; _o_line xF "$REPLY"; printf '%s\n' "$REPLY"; _o_del_F "$p"; fi; done >> "$O_STATE/manifest"
      note "removed ${#gone[@]} files"
    fi
  fi
  for p; do if [ -n "${F_how[$p]+x}" ]; then _o_undo_file "$p"; fi; done
}
_o_undo_dirs() { # [module...]   removes our empty folders, the deepest first; those asked for in this run stay
  local d f mods=" $* "
  while IFS= read -r d; do
    if [ -z "$d" ] || [ "${D_mod[$d]}" = state ] || [ -n "${SEEN["D$T$d"]:-}" ]; then continue; fi
    if [ $# -gt 0 ] && [[ $mods != *" ${D_mod[$d]} "* ]]; then continue; fi
    if [ -d "$d" ] && [ ! -L "$d" ]; then
      for f in "$d"/* "$d"/.[!.]* "$d"/..?*; do if [ -e "$f" ] || [ -L "$f" ]; then continue 2; fi; done
      _o_dir_time "${d%/*}"; rmdir -- "$d" 2>/dev/null || continue
    fi
    unset "D_mod[\$d]"; _o_short "$d"; _o_book xD "$REPLY"
  done < <(printf '%s\n' "${!D_mod[@]}" | LC_ALL=C sort -r)
}
_o_undo_edit() { # key    one block or one key; with the last one of a file the whole file goes back
  local p a b c more=0; IFS=$T read -r p a b c <<< "$1"
  if [ "$a" = sect ]; then return 0; fi
  if [ "$O_DRY" = 1 ]; then _o_edit_name "$1"; _o_plan "take out" "$p" "$REPLY"; return 0; fi
  if ! _o_edit_open "$p"; then if [ "$O_GONE_FILE" = 1 ]; then _o_undo_file "$p"; fi; return 0; fi
  if [ -z "${E_new[$1]+x}" ]; then return 0; fi
  for c in "${!E_new[@]}"; do if [ "${c%%"$T"*}" = "$p" ] && [ "$c" != "$1" ] && [[ $c != *"${T}sect$T"* ]]; then more=1; fi; done
  if [ "$more" = 0 ]; then _o_undo_file "$p"; return 0; fi
  _o_strip "$p" "$1" || return 0; _o_drop_E "$1"; c="$p${T}sect$T$b$T-"
  if [ -n "${E_new[$c]+x}" ]; then _o_unset_sect "$c" "$b"; _o_find_ini "$b" ''; if [ "$I_SEC" = -1 ]; then _o_drop_E "$c"; fi; fi
  _o_edit_close "$1" || :
}
_o_undo_steps() { # lines on the input: number TAB kind TAB key.  The newest goes first, so every step finds things as it left them
  local k kind; local -a files=() steps=()
  mapfile -t steps < <(LC_ALL=C sort -t "$T" -k 1,1nr -k 2)
  for k in "${steps[@]}"; do
    k=${k#*"$T"} kind=${k%%"$T"*} k=${k#*"$T"}
    if [ "$kind" = F ]; then files+=("$k"); continue; fi
    if [ "${#files[@]}" -gt 0 ]; then _o_undo_many "${files[@]}"; files=(); fi
    if [ "$kind" = V ] && [ -n "${V_new[$k]+x}" ]; then _o_undo_value "$k"; elif [ "$kind" = E ] && [ -n "${E_new[$k]+x}" ]; then _o_undo_edit "$k"; fi
  done
  if [ "${#files[@]}" -gt 0 ]; then _o_undo_many "${files[@]}"; fi
}
orion_sweep() { # [module...]    what these modules put there earlier and did not ask for in this run; without names: all modules, also those this version no longer has
  local k mods=' '; local -a all=(); O_MODULE=base
  if [ $# = 0 ]; then mapfile -t all < <(printf '%s\n' "${F_mod[@]}" "${E_mod[@]}" "${V_mod[@]}" "${D_mod[@]}" | sort -u); set -- "${all[@]}"; fi
  for k; do if [ -n "$k" ] && [ "$k" != state ] && [ -z "${O_SKIP[$k]:-}" ]; then mods+="$k "; fi; done
  _o_undo_steps < <(
    for k in "${!V_new[@]}"; do if [[ $mods == *" ${V_mod[$k]} "* ]] && [ -z "${SEEN["V$T$k"]:-}" ]; then printf '%s\tV\t%s\n' "${O_SEQ["V$T$k"]:-0}" "$k"; fi; done
    for k in "${!E_new[@]}"; do if [[ $mods == *" ${E_mod[$k]} "* ]] && [ -z "${SEEN["E$T$k"]:-}" ]; then printf '%s\tE\t%s\n' "${O_SEQ["E$T$k"]:-0}" "$k"; fi; done
    for k in "${!F_how[@]}"; do if [ "${F_how[$k]}" != edit ] && [[ $mods == *" ${F_mod[$k]} "* ]] && [ -z "${SEEN["F$T$k"]:-}" ]; then printf '%s\tF\t%s\n' "${O_SEQ["F$T$k"]:-0}" "$k"; fi; done )
  # shellcheck disable=SC2086
  if [ "$O_DRY" != 1 ] && [ "$mods" != ' ' ]; then _o_undo_dirs $mods; fi
}
restore() { # [module ...]
  local k f e v
  SEEN=() O_MODULE=base
  if [ $# -gt 0 ]; then orion_sweep "$@"; orion_close; return 0; fi
  _o_undo_steps < <(
    for k in "${!V_new[@]}"; do printf '%s\tV\t%s\n' "${O_SEQ["V$T$k"]:-0}" "$k"; done
    for k in "${!F_how[@]}"; do printf '%s\tF\t%s\n' "${O_SEQ["F$T$k"]:-0}" "$k"; done
    for k in "${!E_new[@]}"; do
      f=${O_SEQ["F$T${k%%"$T"*}"]:-0} e=${O_SEQ["E$T$k"]:-0}
      for v in "${!V_new[@]}"; do v=${O_SEQ["V$T$v"]:-0}; if [ "$f" -lt "$v" ] && [ "$v" -lt "$e" ]; then printf '%s\tE\t%s\n' "$e" "$k"; break; fi; done
    done )
  if [ "$O_DRY" = 1 ]; then return 0; fi
  _o_undo_dirs
  if [ "${#F_how[@]}" -gt 0 ] || [ "${#V_new[@]}" -gt 0 ]; then
    warn "What could not be undone is still written down. Solve the points above and start uninstall again."; orion_close; return 1
  fi
  _o_drop_state; _o_back_times
}
_o_back_times() { local d; for d in "${!T_old[@]}"; do if [ -d "$d" ]; then touch -d "${T_old[$d]}" -- "$d" 2>/dev/null || :; fi; done; }
_o_drop_state() { # removes only names we made ourselves in the state folder, then the folders above it that were ours
  local d
  if [ ! -f "$O_STATE/manifest" ] || [ -L "$O_STATE" ]; then return 0; fi
  if [ -d "$O_STATE/yours" ]; then O_KEPT+=("your versions of program files, in $O_STATE/yours"); fi
  _o_dir_time "${O_STATE%/*}"
  for d in before new shell wallpaper; do if [ -d "$O_STATE/$d" ] && [ ! -L "$O_STATE/$d" ]; then rm -rf -- "${O_STATE:?}/$d"; fi; done
  rm -f -- "$O_STATE"/*.json "$O_STATE"/.orion-* "$O_STATE/manifest.new" "$O_STATE/install.log" "$O_STATE/choices" "$O_STATE/choices.new"; rm -f -- "$O_STATE/manifest"; O_GONE=1
  while IFS= read -r d; do if [ "${D_mod[$d]:-}" = state ] || [ "$d" = "$O_STATE" ]; then rmdir -- "$d" 2>/dev/null || :; fi; done < <(printf '%s\n' "$O_STATE" "${!D_mod[@]}" | LC_ALL=C sort -ru)
}
orion_report() { # the points to know at the end, each one once
  local x
  if [ "${#O_KEPT[@]}" -gt 0 ]; then
    head1 "Kept, because you changed it"; for x in "${O_KEPT[@]}"; do say "  $x"; done
    if [ -n "$O_HINT" ] && [ "$O_ACTION" != uninstall ]; then say "  $O_HINT"; fi
  fi
  if [ "${#O_WARNED[@]}" -gt 0 ]; then head1 "Please look at these points"; for x in "${O_WARNED[@]}"; do say "  $x"; done; fi
  O_KEPT=() O_WARNED=()
}

# Questions
# They use the terminal itself, so they also work in "curl ... | bash".  Without a terminal, or with O_YES=1, the default
# is taken.  Drawn on the second screen of the terminal: nothing is left behind and a changed window size does no harm.
# Arrow keys, Space and Enter are enough, whatever keyboard language is on.
_o_asking()   { [ "$O_YES" != 1 ] && [ -n "$O_TTY" ] && [ "${TERM:-dumb}" != dumb ]; }
_o_menu_on()  { O_STTY=$(stty -g <&"$O_TTY") || O_STTY=''; stty -echo -icanon min 1 time 0 <&"$O_TTY" || :; O_MENU=1; printf '\e[?1049h\e[?25l' >&"$O_TTY"; }
_o_menu_off() { if [ "$O_MENU" = 1 ]; then O_MENU=0; printf '\e[?25h\e[?1049l' >&"$O_TTY"; if [ -n "$O_STTY" ]; then stty "$O_STTY" <&"$O_TTY" || :; fi; fi; }
_o_size() { local r c; read -r r c < <(stty size <&"$O_TTY" 2>/dev/null) || :; O_ROWS=${r:-24} O_COLS=${c:-80}; if [ "$O_ROWS" -lt 5 ]; then O_ROWS=24; fi; if [ "$O_COLS" -lt 20 ]; then O_COLS=80; fi; }
_o_key() { # -> KEY: up down left right home end space enter esc none eof, or the sign itself
  local a='' b='' rc=0; KEY=none
  IFS= read -rsn1 -t 1 -u "$O_TTY" a || rc=$?
  if [ "$rc" -gt 128 ]; then return 0; elif [ "$rc" != 0 ]; then KEY=eof; return 0; fi
  case $a in
    '') KEY=enter;; ' ') KEY=space;; $'\t') KEY=down;;
    $'\e') if ! IFS= read -rsn1 -t 0.05 -u "$O_TTY" a; then KEY=esc; return 0; fi
           if [ "$a" = '[' ] || [ "$a" = O ]; then while IFS= read -rsn1 -t 0.05 -u "$O_TTY" a; do b+=$a; if [[ $a == [A-Za-z~] ]]; then break; fi; done; fi
           case $b in A) KEY=up;; B) KEY=down;; C) KEY=right;; D) KEY=left;; H|1~) KEY=home;; F|4~) KEY=end;; esac;;
    *) KEY=$a;;
  esac
}
_o_wrap() { # text width   -> O_LINES
  local line word out; O_LINES=()
  while IFS= read -r line; do
    # shellcheck disable=SC2086
    out=''; for word in $line; do
      if [ -n "$out" ] && [ $((${#out} + 1 + ${#word})) -gt "$2" ]; then O_LINES+=("$out"); out=$word; else out+="${out:+ }$word"; fi
    done; O_LINES+=("$out")
  done <<< "$1"
}
_o_fit() { if [ "${#1}" -gt "$2" ]; then REPLY="${1:0:$(($2 > 1 ? $2 - 1 : 1))}~"; else REPLY=$1; fi; }
_o_choose() { # many|one title at item...   item: key|on or off|name|explanation     -> REPLY, the chosen keys; O_WORDS stands above them
  local kind=$1 title=$2 at=$3 i n top=0 room wide=0 out mark line rest on='[x]' off='[ ]' help short; shift 3; n=$#
  local -a key=() st=() name=() text=()
  for i; do IFS='|' read -r mark line out rest <<< "$i"; key+=("$mark"); st+=("$line"); name+=("$out"); text+=("$rest"); if [ "${#out}" -gt "$wide" ]; then wide=${#out}; fi; done
  help="Up, Down: move   Space: on or off   A: all   N: none   Enter: go on   Q: stop" short="Arrows, Space, Enter   Q: stop"
  if [ "$kind" = one ]; then on='(o)' off='( )' help="Up and Down: move   Enter: choose   Q: stop" short="Arrows, Enter   Q: stop"; fi
  _o_menu_on
  while :; do
    _o_size; room=$((O_ROWS - 6)); O_LINES=(); if [ "$room" -lt 1 ]; then room=1; fi
    if [ -n "$O_WORDS" ]; then
      _o_wrap "$O_WORDS" $((O_COLS < 82 ? O_COLS - 4 : 78)); i=$((room - 1 - (n < 3 ? n : 3))); if [ "$i" -lt 0 ]; then i=0; fi
      if [ "${#O_LINES[@]}" -gt "$i" ]; then O_LINES=("${O_LINES[@]:0:i}"); if [ "$i" -gt 0 ]; then O_LINES[i-1]="(Make the window larger to read all of it.)"; fi; fi
      room=$((room - ${#O_LINES[@]} - 1)); if [ "$room" -lt 1 ]; then room=1; fi
    fi
    if [ "$at" -lt "$top" ]; then top=$at; elif [ "$at" -ge $((top + room)) ]; then top=$((at - room + 1)); fi
    if [ $((top + room)) -gt "$n" ]; then top=$((n > room ? n - room : 0)); fi
    _o_fit "$title" $((O_COLS - 3)); out=$'\e[H\e[K'"$NL  "$'\e[1m'"$REPLY"$'\e[0m\e[K'"$NL"$'\e[K'"$NL"
    if [ "${#O_LINES[@]}" -gt 0 ]; then for line in "${O_LINES[@]}"; do out+="  $line"$'\e[K'"$NL"; done; out+=$'\e[K'"$NL"; fi
    for ((i = top; i < n && i < top + room; i++)); do
      mark=$off; if [ "$kind" = one ] && [ "$i" = "$at" ]; then mark=$on; elif [ "$kind" = many ] && [ "${st[i]}" = on ]; then mark=$on; fi
      printf -v line '%-*s' "$wide" "${name[i]}"; _o_fit "$line" $((O_COLS - 11)); line=$REPLY rest=$((O_COLS - 12 - ${#REPLY}))
      REPLY=''; if [ "$rest" -gt 12 ]; then _o_fit "${text[i]}" "$rest"; fi
      if [ "$i" = "$at" ]; then out+="  > $mark "$'\e[1m'"$line"$'\e[0m'"  $REPLY"; else out+="    $mark $line  "$'\e[2m'"$REPLY"$'\e[0m'; fi
      out+=$'\e[K'"$NL"
    done
    mark=''; if [ "$n" -gt "$room" ]; then mark="$((at + 1)) of $n   "; fi
    line=$mark$help; if [ "${#line}" -gt $((O_COLS - 3)) ]; then line=$mark$short; fi
    _o_fit "$line" $((O_COLS - 3)); out+=$'\e[K'"$NL  "$'\e[2m'"$REPLY"$'\e[0m\e[J'; printf '%s' "$out" >&"$O_TTY"
    _o_key
    case $KEY in
      up|k) at=$(((at + n - 1) % n));; down|j) at=$(((at + 1) % n));; home) at=0;; end) at=$((n - 1));;
      space) if [ "$kind" = one ]; then break; elif [ "${st[at]}" = on ]; then st[at]=off; else st[at]=on; fi;;
      a|A) for i in "${!st[@]}"; do st[i]=on; done;;
      n|N) for i in "${!st[@]}"; do st[i]=off; done;;
      [1-9]) if [ "$KEY" -le "$n" ]; then at=$((KEY - 1)); fi;;
      enter) break;;
      q|Q|esc|eof) _o_menu_off; O_SAID=1; say "Stopped. Nothing was changed."; exit 0;;
    esac
  done
  _o_menu_off; O_WORDS=''
  if [ "$kind" = one ]; then REPLY=${key[at]}; return 0; fi
  REPLY=''; for i in "${!st[@]}"; do if [ "${st[i]}" = on ]; then REPLY+="${REPLY:+ }${key[i]}"; fi; done
}
ask_many() { # title item...    item: key|on|name|explanation     -> REPLY: the keys that are on
  local title=$1 i k s x; shift
  if _o_asking; then _o_choose many "$title" 0 "$@"
  else x=''; for i; do IFS='|' read -r k s _ <<< "$i"; if [ "$s" = on ]; then x+="${x:+ }$k"; fi; done; REPLY=$x; fi
  note "$title -> $REPLY"
}
ask_one() { # title default item...   item: key|name|explanation  -> REPLY: one key
  local title=$1 def=$2 at=0 i n=0; local -a items=(); shift 2
  for i; do if [ "${i%%|*}" = "$def" ]; then at=$n; fi; items+=("${i%%|*}|off|${i#*|}"); n=$((n + 1)); done
  if _o_asking; then _o_choose one "$title" "$at" "${items[@]}"; else REPLY=$def O_WORDS=''; fi
  note "$title -> $REPLY"
}
ask_yes() { # question [yes|no]     true for yes; what follows the first line of the question stands below it
  if [[ $1 == *"$NL"* ]]; then O_WORDS=${1#*"$NL"}; fi; set -- "${1%%"$NL"*}" "${2:-yes}"
  ask_one "$1" "${2:-yes}" "yes|Yes" "no|No"; [ "$REPLY" = yes ]
}
