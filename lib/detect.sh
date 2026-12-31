# shellcheck shell=bash disable=SC2034
# orion_detect: what system is this?  Bash 4.4 or newer, only builtins plus id, stat, readlink, uname, timeout.
# Sets SYS_* variables; writes nothing else.  ORION_ROOT=/path makes it read a fake tree (tests).  ORION_USER=name looks at another user (as root).
# helpers; R and uid are those of orion_detect
_sys_has() { if [[ -n $R ]]; then [[ -x $R/usr/bin/$1 || -x $R/bin/$1 || -x $R/sbin/$1 ]]; else command -v "$1" >/dev/null 2>&1; fi; }
# a display counts only while its socket exists: tmux and left-over programs keep the variables of a session that ended
_sys_wl() { [[ -n $2 ]] || return 1; if [[ $2 == /* ]]; then [[ -e $R$2 ]]; else [[ -e $R${1:-/run/user/$uid}/$2 ]]; fi; }
_sys_x()  { local s=${1#:}; [[ $1 == :* && -e $R/tmp/.X11-unix/X${s%%.*} ]]; }
_sys_desk() { # a value of XDG_CURRENT_DESKTOP, or the name of a session -> SYS_DESKTOP
  local s=":${1,,}:"; case $s in
    *:kde:*|*:plasma*) SYS_DESKTOP=kde;; *:x-cinnamon:*|*:cinnamon:*) SYS_DESKTOP=cinnamon;; *:budgie*) SYS_DESKTOP=budgie;; *:phosh:*) SYS_DESKTOP=phosh;;
    *:xfce:*) SYS_DESKTOP=xfce;; *:lxqt:*) SYS_DESKTOP=lxqt;; *:mate:*) SYS_DESKTOP=mate;; *:cosmic:*) SYS_DESKTOP=cosmic;; *:gnome*|*:ubuntu:*|*:unity:*) SYS_DESKTOP=gnome;;
    *:lxde*) SYS_DESKTOP=lxde;; *:hyprland:*) SYS_DESKTOP=hyprland;; *:niri:*) SYS_DESKTOP=niri;; *:sway:*) SYS_DESKTOP=sway;; *:wayfire:*) SYS_DESKTOP=wayfire;;
    *:labwc:*) SYS_DESKTOP=labwc;; *:openbox*) SYS_DESKTOP=openbox;; *) return 1;; esac; }
orion_detect() {
  local R=${ORION_ROOT:-} k v f p d x a='' best n; local -a all=()
  SYS_ID='' SYS_LIKE='' SYS_VERSION='' SYS_CODENAME='' SYS_VARIANT='' SYS_PRETTY='' SYS_FAMILY=unknown SYS_PKG=none SYS_RPIOS=no
  SYS_DESKTOP=none SYS_DESKTOP_RUNNING=no SYS_SESSION='' SYS_DISPLAY=none SYS_COMP=none SYS_WL='' SYS_X=''
  SYS_MODEL='' SYS_PI='' SYS_ARCH='' SYS_BUS=none SYS_BUS_ADDR='' SYS_ROOT=none SYS_IMMUTABLE=no SYS_DM=none SYS_INIT=other SYS_CONTAINER=no SYS_CMDLINE='' SYS_CONFIG_DIRS=''

  # 1 distribution: files first (several derivatives keep Debian's os-release), then ID, then ID_LIKE
  for f in "$R/etc/os-release" "$R/usr/lib/os-release"; do
    [[ -r $f ]] || continue
    while IFS='=' read -r k v || [[ -n $k ]]; do
      v=${v%$'\r'}; v=${v#[\"\']}; v=${v%[\"\']}
      case $k in ID) SYS_ID=${v,,};; ID_LIKE) SYS_LIKE=${v,,};; VERSION_ID) SYS_VERSION=$v;; VERSION_CODENAME) SYS_CODENAME=$v;; VARIANT_ID) SYS_VARIANT=$v;; PRETTY_NAME) SYS_PRETTY=$v;; esac
    done < "$f"
    break
  done
  if   [[ -e $R/boot/dietpi/.version ]];  then SYS_ID=dietpi  SYS_LIKE="debian $SYS_LIKE"
  elif [[ -e $R/etc/armbian-release ]];   then SYS_ID=armbian SYS_LIKE="debian $SYS_LIKE"
  elif [[ -e $R/etc/rpi-issue && ( $SYS_ID == debian || $SYS_ID == raspbian ) ]]; then SYS_ID=raspios SYS_LIKE="debian $SYS_LIKE"
  fi
  [[ -e $R/etc/rpi-issue ]] && SYS_RPIOS=yes
  for x in $SYS_ID $SYS_LIKE; do
    case $x in
      debian|raspbian|raspios|ubuntu|kali|armbian|dietpi) SYS_FAMILY=debian;;
      fedora|rhel|centos|ultramarine) SYS_FAMILY=fedora;;
      arch|archarm|manjaro|manjaro-arm|endeavouros) SYS_FAMILY=arch;;
      alpine|postmarketos|nura) SYS_FAMILY=alpine;;
      opensuse*|suse|sles) SYS_FAMILY=suse;;
      *) continue;;
    esac; break
  done
  for x in apt-get:apt dnf:dnf pacman:pacman zypper:zypper apk:apk; do _sys_has "${x%:*}" && { SYS_PKG=${x#*:}; break; }; done
  # image-based systems: packages cannot be added in place
  [[ -e $R/run/ostree-booted || -d $R/etc/transactional-update.conf.d || -e $R/usr/sbin/transactional-update && $SYS_VARIANT == *kubic* ]] && SYS_IMMUTABLE=yes

  # 2 hardware.  uname -m says aarch64 on a 32-bit Raspberry Pi OS with a 64-bit kernel, so ask the userland
  for f in "$R/proc/device-tree/model" "$R/sys/firmware/devicetree/base/model" "$R/sys/class/dmi/id/product_name"; do
    [[ -r $f ]] && { IFS= read -r -d '' SYS_MODEL < "$f" || true; SYS_MODEL=${SYS_MODEL%$'\n'}; [[ -n $SYS_MODEL ]] && break; }
  done
  x=''; [[ -r $R/proc/device-tree/compatible ]] && while IFS= read -r -d '' v; do x+=" $v"; done < "$R/proc/device-tree/compatible"
  case "$x $SYS_MODEL" in *bcm2712*|*'Raspberry Pi 5'*|*'Compute Module 5'*) SYS_PI=5;; *bcm2711*|*'Raspberry Pi 4'*|*'Compute Module 4'*) SYS_PI=4;; *bcm2837*|*'Raspberry Pi 3'*|*'Zero 2'*) SYS_PI=3;; *bcm283[56]*|*'Raspberry Pi'*) SYS_PI=old;; esac
  if [[ -r $R/var/lib/dpkg/arch-native ]]; then IFS= read -r SYS_ARCH < "$R/var/lib/dpkg/arch-native"
  elif [[ -z $R ]] && _sys_has dpkg; then SYS_ARCH=$(dpkg --print-architecture 2>/dev/null); fi
  [[ -z $SYS_ARCH ]] && { SYS_ARCH=${ORION_UNAME:-$(uname -m)}; [[ $SYS_ARCH == aarch64 ]] && SYS_ARCH=arm64; [[ $SYS_ARCH == armv[67]* ]] && SYS_ARCH=armhf; [[ $SYS_ARCH == x86_64 ]] && SYS_ARCH=amd64; }

  # 3 who: the user whose desktop is meant
  local uid=${ORION_UID:-} me; me=$(id -u)
  if [[ -z $uid && -n ${ORION_USER:-} ]]; then uid=$(id -u "$ORION_USER" 2>/dev/null) || uid=''; fi
  [[ -n $uid ]] || uid=$me

  # 4 running session: own environment, unless this is ssh (forwarded DISPLAY is not a desktop); else the user's processes
  local cur='' ses='' type='' wl='' xd='' bus='' rt='' menu='' dirs='' names=' '
  [[ $uid == "$me" ]] && { bus=${DBUS_SESSION_BUS_ADDRESS:-} rt=${XDG_RUNTIME_DIR:-}; }
  if [[ -z ${SSH_CONNECTION:-}${SSH_TTY:-} && $uid == "$me" ]]; then
    cur=${XDG_CURRENT_DESKTOP:-} ses=${DESKTOP_SESSION:-} type=${XDG_SESSION_TYPE:-} wl=${WAYLAND_DISPLAY:-} xd=${DISPLAY:-} menu=${XDG_MENU_PREFIX:-} dirs=${XDG_CONFIG_DIRS:-}
    _sys_wl "$rt" "$wl" || wl=''; _sys_x "$xd" || xd=''
    [[ -z $wl$xd ]] && cur='' ses='' type='' menu='' dirs=''
  fi
  best=-1
  for d in "$R"/proc/[0-9]*; do
    [[ -r $d/comm ]] || continue
    if [[ $uid == "$me" ]]; then [[ -O $d/comm ]] || continue; else [[ $(stat -c %u "$d" 2>/dev/null) == "$uid" ]] || continue; fi
    { IFS= read -r p < "$d/comm"; } 2>/dev/null || continue
    { IFS= read -r x < "$d/stat"; } 2>/dev/null && [[ ${x##*) } == [ZX]* ]] && continue
    # a greeter or the display manager's own session is not the user's desktop
    names+="$p "
    [[ -n $cur && -n $wl$xd ]] && continue
    [[ -r $d/environ ]] || continue
    ((best < 9)) || continue
    a='' n=0 all=(); local pc='' ps='' pt='' pw='' px='' pb='' pr='' pm='' pd='' ssh=0
    { mapfile -d '' -t all < "$d/environ"; } 2>/dev/null
    for v in "${all[@]}"; do case $v in
        XDG_CURRENT_DESKTOP=*) pc=${v#*=};; DESKTOP_SESSION=*) ps=${v#*=};; XDG_SESSION_TYPE=*) pt=${v#*=};; WAYLAND_DISPLAY=*) pw=${v#*=};;
        DISPLAY=*) px=${v#*=};; DBUS_SESSION_BUS_ADDRESS=*) pb=${v#*=};; XDG_RUNTIME_DIR=*) pr=${v#*=};; XDG_MENU_PREFIX=*) pm=${v#*=};; XDG_CONFIG_DIRS=*) pd=${v#*=};;
        SSH_CONNECTION=*|SSH_TTY=*) ssh=1;; esac; done
    [[ $ssh == 1 ]] && continue
    _sys_wl "$pr" "$pw" || pw=''; _sys_x "$px" || px=''
    [[ -z $pw$px ]] && continue
    n=1; [[ -n $pc ]] && ((n+=4)); [[ -n $ps ]] && ((n+=2)); [[ -n $pb ]] && ((n+=1)); [[ -n $pw ]] && ((n+=1))
    if ((n > best)); then best=$n; SYS_P_CUR=$pc SYS_P_SES=$ps SYS_P_TYPE=$pt SYS_P_WL=$pw SYS_P_X=$px SYS_P_BUS=$pb SYS_P_RT=$pr SYS_P_MENU=$pm SYS_P_DIRS=$pd; fi
  done
  if [[ -z $cur || -z $wl$xd ]] && ((best > 0)); then
    [[ -z $cur ]] && cur=$SYS_P_CUR; [[ -z $ses ]] && ses=$SYS_P_SES; [[ -z $type || $type == tty ]] && type=$SYS_P_TYPE
    [[ -z $wl$xd ]] && { wl=$SYS_P_WL xd=$SYS_P_X; }
    [[ -z $bus ]] && bus=$SYS_P_BUS; [[ -z $rt ]] && rt=$SYS_P_RT; [[ -z $menu ]] && menu=$SYS_P_MENU; [[ -z $dirs ]] && dirs=$SYS_P_DIRS
  fi
  unset SYS_P_CUR SYS_P_SES SYS_P_TYPE SYS_P_WL SYS_P_X SYS_P_BUS SYS_P_RT SYS_P_MENU SYS_P_DIRS
  [[ -z $rt ]] && rt=/run/user/$uid

  # 5 compositor or window manager: a running process of this user decides
  for x in kwin_wayland:kwin gnome-shell:gnome-shell cosmic-comp:cosmic niri:niri Hyprland:hyprland labwc:labwc wayfire:wayfire sway:sway \
           miracle-wm:miracle river:river phoc:phoc weston:weston cinnamon:muffin kwin_x11:kwin_x11 xfwm4:xfwm4 marco:marco openbox:openbox i3:i3 icewm:icewm fluxbox:fluxbox; do
    [[ $names == *" ${x%:*} "* ]] && { SYS_COMP=${x#*:}; break; }
  done
  case $SYS_COMP in none) :;; kwin|cosmic|niri|hyprland|labwc|wayfire|sway|miracle|river|phoc|weston) type=wayland;; gnome-shell|muffin) :;; *) type=x11;; esac
  case $type in wayland|x11) SYS_DISPLAY=$type;; *) if [[ -n $wl ]]; then SYS_DISPLAY=wayland; elif [[ -n $xd ]]; then SYS_DISPLAY=x11; fi;; esac
  SYS_WL=$wl SYS_X=$xd SYS_SESSION=$ses SYS_CONFIG_DIRS=$dirs

  # 6 desktop: names in XDG_CURRENT_DESKTOP, whole desktops before bare compositors; then processes; then installed sessions
  if [[ -n $cur ]] && _sys_desk "$cur"; then SYS_DESKTOP_RUNNING=yes
  else
    for x in plasmashell:kde xfce4-session:xfce lxqt-session:lxqt mate-session:mate cinnamon:cinnamon gnome-shell:gnome cosmic-session:cosmic lxsession:lxde; do
      [[ $names == *" ${x%:*} "* ]] && { SYS_DESKTOP=${x#*:} SYS_DESKTOP_RUNNING=yes; break; }
    done
    [[ $SYS_DESKTOP == none && $SYS_COMP != none ]] && { SYS_DESKTOP=$SYS_COMP SYS_DESKTOP_RUNNING=yes; }
  fi
  # some compositors belong to one desktop only
  case $SYS_COMP in
    gnome-shell) SYS_DESKTOP=gnome;; muffin) SYS_DESKTOP=cinnamon;; cosmic) SYS_DESKTOP=cosmic;;
    kwin|kwin_x11) [[ $SYS_DESKTOP == lxqt ]] || SYS_DESKTOP=kde;;
    hyprland|niri|sway|wayfire) [[ $SYS_DESKTOP =~ ^(lxqt|xfce|mate|lxde)$ ]] || SYS_DESKTOP=$SYS_COMP;;
  esac
  # the Raspberry Pi desktop is labwc, wayfire or openbox plus its own panel: a desktop of its own
  case "$ses|$menu" in rpd-*|LXDE-pi*|*'|rpd-'|*'|lxde-pi-') [[ $SYS_DESKTOP =~ ^(labwc|wayfire|lxde|openbox|none)$ ]] && SYS_DESKTOP=rpd;; esac

  # 7 login manager, and the desktop that would start when none runs
  for f in "$R/etc/systemd/system/display-manager.service" "$R/etc/X11/default-display-manager"; do
    if [[ -L $f ]]; then x=$(readlink "$f"); elif [[ -r $f ]]; then IFS= read -r x < "$f"; else continue; fi
    x=${x##*/}; x=${x%.service}; [[ -n $x ]] && { SYS_DM=$x; break; }
  done
  [[ $SYS_DM == none ]] && for x in gdm sddm lightdm greetd lxdm plasmalogin; do [[ -e $R/etc/runlevels/default/$x ]] && SYS_DM=$x; done
  case $SYS_DM in gdm3) SYS_DM=gdm;; plasmalogin|plasma-login-manager) SYS_DM=plasmalogin;; esac
  if [[ $SYS_DESKTOP == none ]]; then
    x=''
    if [[ $SYS_DM == lightdm ]]; then
      for f in "$R"/usr/share/lightdm/lightdm.conf.d/*.conf "$R"/etc/lightdm/lightdm.conf.d/*.conf "$R/etc/lightdm/lightdm.conf"; do
        [[ -r $f ]] || continue
        while IFS='=' read -r k v; do case $k in user-session) x=$v;; autologin-session) [[ -n $v ]] && a=$v;; esac; done < "$f"
      done
      [[ -n ${a:-} ]] && x=$a
    fi
    [[ -z $x ]] && for f in "$R"/usr/share/wayland-sessions/*.desktop "$R"/usr/share/xsessions/*.desktop; do
      [[ -r $f ]] || continue; f=${f##*/}; f=${f%.desktop}
      case $f in rpd-labwc|LXDE-pi-labwc) x=$f; break;; lightdm-xsession|default|weston) :;; *) [[ -z $x ]] && x=$f;; esac
    done
    SYS_SESSION=${x:-}
    case ${x,,} in '') :;; rpd-*|lxde-pi*) SYS_DESKTOP=rpd;; gnome*|ubuntu*) SYS_DESKTOP=gnome;; plasma*|kde*) SYS_DESKTOP=kde;; xfce*) SYS_DESKTOP=xfce;; *) _sys_desk "$x" || SYS_DESKTOP=other;; esac
  fi

  # 8 session bus: given address, else the systemd user bus, else the bus of the running session; "none" means: use dbus-run-session
  [[ -z $bus && -S $R$rt/bus ]] && bus=unix:path=$rt/bus
  case $bus in '') :;;
    unix:path=*) x=${bus#unix:path=}; x=${x%%,*}; if [[ -S $R$x ]]; then SYS_BUS=yes; else SYS_BUS=stale; bus=''; fi;;
    *) SYS_BUS=yes;; esac
  if [[ -z $R && $SYS_BUS == yes && $uid == "$me" ]] && _sys_has gdbus; then
    DBUS_SESSION_BUS_ADDRESS=$bus timeout 5 gdbus call --session -d org.freedesktop.DBus -o / -m org.freedesktop.DBus.GetId >/dev/null 2>&1 || { SYS_BUS=stale; bus=''; }
  fi
  SYS_BUS_ADDR=$bus

  # 9 root: never asks for a password here
  if [[ $me == 0 ]]; then SYS_ROOT=root
  elif _sys_has sudo && sudo -n true 2>/dev/null; then SYS_ROOT=sudo
  elif _sys_has doas && doas -n true 2>/dev/null; then SYS_ROOT=doas
  elif _sys_has sudo && [[ " $(id -nG) " =~ \ (sudo|wheel|admin)\  ]]; then SYS_ROOT=sudo-password
  elif _sys_has doas && [[ " $(id -nG) " == *' wheel '* ]]; then SYS_ROOT=doas-password
  fi
  [[ -d $R/run/systemd/system ]] && SYS_INIT=systemd; [[ -d $R/run/openrc ]] && SYS_INIT=openrc
  [[ -e $R/.dockerenv || -e $R/run/.containerenv || -n ${container:-} ]] && SYS_CONTAINER=yes
  for f in "$R/boot/firmware/cmdline.txt" "$R/boot/cmdline.txt"; do [[ -f $f ]] && { SYS_CMDLINE=$f; break; }; done

  # 10 what our own programs may do: dock on layer-shell, dock on X11, or style the system's own panel
  case $SYS_DISPLAY:$SYS_COMP in
    *:gnome-shell|*:muffin|*:kwin*|*:weston) SYS_DOCK=system;;
    *:none) case $SYS_DESKTOP in
        gnome|kde|cinnamon|budgie|phosh) SYS_DOCK=system;; rpd|labwc|sway|hyprland|wayfire|niri|cosmic) SYS_DOCK=layer;; xfce|lxde|lxqt|mate|openbox) SYS_DOCK=x11;; *) SYS_DOCK=none;; esac
      if [[ $SYS_DOCK == layer && $SYS_DISPLAY == x11 ]]; then SYS_DOCK=x11; elif [[ $SYS_DOCK == x11 && $SYS_DISPLAY == wayland ]]; then SYS_DOCK=layer; fi;;
    wayland:*) SYS_DOCK=layer;;
    *) SYS_DOCK=x11;;
  esac
  return 0
}
orion_detect_print() { local v; for v in ID FAMILY VERSION CODENAME VARIANT PRETTY RPIOS PKG IMMUTABLE ARCH MODEL PI DESKTOP DESKTOP_RUNNING SESSION DISPLAY COMP WL X DOCK DM INIT CONTAINER CMDLINE CONFIG_DIRS BUS BUS_ADDR ROOT; do local n=SYS_$v; printf '%s=%q\n' "$v" "${!n}"; done; }
if [[ ${BASH_SOURCE[0]} == "$0" ]]; then orion_detect; orion_detect_print; fi
