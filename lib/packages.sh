# shellcheck shell=bash
# packages.sh: programs Orion needs from the system's own store.  Source it after lib.sh.
#   need_packages "apt:gir1.2-gtklayershell-0.1 dnf:gtk-layer-shell pacman:gtk-layer-shell apk:gtk-layer-shell" ...
# One password, only what is missing, nothing "recommended" on top; what was added is remembered as "packages" for the uninstall text.
_o_pm() { local p; for p in apt-get:apt dnf:dnf pacman:pacman apk:apk zypper:zypper; do if command -v "${p%%:*}" >/dev/null; then REPLY=${p#*:}; return 0; fi; done; REPLY=''; return 1; }
_o_has() { # manager package
  case $1 in
    apt) [ "$(dpkg-query -W -f='${db:Status-Status}' "$2" 2>/dev/null)" = installed ];;
    dnf|zypper) rpm -q --whatprovides "$2" >/dev/null 2>&1;;
    pacman) [ -z "$(pacman -T "$2" 2>/dev/null)" ];;
    apk) apk info -e "$2" >/dev/null 2>&1;;
  esac
}
_o_add() { # manager package...
  local pm=$1; shift
  case $pm in
    apt) as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends -o DPkg::Lock::Timeout=180 -o Dpkg::Options::=--force-confold "$@";;
    dnf) as_root dnf install -y --setopt=install_weak_deps=False "$@";;
    pacman) as_root pacman -S --needed --noconfirm "$@";;
    apk) as_root apk add "$@";;
    zypper) as_root zypper --non-interactive install --no-recommends "$@";;
  esac
}
_o_missing() { # manager names...   -> O_MISS
  local pm=$1 s; local -a all; O_MISS=(); shift
  read -ra all <<< "$*"; for s in "${all[@]}"; do if [ "${s%%:*}" = "$pm" ] && ! _o_has "$pm" "${s#*:}"; then O_MISS+=("${s#*:}"); fi; done
}
have_packages() { local -a O_MISS; _o_pm || return 0; _o_missing "$REPLY" "$@"; [ "${#O_MISS[@]}" = 0 ]; }
need_packages() { # 0: everything is there now
  local pm p; local -a miss O_MISS
  [ -n "${*//[[:space:]]/}" ] || return 0
  _o_pm || { warn "This system's package manager is not known here. Orion needs what Debian calls:$(printf ' %s' "$@" | grep -o 'apt:[^ ]*' | sed 's/^apt:/ /' | tr -d '\n')"; return 1; }; pm=$REPLY
  _o_missing "$pm" "$@"; miss=("${O_MISS[@]}"); [ "${#miss[@]}" -gt 0 ] || return 0
  if [ "$O_DRY" = 1 ]; then printf '  %-9s %s  %s\n' install "${miss[*]}" "$O_D(needs sudo)$O_0"; return 0; fi
  say "  These packages are missing: ${miss[*]}. If a password is asked for, it is yours."
  if ! as_root true; then warn "Without the password these packages cannot be added: ${miss[*]}"; return 1; fi  # asked here, on the screen; "sudo -v" would ask even where no password is needed
  if ! run "Packages: ${miss[*]}" _o_add "$pm" "${miss[@]}" 2>/dev/null; then
    if [ "$pm" = apt ]; then run "Reading the list of packages" as_root apt-get update -o DPkg::Lock::Timeout=180 || :; fi
    if ! run "Packages: ${miss[*]}" _o_add "$pm" "${miss[@]}" && [ "${#miss[@]}" -gt 1 ]; then for p in "${miss[@]}"; do run "Package: $p" _o_add "$pm" "$p" 2>/dev/null || :; done; fi
  fi
  recall packages; local new=$REPLY bad=''
  for p in "${miss[@]}"; do if _o_has "$pm" "$p"; then new+="${new:+ }$p"; else bad+="${bad:+ }$p"; fi; done; remember packages "$new"
  [ -z "$bad" ] || { warn "These packages could not be added: $bad. Is there a connection?"; return 1; }
}
