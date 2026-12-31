# shellcheck shell=bash
# Wallpaper folder, first wallpaper and the "Change wallpaper" menu entry.
wallpapers_about() { echo "32 wallpapers, one folder for them and yours, a chooser"; }
wallpapers_needs() { shell_needs; }
_folder() { # REPLY: the one folder
  choice wallpaper.folder
  # shellcheck disable=SC2088
  case $REPLY in '') user_dir PICTURES Pictures; REPLY+=/Wallpapers;; "~/"*) REPLY=$HOME/${REPLY#"~/"};; /*) ;; *) REPLY=$HOME/$REPLY;; esac
}
wallpapers_apply() {
  local folder last f t fresh shown stock; local -a big=()
  _folder; folder=$REPLY; recall folder; last=$REPLY; own_picture
  for f in "$ORION_HOME"/wallpapers/deck/*.png; do
    t=$folder/Orion/${f##*/} fresh=''; if [ -z "${F_how[$t]+x}" ] || { [ "$O_REPAIR" = 1 ] && [ -z "$GROUPS_TO_DO" ]; }; then fresh=1; fi
    own_file "$t"
    if [ "$O_DRY" = 1 ]; then continue; fi
    if [ -n "$last" ] && [ "$last" != "$folder" ] && [ -f "$last/Orion/${f##*/}" ] && [ ! -e "$t" ]; then mv -- "$last/Orion/${f##*/}" "$t" 2>> "$O_LOG" || :; fi
    if [ -n "$fresh" ] && [ ! -e "$t" ] && ! cp -- "$f" "$t" 2>> "$O_LOG"; then orion_incomplete; warn "The pictures could not be put into $folder. Is there room, and may you write there?"; return 3; fi
    if [ "$PICTURES" = 4k ] && [ -f "$t" ] && [ "$(stat -c %s -- "$t")" -lt 2000000 ]; then big+=("Orion/${f##*/}"); fi
  done
  if command -v pcmanfm >/dev/null; then _desktop; fi
  for t in 'org.gnome.desktop.background picture-uri' 'org.gnome.desktop.background picture-uri-dark' 'org.gnome.desktop.background picture-options' \
           'org.cinnamon.desktop.background picture-uri' 'org.cinnamon.desktop.background picture-options' \
           'org.mate.background picture-filename' 'org.mate.background picture-options'; do own_setting gsetting "$t"; done
  if [ "$O_DRY" = 1 ]; then if [ -z "$last" ]; then echo "  fill      ${folder/#"$HOME"/\~}/Orion/  32 pictures${PICTURES:+, $PICTURES}"; fi; return 0; fi

  recall pictures; if [ -n "$PICTURES" ] && [ "$PICTURES" != "${REPLY:-deck}" ]; then quiet py config set wallpaper.set "$PICTURES"; fi
  shown=$(py wallpapers current 2>/dev/null) || shown=''; stock=$(sed -n 's/^wallpaper=//p' /etc/xdg/pcmanfm/*/desktop-items-0.conf 2>/dev/null | head -n 1)
  if [ -z "$last" ] || [ -z "$shown" ] || [ "$shown" = "$stock" ] || [ ! -e "$shown" ]; then quiet py wallpapers apply || note "no picture yet, the next login shows it"; fi
  if [ "$last" != "$folder" ]; then remember folder "$folder"; fi
  if [ "${#big[@]}" -gt 0 ]; then
    if py wallpapers fetch "${big[@]}"; then quiet py wallpapers apply || :; else orion_incomplete; warn "Not all of the 4K pictures are here. The rest comes with:  orion wallpaper fetch"; fi
  fi
}
_desktop() { # Raspberry Pi's desktop: the file manager draws it
  local profile=default conf stock items seed='' f k
  desk; if [ -d /etc/xdg/pcmanfm/LXDE ] && { [ "$SYS_DESKTOP" = lxde ] || [ ! -d /etc/xdg/pcmanfm/default ]; }; then profile=LXDE; fi
  conf=$O_CONFIG/pcmanfm/$profile stock=/etc/xdg/pcmanfm/$profile items=$O_CONFIG/pcmanfm/$profile/desktop-items-0.conf
  for f in "$conf"/desktop-items-*.conf; do if [ -f "$f" ] && { [ -z "$seed" ] || [ "$f" -nt "$seed" ]; }; then seed=$f; fi; done
  if [ -z "$seed" ]; then seed=$stock/desktop-items-0.conf; fi
  for k in wallpaper wallpaper_mode wallpaper_common; do own_ini_key -s "$seed" "$items" '*' "$k"; done
  own_ini_key -s "$stock/pcmanfm.conf" "$conf/pcmanfm.conf" ui common_bg
  for k in desktop_bg=#09090b desktop_fg=#f4f4f5 desktop_shadow=#000000 'desktop_font=Orion Sans 10'; do set_ini_key -s "$seed" "$items" '*' "${k%%=*}" "${k#*=}"; done
  choice dock.enabled; k=$REPLY; choice dock.trash
  if [ "$k" = true ] && [ "$REPLY" = true ]; then O_REPAIR=1 set_ini_key -s "$seed" "$items" '*' show_trash 0; fi
  command_line "$ORION_HOME/bin/orion" settings wallpaper  # "Desktop Preferences" in the right-click menu; pcmanfm takes 120 letters
  if [ "${#REPLY}" -lt 120 ]; then set_ini_key -s "$stock/pcmanfm.conf" "$conf/pcmanfm.conf" ui prefs_app "$REPLY"; fi
  user_dir DESKTOP Desktop; f=${REPLY##*/}; command_line "$ORION_HOME/bin/orion" wallpapers
  put_text -r "$O_DATA/file-manager/actions/orion-wallpaper.desktop" <<X
[Desktop Entry]
Type=Action
Name=Change wallpaper
Icon=orion-wallpapers
Profiles=main;

[X-Action-Profile main]
Exec=${REPLY//%/%%}
Basenames=$f;
X
}
wallpapers_live() { # the running desktop reads its files again; it is found by the values of its own session
  local p line; local -a env
  for p in $(pgrep -u "$EUID" -x pcmanfm); do
    if ! tr '\0' ' ' < "/proc/$p/cmdline" | grep -q -- ' --desktop'; then continue; fi
    env=(); while IFS= read -r -d '' line; do case $line in DISPLAY=*|WAYLAND_DISPLAY=*|XDG_RUNTIME_DIR=*|XAUTHORITY=*|DBUS_SESSION_BUS_ADDRESS=*) env+=("$line");; esac; done < "/proc/$p/environ"
    quiet env "${env[@]}" timeout 60 pcmanfm --reconfigure || :
  done 2>/dev/null
}
wallpapers_remove() { # a fetch that a power cut broke off leaves its store behind
  local d; _folder; for d in "$REPLY"/Orion/.orion-fetch.*; do if [ -d "$d" ] && [ ! -L "$d" ]; then rm -rf -- "$d"; fi; done
  remember folder ''
}
wallpapers_check()  { _folder; [ -d "$REPLY/Orion" ] || { echo "the folder $REPLY/Orion is not there"; return 1; }; }
