# shellcheck shell=bash
# Orion Dive, the program that controls other computers from this one: https://github.com/MultiX0/orion-dive
# A release is named here together with its checksum, so "orion update" also brings the next one.
DIVE_VERSION=0.1.0
DIVE_SUM=5ca1ce4f4206a4276c472b4828a6f9d5d338449dc1b8524dda6168d2ec7b95c0
DIVE_FROM=${ORION_DIVE_SOURCE:-https://github.com/MultiX0/orion-dive/releases/download/v0.1.0-alpha}
dive_about() { echo "Orion Dive: controls your other computers by voice (asks for password)"; }
dive_ask()   { cat <<'X2'
Install Orion Dive on this deck?
With Orion Dive you control your other computers from here: by voice, by typing or with a finger. You see their screen live and can take over at any moment.

It is a separate program, free, and still an alpha. The other computer needs it too, and you need your own keys for Claude and for the voice. The download is 22 MB.

Later it comes with one command:  orion dive
X2
}
dive_off()   { :; }
dive_needs() { echo "apt:curl apt:ca-certificates"; }
dive_fits()  {
  if ! command -v dpkg >/dev/null || [ "$(dpkg --print-architecture)" != arm64 ]; then echo "the finished package is for 64 bit ARM with Raspberry Pi OS, Debian or Ubuntu"; return 1; fi
  if ! dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libc6 2>/dev/null)" ge 2.39; then echo "it needs Raspberry Pi OS or Debian 13, or Ubuntu 24.04, or newer"; return 1; fi
}
_dive_here() { [ "$(dpkg-query -W -f='${db:Status-Status}' orion-dive 2>/dev/null)" = installed ]; }
dive_apply() {
  local name=orion-dive_${DIVE_VERSION}_arm64.deb dir=${XDG_CACHE_HOME:-$HOME/.cache}/orion/dive before=no
  if _dive_here; then before=yes; if dpkg --compare-versions "$(dpkg-query -W -f='${Version}' orion-dive)" ge "$DIVE_VERSION"; then return 0; fi; fi
  if [ "$O_DRY" = 1 ]; then printf '  %-9s %s  %s\n' install "Orion Dive $DIVE_VERSION" "$O_D(22 MB, needs sudo)$O_0"; return 0; fi
  mkdir -p -- "$dir"
  if ! run "Getting Orion Dive $DIVE_VERSION" curl -fL --retry 3 --connect-timeout 20 --speed-limit 1000 --speed-time 30 -o "$dir/$name" "$DIVE_FROM/$name"; then
    rm -f -- "$dir/$name"; warn "Orion Dive could not be fetched. Try again later with:  orion dive"; return 3
  fi
  if ! sha256sum -c --status <<< "$DIVE_SUM  $dir/$name"; then
    rm -f -- "$dir/$name"; warn "The file of Orion Dive is not the one it should be, so it was not installed."; return 3
  fi
  say "  Orion Dive is installed for the whole machine. If a password is asked for, it is yours."
  if ! as_root true; then warn "Without the password Orion Dive cannot be installed. Later:  orion dive"; return 3; fi
  if ! run "Installing Orion Dive" _dive_add "$dir/$name" 2>/dev/null; then
    run "Reading the list of packages" as_root apt-get update -o DPkg::Lock::Timeout=180 || :
    run "Installing Orion Dive" _dive_add "$dir/$name" || { warn "Orion Dive could not be installed. The log says why: $O_LOG"; return 3; }
  fi
  rm -f -- "$dir/$name"; if [ "$before" = no ]; then remember dive ours; fi; O_RENEW+=" dive"
}
_dive_add()   { as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y -o DPkg::Lock::Timeout=180 "$1"; }
dive_check()  { _dive_here || { echo "it is not installed any more"; return 1; }; }
dive_live()   { say "  Orion Dive is in the menu now. It also opens with:  orion dive"; }
dive_remove() { # only what came with this installer
  recall dive; if [ "$REPLY" != ours ] || ! _dive_here; then return 0; fi
  say "  Orion Dive is removed. If a password is asked for, it is yours."
  if as_root true && run "Removing Orion Dive" as_root env DEBIAN_FRONTEND=noninteractive apt-get remove -y -o DPkg::Lock::Timeout=180 orion-dive; then remember dive ''; else warn "Orion Dive is still installed. Remove it with:  sudo apt remove orion-dive"; fi
}
