# shellcheck shell=bash
# The Raspberry Pi panel with Orion colours (wf-panel-pi on labwc, lxpanel-pi on X11).
# Turning it off only moves it off screen, because it also shows notifications and mounts USB sticks.
topbar_about() { echo "The thin dark bar at the top, with the star"; }
topbar_fits()  { command -v wf-panel-pi >/dev/null || command -v lxpanel-pi >/dev/null || { echo "this system does not have Raspberry Pi's bar"; return 1; }; }
topbar_apply() {
  local on place size dock hours date
  choice topbar.enabled; on=$REPLY; choice topbar.position; place=$REPLY; choice topbar.height; size=$REPLY; if [ "$size" = 0 ]; then size=24; fi
  choice dock.enabled; dock=$REPLY; choice clock.hours; hours=$REPLY; choice clock.date; date=$REPLY
  if command -v wf-panel-pi >/dev/null; then _bar_wayland; fi
  if command -v lxpanel-pi >/dev/null; then _bar_x11; fi
}
_bar() { O_REPAIR=1 set_ini_key "$O_CONFIG/wf-panel-pi/wf-panel-pi.ini" "$@"; }
_bar_wayland() {
  local left='spacing4 smenu' right='tray power ejecter updater spacing4 connect spacing4 bluetooth spacing4 netman spacing4 volumepulse spacing4' time room parts=${PARTS:-}
  if [ -z "$parts" ]; then recall parts; parts=$REPLY; fi
  # the shell draws the battery itself and says how much room that takes
  if [[ " $parts " == *" shell "* ]]; then room=$(py gauge room 2>> "$O_LOG") || room=6; else right+=' batt spacing4' room=6; fi
  O_BAR_WAS=on; if grep -qs '^offset *= *-200' "$O_CONFIG/wf-panel-pi/wf-panel-pi.ini"; then O_BAR_WAS=off; fi
  if [ "$on" = false ]; then _bar panel exclusive false; _bar panel offset -200; _bar panel icon_size 16; return 0; fi
  _bar panel position "$place"; _bar panel icon_size $((size - 4))
  if [ "$dock" = false ]; then left+=' spacing4 launchers spacing8 window-list' right+=' squeek spacing4'; fi
  _bar panel widgets_left "$left"; _bar panel widgets_right "$right clock spacing$room"
  if [ "$hours" = 24 ]; then time=%H:%M; else time='%-I:%M %p'; fi
  if [ "$date" = true ]; then time="%a %-d %b  $time"; fi
  _bar clock time_format "$time"; _bar clock date_format '%A %-d %B %Y'
  _bar clock custom_font true; _bar clock font 'Orion Mono 9.5'
}
_bar_x11() { # its file has a form of its own and is written anew by the bar when somebody changes it there, so it is always the whole file
  local time=%H:%M w; if [ "$hours" = 12 ]; then time='%-I:%M %p'; fi; if [ "$date" = true ]; then time="%a %-d %b  $time"; fi
  {
    printf 'Global {\n  edge=%s\n  align=left\n  margin=0\n  widthtype=percent\n  width=100\n  height=%s\n  iconsize=%s\n' "$place" "$((size + 4))" "$((size - 4))"
    printf '  transparent=0\n  tintcolor=#0c0c0f\n  alpha=0\n  autohide=%s\n  heightwhenhidden=0\n  setdocktype=1\n  setpartialstrut=%s\n' "$([ "$on" = true ] && echo 0 || echo 1)" "$([ "$on" = true ] && echo 1 || echo 0)"
    printf '  usefontcolor=0\n  fontsize=10\n  fontcolor=#f4f4f5\n  usefontsize=0\n  background=0\n  backgroundfile=\n  monitor=0\n  point_at_menu=0\n}\n'
    _plugin space Size=4; _plugin smenu
    if [ "$dock" = true ]; then printf 'Plugin {\n  type=space\n  expand=1\n  Config {\n  }\n}\n'
    else
      printf 'Plugin {\n  type=launchbar\n  Config {\n'; for w in x-www-browser pcmanfm x-terminal-emulator; do printf '    Button {\n      id=%s.desktop\n    }\n' "$w"; done; printf '  }\n}\n'
      _plugin space Size=8; printf 'Plugin {\n  type=taskbar\n  expand=1\n  Config {\n    tooltips=1\n    IconsOnly=0\n    ShowAllDesks=0\n    UseMouseWheel=1\n    UseUrgencyHint=1\n    FlatButton=0\n    MaxTaskWidth=200\n    spacing=1\n    GroupedTasks=0\n  }\n}\n'
    fi
    for w in tray power ejecter updater bluetooth netman volumepulse batt; do _plugin "$w"; _plugin space Size=2; done
    _plugin clock "time_format=$time" 'date_format=%A %-d %B %Y' custom_font=1 'font=Orion Mono 9.5'; _plugin space Size=6; _plugin magnifier
  } | put_text -r "$O_CONFIG/lxpanel-pi/panels/panel"
}
_plugin() { printf 'Plugin {\n  type=%s\n  Config {\n' "$1"; shift; if [ $# -gt 0 ]; then printf '    %s\n' "$@"; fi; printf '  }\n}\n'; }
topbar_live() {
  if pgrep -u "$EUID" -x lxpanel-pi >/dev/null && [ -n "${DISPLAY:-}" ]; then quiet timeout 5 lxpanelctl-pi restart || :; return 0; fi
  # the other bar reads its file by itself, but one that was outside the screen has to start anew to come back
  choice topbar.enabled; if [ "$REPLY" = true ] && [ "${O_BAR_WAS:-on}" = off ]; then pkill -u "$EUID" -x wf-panel-pi || :; fi
}
