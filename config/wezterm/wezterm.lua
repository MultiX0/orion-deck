-- Orion for WezTerm.  The colours are in colors/Orion.toml beside this file.
local wezterm = require 'wezterm'
local config = wezterm.config_builder and wezterm.config_builder() or {}

config.color_scheme = 'Orion'
config.font = wezterm.font 'Orion Mono'
config.font_size = 11
config.window_background_opacity = 0.96
config.window_padding = { left = 10, right = 10, top = 8, bottom = 8 }
config.hide_tab_bar_if_only_one_tab = true
config.use_fancy_tab_bar = false

return config
