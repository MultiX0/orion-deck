# shellcheck shell=bash
# Calm colours for ls, grep, less, man pages, bat and whiptail, for bash and zsh.  They are numbers of the terminal's own 16 colours,
# so they follow the terminal.  What you set yourself before (LS_COLORS from ~/.dircolors, BAT_THEME, MANROFFOPT) stays.
# __orion_dir is the folder of this file.

if [ ! -r "$HOME/.dircolors" ] && [ ! -r "$HOME/.dir_colors" ]; then
  __orion_ls() { local x c=$1; shift; for x; do LS_COLORS+=":*.$x=$c"; done; }
  LS_COLORS='rs=0:di=36:ln=34:or=31:mi=31:mh=0:ex=32:pi=35:so=35:do=35:bd=33:cd=33:su=91:sg=91:ca=0:tw=36:ow=36:st=36'
  __orion_ls 33 7z ace apk ar arj bz bz2 cab cpio crate deb dmg gem gz iso img jar lz lz4 lzma lzo rar rpm tar taz tbz tbz2 tgz tlz txz tzst war whl xz z zip zst
  __orion_ls 35 avif bmp gif heic heif ico jpeg jpg jxl png psd svg svgz tif tiff webp xcf \
    avi flv m2v m4v mkv mov mp4 mpeg mpg ogv ts webm wmv aac flac m4a mid midi mka mp3 oga ogg opus wav wma
  __orion_ls 90 bak log old orig part pyc rej swp tmp
  LS_COLORS+=':*~=90'
  export LS_COLORS; unset -f __orion_ls
fi

export GREP_COLORS='ms=1;96:mc=1;96:sl=:cx=:fn=35:ln=90:bn=90:se=90'

# less asks for bold, underlined and standing out text; manual pages are made of these three.
export LESS_TERMCAP_mb=$'\e[1;36m' LESS_TERMCAP_md=$'\e[1;36m' LESS_TERMCAP_me=$'\e[0m'
export LESS_TERMCAP_us=$'\e[4;37m' LESS_TERMCAP_ue=$'\e[24;39m'
export LESS_TERMCAP_so=$'\e[97;48;5;238m' LESS_TERMCAP_se=$'\e[39;49m'
export MANROFFOPT=${MANROFFOPT--c}
export BAT_THEME=${BAT_THEME-ansi}  # bat, on Debian batcat: the 16 colours; a theme in its own config file wins
if [ -z "${NEWT_COLORS_FILE-}${NEWT_COLORS-}" ]; then export NEWT_COLORS_FILE=${__orion_dir%/shell}/newt/palette; fi

# The terminal of Raspberry Pi OS has no setting for the colours of the cursor and of marked text, but it listens to these codes.
__orion_x=''; { IFS= read -r __orion_x < "/proc/$PPID/comm"; } 2>/dev/null
if [ "$__orion_x" = lxterminal ] && [ -t 1 ]; then
  { IFS= read -r -d '' __orion_x < "${XDG_CONFIG_HOME:-$HOME/.config}/lxterminal/lxterminal.conf"; } 2>/dev/null
  case $__orion_x in *'palette_color_15=rgb(244,244,245)'*)
    __orion_cursor=$'\e]12;#a8ccd8\a'; printf '%s\e]17;#1a2535\a\e]19;#f4f4f5\a' "$__orion_cursor";; esac
fi
unset __orion_x
