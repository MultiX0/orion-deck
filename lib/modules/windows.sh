# shellcheck shell=bash
# Window and key settings for labwc and openbox. Only touches our block in rc.xml.
windows_about() { echo "Window frames, and keys for launcher, lock and sound"; }
windows_fits()  { command -v labwc >/dev/null || x11_session || { echo "only for the window managers labwc and openbox of Raspberry Pi OS"; return 1; }; }
_keys() { # one key per line:  key|on release|command
  local do=$ORION_HOME/shell/bin/orion-do
  _key() { local k=$1 up=$2; shift 2; command_line "$@"; printf '%s|%s|%s\n' "$k" "$up" "$REPLY"; }
  _key Super_L yes "$do" menu
  _key XF86PowerOff yes "$do" power button
  _key C-A-Delete no "$do" power
  _key C-A-l no "$ORION_HOME/bin/orion" lock
  _key XF86AudioRaiseVolume no "$do" volume up
  _key XF86AudioLowerVolume no "$do" volume down
  _key XF86AudioMute no "$do" volume mute
  _key XF86MonBrightnessUp no "$do" brightness up
  _key XF86MonBrightnessDown no "$do" brightness down
  _key XF86Launch9 no "$ORION_HOME/bin/orion-osk" hide
}
windows_apply() {
  local corners shadows=yes left k up run
  choice windows.corners; corners=$REPLY
  choice windows.shadows; if [ "$REPLY" = false ]; then shadows=no; fi
  choice windows.buttons; left=$REPLY
  if command -v labwc >/dev/null; then
    {
      printf '  <theme>\n    <cornerRadius>%s</cornerRadius>\n    <keepBorder>yes</keepBorder>\n    <dropShadows>%s</dropShadows>\n' "$corners" "$shadows"
      printf '    <titlebar><layout>%s</layout></titlebar>\n  </theme>\n  <keyboard>\n' "$(if [ "$left" = left ]; then echo close,iconify,max:; else echo :iconify,max,close; fi)"
      _keys | while IFS='|' read -r k up run; do
        xml "$run"; if [ "$up" = yes ]; then up=' onRelease="yes"'; else up=''; fi
        printf '    <keybind key="%s"%s><action name="Execute" command="%s"/></keybind>\n' "$k" "$up" "$REPLY"
      done
      printf '  </keyboard>\n'
    } | frame_block windows
  fi
  if x11_session; then
    {
      printf '  <theme>\n    <titleLayout>%s</titleLayout>\n    <keepBorder>yes</keepBorder>\n    <roundCorners>%s</roundCorners>\n  </theme>\n' \
        "$(if [ "$left" = left ]; then echo CIML; else echo LIMC; fi)" "$(if [ "$corners" = 0 ]; then echo no; else echo yes; fi)"
      _keys | _box_keys "$O_CONFIG/openbox/$BOX" "/etc/xdg/openbox/$BOX"
    } | box_block windows
  fi
}
_box_keys() { # a second <keyboard> section takes the place of the first one, so it holds the keys from there, too; only a key we need is ours
  python3 -I -c '
import re, sys
from xml.sax.saxutils import escape, quoteattr
for path in sys.argv[1:]:
    try:
        text = open(path, encoding="utf-8").read()
        break
    except OSError:
        text = ""
first = re.search(r"<keyboard>(.*?)</keyboard>", re.sub(r"<!--.*?-->", "", text, flags=re.S), re.S)
mine = [line.rstrip("\n").split("|", 2) for line in sys.stdin]
names = {key.lower() for key, _, _ in mine}
print("  <keyboard>")
for whole, key in re.findall(r"(<keybind\s+key=\"([^\"]*)\".*?</keybind>)", first.group(1) if first else "", re.S):
    if key.lower() not in names:
        print("    " + re.sub(r"\s*\n\s*", "", whole))
for key, _, run in mine:
    print("    <keybind key=%s><action name=\"Execute\"><command>%s</command></action></keybind>" % (quoteattr(key), escape(run)))
print("  </keyboard>")
' "$@"
}
windows_live() { reload_windows; }
