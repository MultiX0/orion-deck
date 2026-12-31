# shellcheck shell=bash disable=SC2034
# (SC2034: SEEN and O_PART belong to lib.sh)
# repo.sh: the copy of the repository on this machine.  Source it after lib.sh.
#   repo_ready  <folder> <part>...           a sparse clone gets the parts that are still missing
#   repo_update <folder>                     newest version; REPLY: same | new | off (not a clone)
#   repo_back   <folder>                     the version before the last update
#   repo_remove <folder> <place>             at the very end: the clone goes too, if it lies at <place> and holds nothing of the person's own
# Git waits for ever on a line that went silent, so every transfer ends after 30 s with less than 1 kB/s.
_o_git()     { _o_free git -C "$1" -c http.lowSpeedLimit=1000 -c "http.lowSpeedTime=${O_STALL:-30}" -c advice.detachedHead=false "${@:2}"; }
_o_is_repo() { command -v git >/dev/null && [ -e "$1/.git" ] && [ "$(git -C "$1" rev-parse --show-prefix 2>/dev/null; printf x)" = "${NL}x" ]; }
_o_repo_unlock() { # a power cut leaves lock files and half a download behind; both are removed when no git is running
  local g; if pgrep -u "$EUID" -x git >/dev/null; then return 0; fi
  g=$(git -C "$1" rev-parse --absolute-git-dir) || return 0
  find "$g" -type f \( -name '*.lock' -o -path '*/objects/pack/tmp_*' \) -delete 2>/dev/null || :
}
_o_repo_why() { # the last lines of git -> one sentence for a person
  local t; t=$(tail -n 12 "$O_TMP/git" 2>/dev/null)
  case $t in
    *"No space left"*|*"disk full"*|*"unable to write"*) REPLY="The disk is full.";;
    *"could not read Username"*|*"Authentication failed"*|*"Invalid username or token"*|*"terminal prompts disabled"*|*"returned error: 403"*)
      REPLY="GitHub asked for a sign-in. The address of the repository may be wrong or have changed.";;
    *"Repository not found"*|*"returned error: 404"*) REPLY="GitHub says there is no such repository, or this account may not see it.";;
    *"Could not resolve host"*|*"Failed to connect"*|*"Network is unreachable"*|*"Connection refused"*) REPLY="There is no connection to GitHub.";;
    *"too slow"*|*"timed out"*|*"early EOF"*|*"unexpected disconnect"*|*"RPC failed"*) REPLY="The connection broke off.";;
    *"dubious ownership"*) REPLY="The folder belongs to another user, repair it with: sudo chown -R $USER: \"$1\".";;
    *) REPLY="Git said: $(printf '%s' "$t" | tail -n 1)";;
  esac
}
_o_repo_do() { # folder git-arguments...   quiet, no questions, the reason in REPLY when it fails
  if GIT_TERMINAL_PROMPT=0 LC_ALL=C _o_git "$@" > "$O_TMP/git" 2>&1; then return 0; fi
  sed 's/^/git: /' "$O_TMP/git" >> "$O_LOG"; _o_repo_why "$1"; return 1
}

repo_ready() {
  local d=$1 p have; local -a miss=(); shift
  if ! _o_is_repo "$d" || [ "$(git -C "$d" config --bool core.sparseCheckout)" != true ]; then return 0; fi
  have=$NL$(git -C "$d" sparse-checkout list)$NL
  for p; do if [[ $have != *"$NL$p$NL"* ]]; then miss+=("$p"); fi; done
  if ! git -C "$d" rev-parse -q --verify refs/orion/base >/dev/null; then git -C "$d" update-ref refs/orion/base HEAD; fi
  git -C "$d" config merge.stat false  # or a plain "git pull" loads all changed pictures to count their bytes
  [ "${#miss[@]}" -gt 0 ] || return 0
  _o_repo_unlock "$d"; _o_repo_do "$d" sparse-checkout add "${miss[@]}" || die "Some parts of Orion could not be fetched. $REPLY Start the same command again later."
}

repo_update() {
  local d=$1 old new ref branch
  if ! _o_is_repo "$d"; then REPLY=off; return 0; fi
  _o_repo_unlock "$d"
  if ref=$(git -C "$d" rev-parse -q --verify refs/orion/updating); then
    _o_repo_do "$d" reset -q --hard "$ref" || die "The interrupted update could not be finished. $REPLY"; git -C "$d" update-ref refs/orion/base "$ref"; git -C "$d" update-ref -d refs/orion/updating
  fi
  old=$(git -C "$d" rev-parse HEAD) || die "The folder $d is not in order. Move it away and install again."
  branch=$(git -C "$d" symbolic-ref -q --short refs/remotes/origin/HEAD) || branch=origin/main
  _o_repo_do "$d" fetch -q --no-tags origin "+refs/heads/${branch#origin/}:refs/remotes/$branch" || die "No update: $REPLY"
  new=$(git -C "$d" rev-parse "refs/remotes/$branch")
  if [ "$O_DRY" = 1 ]; then if [ "$old" = "$new" ]; then REPLY=same; else say "There is a newer version."; REPLY=new; fi; return 0; fi
  if [ "$old" = "$new" ] && _o_repo_clean "$d" "$new"; then REPLY=same; return 0; fi
  _o_repo_mine "$d" "$new"
  git -C "$d" update-ref refs/orion/previous "$old"
  git -C "$d" update-ref refs/orion/updating "$new"
  _o_repo_do "$d" reset -q --hard "$new" || die "The new version could not be fetched completely. $REPLY The next start goes on from here."
  git -C "$d" update-ref refs/orion/base "$new"; git -C "$d" update-ref -d refs/orion/updating; note "repository ${old:0:9} -> ${new:0:9}"; REPLY=new
}
_o_repo_clean() { # folder version    nothing changed by hand, and no loose file where the version has one; REPLY: such loose files
  mapfile -d '' -t O_LOOSE < <(LC_ALL=C comm -z -12 <(git -C "$1" ls-files -z --others --exclude-standard | LC_ALL=C sort -z) <(git -C "$1" ls-tree -rz --name-only "$2" | LC_ALL=C sort -z))
  [ "${#O_LOOSE[@]}" = 0 ] && [ -z "$(git -C "$1" status --porcelain --untracked-files=no)" ]
}
_o_repo_mine() { # what a person changed in the clone itself is kept on a branch of its own; the new version starts clean
  local d=$1 name base; local -a O_LOOSE=(); base=$(git -C "$d" rev-parse -q --verify refs/orion/base) || base=$2; name=mine-$(date +%Y-%m-%d); while git -C "$d" rev-parse -q --verify "refs/heads/$name" >/dev/null; do name+=b; done
  if ! _o_repo_clean "$d" "$2"; then
    { _o_repo_do "$d" add --sparse -u && { [ "${#O_LOOSE[@]}" = 0 ] || _o_repo_do "$d" add --sparse -- "${O_LOOSE[@]}"; } &&
      _o_repo_do "$d" -c user.name=me -c user.email=me@localhost -c commit.gpgsign=false commit -q --no-verify -m "My changes"; } || die "Your changes in $d could not be kept. $REPLY"
  elif [ -z "$(git -C "$d" rev-list -n 1 HEAD --not "$2" "$base")" ]; then return 0; fi
  git -C "$d" branch -q "$name"; warn "You changed files in $d. They are kept there on the branch $name, the version in use does not contain them."
}
repo_back() {
  local d=$1 to now; to=$(git -C "$d" rev-parse -q --verify refs/orion/previous) || { warn "There is no earlier version to go back to."; return 1; }
  now=$(git -C "$d" rev-parse HEAD); _o_repo_unlock "$d"
  if ! _o_repo_clean "$d" "$to"; then _o_repo_mine "$d" "$now"; fi
  _o_repo_do "$d" reset -q --hard "$to" || die "The earlier version could not be brought back. $REPLY"
  git -C "$d" update-ref refs/orion/base "$to"; git -C "$d" update-ref refs/orion/previous "$now"
}

repo_remove() { # by name: what git put there and what our own .gitignore calls generated; anything else, and the folder stays as it is
  local d=$1 t; if [ "$d" != "$2" ] || [ -L "$d" ] || ! _o_is_repo "$d" || [ ! -f "$d/install.sh" ]; then return 1; fi
  if [ -n "$(git -C "$d" status --porcelain --untracked-files=no)" ] || [ -n "$(git -C "$d" ls-files --others --exclude-per-directory=.gitignore)" ] || [ -n "$(git -C "$d" stash list)" ]; then return 1; fi
  t=$(git -C "$d" rev-parse -q --verify refs/orion/base) || t=HEAD
  if [ -n "$(git -C "$d" rev-list -n 1 HEAD --branches --not "$t" --remotes)" ]; then return 1; fi
  t=$(stat -L -c %y -- "${d%/*}")
  { git -C "$d" ls-files -z; git -C "$d" ls-files -z --others --ignored --exclude-per-directory=.gitignore; } | (cd -- "$d" && xargs -0 -r rm -f --) || return 1
  rm -rf -- "${d:?}/.git"; find "$d" -xdev -depth -type d -empty -delete; if [ -e "$d" ]; then return 1; fi
  touch -d "$t" -- "${d%/*}" 2>/dev/null || :
}
