#!/usr/bin/env bash
# shellcheck disable=SC2016,SC2024
# test_lib.sh: proves the promises of lib.sh.  Needs no test program.  bash test_lib.sh [name part]
#   install twice = no second change; uninstall = the same home folder as before, byte for byte, with modes and times;
#   whatever a person changed in between is still there; a killed run can be repeated or undone.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); W=$(mktemp -d "${TMPDIR:-/tmp}/orion-test.XXXXXX"); trap 'chmod -R u+w "$W" 2>/dev/null; rm -rf -- "$W"' EXIT
good=0 bad=0 only=${1:-}
mkdir -m 700 "$W/run"; export XDG_RUNTIME_DIR=$W/run; unset DBUS_SESSION_BUS_ADDRESS DISPLAY WAYLAND_DISPLAY         # never the desktop that is running here
BASH_BIN=${BASH_BIN:-bash} DEMO=${DEMO:-$here/lib_demo.sh}

ok()   { good=$((good + 1)); echo "ok    $*"; }
fail() { bad=$((bad + 1)); echo "FAIL  $*"; }
check() { local what=$1; shift; if "$@"; then ok "$what"; else fail "$what"; fi; }
snap() { # folder [notimes]    type, mode, owner, time, name, link text, checksum
  local f='%y %m %U:%G %T@ %P -> %l\n'; [ "${2:-}" = notimes ] && f='%y %m %U:%G - %P -> %l\n'
  ( cd "$1" && { find . -mindepth 1 -printf "$f" | sort -k5; find . -type f -print0 | sort -z | xargs -0r sha256sum; } )
}
same() { # label before after
  if diff "$2" "$3" > "$W/diff"; then ok "$1"; else fail "$1"; head -20 "$W/diff"; fi
}
demo() { env -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_STATE_HOME HOME="$H" PKG="$PKG" "$BASH_BIN" "$DEMO" "$@" < /dev/null; }
part() { [ -z "$only" ] || [[ $1 == *"$only"* ]] || return 1; echo; echo "== $1"; }

pack() { # version    a package like the real one
  local p=$W/pkg$1 i; mkdir -p "$p"/{theme/gtk-3.0,theme/gtk-4.0,fonts,app/lib}; PKG=$p
  for i in $(seq 40); do echo "asset $i" > "$p/theme/gtk-3.0/asset $i.svg"; done
  echo "window { v$1 }" > "$p/theme/gtk-3.0/gtk.css"; ln -sfn ../gtk-3.0/gtk.css "$p/theme/gtk-4.0/gtk.css"; echo "[Desktop Entry]" > "$p/theme/index.theme"
  echo "font" > "$p/fonts/Inter.ttf"; echo "OFL" > "$p/fonts/OFL.txt"
  printf '#!/bin/sh\necho v%s\n' "$1" > "$p/app/orion"; chmod 755 "$p/app/orion"; echo "x=$1" > "$p/app/lib/a.py"
  echo "window.active.border.color: #$1" > "$p/themerc"; printf '[ -r ~/.config/orion/bashrc ] && . ~/.config/orion/bashrc\nexport ORION=%s\n' "$1" > "$p/bashrc-block"
  echo "{ \"logo\": \"orion\", \"v\": $1 }" > "$p/fastfetch.jsonc"; printf '[Desktop Entry]\nHidden=true\n' > "$p/squeekboard.desktop"
  printf 'fontname=DM Mono 11\nbgcolor=rgb(9,11,18)\nfgcolor=rgb(232,233,237)\nhidescrollbar=true\n' > "$p/terminal.keys"
  printf '[*]\nwallpaper=/usr/share/old.jpg\nshow=1\n' > "$p/items-template"; printf '<openbox_config>\n</openbox_config>\n' > "$p/rc-template"
  if [ "$1" = 2 ]; then rm "$p/theme/gtk-3.0/asset 7.svg" "$p/app/lib/a.py"; echo "new" > "$p/app/lib/b.py"; echo "asset 8 changed" > "$p/theme/gtk-3.0/asset 8.svg"
    printf 'fontname=DM Mono 12\nbgcolor=rgb(9,11,18)\n' > "$p/terminal.keys"; fi
}
home() { # name   a home folder that has been lived in
  H=$W/$1; mkdir -p "$H"/{.config/lxterminal,.config/labwc,.config/libfm,Bilder,.local/share/fonts,Documents}; chmod 700 "$H"
  cp /etc/skel/.bashrc "$H/.bashrc" 2>/dev/null || echo 'PS1="$ "' > "$H/.bashrc"
  printf 'alias ll="ls -l"\nexport EDITOR=nano' >> "$H/.bashrc"                              # no line end after the last line
  printf 'autoload -U compinit\n' > "$H/.zshrc"; chmod 600 "$H/.zshrc"
  printf '[general]\nfontname=Monospace 10\n# a remark\nbgcolor = rgb(0,0,0)\nhidescrollbar=true\n\n[other]\nfgcolor=1\n' > "$H/.config/lxterminal/lxterminal.conf"; chmod 640 "$H/.config/lxterminal/lxterminal.conf"
  printf '[config]\r\nsingle_click=0\r\n' > "$H/.config/libfm/libfm.conf"
  printf 'theme.old: 1\n' > "$H/.config/labwc/themerc-override"; chmod 604 "$H/.config/labwc/themerc-override"
  printf '<menu>\n</menu>\n' > "$H/.config/labwc/menu.xml"
  printf 'XDG_DESKTOP_DIR="$HOME/Desktop"\nXDG_PICTURES_DIR="$HOME/Bilder"\n' > "$H/.config/user-dirs.dirs"
  echo "diary" > "$H/Documents/note with space.txt"; ln -s Documents/none "$H/dangling"; echo own > "$H/.local/share/fonts/own.ttf"
  find "$H" -mindepth 1 -exec touch -h -d '2026-01-02 03:04:05.123456789' {} +; touch -d '2026-02-03 04:05:06.987654321' "$H/.bashrc" "$H/.config"
}

pack 1; P1=$PKG; pack 2; P2=$PKG; PKG=$P1

if part "plain: install, install, uninstall"; then
  home plain; snap "$H" > "$W/0"
  O_DRY=1 demo install > "$W/dry"; snap "$H" > "$W/1"; same "--dry-run changes nothing, not even times or the state folder" "$W/0" "$W/1"
  check "--dry-run names the files" grep -q 'edit .*~/.bashrc' "$W/dry"
  demo install || fail "install ended with $?"
  check "the block is in .bashrc" grep -q '^export ORION=1' "$H/.bashrc"
  check "the program is runnable" test -x "$H/.local/bin/orion"
  check "translated picture folder used" test -d "$H/Bilder/Orion"
  grep -v -e ' ./.local/state/orion' "$H/.local/state/orion/manifest" | sort > "$W/m1"
  snap "$H" | grep -v 'local/state' > "$W/1"; sleep 0.05
  demo install; snap "$H" | grep -v 'local/state' > "$W/2"; same "second install changes nothing" "$W/1" "$W/2"
  sort "$H/.local/state/orion/manifest" > "$W/m2"; same "and the manifest says the same" "$W/m1" "$W/m2"
  O_DRY=1 demo install > "$W/dry"; check "--dry-run after that has nothing to say" test ! -s "$W/dry"
  O_DRY=1 demo uninstall > "$W/dry"; snap "$H" | grep -v 'local/state' > "$W/2"; same "uninstall --dry-run changes nothing" "$W/1" "$W/2"
  demo uninstall || fail "uninstall ended with $?"; snap "$H" > "$W/1"; same "uninstall: byte for byte the old home, with modes and times" "$W/0" "$W/1"
  check "uninstall again is harmless" demo uninstall
fi

if part "empty home folder"; then
  H=$W/empty; mkdir -m 700 "$H"; touch -d '2026-01-02 03:04:05' "$H"; snap "$H" > "$W/0"; stat -c %y "$H" >> "$W/0"
  demo install; demo uninstall; snap "$H" > "$W/1"; stat -c %y "$H" >> "$W/1"; same "nothing is left, not even folders" "$W/0" "$W/1"
fi

edits() { # what a person does after the installation, or without it
  printf '\nalias mine="echo mine"\n' >> "$1/.bashrc"; sed -i 's/ll="ls -l"/ll="ls -la"/' "$1/.bashrc"
  printf 'newkey=mine\n' >> "$1/.config/lxterminal/lxterminal.conf"; sed -i 's/^# a remark/# another remark/' "$1/.config/lxterminal/lxterminal.conf"
  printf '[extra]\r\na=1\r\n' >> "$1/.config/libfm/libfm.conf"
  sed -i '1a <item label="mine"/>' "$1/.config/labwc/menu.xml"; echo "hello" > "$1/Documents/new.txt"; mkdir -p "$1/.config/labwc"; echo "own" > "$1/.config/labwc/rc.xml"; rm -f "$1/.zshrc"
}
if part "a person edits files, then uninstall"; then
  home edit; cp -a "$H" "$W/edit-pristine"; demo install; edits "$H"; edits "$W/edit-pristine"
  demo uninstall; snap "$H" notimes > "$W/1"; snap "$W/edit-pristine" notimes > "$W/0"; same "old home plus exactly their edits" "$W/0" "$W/1"
fi
if part "a person edits files, then update, then uninstall"; then
  home edit2; cp -a "$H" "$W/edit2-pristine"; demo install; edits "$H"; edits "$W/edit2-pristine"
  rm -f "$H/.zshrc"; PKG=$P2 demo install; check "update came through" grep -q '^export ORION=2' "$H/.bashrc"
  check "their alias is still there" grep -q 'alias mine=' "$H/.bashrc"; check "block stands once" test "$(grep -c '>>> orion shell' "$H/.bashrc")" = 1
  PKG=$P2 demo uninstall; snap "$H" notimes > "$W/1"; snap "$W/edit2-pristine" notimes > "$W/0"; same "old home plus exactly their edits" "$W/0" "$W/1"
fi
if part "a person changes what we wrote"; then
  home own; demo install
  sed -i 's/^fontname=.*/fontname=Hack 9/' "$H/.config/lxterminal/lxterminal.conf"          # a key we had set
  echo "window.mine: 1" >> "$H/.config/labwc/themerc-override"                               # one of our whole files, had an original
  echo "// mine" >> "$H/.config/fastfetch/config.jsonc"                                      # one of our whole files, had none
  sed -i '/^export ORION/a export MINE=1' "$H/.bashrc"                                       # a line inside our block
  echo "changed" > "$H/.local/share/orion/app/lib/a.py"                                      # a program file
  rm "$H/.local/share/themes/Orion/index.theme"                                              # deletes one of ours
  cp "$H/.config/labwc/themerc-override" "$W/t1"
  PKG=$P2 demo install > "$W/out" 2>&1; sed 's/^/      /' "$W/out" | cut -c1-150
  check "update keeps their settings file" cmp -s "$W/t1" "$H/.config/labwc/themerc-override"
  check "and puts the new version aside" grep -q '#2' "$H/.local/state/orion/new/home/.config/labwc/themerc-override"
  check "their line inside the block survives" grep -q '^export MINE=1' "$H/.bashrc"; check "the font they chose stays" grep -q '^fontname=Hack 9' "$H/.config/lxterminal/lxterminal.conf"
  check "deleted file of ours is back" test -f "$H/.local/share/themes/Orion/index.theme"
  PKG=$P2 demo install > "$W/out" 2>&1; check "a further run does not nag" test ! -s "$W/out"
  PKG=$P2 demo uninstall > "$W/out" 2>&1; sed 's/^/      /' "$W/out" | cut -c1-150
  check "uninstall leaves the font they chose" grep -q '^fontname=Hack 9' "$H/.config/lxterminal/lxterminal.conf"
  check "but takes our colour back" grep -q '^bgcolor = rgb(0,0,0)' "$H/.config/lxterminal/lxterminal.conf"
  check "their settings file stays" cmp -s "$W/t1" "$H/.config/labwc/themerc-override"
  check "the original lies beside it" grep -q 'theme.old' "$H/.config/labwc/themerc-override.before-orion"
  check "their line stays, ours are gone" test "$(grep -c -e 'export MINE=1' -e ORION -e orion "$H/.bashrc")" = 1
  check "nothing else of ours is left" test ! -e "$H/.local/share/themes/Orion" -a ! -e "$H/.local/bin"
fi
if part "what a person deleted stays away, until they ask for a repair"; then
  home resp; snap "$H" notimes > "$W/0"; demo install; c=$H/.config
  rm "$c/autostart/squeekboard.desktop"; sed -i '/>>> orion shell/,/<<< orion shell/d' "$H/.bashrc"; sed -i '/^fgcolor=rgb/d; s/^bgcolor.*/bgcolor=red/' "$c/lxterminal/lxterminal.conf"; echo 'theme.old: 1' > "$c/labwc/themerc-override"; rm "$c/labwc/autostart"
  snap "$H" notimes | grep -v local/state > "$W/1"; demo install > "$W/out" 2>&1; sed 's/^/      /' "$W/out" | cut -c1-150; snap "$H" notimes | grep -v local/state > "$W/2"; same "a second run leaves all of it as they made it" "$W/1" "$W/2"
  check "and tells what it left, once" test "$(grep -c -e squeekboard -e 'block "shell"' -e fgcolor -e 'bgcolor stays red' -e labwc/autostart "$W/out")" = 5; demo install > "$W/out" 2>&1; check "the third run is silent" test ! -s "$W/out"
  O_REPAIR=1 demo install > "$W/out" 2>&1; check "a repair brings everything back" test -f "$c/autostart/squeekboard.desktop" -a -f "$c/labwc/autostart" -a "$(cat "$H/.bashrc" "$c/lxterminal/lxterminal.conf" "$c/labwc/themerc-override" | grep -c -e '^export ORION=1' -e '^fgcolor=rgb' -e '^bgcolor=rgb(9' -e 'window.active')" = 4
  demo uninstall > "$W/out" 2>&1; snap "$H" notimes > "$W/1"; diff "$W/0" "$W/1" | sed 's/^/      /'; check "uninstall: their colour, the rest as before" grep -q '^bgcolor=red' "$c/lxterminal/lxterminal.conf"
fi

program() { # what Orion's own programs write while they run
  local c=$H/.config s=$H/.local/state/orion; mkdir -p "$s/shell" "$s/wallpaper"; echo '{}' > "$s/apps.json"; echo '{}' > "$s/wallpaper.json"; echo x > "$s/.orion-a1b2"; echo x > "$s/choices.new"; echo log > "$s/shell/shell.log"; ln -sf "$H/.bashrc" "$s/wallpaper/0a.png"
  echo "{ \"dock\": \"$1\" }" > "$c/orion/orion.json"; echo "ours $1" > "$c/owned.conf"; mkdir -p "$c/pcmanfm"
  printf '[*]\nwallpaper=/home/%s.png\nshow=1\nmode=crop\n' "$1" > "$c/pcmanfm/items.conf"; printf '[group]\nkey=%s\n' "$1" > "$c/new.ini"
  sed -i 's/^offset=.*/offset=-200/' "$c/wf-panel-pi/wf-panel-pi.ini"
  sed -i "s#^<openbox_config>#&<theme>$1</theme>#" "$c/labwc/rc.xml"
}
if part "what Orion's own programs change later"; then
  home prog; c=$H/.config; mkdir -p "$c/wf-panel-pi"; printf '[panel]\nposition=top\noffset=3\n' > "$c/wf-panel-pi/wf-panel-pi.ini"; echo "before" > "$c/owned.conf"; chmod 600 "$c/owned.conf"; snap "$H" > "$W/0"
  O_DRY=1 MORE=program demo install program > /dev/null; snap "$H" > "$W/1"; same "--dry-run changes nothing" "$W/0" "$W/1"
  MORE=program demo install program; check "to name them changes nothing in them" test "$(cat "$c/owned.conf" "$c/wf-panel-pi/wf-panel-pi.ini" | tr '\n' ' ')$(ls -d "$c/orion/orion.json" "$c/pcmanfm/items.conf" "$c/new.ini" 2>/dev/null)" = "before [panel] position=top offset=3 "
  MORE=program demo uninstall; snap "$H" > "$W/1"; same "install and uninstall alone: the old home, with times" "$W/0" "$W/1"
  MORE=program demo install; program a; MORE=program demo install > "$W/out" 2>&1; check "a second run says nothing about them" test ! -s "$W/out"; program b; sed -i 's/position=top/position=left/' "$c/wf-panel-pi/wf-panel-pi.ini"
  MORE=program PKG=$P2 demo install; check "an update leaves the choice alone" grep -q '"b"' "$c/orion/orion.json"; check "in every file" test "$(cat "$c/owned.conf" "$c/pcmanfm/items.conf" "$c/wf-panel-pi/wf-panel-pi.ini" | grep -c -e '^ours b' -e 'home/b.png' -e 'offset=-200' -e 'position=left')" = 4
  sed -i 's#<theme>.*</theme>##' "$c/labwc/rc.xml"                                          # that tool has taken its own part back
  MORE=program demo uninstall > "$W/out" 2>&1; check "uninstall keeps what the person changed in the same file" test "$(tr '\n' ' ' < "$c/wf-panel-pi/wf-panel-pi.ini")" = "[panel] position=left offset=3 "
  sed -i 's/position=left/position=top/' "$c/wf-panel-pi/wf-panel-pi.ini"; snap "$H" notimes > "$W/1"; sed -E 's/^(. [0-9]+ [^ ]+) [^ ]+ /\1 - /' "$W/0" > "$W/2"; same "and brings back everything else, without a word" "$W/2" "$W/1"; check "nothing to report" test ! -s "$W/out"
fi

if part "a settings file in XML that other programs write, too"; then
  home xml; r=$H/.config/labwc/rc.xml; t='<?xml version="1.0"?>\n<openbox_config xmlns="http://openbox.org/3.4/rc">\n'; b='<theme><name>Orion</name></theme>\n<keyboard><keybind key="F10"><action name="Execute" command="orion menu"/></keybind></keyboard>'
  printf '%b' "$t</openbox_config>\n" > "$P1/rc-template"; printf '%b' "$b\n" > "$P1/rc-block"; snap "$H" notimes > "$W/0"
  name() { sed -n 's/.*<name>\(.*\)<\/name>.*/\1/p' "$r" | tr '\n' ' '; }
  MORE=xml demo install; check "made from the template, with our block" test "$(grep -c -e '</openbox_config>' -e 'key="F10"' "$r")$(name)" = "2Orion "
  sed -i 's#<name>Orion</name>#<name>PiXtrix</name><font place="ActiveWindow"/>#; s#^</openbox_config>#<mouse/></openbox_config>#' "$r"          # the Control Centre: our name, and something behind our block
  MORE=xml demo install > "$W/out" 2>&1; check "a change inside our block stands below it and wins" test "$(name)" = "Orion PiXtrix "
  O_REPAIR=1 MORE=xml demo install > "$W/out" 2>&1; check "a repair makes the block ours again" test "$(grep -A 1 '>>> orion rc' "$r" | grep -c '<theme><name>Orion</name></theme>')" = 1
  sed -i '/^  <theme>$/,/^  <\/theme>$/d; s#<mouse/>##' "$r"; MORE=xml demo uninstall > "$W/out" 2>&1; snap "$H" notimes > "$W/1"; same "uninstall: the file is gone again" "$W/0" "$W/1"
  long='<theme>\n  <name>Orion</name>\n  <font place="A">\n    <name>Sans</name>\n  </font>\n</theme>\n<keyboard>\n  <keybind key="F10"><action name="Execute" command="orion menu"/></keybind>\n</keyboard>\n'
  left() { tr -d '\n' < "$r" | sed 's/>  *</></g; s#^.*/rc">##; s#</openbox_config>$##'; }                          # what stands in the file without the outer element
  whole() { python3 -c 'import sys, xml.dom.minidom as m; m.parse(sys.argv[1])' "$r"; }
  try() { # what is changed (sed), what must be left after the uninstall
    printf '%b' "$long" > "$P1/rc-block"; rm -f "$r"; MORE=xml demo install; sed -i "$1" "$r"; if [ -n "${3:-}" ]; then O_REPAIR=1 MORE=xml demo install > "$W/out" 2>&1; fi
    MORE=xml demo uninstall > "$W/out" 2>&1; if [ -z "$2" ]; then check "$1${3:+, repaired}: nothing is left" test ! -e "$r"; else check "$1: it stays, in its place" test "$(left)" = "$2"; check "and the file is whole" whole; fi
  }
  try 's#<name>Orion<#<name>PiXonyx<#' '<theme><name>PiXonyx</name></theme>'; try 's#<name>Orion<#<name>PiXonyx<#' '' repair
  try 's#<name>Sans<#<name>Hack<#' '<theme><font place="A"><name>Hack</name></font></theme>'
  try 's#key="F10"#key="F9"#' '<keyboard><keybind key="F9"><action name="Execute" command="orion menu"/></keybind></keyboard>'
  try 's#^</theme>#<icon a="1>0"/></theme><mouse><x/></mouse>#' '<theme><icon a="1>0"/></theme><mouse><x/></mouse>'; try 's#^</keyboard>#<!-- mine --></keyboard>#' '<!-- mine -->'
  try 's#<keyboard>#<keyboard >#' ''; try '/<font/d; /Sans/d; /<.font/d' ''
  printf '%b' "$long" > "$P1/rc-block"; rm -f "$r"; MORE=xml demo install; sed -i '/<<< orion/d; s#key="F10"#key="F9"#; s#><action#>\n<action#; s#/></keybind#/>\n</keybind#' "$r"; cp "$r" "$W/r"
  MORE=xml demo uninstall > "$W/out" 2>&1; check "cannot be told apart: left alone, and said so" cmp -s "$r" "$W/r"; check "with what to do" grep -q 'cannot be told' "$W/out"
  sed -i '/orion rc/,/^<.keyboard>/d' "$r"; MORE=xml demo uninstall > "$W/out" 2>&1; check "taken out by hand, uninstall goes on to the end" test ! -e "$H/.local/state/orion"; rm -f "$r"
  if command -v xmlstarlet > /dev/null; then
    for i in none own; do
      rm -f "$r"; if [ "$i" = own ]; then printf '%b' "$t  <touch mapToOutput=\"DSI-1\"/>\n</openbox_config>\n" > "$r"; fi; snap "$H" notimes > "$W/0"
      MORE=xml demo install; xmlstarlet ed -L -s '/*' -t elem -n mouse "$r"; check "xmlstarlet has written the block anew" grep -q '^ *<action name' "$r"
      MORE=xml demo install; check "it is still found" test "$(grep -c '>>> orion rc' "$r")$(grep -c 'key="F10"' "$r")" = 11
      xmlstarlet ed -L -d "/*/*[local-name()='mouse']" "$r"; MORE=xml demo uninstall > "$W/out" 2>&1; snap "$H" notimes > "$W/1"; same "uninstall ($i): as before" "$W/0" "$W/1"
    done
  fi
  printf '%b' "$t</openbox_config>\n" > "$r"; MORE=xml demo install; sed -i '/<<< orion rc/d; s/^<keyboard>/   &/' "$r"; MORE=xml demo uninstall > "$W/out" 2>&1; check "one mark is gone: ours goes all the same" test "$(cat "$r")" = "$(printf '%b' "$t</openbox_config>")"
  printf '<openbox_config>\n</openbox_config>\n' > "$P1/rc-template"
fi

if part "text that comes through a pipe"; then
  home pipe; r=$H/.config/labwc/rc.xml; snap "$H" > "$W/0"; printf '<b/>\n' > "$P1/rc-block"; MORE="xml pipe" demo install; snap "$H" > "$W/1"
  check "both blocks and all keys are there" test "$(grep -c '>>> orion' "$r")$(grep -c '=[12]$' "$H/.config/pipe.ini")" = 26; check "and all are written down" test "$(grep -c -e 'block.rc.' -e 'block.pipe.' -e 'pipe.ini.ini.group' "$H/.local/state/orion/manifest")" = 8
  MORE="xml pipe" demo install; snap "$H" > "$W/2"; for i in 1 2; do grep -v 'state/orion' "$W/$i" > "$W/$i.x"; done; same "the second install changes nothing" "$W/1.x" "$W/2.x"
  COPY=1 MORE="xml pipe" demo install > "$W/out" 2>&1; check "inside ( ) and \$( ) it says no, three times" test "$(grep -c '^refused' "$W/out")$(grep -c 'cannot run inside' "$W/out")" = 33; check "and writes nothing" test ! -e "$H/.config/in-a-copy"
  MORE="xml pipe" demo uninstall > /dev/null; snap "$H" > "$W/2"; same "uninstall: as before" "$W/0" "$W/2"
fi

if part "which parts changed"; then
  home chg; check "the first run: all of them" test "$(SHOW=1 demo install | tr '\n' ' ')" = "changed look changed shell changed terminal changed keyboard changed dock "; check "the second run: none" test -z "$(SHOW=1 demo install)"
  check "one part switched off: only that one" test "$(SHOW=1 demo install look shell terminal dock)" = "changed keyboard"; echo "window { v3 }" > "$P2/theme/gtk-3.0/gtk.css"; SHOW=1 PKG=$P2 demo install look shell terminal dock > /dev/null
  echo "window { v4 }" > "$P2/theme/gtk-3.0/gtk.css"; check "one new theme file: only the look" test "$(SHOW=1 PKG=$P2 demo install look shell terminal dock)" = "changed look"
  check "uninstall: all that were there" test "$(SHOW=1 PKG=$P2 demo uninstall | tr '\n' ' ')" = "changed look changed shell changed terminal changed dock "; echo "window { v2 }" > "$P2/theme/gtk-3.0/gtk.css"
fi

if part "uninstall with the originals"; then
  home orig; cp -a "$H" "$W/orig0"; demo install; echo "window.mine: 1" >> "$H/.config/labwc/themerc-override"
  O_ORIGINALS=1 demo uninstall > /dev/null; check "original is back" grep -q '^theme.old' "$H/.config/labwc/themerc-override"; check "theirs is beside it" grep -q 'window.mine' "$H/.config/labwc/themerc-override.with-orion"
fi

if part "a settings file that a program would make at its first start"; then
  home seed; rm "$H/.config/lxterminal/lxterminal.conf"; printf '# made by the program\n[general]\nfontname=Monospace 10\nscrollback=1000\n\n[shortcut]\na=1\n' > "$W/seed.conf"; snap "$H" > "$W/0"
  SEED=$W/seed.conf demo install; check "starts from the template" grep -q '^scrollback=1000' "$H/.config/lxterminal/lxterminal.conf"; check "with our values" grep -q '^fontname=DM Mono' "$H/.config/lxterminal/lxterminal.conf"
  cp -a "$H" "$W/seed2"; demo uninstall; snap "$H" > "$W/1"; same "uninstall: no file, as before" "$W/0" "$W/1"
  H=$W/seed2; sed -i 's/^scrollback=.*/scrollback=5000/' "$H/.config/lxterminal/lxterminal.conf"; demo uninstall; check "changed in between: their value stays, ours go back" test "$(grep -c -e '^scrollback=5000' -e '^fontname=Monospace 10' "$H/.config/lxterminal/lxterminal.conf")" = 2
fi

if part "update from version 1 to 2"; then
  home up; snap "$H" > "$W/0"; PKG=$P1 demo install; O_DRY=1 PKG=$P2 demo install > "$W/dry"; check "--dry-run of the update: what goes and nothing else" test "$(grep remove "$W/dry" | sort | tr -s ' ' | tr '\n' ';')" = ' remove ~/.local/share/orion/app/lib/a.py; remove ~/.local/share/themes/Orion/gtk-3.0/asset 7.svg;'
  PKG=$P2 demo install
  check "file that is gone in 2 is gone here" test ! -e "$H/.local/share/orion/app/lib/a.py" -a ! -e "$H/.local/share/themes/Orion/gtk-3.0/asset 7.svg"
  check "new and changed files are here" grep -q changed "$H/.local/share/themes/Orion/gtk-3.0/asset 8.svg"
  check "a key that 2 no longer sets has its old value" test "$(grep -c fgcolor "$H/.config/lxterminal/lxterminal.conf")" = 1
  H2=$H; home up2; PKG=$P2 demo install; snap "$H2" notimes | grep -v local/state | sed 's|/up/|/up2/|' > "$W/1"; snap "$H" notimes | grep -v local/state > "$W/2"; same "updated and freshly installed homes are equal" "$W/2" "$W/1"
  H=$H2; PKG=$P2 demo uninstall; snap "$H" > "$W/1"; same "uninstall after the update: the old home" "$W/0" "$W/1"
fi
if part "modules on and off"; then
  home mods; snap "$H" > "$W/0"; demo install; demo install look keyboard
  check "dock is gone" test ! -e "$H/.local/share/orion" -a ! -e "$H/.config/labwc/autostart"; check "look is still there" test -f "$H/.local/share/themes/Orion/index.theme"
  cp -a "$W/plain" "$W/x" 2>/dev/null; check ".bashrc is the original again" cmp -s "$H/.bashrc" <(cat /etc/skel/.bashrc; printf 'alias ll="ls -l"\nexport EDITOR=nano')
  demo install; demo uninstall look; check "only look is undone" test ! -e "$H/.local/share/themes" -a -e "$H/.local/share/orion/app/orion"
  demo uninstall; snap "$H" > "$W/1"; same "uninstall: the old home" "$W/0" "$W/1"
fi

if part "a version that no longer has one of the parts"; then
  home less; cp "$H/.config/lxterminal/lxterminal.conf" "$W/lx"; snap "$H" > "$W/0"; demo install; GONE=1 PKG=$P2 demo install; check "what that part had set is undone" cmp -s "$W/lx" "$H/.config/lxterminal/lxterminal.conf"
  GONE=1 demo uninstall; snap "$H" > "$W/1"; same "uninstall: the old home" "$W/0" "$W/1"
fi

if part "links, protected files, strange files"; then
  home links; mkdir -p "$H/dotfiles/foot"; mv "$H/.bashrc" "$H/dotfiles/bashrc"; ln -s dotfiles/bashrc "$H/.bashrc"
  mv "$H/.config/lxterminal/lxterminal.conf" "$H/dotfiles/lx.conf"; ln -s "$H/dotfiles/lx.conf" "$H/.config/lxterminal/lxterminal.conf"
  mv "$H/.config/labwc/themerc-override" "$H/dotfiles/themerc"; ln -s ../../dotfiles/themerc "$H/.config/labwc/themerc-override"
  mv "$H/.config/libfm" "$H/dotfiles/libfm"; ln -s ../dotfiles/libfm "$H/.config/libfm"
  rm "$H/.zshrc"; ln -s /nowhere/zshrc "$H/.zshrc"; printf 'a\0b' > "$H/.config/labwc/menu.xml"; mkdir -p "$H/.config/fastfetch/config.jsonc"
  : > "$H/.config/labwc/autostart"; chmod 755 "$H/.config/labwc/autostart"; echo "ro" > "$H/.config/top.conf"; chmod 444 "$H/.config/top.conf"
  snap "$H" > "$W/0"; demo install > "$W/out" 2>&1; echo "      code $?"; grep -v '^$' "$W/out" | sort -u | sed 's/^/      /' | cut -c1-170
  check "the link .bashrc is still a link, its file has the block" test -L "$H/.bashrc" -a "$(grep -c 'orion shell' "$H/dotfiles/bashrc")" = 2
  check "the linked settings file has the keys" grep -q 'DM Mono' "$H/dotfiles/lx.conf"
  check "their theme file behind the link is untouched" grep -q '^theme.old' "$H/dotfiles/themerc"
  demo install > /dev/null 2>&1; demo uninstall > /dev/null 2>&1; snap "$H" > "$W/1"; same "uninstall: links and files as before" "$W/0" "$W/1"
fi
if part "folders that belong to root by mistake"; then
  home locked; chmod 555 "$H/.config/labwc"; snap "$H" > "$W/0"
  demo install > "$W/out" 2>&1; rc=$?; check "goes on and says how to repair it" grep -q 'sudo chown -R' "$W/out"; check "ends without an error" test $rc = 0
  demo uninstall > /dev/null 2>&1; snap "$H" > "$W/1"; same "uninstall: the old home" "$W/0" "$W/1"; chmod 755 "$H/.config/labwc"
fi

if part "odd home folders"; then
  for name in "with space" "شاشة" "a]b[c" 'q"uote'\''s' 'do$llar`x`' "star*?" "back\\slash" "-dash" "~tilde" "per%cent%0A"; do
    home "odd/$name"; snap "$H" > "$W/0"; demo install > "$W/out" 2>&1 || fail "install in [$name]: $(tail -3 "$W/out")"; demo install >> "$W/out" 2>&1; edits "$H"; PKG=$P2 demo install >> "$W/out" 2>&1; demo uninstall >> "$W/out" 2>&1
    cp -a "$H" "$W/odd-after"; home "odd2/$name"; edits "$H"; snap "$H" notimes > "$W/0"; snap "$W/odd-after" notimes > "$W/1"; same "[$name]" "$W/0" "$W/1"; rm -rf "$W/odd-after"
  done
  home slash; snap "$H" > "$W/0"; H=$H/ demo install; H=${H%/}; demo uninstall; snap "$H" > "$W/1"; same "HOME with a slash at the end" "$W/0" "$W/1"
  H="$W/no such" demo install > "$W/out" 2>&1; check "HOME that does not exist: $(tail -1 "$W/out")" test $? = 0; H="relative" demo install > "$W/out" 2>&1; check "relative HOME: $(tail -1 "$W/out" | cut -c1-70)" grep -q 'not a home folder' "$W/out"
  H=/usr demo install > "$W/out" 2>&1; check "HOME of somebody else: $(tail -1 "$W/out" | cut -c1-70)" grep -q 'does not belong' "$W/out"
fi

if part "marks and manifest that were damaged"; then
  home marks; demo install; sed -i '/<<< orion shell/d' "$H/.bashrc"; echo "after=1" >> "$H/.bashrc"
  demo install > "$W/out" 2>&1; check "broken mark: says so, touches nothing" grep -q 'one of the two Orion marks is missing' "$W/out"
  demo uninstall > /dev/null 2>&1; check "uninstall takes only our lines" test "$(grep -c -e orion -e ORION "$H/.bashrc")" = 0 -a "$(tail -1 "$H/.bashrc")" = after=1; check "their last lines are complete" grep -q '^export EDITOR=nano' "$H/.bashrc"
  home torn; snap "$H" > "$W/0"; demo install; printf 'F\t~/.bashrc\twho' >> "$H/.local/state/orion/manifest"; demo install; demo uninstall; snap "$H" > "$W/1"; same "a cut-off last line in the manifest does no harm" "$W/0" "$W/1"
  home newer; demo install; sed -i 's/^M\t1/M\t2/' "$H/.local/state/orion/manifest"; demo install > "$W/out" 2>&1; check "a manifest from a newer version stops the run" grep -q 'newer installer' "$W/out"
fi

if part "killed at any moment"; then
  n=0; for i in $(seq "${KILLS:-40}"); do
    home "kill$i"; snap "$H" notimes > "$W/0"; [ $((i % 2)) = 0 ] && demo install > /dev/null 2>&1; PKG=$P2 demo install > /dev/null 2>&1 & p=$!
    sleep "0.$(printf %03d $((RANDOM % 900)))"; pkill -KILL -P $p 2>/dev/null; kill -KILL $p 2>/dev/null; wait $p 2>/dev/null
    if [ $((i % 3)) = 0 ]; then cp -a "$H" "$W/k"; H=$W/k; else PKG=$P2 demo install > "$W/out" 2>&1 || { fail "kill $i: the repeated run ended with an error"; cat "$W/out"; }; fi
    demo uninstall > "$W/out" 2>&1; snap "$H" notimes > "$W/1"
    if diff "$W/0" "$W/1" > "$W/diff"; then n=$((n + 1)); else fail "kill $i"; head -8 "$W/diff"; cat "$W/out"; fi; rm -rf "${W:?}/k" "$W/kill$i"
  done; check "$n of ${KILLS:-40} killed installs: repeated or undone, the old home came back" test "$n" = "${KILLS:-40}"
  n=0; for i in $(seq 15); do home "ukill$i"; snap "$H" notimes > "$W/0"; demo install > /dev/null 2>&1; demo uninstall > /dev/null 2>&1 & p=$!
    sleep "0.$(printf %03d $((RANDOM % 700)))"; pkill -KILL -P $p 2>/dev/null; kill -KILL $p 2>/dev/null; wait $p 2>/dev/null; demo uninstall > "$W/out" 2>&1
    snap "$H" notimes | grep -v -e ' \.local/state -> $' > "$W/1"; if diff "$W/0" "$W/1" > "$W/diff"; then n=$((n + 1)); else fail "killed uninstall $i"; head -8 "$W/diff"; cat "$W/out"; fi; rm -rf "$W/ukill$i"; done
  check "$n of 15 killed uninstalls could be finished" test "$n" = 15
  home last; snap "$H" notimes > "$W/0"; mkdir -p "$H/.local/state/orion"; demo uninstall > "$W/out" 2>&1; snap "$H" notimes > "$W/1"; same "killed in its last moment: the empty folders go at the next start" "$W/0" "$W/1"
fi

if part "the record is lost, or a file came from another machine"; then
  home lost; cp -a "$H" "$W/lost0"; demo install; rm -rf "$H/.local/state/orion"; demo install; demo uninstall > "$W/out" 2>&1
  check "our program files are gone all the same" test ! -e "$H/.local/share/themes/Orion" -a -z "$(find "$H/.local" ! -type d ! -name own.ttf)"
  check ".bashrc and .zshrc have no trace of us" test "$(cat "$H/.bashrc" "$H/.zshrc" | grep -c -i orion)" = 0; check "and their lines are all there" cmp -s "$H/.zshrc" "$W/lost0/.zshrc"
  H2=$H; home first; demo install; cp "$H/.bashrc" "$W/synced"; home second; cp "$W/synced" "$H/.bashrc"; PKG=$P2 demo install; check "a .bashrc from another machine: one block, the new one" test "$(grep -c '>>> orion' "$H/.bashrc")$(grep -c 'ORION=2' "$H/.bashrc")" = 11
  PKG=$P2 demo uninstall; check "and uninstall takes it out" test "$(grep -c -i orion "$H/.bashrc")" = 0; H=$H2
  home zero; demo install; : > "$H/.config/fastfetch/config.jsonc"; : > "$H/.local/share/orion/app/orion"; demo install > "$W/out" 2>&1; check "files that a power cut left empty are written again" test -s "$H/.config/fastfetch/config.jsonc" -a -s "$H/.local/share/orion/app/orion" -a ! -s "$W/out"
fi

if part "disk full"; then
  if [ -d "${SMALL:=/dev/shm}" ] && [ "$(df -Pk "$SMALL" | awk 'NR==2{print $4}')" -lt 700000 ]; then
    H=$SMALL/orion-test-home; rm -rf "$H"; home tmp; cp -a "$H" "$SMALL/orion-test-home"; H=$SMALL/orion-test-home; snap "$H" > "$W/0"
    for left in 0 20 60 120 200 400; do
      rm -f "$SMALL/fill"; head -c $(($(df -Pk "$SMALL" | awk 'NR==2{print $4}') * 1024 - left * 1024)) /dev/zero > "$SMALL/fill" 2>/dev/null
      demo install > "$W/out" 2>&1; rc=$?; echo "      $left KB left: code $rc, $(grep -v '^$' "$W/out" | head -1 | cut -c1-120)"
      if snap "$H" | grep -e orion-tmp -e orion-new; then fail "temporary file left behind"; fi
    done; rm -f "$SMALL/fill"
    check "with room again the same command finishes" demo install; demo uninstall; snap "$H" notimes > "$W/1"; sed -E 's/^(. [0-9]+ [^ ]+) [0-9.]+ /\1 - /' "$W/0" > "$W/0n"; same "and uninstall gives the old home" "$W/0n" "$W/1"; rm -rf "$SMALL/orion-test-home"
  else echo "      left out: $SMALL is too large to fill"; fi
fi

if part "settings (gsettings)" && command -v gsettings > /dev/null; then
  s=org.gnome.desktop.interface; dump() { HOME=$H dconf dump / 2>/dev/null; }
  home gs; export GSET=1
  HOME=$H dbus-run-session -- gsettings set $s icon-theme Mine 2>/dev/null; dump > "$W/0"
  demo install; demo install; check "theme is set, also without a session bus" test "$(dump | grep -c -e "gtk-theme='Orion'" -e "icon-theme='Orion'" -e 'cursor-size=32')" = 3
  demo uninstall; dump > "$W/1"; same "uninstall: set ones as before, unset ones unset" "$W/0" "$W/1"
  demo install; HOME=$H dbus-run-session -- gsettings set $s gtk-theme Other 2>/dev/null; demo uninstall > "$W/out" 2>&1; sed 's/^/      /' "$W/out"
  demo install; HOME=$H dbus-run-session -- gsettings set $s gtk-theme Third 2>/dev/null; HOME=$H dbus-run-session -- gsettings reset $s cursor-size 2>/dev/null; demo install > "$W/out" 2>&1
  check "a second run leaves the theme and the size they chose" test "$(dump | grep -c -e "gtk-theme='Third'")$(dump | grep -c cursor-size)$(grep -c -e 'stays .Third' -e 'stays at its default' "$W/out")" = 102
  O_REPAIR=1 demo install > /dev/null 2>&1; check "a repair sets them again" test "$(dump | grep -c -e "gtk-theme='Orion'" -e cursor-size=32)" = 2; demo uninstall > /dev/null 2>&1; check "uninstall: their choice from before the repair" test "$(dump | grep -c -e "gtk-theme='Third'" -e "icon-theme='Mine'")$(dump | grep -c cursor-size)" = 20
  HOME=$H dbus-run-session -- gsettings set $s gtk-theme Other 2>/dev/null
  check "a theme chosen later stays" test "$(dump | grep -c "gtk-theme='Other'")" = 1; check "the rest goes back" test "$(dump | grep -c -e "icon-theme='Mine'" -e cursor-size)" = 1
  unset GSET
fi

if part "one at a time, not as root, many files"; then
  home lock; ( exec 8< "$H"; flock 8; sleep 9 ) & sleep 0.3
  demo install > "$W/out" 2>&1; check "second window: $(tail -1 "$W/out" | cut -c1-80)" grep -q 'another window' "$W/out"; wait
  MORE=run demo install > "$W/out" 2>&1; check "a program we started goes on, and does not keep the door shut" demo install; demo uninstall > /dev/null
  if sudo -n true 2>/dev/null; then sudo env HOME="$H" PKG="$PKG" "$BASH_BIN" "$DEMO" install > "$W/out" 2>&1; check "with sudo: $(tail -1 "$W/out" | cut -c1-60)" grep -q 'without sudo' "$W/out"; fi
  mkdir -p "$W/pkg1b"; cp -a "$P1/." "$W/pkg1b"; for i in $(seq 2000); do echo "icon $i" > "$W/pkg1b/theme/gtk-3.0/icon$i.svg"; done
  snap "$H" > "$W/0"; t=$(date +%s%N); PKG=$W/pkg1b demo install; t1=$(date +%s%N); PKG=$W/pkg1b demo install; t2=$(date +%s%N); demo uninstall; t3=$(date +%s%N)
  echo "      2000 more files: first install $(((t1 - t) / 1000000)) ms, second $(((t2 - t1) / 1000000)) ms, uninstall $(((t3 - t2) / 1000000)) ms"
  snap "$H" > "$W/1"; same "and all are gone again" "$W/0" "$W/1"
fi

echo; echo "$good good, $bad bad  ($("$BASH_BIN" --version | head -1))"; [ "$bad" = 0 ]
