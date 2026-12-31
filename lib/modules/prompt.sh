# shellcheck shell=bash
# Shell prompt for bash, zsh and fish, plus colours for ls, grep and less.
# Adds one block to the shell config that sources our file.
# Leaves Starship, Powerlevel10k and Oh My Posh alone.
prompt_about() { echo "A quiet prompt with the star, and calm colours for ls, grep, less and manual pages"; }
mod_prompt()   { prompt_apply; }

prompt_apply() {
  prompt_lines prompt config/bash/prompt.bash config/zsh/prompt.zsh config/fish/prompt.fish
  _prompt_other "$HOME/.bashrc" bash; _prompt_other "$PROMPT_ZSH/.zshrc" zsh; _prompt_other "$O_CONFIG/fish/config.fish" fish
}
prompt_lines() { # name, our files for bash, zsh and fish, and a word for them      the part "fetch" uses this, too
  local home
  case $ORION_HOME in "$HOME"/*) printf -v home '%q' "${ORION_HOME#"$HOME"/}"; home=\~/$home;; *) printf -v home '%q' "$ORION_HOME";; esac
  put_block "$HOME/.bashrc" "$1" <<< "if [ -r $home/$2 ]; then . $home/$2${5:+ $5}; fi"
  PROMPT_ZSH=$HOME
  if command -v zsh > /dev/null; then
    PROMPT_ZSH=$(zsh -c 'printf %s "${ZDOTDIR:-$HOME}"' 2>> "$O_LOG" < /dev/null) || PROMPT_ZSH=$HOME; [ -n "$PROMPT_ZSH" ] || PROMPT_ZSH=$HOME
    if [ -f "$PROMPT_ZSH/.zshrc" ] || [[ $(getent passwd "$EUID") == */zsh ]]; then put_block "$PROMPT_ZSH/.zshrc" "$1" <<< "if [ -r $home/$3 ]; then . $home/$3${5:+ $5}; fi"; fi
  fi
  if command -v fish > /dev/null; then put_text "$O_CONFIG/fish/conf.d/orion-$1.fish" <<< "if test -r $home/$4; ${5:+set -g __orion_word $5; }source $home/$4; end"; fi
}
_prompt_other() { # file shell      our files notice this themselves when the shell starts; here it is only said
  local who=''
  case $(grep -Eoi '^[^#]*(starship +init|oh-my-posh|powerlevel10k|p10k)' "$1" 2>/dev/null) in
    '') return 0;; *[Ss]tarship*) who=Starship;; *oh-my-posh*) who='Oh My Posh';; *) who=Powerlevel10k;;
  esac
  say "  Your prompt from $who stays in $2. Only the colours of ls, grep, less and manual pages change there."
}
prompt_check() { grep -qs 'config/bash/prompt.bash' "$HOME/.bashrc" || { echo "the line in ~/.bashrc is missing"; return 1; }; }
