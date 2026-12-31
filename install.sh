#!/usr/bin/env bash
# Orion installer. See: bash install.sh --help
if [ -z "${BASH_VERSION:-}" ]; then
  if [ -r "$0" ] && command -v bash >/dev/null 2>&1; then exec bash "$0" "$@"; fi
  echo "Please start this with bash:  bash install.sh" >&2; exit 1
fi
set -euo pipefail

SOURCE=${ORION_SOURCE:-https://github.com/MultiX0/orion-deck.git}
BOARDS="5 4 3 other"
FOLDERS="assets bin config fonts lib shell system theme wallpapers/deck"
USER_PARTS="wallpapers fonts theme windows desktop topbar shell keyboard terminal prompt fetch tools lock"
ROOT_PARTS="boot login console powerbank dive"  # for the whole machine, with sudo

usage() { cat <<'X'
Orion for Raspberry Pi OS and other ARM Linux systems

  bash install.sh                    asks what to set up, then does it; also changes an earlier choice
  bash install.sh update             gets the newest version, keeps your choice
  bash install.sh back               goes back to the version before the last update
  bash install.sh check              says whether everything is in place
  bash install.sh repair             sets everything to the Orion version again, also what you changed or deleted since
  bash install.sh uninstall          puts everything back as it was before

  --yes                  no questions: your last choice, or the standard one
  --parts "a b"          exactly these parts           --without "c d"   all but these
  --add "e"              your last choice and this part
  --board 5|4|3|other    which Raspberry Pi this is; without it, it looks by itself and asks
  --pictures deck|4k     the wallpapers for the small screen, or the 254 MB set in 3840x2160
  --dry-run              only says what would be changed
  --originals            with uninstall: the old files come back even where you changed ours
  --list                 the parts with their names
X
}
stop() { printf '\n%s\n' "$*" >&2; exit 1; }
has()  { declare -F "$1" >/dev/null; }

first_steps() { # HERE is the folder with the rest of Orion; fetches it when this file came alone
  local me=${BASH_SOURCE[0]:-} dir; HERE=''
  if [ -n "$me" ] && [ -f "$me" ]; then
    dir=$(cd -- "$(dirname -- "$(readlink -f -- "$me")")" && pwd)
    if [ -f "$dir/lib/lib.sh" ] || { [ -e "$dir/.git" ] && [ -n "$(git -C "$dir" ls-tree HEAD lib/lib.sh 2>/dev/null)" ]; }; then HERE=$dir; fi
  fi
  if [ -n "$HERE" ] && [ -f "$HERE/lib/lib.sh" ]; then return 0; fi
  if [ "$(id -u)" = 0 ]; then stop "Please start this without sudo, as the person whose desktop it is."; fi
  if ! command -v git >/dev/null && command -v apt-get >/dev/null; then
    echo "Git is missing and is installed first. If a password is asked for, it is yours."
    sudo apt-get install -y git < /dev/null || { sudo apt-get update && sudo apt-get install -y git; } < /dev/null || :
  fi
  command -v git >/dev/null || stop "Git is missing. Install it with the package manager of your system and start again."
  if [ -z "$HERE" ]; then
    case ${XDG_DATA_HOME:-} in /*) dir=$XDG_DATA_HOME;; *) dir=$HOME/.local/share;; esac
    HERE=${ORION_HOME:-$dir/orion}
    if [ ! -e "$HERE/.git" ]; then
      if [ -e "$HERE" ]; then stop "$HERE is there already, but it is not Orion. Move it away, or choose another place:  export ORION_HOME=..."; fi
      echo "Getting Orion ..."; git -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=30 clone -q --filter=blob:none --sparse "$SOURCE" "$HERE" || stop "Orion could not be fetched. The lines above say why. Nothing was changed."
    fi
  fi
  if [ ! -f "$HERE/lib/lib.sh" ]; then
    echo "Getting the parts for this system, about 16 MB ..."
    if ! pgrep -u "$(id -u)" -x git >/dev/null; then find "$HERE/.git" -type f -name '*.lock' -delete; fi
    # shellcheck disable=SC2086
    git -C "$HERE" -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=30 sparse-checkout add $FOLDERS || stop "Orion could not be fetched completely, the lines above say why. Nothing was changed yet.
Start the same command again, it goes on where it stopped."
  fi
  [ -f "$HERE/lib/lib.sh" ] || stop "$HERE is not complete. Move it away and start again."
}

# A part is a file lib/modules/<name>.sh with these functions (only _about and _apply are needed):
#   <name>_about    prints one line: what it changes        <name>_fits     0, or prints why it makes no sense here and returns 1
#   <name>_apply    does it, any number of times            <name>_live     shows it in the running session, after a change and after an undo
#   <name>_check    0, or prints what is missing            <name>_remove   before the undo: only what no file and no setting can say
#   <name>_needs    prints the packages it needs            <name>_off      is there when the part is off until somebody chooses it
#   <name>_ask      a question with yes or no, in place of a line in the list; more lines explain it
#   <name>_board    the only boards that are asked, such as 5
load_parts() { # ALL: every part there is, in the right order
  local f m found=' '; ALL=''
  # shellcheck disable=SC2046
  readonly -f $(compgen -A function)
  # shellcheck disable=SC1090
  for f in "$HERE"/lib/modules/*.sh; do . "$f"; f=${f##*/}; found+="${f%.sh} "; done
  for m in $USER_PARTS $ROOT_PARTS $found; do if [[ $found == *" $m "* ]] && [[ " $ALL " != *" $m "* ]]; then ALL+="${ALL:+ }$m"; fi; done
}
makes_sense() { REPLY=''; if has "$1_fits" && ! REPLY=$("$1_fits"); then return 1; fi; }
fits() { # name -> the same, and its packages are there
  makes_sense "$1" || return 1
  if has "$1_needs" && [ "$O_DRY" != 1 ] && ! have_packages "$("$1_needs")"; then REPLY="a package it needs is missing"; return 1; fi
}
do_parts() { # what was chosen is done, what the choice no longer contains is undone, and what changed is shown
  local m need='' last code; recall parts; last=$REPLY
  orion_module choices; own_file "$O_CONFIG/orion/orion.json"
  orion_module command; programs
  for m in $last; do if [[ " $PARTS " != *" $m "* ]] && has "${m}_remove" && [ "$O_DRY" != 1 ]; then orion_module "$m"; "${m}_remove" || :; fi; done
  for m in $PARTS; do if has "${m}_needs"; then need+=" $("${m}_needs")"; fi; done; need_packages "$need" || :
  for m in $PARTS; do
    orion_module "$m"
    if ! fits "$m"; then orion_incomplete; say "  ${m^}: left out, ${REPLY:-it does not fit here}"; continue; fi
    if [ "$O_DRY" = 1 ]; then echo "${m^}"; else say "  ${m^}"; fi
    code=0; "${m}_apply" || code=$?
    if [ "$code" != 0 ]; then orion_incomplete; [ "$code" = 3 ] || warn "${m^} did not finish. The log says why: $O_LOG"; fi
  done
  orion_sweep; show
}
show() { # what changed, and what a part itself put into O_RENEW
  local m; if [ "$O_DRY" = 1 ]; then return 0; fi
  for m in $ALL; do if has "${m}_live" && { orion_changed "$m" || [[ " $O_RENEW " == *" $m "* ]]; }; then orion_module "$m"; "${m}_live" || note "${m}_live: code $?"; fi; done
}
standard() { # REPLY: the last choice, and for parts that are new since then their own default
  local m known out=''; recall parts; local last=" $REPLY "; recall known; known=" $REPLY "
  for m in $ALL; do if [[ $known == *" $m "* ]]; then if [[ $last == *" $m "* ]]; then out+="${out:+ }$m"; fi; elif ! has "${m}_off" && makes_sense "$m"; then out+="${out:+ }$m"; fi; done; REPLY=$out
}
board() { # BOARD: which Raspberry Pi this is. It is found by itself, and the person has the last word.
  local model='' found=other
  if [ -r /proc/device-tree/model ]; then model=$(tr -d '\0' < /proc/device-tree/model); fi
  case $model in
    "Raspberry Pi 5"*|"Raspberry Pi Compute Module 5"*) found=5;; "Raspberry Pi 4"*|"Raspberry Pi Compute Module 4"*) found=4;;
    "Raspberry Pi 3"*|"Raspberry Pi Zero 2"*|"Raspberry Pi Compute Module 3"*) found=3;;
  esac
  if [ -n "$BOARD" ]; then return 0; fi
  BOARD=$found; if [ -z "$model" ] || [ "$1" != ask ]; then return 0; fi
  O_WORDS="This computer says it is: $model"
  ask_one "Which Raspberry Pi is this?" "$found" "5|Raspberry Pi 5|also 500 and Compute Module 5" "4|Raspberry Pi 4|also 400 and Compute Module 4" \
    "3|Raspberry Pi 3|also Zero 2 W; short of memory, so leave out what you do not need" "other|Another computer|a different board"
  BOARD=$REPLY
  if [ "$BOARD" = 5 ] && [ "$found" != 5 ]; then warn "This computer says it is: $model. What only a Raspberry Pi 5 can do was left out."; fi
}
choose() { # PARTS, BOARD and PICTURES
  local m on; local -a items=()
  standard; local now=" $REPLY "
  if [ -n "$ADD" ]; then PARTS="$REPLY $ADD"; fi
  if [ -n "$PARTS" ]; then board quiet; else
    board ask
    for m in $ALL; do if has "${m}_ask"; then continue; fi; on=off; if [[ $now == *" $m "* ]]; then on=on; fi; items+=("$m|$on|${m^}|$("${m}_about")"); done
    ask_many "What should Orion set up?" "${items[@]}"; PARTS=$REPLY
    for m in $ALL; do
      if ! has "${m}_ask" || ! makes_sense "$m"; then continue; fi
      if has "${m}_board" && [[ " $("${m}_board") " != *" $BOARD "* ]]; then continue; fi
      on=no; if [[ $now == *" $m "* ]]; then on=yes; fi
      if ask_yes "$("${m}_ask")" "$on"; then PARTS+=" $m"; fi
    done
  fi
  for m in $PARTS $WITHOUT; do [[ " $ALL " == *" $m "* ]] || die "There is no part called $m. The parts are: $ALL"; done
  on=''; for m in $ALL; do if [[ " $PARTS " == *" $m "* ]] && [[ " $WITHOUT " != *" $m "* ]]; then on+="${on:+ }$m"; fi; done; PARTS=$on
  if [ -z "$PICTURES" ]; then recall pictures deck; ask_one "Which wallpapers?" "$REPLY" "deck|Small|800x480, here already" "4k|4K|3840x2160, 254 MB to download"; PICTURES=$REPLY; fi
}

settle() { # started from a copy somewhere else: ~/.local/share/orion points to it, and everything of ours uses this one path
  local place=$O_DATA/orion real; real=$(readlink -f -- "$HERE")
  if [ -n "$STAY" ] || [ "$real" = "$(readlink -f -- "${place%/*}")/orion" ]; then return 0; fi
  if [ -e "$place" ] && [ ! -L "$place" ]; then die "Orion is in $place already. For the newest version:  orion update      To change something:  bash $place/install.sh"; fi
  orion_module home; put_link "$real" "$place"; if [ "$O_DRY" != 1 ]; then HERE=$place; export ORION_HOME=$HERE; fi
}
main() {
  local STAY=${ORION_HOME:-} action=install m code=0 cmd; O_RENEW='' BOARD='' PARTS='' WITHOUT='' ADD='' GROUPS_TO_DO='' PICTURES=${ORION_PICTURES:-}; local -a again=()
  while [ $# -gt 0 ]; do
    case $1 in
      install|update|uninstall|back|check|list) action=$1;;
      apply) action=apply; shift; GROUPS_TO_DO=$*; export O_REPAIR=1; break;;
      repair|--repair) export O_REPAIR=1; again+=(--repair);;
      --list) action=list;;
      -y|--yes) export O_YES=1; again+=(--yes);;
      -n|--dry-run) export O_DRY=1; again+=(--dry-run);;
      --parts|--without|--add|--pictures|--board) [ $# -gt 1 ] || stop "$1 needs a value. See:  bash install.sh --help"; again+=("$1" "$2")
        case $1 in --parts) PARTS=$2;; --without) WITHOUT=$2;; --add) ADD=$2;; --board) BOARD=$2;; *) PICTURES=$2;; esac; shift;;
      --originals) export O_ORIGINALS=1;;
      -h|--help) usage; exit 0;;
      *) stop "I do not know \"$1\". See:  bash install.sh --help";;
    esac; shift
  done
  case $PICTURES in ''|deck|4k) ;; *) stop "--pictures is deck or 4k.";; esac
  if [ -n "$BOARD" ] && [[ " $BOARDS " != *" $BOARD "* ]]; then stop "--board is one of: $BOARDS"; fi
  first_steps
  # shellcheck source=lib.sh disable=SC1091
  . "$HERE/lib/lib.sh"
  # shellcheck source=repo.sh disable=SC1091
  . "$HERE/lib/repo.sh"
  # shellcheck source=packages.sh disable=SC1091
  . "$HERE/lib/packages.sh"
  # shellcheck source=bridges.sh disable=SC1091
  . "$HERE/lib/bridges.sh"
  # shellcheck source=parts.sh disable=SC1091
  . "$HERE/lib/parts.sh"
  load_parts
  export ORION_HOME=$HERE O_HINT="The Orion version of these comes back with:  bash $HERE/install.sh repair"
  orion_open "$action"
  if [ -z "$STAY" ] && [ "$(readlink -f -- "$O_DATA/orion")" = "$HERE" ]; then HERE=$O_DATA/orion; export ORION_HOME=$HERE; fi
  # shellcheck disable=SC2034
  case $action in
    list) for m in $ALL; do printf '  %-12s %s\n' "$m" "$("${m}_about")"; done; return 0;;
    check)
      recall parts; [ -n "$REPLY" ] || { say "Orion is not installed for $USER."; O_SAID=1; return 1; }
      for m in $REPLY; do if has "${m}_check" && makes_sense "$m" && ! REPLY=$("${m}_check"); then say "  ${m^}: ${REPLY:-not in order}"; code=1; fi; done
      if [ "$code" = 0 ]; then say "Everything is in place."; else say "Put it in order with:  bash $HERE/install.sh repair"; O_SAID=1; fi; return "$code";;
    uninstall) take_back; return 0;;
    apply) apply_again; return 0;;
    update|back)
      if [ "$action" = update ]; then repo_update "$HERE"; else repo_back "$HERE"; REPLY=new; fi
      case $REPLY in off) die "$HERE is not a clone, so it cannot update itself. Fetch the new version and start its install.sh.";; same) say "This is the newest version.";; esac
      if [ "$O_DRY" = 1 ]; then return 0; fi
      orion_exec bash "$HERE/install.sh" install --yes "${again[@]}";;
  esac
  # shellcheck disable=SC2086
  repo_ready "$HERE" $FOLDERS
  choose; settle; do_parts
  remember parts "$PARTS"; remember known "$ALL"; remember pictures "$PICTURES"; remember board "$BOARD"
  orion_close; orion_report
  if [ "$O_DRY" = 1 ]; then echo "Nothing was changed."; else say ""; cmd=orion; if [[ :$PATH: != *":$O_BIN:"* ]]; then cmd="${O_BIN/#"$HOME"/\~}/orion"; fi
    if [[ " $PARTS " == *" shell "* ]] && own_dock; then say "Orion is set up. The sliders in the dock open quick settings, and from there all settings. Or here:  $cmd settings"
    else say "Orion is set up. All settings:  $cmd settings"; fi
    if [ -L "$O_DATA/orion" ]; then say "The desktop uses the files in $(readlink -f -- "$O_DATA/orion"), so keep that folder."; fi
    say "Undo everything at any time:  $cmd uninstall"; fi
}
apply_again() { # "theme windows" or "all": only what is set up already
  local m last; recall parts; last=" $REPLY "; [ -n "${REPLY// /}" ] || die "Orion is not set up for $USER yet."
  if [ "$GROUPS_TO_DO" = all ]; then GROUPS_TO_DO=''; for m in $last; do if [[ " $ROOT_PARTS shell " != *" $m "* ]]; then GROUPS_TO_DO+=" $m"; fi; done; fi
  for m in $GROUPS_TO_DO; do
    [[ $last == *" $m "* ]] || continue
    orion_module "$m"; "${m}_apply" || { orion_incomplete; warn "${m^} did not finish. The log says why: $O_LOG"; }
  done
  # shellcheck disable=SC2086
  orion_sweep $GROUPS_TO_DO; show; orion_close; orion_report
}
take_back() {
  local m packages
  if [ "$O_NONE" = 1 ]; then say "Orion is not installed for $USER, there is nothing to undo."; return 0; fi
  if [ "$O_DRY" != 1 ] && ! ask_yes "Take Orion back and restore everything as it was before?"; then say "Stopped. Nothing was changed."; return 0; fi
  if [ "$O_DRY" != 1 ]; then say "Putting everything back ..."; fi
  HERE=$(readlink -f -- "$HERE"); export ORION_HOME=$HERE
  recall packages; packages=$REPLY; recall parts
  if [ "$O_DRY" != 1 ]; then for m in $REPLY; do if has "${m}_remove"; then orion_module "$m"; "${m}_remove" || :; fi; done; fi
  if [ -n "${V_new["root${T}files"]+x}" ]; then say "  The parts for the whole machine. If a password is asked for, it is yours."; undo_value root files; fi
  # shellcheck disable=SC2119
  restore || { show; orion_report; exit 1; }
  show; orion_report; if [ "$O_DRY" = 1 ]; then return 0; fi
  m=${XDG_CACHE_HOME:-$HOME/.cache}/orion; if [ -d "$m" ] && [ ! -L "$m" ]; then rm -rf -- "$m"; fi
  say "Orion is gone. Sign out and in again to see the old desktop everywhere."
  if [ -n "$packages" ]; then say "These packages were added for Orion and are still there:  $packages"; fi
  if repo_remove "$HERE" "$O_DATA/orion"; then say "The folder $HERE is gone, too."; elif [ -e "$HERE" ]; then say "The folder $HERE is still there. Delete it when you do not need it any more."; fi
}
main "$@"; exit
