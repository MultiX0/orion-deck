# shellcheck shell=bash
# Colours for btop, nano, tmux, mc, Vim and Neovim, if installed.
# Our file is loaded first, so your own settings win.
tools_about() { echo "The same calm colours in btop, nano, tmux, Midnight Commander, Vim and Neovim"; }
tools_fits()  {
  local p; for p in btop nano tmux mc vim nvim; do if command -v "$p" > /dev/null; then return 0; fi; done
  echo "none of the terminal tools it knows is here"; return 1
}
mod_tools()   { tools_apply; }
tools_apply() {
  local ours=$ORION_HOME/config f
  if command -v btop > /dev/null; then
    put_file "$ours/btop/orion.theme" "$O_CONFIG/btop/themes/orion.theme"; set_ini_key "$O_CONFIG/btop/btop.conf" '' color_theme '"orion"'
  fi
  if command -v nano > /dev/null && nano --version 2>/dev/null | grep -q 'GNU nano, version [6-9]\|GNU nano, version [1-9][0-9]'; then
    f=$HOME/.nanorc; [ -f "$f" ] || f=$O_CONFIG/nano/nanorc; put_block -t "$f" tools < "$ours/nano/orion.nanorc"
  fi
  if command -v tmux > /dev/null; then
    f=$HOME/.tmux.conf; [ -f "$f" ] || f=$O_CONFIG/tmux/tmux.conf; put_block -t "$f" tools <<< "source-file -q '$ours/tmux/orion.conf'"
  fi
  if command -v mc > /dev/null; then
    put_file "$ours/mc/orion.ini" "$O_DATA/mc/skins/orion.ini"; set_ini_key "$O_CONFIG/mc/ini" Midnight-Commander skin orion
  fi
  if command -v vim > /dev/null; then put_file "$ours/vim/orion.vim" "$HOME/.vim/colors/orion.vim"; fi
  if command -v nvim > /dev/null; then put_file "$ours/vim/orion.vim" "$O_CONFIG/nvim/colors/orion.vim"; fi
}
tools_live() { # a tmux that runs already
  if command -v tmux > /dev/null && tmux list-sessions > /dev/null 2>&1; then tmux source-file "$ORION_HOME/config/tmux/orion.conf" 2>/dev/null || :; fi
}
tools_check() { if command -v btop > /dev/null && [ ! -f "$O_CONFIG/btop/themes/orion.theme" ]; then echo "the colours for btop are not there"; return 1; fi; }
