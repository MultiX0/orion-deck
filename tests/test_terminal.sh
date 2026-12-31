#!/usr/bin/env bash
# test_terminal.sh [name]: the parts terminal, prompt, fetch and tools, in a home folder of their own.  Nothing of yours is touched.
# The terminal programs, gsettings and xfconf-query are small stand-ins here; bash, git and, when they are installed, zsh and fish are real.
set -uo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd); W=$(mktemp -d "${TMPDIR:-/tmp}/orion-test.XXXXXX"); trap 'chmod -R u+w "$W" 2>/dev/null; rm -rf -- "$W"' EXIT
good=0 bad=0 only=${1:-}
ok()    { good=$((good + 1)); echo "ok    $*"; }
fail()  { bad=$((bad + 1)); echo "FAIL  $*"; }
check() { local what=$1; shift; if "$@"; then ok "$what"; else fail "$what"; fi; }
has()   { grep -qF -- "$2" "$1"; }
hasnt() { ! grep -qF -- "$2" "$1"; }
snap()  { # folder [notimes]    type, mode, owner, time, name, link text, checksum
  local f='%y %m %U:%G %T@ %P -> %l\n'; if [ "${2:-}" = notimes ]; then f='%y %m %U:%G - %P -> %l\n'; fi
  ( cd "$1" && { find . -mindepth 1 -printf "$f" | sort -k5; find . -type f -print0 | sort -z | xargs -0r sha256sum; } )
}
same()  { if diff "$2" "$3" > "$W/diff"; then ok "$1"; else fail "$1"; head -20 "$W/diff"; fi; }
clean_env() { env -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_STATE_HOME -u TMUX -u STY -u SSH_CONNECTION -u VIRTUAL_ENV -u VTE_VERSION -u COLORFGBG -u ZDOTDIR -u LS_COLORS -u BAT_THEME -u MANROFFOPT \
  -u NEWT_COLORS_FILE -u PROMPT_COMMAND -u PS0 -u DISPLAY -u DBUS_SESSION_BUS_ADDRESS -u ORION_HOME -u ORION_STAR HOME="$H" LANG=C.UTF-8 LC_ALL=C.UTF-8 TERM=xterm-256color COLORTERM=truecolor "$@"; }

# The stand-ins
mkdir -p "$W/bin" "$W/desktop" "$W/run"                                                       # "desktop": those that keep their settings in a service, which takes longer
for p in lxterminal wezterm xterm konsole qterminal btop mc vim nvim; do printf '#!/bin/sh\necho "%s 9.9"\n' "$p" > "$W/bin/$p"; done
for p in mate-terminal gnome-terminal ptyxis; do printf '#!/bin/sh\necho "%s 9.9"\n' "$p" > "$W/desktop/$p"; done
printf '#!/bin/sh\necho "foot version: ${FOOT:-1.21.0} +pgo"\n' > "$W/bin/foot"; printf '#!/bin/sh\necho "kitty 0.41.1"\n' > "$W/bin/kitty"
printf '#!/bin/sh\necho "alacritty ${ALACRITTY:-0.15.1}"\n' > "$W/bin/alacritty"; printf '#!/bin/sh\necho "xfce4-terminal ${XFCE:-1.1.4} (Xfce 4.20)"\n' > "$W/desktop/xfce4-terminal"
printf '#!/bin/sh\necho " GNU nano, version 8.4"\n' > "$W/bin/nano"; printf '#!/bin/sh\n[ "$1" != list-sessions ]\n' > "$W/bin/tmux"
cat > "$W/bin/gsettings" <<'X'
#!/bin/bash
# every key exists; its value is a file, named by the place of the schema and the key
place() { case $1 in *:/*) echo "$STORE/gs${1#*:}";; *) echo "$STORE/gs/${1//.//}/";; esac; }
case $1 in
  writable) echo true;; list-schemas) printf '%s\n' "org.gnome.Ptyxis /org/gnome/Ptyxis/" "org.gnome.Console /org/gnome/Console/";;
  get) case "$2 $3" in 'org.gnome.Terminal.ProfilesList default'|'com.gexperts.Tilix.ProfilesList default'|'org.gnome.Ptyxis default-profile-uuid') echo "'b1dcc9dd'"; exit;; 'org.mate.terminal.global default-profile') echo "'default'"; exit;; esac
    f=$(place "$2")$3; [ -f "$f" ] && cat "$f" || echo "'stock'";;
  set) mkdir -p "$(place "$2")"; case $4 in true|false|\[*|\'*|[0-9]*) echo "$4";; *) echo "'$4'";; esac > "$(place "$2")$3";;
  reset) rm -f "$(place "$2")$3";;
esac
X
cat > "$W/bin/dconf" <<'X'
#!/bin/sh
[ "$1" = read ] && cat "$STORE/gs$2" 2>/dev/null
X
cat > "$W/bin/xfconf-query" <<'X'
#!/bin/bash
while [ $# -gt 0 ]; do case $1 in -c) c=$2; shift;; -p) p=$2; shift;; -t) shift;; -s) s=$2; shift;; -r) r=1;; esac; shift; done
f=$STORE/xf/$c$p; if [ -n "${r:-}" ]; then rm -f "$f"; elif [ -n "${s+x}" ]; then mkdir -p "${f%/*}"; echo "$s" > "$f"; else cat "$f" 2>/dev/null; fi
X
chmod +x "$W"/bin/* "$W"/desktop/*
export STORE=$W/store XDG_RUNTIME_DIR=$W/run; plain=$W/bin:$PATH full=$W/desktop:$W/bin:$PATH; PATH=$plain

installer() { # action [parts]     the smallest installer: like install.sh, without its questions
  local action=$1; shift
  ( cd "$H" && clean_env ORION_HOME="$here" bash -c '
    set -euo pipefail; . "$ORION_HOME/lib/lib.sh"; . "$ORION_HOME/lib/parts.sh"
    action=$1; shift; parts=${*:-terminal prompt fetch tools}
    readonly -f $(compgen -A function)                                                      # no part may take a name of the library
    for m in terminal prompt fetch tools; do . "$ORION_HOME/lib/modules/$m.sh"; done
    orion_open "$action"
    if [ "$action" = uninstall ]; then restore
    else
      for m in $parts; do orion_module "$m"; if ! why=$("${m}_fits" 2>&1); then case $why in *"not found"*) ;; *) echo "$m: left out, $why"; continue;; esac; fi; code=0; "${m}_apply" || code=$?; [ "$code" = 0 ] || echo "$m: code $code"; done
      orion_sweep
    fi
    for m in terminal prompt fetch tools; do if orion_changed "$m"; then echo "changed: $m"; if [ "$O_DRY" != 1 ] && declare -F "${m}_live" > /dev/null; then "${m}_live"; fi; fi; done
    if [ "$action" != uninstall ]; then remember parts "$parts"; orion_close; fi
    orion_report' installer "$action" "$@" < /dev/null )
}
choose() { ( cd "$here/shell" && HOME=$H PYTHONDONTWRITEBYTECODE=1 clean_env python3 -m orion_shell.config "$@" ) > /dev/null; }

# tty ROWS COLUMNS PARENT command...  < lines     runs a shell in a terminal of its own, types the lines one after the other and waits
# for the prompt after each.  PARENT is the name the terminal program seems to have.  Leaves $W/raw and, without colours, $W/text.
cat > "$W/tty.py" <<'X'
import fcntl, os, pty, re, select, struct, sys, termios, time
rows, columns, name, raw, text = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4], sys.argv[5]
open("/proc/self/comm", "w").write(name)
go, gone = os.pipe()
pid, fd = pty.fork()
if pid == 0:
    os.close(gone); os.read(go, 1)                      # the size of the window first
    os.execvp(sys.argv[6], sys.argv[6:])
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0)); os.write(gone, b"x")
out, prompt = b"", re.compile(os.environ.get("PROMPT", r"(›|>|#)(\x1b\[[0-9;]*m|\x1b\(B)+ ").encode())
def wait(start, limit):
    global out
    end = time.time() + limit
    while time.time() < end and not prompt.search(out, start):
        if select.select([fd], [], [], .05)[0]:
            try: data = os.read(fd, 65536)
            except OSError: return False
            if not data: return False
            out += data
            if b"\x1b[c" in data: os.write(fd, b"\x1b[?62;22c")       # fish asks the terminal who it is
    while select.select([fd], [], [], .03)[0]:
        try: out += os.read(fd, 65536)
        except OSError: return False
    return True
begin = time.time(); alive = wait(0, 10); print("%d ms to the first prompt" % ((time.time() - begin) * 1000 - 30))
for line in sys.stdin.read().split("\n"):
    if not line or not alive: continue
    start = len(out); os.write(fd, line.encode() + b"\n"); alive = wait(start + len(line), 8)
try: os.write(fd, b"\x04")
except OSError: pass
open(raw, "wb").write(out)
plain = re.sub(rb"\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b\[[0-9;?<>=]*[A-Za-z]|\x1b[()][A-Z0-9]|\x1b[=>]|[\x01\x02]", b"", out).replace(b"\r\n", b"\n")
open(text, "wb").write(re.sub(rb"[^\n]*\r", b"", plain))
X
tty() { ( cd "${FOLDER:-$H}" && clean_env "${E[@]}" python3 "$W/tty.py" "$1" "$2" "$3" "$W/raw" "$W/text" "${@:4}" ) > "$W/time" 2>&1; }
E=()
rc()  { printf '%s\n' "$@" > "$W/rc"; }                                                     # a ~/.bashrc for tty: bash --rcfile
ours=". '$here/config/bash/prompt.bash'"
sh_() { tty 24 "${COLS:-100}" "${PARENT:-python}" bash --noprofile --rcfile "$W/rc" -i; }
new_home() { H=$W/home.$1; mkdir -p "$H"; rm -rf "$W/store"; mkdir -p "$W/store"; }

# Files
if [ -z "$only" ] || [ "$only" = files ]; then
  echo "# files"
  mapfile -t mine < <(cd "$here" && find config/{alacritty,bash,btop,fastfetch,fish,kitty,konsole,mc,nano,neofetch,newt,ptyxis,qterminal,shell,tmux,vim,wezterm,xterm,zsh} lib/modules/{terminal,prompt,fetch,tools}.sh tests/test_terminal.sh -type f)
  cd "$here" || exit 1
  if grep -lU $'\r' "${mine[@]}"; then fail "Windows line ends"; else ok "only LF line ends in ${#mine[@]} files"; fi
  if grep -lP '\x{2014}|\x{2013}' "${mine[@]}" 2>/dev/null; then fail "long dashes"; else ok "no long dashes"; fi
  for f in config/bash/prompt.bash config/shell/*.sh config/fastfetch/star.sh lib/modules/{terminal,prompt,fetch,tools}.sh; do bash -n "$f" || fail "bash cannot read $f"; done; ok "bash reads its files"
  sh -n config/neofetch/neofetch && ok "sh reads the word neofetch"
  if command -v zsh > /dev/null; then check "zsh reads its files" zsh -fnc '. config/zsh/prompt.zsh; . config/shell/prompt.sh; . config/shell/colors.sh; . config/shell/fetch.sh'; fi
  if command -v fish > /dev/null; then check "fish reads its files" fish -n config/fish/prompt.fish config/fish/fetch.fish; fi
  if command -v shellcheck > /dev/null; then
    check "shellcheck: modules" shellcheck -x -s bash -e SC1091,SC2154,SC2034 lib/modules/{terminal,prompt,fetch,tools}.sh
    check "shellcheck: shells" shellcheck -x -s bash -e SC1091,SC2154,SC2034 config/bash/prompt.bash config/shell/*.sh
    check "shellcheck: sh" shellcheck -x -s sh -e SC1091 config/neofetch/neofetch config/fastfetch/star.sh
  fi
  for f in star:20:10 star-fine:22:10 star-small:14:8 star-fine-small:14:8 star-console:12:8 star-sign:1:1; do
    IFS=: read -r f w h <<< "$f"; check "$f is $w x $h and the same on both sides" python3 -c '
import sys; name, w, h = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]); rows = open(name, encoding="utf-8").read().split("\n")[:-1]
assert len(rows) == h and max(map(len, rows)) == w, (len(rows), max(map(len, rows)))
def turned(pairs): t = {ord(a): b for a, b in pairs.split()}; t.update({ord(b): chr(a) for a, b in list(t.items())}); return t
left = turned("▗▖ ▟▙ ▝▘ ▜▛ 🭋🭀 🭅🭐 🭖🭡 🭦🭛"); up = turned("▗▝ ▖▘ ▟▜ ▙▛ ▁▔ ▂🮂 ▃🮃 ▄▀ ▅🮄 ▆🮅 ▇🮆 🭋🭦 🭀🭛 🭅🭖 🭐🭡")
star = [r.ljust(w) for r in rows if r.strip()]
if "console" in name: star = [half for r in star for half in ("".join(" #"[c in "█▀"] for c in r), "".join(" #"[c in "█▄"] for c in r)) if half.strip()]; star = [r.strip().center(w - 1) for r in star]
assert all(r.rstrip() == r[::-1].translate(left).rstrip() or r.strip() == r.strip()[::-1].translate(left) for r in star) and star == [r.translate(up) for r in star[::-1]]' "config/fastfetch/$f.txt" "$w" "$h"; done
  cd "$W" || exit 1
fi

# Install and undo
person() { # files as somebody could have them
  mkdir -p "$H"/.config/{lxterminal,foot,kitty,alacritty,fish,btop,mc} "$H/.local/share/konsole"
  printf '# mine\ncase $- in *i*) ;; *) return;; esac\nPS1="\\u@\\h:\\w\\$ "\nalias ll="ls -l"' > "$H/.bashrc"                       # no line end
  printf 'autoload -Uz compinit\n' > "$H/.zshrc"; printf 'set -g mouse on\n' > "$H/.tmux.conf"; printf 'set tabsize 4\n' > "$H/.nanorc"; chmod 600 "$H/.nanorc"
  printf '[general]\nfontname=Hack 14\nscrollback=5000\ncolor_preset=VGA\nbgcolor=rgb(0,0,0)\n\n[shortcut]\ncopy_accel=<Primary><Shift>C\n' > "$H/.config/lxterminal/lxterminal.conf"
  printf '[main]\nfont=Hack:size=9\nshell=/bin/bash\n\n[scrollback]\nlines=5000\n' > "$H/.config/foot/foot.ini"
  printf 'font_size 9\nenable_audio_bell no' > "$H/.config/kitty/kitty.conf"
  printf '[general]\nlive_config_reload = true\n\n[font]\nsize = 9.0\n' > "$H/.config/alacritty/alacritty.toml"
  printf '[Desktop Entry]\nDefaultProfile=Mine.profile\n' > "$H/.config/konsolerc"; printf '[General]\nName=Mine\n' > "$H/.local/share/konsole/Mine.profile"
  printf 'XTerm*scrollBar: true\n' > "$H/.Xresources"; printf '#? Config file for btop v. 1.3.2\ncolor_theme = "Default"\nvim_keys = True\n' > "$H/.config/btop/btop.conf"
  printf '[Midnight-Commander]\nskin=nicedark\nshow_mini_info=true\n' > "$H/.config/mc/ini"
  mkdir -p "$STORE/gs/org/mate/terminal/profiles/default" "$STORE/xf/xfce4-terminal"; echo "'Hack 9'" > "$STORE/gs/org/mate/terminal/profiles/default/font"; echo "Hack 9" > "$STORE/xf/xfce4-terminal/font-name"
  find "$H" -depth -exec touch -h -d '2025-03-04 05:06:07.123' {} +
}
if [ -z "$only" ] || [ "$only" = undo ]; then
  echo "# install and undo"
  new_home undo; person; PATH=$full; snap "$H" > "$W/s0"; snap "$STORE" notimes > "$W/g0"
  O_DRY=1 installer install > "$W/out"; snap "$H" > "$W/s"; same "a dry run changes nothing" "$W/s0" "$W/s"
  installer install > "$W/out"; snap "$H" | grep -v '\.local/state' > "$W/s1"; snap "$STORE" > "$W/g1"
  check "all four parts did something" test "$(grep -c '^changed: ' "$W/out")" = 4; check "no part failed" hasnt "$W/out" "code "; check "nothing could not be done" hasnt "$W/out" "could not"
  installer install > "$W/out"; snap "$H" | grep -v '\.local/state' > "$W/s2"; snap "$STORE" > "$W/g2"
  same "a second run changes no file" "$W/s1" "$W/s2"; same "a second run changes no setting" "$W/g1" "$W/g2"; check "and says so" hasnt "$W/out" "changed:"

  f=$H/.config/lxterminal/lxterminal.conf
  check "lxterminal: typeface and size" has "$f" "fontname=Orion Mono 11"; check "lxterminal: see-through" has "$f" "bgcolor=rgba(9,9,11,0.96)"; check "lxterminal: colours" has "$f" "palette_color_6=rgb(168,204,216)"
  check "lxterminal: own lines stay" has "$f" "scrollback=5000"; check "foot: own shell stays" has "$H/.config/foot/foot.ini" "shell=/bin/bash"; check "foot: colours" has "$H/.config/foot/foot.ini" "[colors]"
  check "kitty: our lines come last" test "$(grep -n 'font_size  ' "$H/.config/kitty/kitty.conf" | cut -d: -f1)" -gt "$(grep -n 'font_size 9' "$H/.config/kitty/kitty.conf" | cut -d: -f1)"
  check "alacritty reads our file first" has "$H/.config/alacritty/alacritty.toml" "import=[\"$H/.config/alacritty/orion.toml\"]"; check "konsole builds on the old profile" has "$H/.local/share/konsole/Orion.profile" "Parent=$H/.local/share/konsole/Mine.profile"
  check "MATE: typeface" has "$STORE/gs/org/mate/terminal/profiles/default/font" "Orion Mono 11"; check "Xfce: see-through" has "$STORE/xf/xfce4-terminal/background-darkness" 0.960000
  check "tmux and nano: ours first" test "$(tail -n 1 "$H/.tmux.conf")$(tail -n 1 "$H/.nanorc")" = "set -g mouse onset tabsize 4"; check "nano: the file keeps its mode" test "$(stat -c %a "$H/.nanorc")" = 600
  check "bash: the line is there" has "$H/.bashrc" "config/bash/prompt.bash"; check "a new window greets" has "$H/.bashrc" "fetch.sh greet"

  choose set terminal.size 14; choose set terminal.opacity 100; choose set terminal.greeting false; installer install > "$W/out"
  check "size: lxterminal" has "$f" "fontname=Orion Mono 14"; check "size: kitty" has "$H/.config/kitty/kitty.conf" "font_size          14"; check "size: alacritty" has "$H/.config/alacritty/orion.toml" "size = 14"
  check "size: GNOME" has "$STORE/gs/org/gnome/terminal/legacy/profiles:/:b1dcc9dd/font" "Orion Mono 14"; check "solid: lxterminal" has "$f" "bgcolor=rgb(9,9,11)"; check "solid: foot" has "$H/.config/foot/foot.ini" "alpha=1.0"
  check "solid: Xfce" has "$STORE/xf/xfce4-terminal/background-mode" TERMINAL_BACKGROUND_SOLID; check "no greeting" hasnt "$H/.bashrc" "greet"
  rm -rf "$H/.config/orion"; O_DRY=1 installer uninstall > "$W/out"; check "a dry undo names the files" has "$W/out" .bashrc; check "a dry undo changes nothing" has "$H/.bashrc" prompt.bash
  installer uninstall > "$W/out"; rm -rf "$H/.local/state/orion"; rmdir "$H/.local/state" 2>/dev/null; touch -d '2025-03-04 05:06:07.123' "$H/.local" "$H/.config"
  snap "$H" > "$W/s"; same "the undo brings everything back, byte for byte and with its times" "$W/s0" "$W/s"; snap "$STORE" notimes | grep -v '^d ' > "$W/g"; grep -v '^d ' "$W/g0" > "$W/g3"; same "and every setting" "$W/g3" "$W/g"

  PATH=$plain; new_home edits; person; f=$H/.config/lxterminal/lxterminal.conf; installer install > /dev/null
  sed -i 's/^fontname=.*/fontname=Hack 20/' "$f"; installer install > "$W/out"; check "a typeface chosen in the program stays" has "$f" "fontname=Hack 20"; check "and that is said" has "$W/out" "Hack 20"
  choose set terminal.size 12; installer install > "$W/out"; check "a new choice in the settings counts" has "$f" "fontname=Orion Mono 12"
  choose set look.theme system; installer install > "$W/out"; check "look.theme = system: the look from before" has "$f" "fontname=Hack 20"; check "look.theme = system: the prompt stays" has "$H/.bashrc" prompt.bash
  choose set look.theme orion; installer install > "$W/out"; check "and back again" has "$f" "fontname=Orion Mono 12"
  echo 'alias mine=true' >> "$H/.bashrc"; sed -i 's/^scrollback=.*/scrollback=9000/' "$f"; installer uninstall > /dev/null
  check "a later line of the person survives the undo" has "$H/.bashrc" "alias mine=true"; check "our lines are gone" hasnt "$H/.bashrc" orion; check "a later setting survives" has "$f" "scrollback=9000"

  new_home empty; snap "$H" > "$W/s0"; installer install > "$W/out"; check "an empty home folder: no part failed" hasnt "$W/out" "code "; check "zsh was never used: no .zshrc" test ! -e "$H/.zshrc"
  check "tmux and nano: in ~/.config" test -f "$H/.config/tmux/tmux.conf" -a -f "$H/.config/nano/nanorc"; check "WezTerm gets settings" has "$H/.config/wezterm/wezterm.lua" "color_scheme = 'Orion'"
  installer uninstall > /dev/null; rm -rf "$H/.local/state/orion"; find "$H" -mindepth 1 -maxdepth 2 -type d -empty -delete; find "$H" -mindepth 1 -maxdepth 1 -type d -empty -delete; snap "$H" > "$W/s"; same "and nothing is left of it" "$W/s0" "$W/s"

  new_home own; mkdir -p "$H/.config/alacritty" "$H/.config/wezterm"; printf 'import = ["~/themes/mine.toml"]\n' > "$H/.config/alacritty/alacritty.toml"; echo 'return {}' > "$H/.config/wezterm/wezterm.lua"
  printf 'eval "$(starship init bash)"\n' > "$H/.bashrc"; printf 'source ~/powerlevel10k/powerlevel10k.zsh-theme\n' > "$H/.zshrc"; installer install > "$W/out"
  check "Alacritty: own import stays" test "$(cat "$H/.config/alacritty/alacritty.toml")" = 'import = ["~/themes/mine.toml"]'; check "and the line for it is named" has "$W/out" "orion.toml\" to the line import"
  check "WezTerm: own settings stay" test "$(cat "$H/.config/wezterm/wezterm.lua")" = 'return {}'; check "Starship is named" has "$W/out" "Your prompt from Starship stays in bash"
  if command -v zsh > /dev/null; then check "Powerlevel10k is named" has "$W/out" "Your prompt from Powerlevel10k stays in zsh"; fi
  new_home new; PATH=$full; FOOT=1.27.0 XFCE=1.0.4 ALACRITTY=0.13.2 installer install terminal > "$W/out"; PATH=$plain
  check "a newer foot: other names" has "$H/.config/foot/foot.ini" "[colors-dark]"; check "an older Alacritty: no section" hasnt "$H/.config/alacritty/alacritty.toml" "[general]"; check "an older Xfce terminal: a file" has "$H/.config/xfce4/terminal/terminalrc" "ColorUseTheme=FALSE"
fi
echo; echo "$good good, $bad bad"; [ "$bad" = 0 ]
