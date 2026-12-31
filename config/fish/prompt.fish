# Orion in fish: the same quiet prompt as in bash and zsh, and calm colours for ls, grep, less and manual pages.
# A small file in ~/.config/fish/conf.d reads this one.  Your own prompt stays: a file functions/fish_prompt.fish is respected here,
# and Starship or Oh My Posh put theirs in place later, from config.fish.
if status is-interactive; and test "$TERM" != dumb
    contains -- $HOME/.local/bin $PATH; or set -gx PATH $HOME/.local/bin $PATH # new since you signed in

    # The list of colours is written for bash. It says what it made of it, and fish takes that over.
    for x in (bash -c '__orion_dir=${0%/*}; . "$0" > /dev/null; for v in LS_COLORS GREP_COLORS MANROFFOPT BAT_THEME NEWT_COLORS_FILE ${!LESS_TERMCAP_@}; do printf "%s=%s\0" "$v" "${!v-}"; done' (status dirname)/../shell/colors.sh 2>/dev/null | string split0)
        set x (string split -m 1 = -- $x); test -n "$x[2]"; and set -gx $x[1] $x[2]
    end

    # The terminal of Raspberry Pi OS has no setting for the colours of the cursor and of marked text, but it listens to these codes.
    set -l parent (string replace -rf '^PPid:\s*(\d+)$' '$1' < /proc/$fish_pid/status 2>/dev/null)
    set -q XDG_CONFIG_HOME; and set -l conf $XDG_CONFIG_HOME; or set -l conf $HOME/.config
    if test "$(cat /proc/$parent/comm 2>/dev/null)" = lxterminal; and string match -q 'palette_color_15=rgb(244,244,245)' < $conf/lxterminal/lxterminal.conf
        printf '\e]17;#1a2535\a\e]19;#f4f4f5\a' # only when it wears the other Orion colours, too
        function __orion_cursor --on-event fish_prompt; printf '\e]12;#a8ccd8\a'; end # again and again: Neovim and others set it back when they end
    end

    if not test -e $__fish_config_dir/functions/fish_prompt.fish
        set -gx VIRTUAL_ENV_DISABLE_PROMPT 1
        set -g __orion_star '✦'; set -g __orion_end '›'; set -g __orion_dots '…'; set -g __orion_dot '•'
        if not string match -qir 'utf-?8' -- "$LC_ALL" "$LC_CTYPE" "$LANG"; or string match -qr '^(linux|vt\d|ansi|cons)' -- $TERM
            set __orion_star '*'; set __orion_end '>' # the fonts of the text console have no star
            string match -qir 'utf-?8' -- "$LC_ALL" "$LC_CTYPE" "$LANG"; or begin
                set __orion_dots ..; set __orion_dot '*'
            end
        end
        set -g __orion_code 0; set -g __orion_took 0; set -g __orion_ran ''; set -g __orion_slow ''; set -g __orion_wait 0

        function __orion_after --on-event fish_postexec
            set -g __orion_code $status; set -g __orion_took $CMD_DURATION; set -g __orion_ran 1
        end
        function __orion_before --on-event fish_prompt # a new line, not only a new drawing of the same one: with only Enter pressed there is nothing to tell
            if test -z "$__orion_ran"; set __orion_code 0; set __orion_took 0; end
            set __orion_ran ''; __orion_git
        end

        function __orion_git # -> __orion_branch
            set -g __orion_branch ''; set -l d $PWD; set -l h; set -l x
            while not test -e $d/.git; test -n "$d"; or return; set d (string replace -r '/[^/]*$' '' -- $d); end
            set -l g $d/.git
            if test -f $g; read x < $g; set x (string replace 'gitdir: ' '' -- $x); string match -q '/*' -- $x; and set g $x; or set g $d/$x; end # a worktree or a submodule
            test -r $g/HEAD; or return
            read h < $g/HEAD
            switch "$h"
                case 'ref: refs/heads/.invalid'; set h (git -C $d symbolic-ref --short HEAD 2>/dev/null) # git's newer way to store branches
                case 'ref: *'; set h (string replace -r '^ref: (refs/heads/)?' '' -- $h)
                case '*'; set h (string sub -l 7 -- $h)
            end
            set h (string replace -ra '[[:cntrl:]]' '' -- $h); test (string length -- "$h") -gt 32; and set h (string sub -l 31 -- $h)$__orion_dots
            if test -d $g/rebase-merge; or test -d $g/rebase-apply; set h "$h rebase"; else if test -f $g/MERGE_HEAD; set h "$h merge"; end
            set __orion_branch $h
            if test "$__orion_slow" = $d; and test (date +%s) -lt $__orion_wait; return; end
            # A very large folder must not hold up the prompt: after a quarter of a second it goes on without the mark, and asks again a minute later.
            timeout 0.25 git --no-optional-locks -C $d -c core.fsmonitor=false status --porcelain 2>/dev/null | read -n 1 x
            if test "$pipestatus[1]" = 124; set __orion_slow $d; set __orion_wait (math (date +%s) + 60); else; set __orion_slow ''; end
            test -n "$x"; and set __orion_branch "$h $__orion_dot"
        end

        function fish_prompt
            set -l white (set_color brwhite); set -l accent (set_color cyan); set -l bad (set_color red); set -l muted (set_color 9a9aa3 brblack); set -l plain (set_color normal)
            set -l front ''; set -l back ''; set -l fail ''; set -l n 4; set -l end $muted$__orion_end; set -l took (math -s0 "$__orion_took / 1000"); set -l t
            # who and where: only what is out of the ordinary
            if functions -q fish_is_root_user; and fish_is_root_user; set front $bad'root '; set n (math $n + 5); set end $bad'#'; end
            if set -q SSH_CONNECTION; set t (string replace -r '\..*' '' -- $hostname); set front $front$muted$t' '; set n (math $n + (string length -- $t) + 1); end
            # what the last command left behind
            if not contains -- $__orion_code 0 130 146 148; set fail $bad$__orion_code' '; set n (math $n + 4); end # stopped with Ctrl C or put aside with Ctrl Z is no failure
            if test $took -ge 3600; set t (printf '%dh %02dm' (math -s0 $took / 3600) (math -s0 $took % 3600 / 60)); else if test $took -ge 60; set t (printf '%dm %02ds' (math -s0 $took / 60) (math $took % 60)); else if test $took -ge 3; set t {$took}s; else; set t; end
            test -n "$t"; and set back $muted$t' '; and set n (math $n + (string length -- $t) + 1)
            # git and Python: left out when the line would become too long for a narrow window
            if set -q VIRTUAL_ENV
                set t (string replace -r '.*/' '' -- $VIRTUAL_ENV); set -q VIRTUAL_ENV_PROMPT; and set t (string replace -ra '[() ]' '' -- $VIRTUAL_ENV_PROMPT)
                if test (math $COLUMNS - $n - (string length -- "$t")) -ge 40; set back $muted$t' '$back; set n (math $n + (string length -- "$t") + 1); end
            end
            if test -n "$__orion_branch"; and test (math $COLUMNS - $n - (string length -- $__orion_branch)) -ge 36; set back $muted$__orion_branch' '$back; set n (math $n + (string length -- $__orion_branch) + 1); end
            # the folder: as much of its end as leaves room to type
            set -l home (string escape --style=regex -- $HOME); set -l folder (string replace -r "^$home(?=/|\$)" '~' -- $PWD | string replace -ra '[[:cntrl:]]' '?')
            set -l room (math -s0 "max(8, $COLUMNS - $n - "(test $COLUMNS -gt 72; and echo 36; or echo $COLUMNS / 2)")")
            if test (string length -- "$folder") -gt $room
                set -l parts (string split / -- $folder); set t $parts[-1]
                for x in $parts[-2..1]; test -n "$x"; and test (math (string length -- $t) + (string length -- $x) + 3) -le $room; or break; set t $x/$t; end
                set folder $__orion_dots/$t; test (string length -- $folder) -gt $room; and set folder (string sub -l (math $room - 1) -- $t)$__orion_dots
            end
            string join '' -- $white $__orion_star ' ' $front $accent $folder ' ' $back $fail $end $plain ' '
        end
    end
end
