# For fish: chooses the star for fastfetch, and with $__orion_word = greet shows it once in a new terminal window instead of the welcome text.
# Not in the terminals of editors, not in tmux, not in a shell inside a shell: only when a terminal program itself started this one.
if status is-interactive; and test "$TERM" != dumb
    set -g __orion_stars (status dirname)/../fastfetch; set -g __orion_wide ''
    function __orion_choose --on-event fish_preexec
        test "$COLUMNS" = "$__orion_wide"; and return
        set __orion_wide $COLUMNS; set -gx ORION_STAR (sh -c '. "$0/star.sh"; orion_star "$0" "$1"; echo "$ORION_STAR"' $__orion_stars $COLUMNS)
    end
    if test "$__orion_word" = greet; and not test -e $__fish_config_dir/functions/fish_greeting.fish
        function fish_greeting
            set -q TMUX; or set -q STY; or not isatty stdin; or not isatty stdout; or test $LINES -lt 15; and return
            set -l parent (string replace -rf '^PPid:\s*(\d+)$' '$1' < /proc/$fish_pid/status 2>/dev/null)
            switch "$(cat /proc/$parent/comm 2>/dev/null)" # the kernel keeps 15 letters of a name
                case lxterminal xfce4-terminal mate-terminal gnome-terminal- ptyxis-agent kgx tilix terminator konsole qterminal foot footclient kitty alacritty wezterm-gui ghostty xterm 'urxvt*' st zutty cool-retro-term sshd sshd-session
                    __orion_choose
                    if command -q fastfetch; fastfetch; else; ORION_STARS=$__orion_stars sh $__orion_stars/../neofetch/neofetch greet; end
            end
        end
    end
end
