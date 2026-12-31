#!/usr/bin/env python3
"""Draws the icon theme theme/icons/Orion from the shapes in icon_shapes.py.

    python3 tools/make_icons.py            writes all icons (needs fonttools for the letters on file icons)
    python3 tools/make_icons.py --check    says which signs or names are missing, writes nothing

One style per meaning: a tile opens something, a folder and a sheet hold something, a plain sign shows a state or an action.
Every name of the stock Raspberry Pi theme is covered, with its old aliases, plus the names of other desktops' own programs.
Logos of other products (VLC, Firefox, Thonny, Raspberry Pi Imager, Raspberry Pi Connect...) stay theirs.
"""
import os
import sys

import icon_shapes as I

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "theme", "icons", "Orion")
FONT = os.path.join(ROOT, "fonts", "OrionMono-Bold.ttf")
ACCENT, GOOD, WARN, BAD = "#a8ccd8", "#9dbfab", "#dcc690", "#dba6a6"

icons = {}


def put(context, names, drawing):
    for name in names.split():
        key = f"{context}/{name}"
        if key in icons:
            raise SystemExit(f"named twice: {key}")
        icons[key] = drawing


def tile(context, sign, names, size=30, fill="url(#s)"):
    put(context, names, I.tile(sign, size, fill))


def folder(sign, names, size=17, open_=False):
    put("places", names, I.folder(sign, size, open_))


def sheet(sign, names, size=21, fill="#cfe4ec"):
    put("mimetypes", names, I.sheet(sign, size, fill=fill))


def lettered(word, names):
    put("mimetypes", names, I.sheet(letters=letters(word)))


def sign(context, name, names, size=16, fill="#e9edf0"):
    put(context, names, I.sign(name, size, fill))


def level(context, names, *layers):
    """A sign made of parts: (sign, how bright), or (sign, how bright, which of its paths)."""
    put(context, names, I.layered(*layers))


def emblem(sign_name, names, fill="#f4f4f5"):
    put("emblems", names, I.emblem(sign_name, fill))


_font = None


def letters(word):
    """Letters as outlines, so that a file icon looks the same without the typeface."""
    global _font
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont
    _font = _font or TTFont(FONT)
    glyphs, cmap, em = _font.getGlyphSet(), _font.getBestCmap(), _font["head"].unitsPerEm
    size = {1: 22, 2: 20, 3: 16, 4: 12.5}.get(len(word), 10)
    k = size / em
    advance = .6 * size + (.2 if len(word) > 2 else .6)
    x = 32 - advance * len(word) / 2 + (advance - .6 * size) / 2
    pen = SVGPathPen(glyphs, ntos=lambda v: f"{v:.2f}".rstrip("0").rstrip("."))
    for letter in word:
        glyphs[cmap[ord(letter)]].draw(TransformPen(pen, (k, 0, 0, -k, x, 37.5 + .35 * size)))
        x += advance
    return pen.getCommands()


# the star wherever a maker's mark was
put("places", "start-here rpi distributor-logo gnome-main-menu debian-logo ubuntu-logo ubuntu-logo-icon fedora-logo "
    "fedora-logo-icon archlinux-logo kali-menu kali-panel-menu manjaro armbian start-here-kde start-here-kde-plasma "
    "start-here-lxqt distributor-logo-debian distributor-logo-ubuntu distributor-logo-fedora distributor-logo-archlinux "
    "distributor-logo-manjaro distributor-logo-kali distributor-logo-raspbian distributor-logo-opensuse "
    "distributor-logo-alpine distributor-logo-linux-mint distributor-logo-linuxmint", I.logo())
put("places", "start-here-symbolic start-here-kde-symbolic start-here-kde-plasma-symbolic distributor-logo-symbolic", I.symbolic_star())
put("apps", "orion org.xfce.panel.whiskermenu xfce4-whiskermenu", I.logo())
emblem("star", "emblem-debian emblem-distributor")

# folders
folder(None, "folder gnome-fs-directory gtk-directory stock_folder inode-directory folder-open-alt")
folder(None, "folder-open folder-drag-accept folder-visiting", open_=True)
folder("house", "user-home folder_home folder-home gnome-fs-home go-home-folder")
folder("display", "user-desktop desktop gnome-fs-desktop folder-desktop")
folder("file-text", "folder-documents folder-text")
folder("download", "folder-download folder-downloads")
folder("music-note-beamed", "folder-music folder-sound")
folder("image", "folder-pictures folder-images folder-photo")
folder("film", "folder-videos folder-video")
folder("people", "folder-publicshare folder-public")
folder("layout-text-window", "folder-templates")
folder("lock", "folder-locked")
folder("hdd-network", "folder-remote gnome-fs-ftp gnome-fs-nfs gnome-fs-share gnome-fs-smb gnome-fs-ssh "
       "gnome-mime-x-directory-smb-share network folder-network")
folder("bookmark", "user-bookmarks folder-bookmarks folder-bookmark")
folder("clock", "folder-recent document-open-recent-folder")
folder("search", "folder-saved-search")
folder("code-slash", "folder-development folder-code folder-projects folder-git folder-github")
folder("controller", "folder-games")
folder("cloud", "folder-cloud")
folder("star", "folder-favorites folder-orion")
tile("places", "diagram-3-fill", "network-workgroup network-server")
tile("places", "trash3", "user-trash emptytrash gnome-fs-trash-empty gnome-stock-trash")
tile("places", "trash3-fill", "user-trash-full gnome-fs-trash-full")

# the programs of the system
tile("apps", "terminal-fill", "utilities-terminal terminal lxterminal gnome-terminal org.gnome.Terminal org.gnome.Console "
     "org.gnome.Ptyxis org.xfce.terminal org.xfce.terminalemulator xfce4-terminal konsole org.kde.konsole qterminal "
     "mate-terminal utilities-x-terminal xterm xterm-color debian-xterm uxterm foot")
tile("apps", "folder-fill", "system-file-manager file-manager org.gnome.Nautilus org.xfce.thunar Thunar thunar pcmanfm "
     "pcmanfm-qt org.kde.dolphin caja nemo org.xfce.filemanager")
tile("apps", "globe2", "web-browser internet-web-browser browser gnome-web-browser")
tile("apps", "pencil-square", "accessories-text-editor text-editor org.xfce.mousepad leafpad org.gnome.TextEditor "
     "org.gnome.gedit gedit pluma kwrite org.kde.kwrite featherpad xed mousepad")
tile("apps", "calculator-fill", "accessories-calculator calc galculator gnome-calculator org.gnome.Calculator kcalc org.kde.kcalc mate-calc")
tile("apps", "activity", "utilities-system-monitor gnome-monitor org.gnome.SystemMonitor gnome-system-monitor "
     "org.xfce.taskmanager lxtask htop btop org.kde.plasma-systemmonitor mate-system-monitor")
tile("apps", "image", "eom eog org.gnome.eog org.gnome.Loupe accessories-image-viewer image-viewer gwenview "
     "org.kde.gwenview org.xfce.ristretto ristretto gpicview lximage-qt viewnior")
tile("apps", "file-earmark-text-fill", "org.gnome.Evince evince org.gnome.Papers accessories-document-viewer okular "
     "org.kde.okular atril xreader qpdfview")
tile("apps", "archive-fill", "xarchiver org.gnome.FileRoller file-roller ark org.kde.ark engrampa lxqt-archiver utilities-file-archiver")
tile("apps", "patch-check-fill", "rp-prefapps")
tile("apps", "bookshelf", "bookshelf rp-bookshelf magpi")
tile("apps", "book-half", "userguide")
tile("apps", "clipboard2-pulse-fill", "agnostics")
tile("apps", "box-seam-fill", "system-software-install pi-packages synaptic gpk-application")
tile("apps", "bag-fill", "org.gnome.Software plasmadiscover software-store software-center")
tile("apps", "arrow-repeat", "system-software-update update-manager")
tile("apps", "life-preserver", "help-browser gnome-help yelp org.gnome.Yelp system-help khelpcenter")
tile("apps", "fonts", "accessories-character-map gnome-character-map gucharmap org.gnome.Characters "
     "org.gnome.font-viewer preferences-desktop-font fontforge-viewer")
tile("apps", "translate", "accessories-dictionary org.gnome.Dictionary")
tile("apps", "list-ul", "menu-edit alacarte menulibre lxmenu-editor")
tile("apps", "envelope-fill", "mail claws-mail internet-mail kmail")
tile("apps", "universal-access-circle", "preferences-desktop-accessibility access accessibility-directory gnome-settings-accessibility-technologies")
tile("apps", "filetype-py", "python python3 idle idle3")
tile("apps", "sliders", "multimedia-volume-control gnome-mixer multimedia volume-knob pavucontrol org.pulseaudio.pavucontrol preferences-desktop-sound")
tile("apps", "palette-fill", "preferences-desktop-theme gnome-settings-theme style nwg-look")
tile("apps", "display", "appset-desktop")
tile("apps", "window-dock", "appset-dock")
tile("apps", "window", "appset-taskbar")
tile("apps", "usb-plug-fill", "rc-gui-interfaces")
tile("apps", "globe-americas", "rc-gui-localisation preferences-desktop-locale")
tile("apps", "gear-fill", "org.gnome.Settings gnome-control-center preferences-system systemsettings org.xfce.settings.manager lxqt-config cinnamon-settings")
tile("apps", "gear-wide-connected", "orion-settings", 32)
tile("apps", "sliders", "org.gnome.tweaks", 32)
tile("apps", "images", "orion-wallpapers preferences-desktop-wallpaper org.xfce.xfdesktop")
tile("apps", None, "orion-tile")
tile("apps", "hdd-fill", "org.gnome.DiskUtility gnome-disks")
tile("apps", "pie-chart-fill", "baobab org.gnome.baobab org.gnome.Baobab filelight")
tile("apps", "journal-text", "org.gnome.Logs logview")
tile("apps", "calendar3", "office-calendar org.gnome.Calendar orage")
tile("apps", "clock-fill", "org.gnome.clocks preferences-system-time")
tile("apps", "cloud-sun-fill", "org.gnome.Weather weather")
tile("apps", "map-fill", "org.gnome.Maps")
tile("apps", "person-lines-fill", "org.gnome.Contacts x-office-address-book")
tile("apps", "music-note-beamed", "multimedia-audio-player org.gnome.Music")
tile("apps", "play-btn-fill", "multimedia-video-player org.gnome.Totem org.gnome.Showtime totem parole org.xfce.parole")
tile("apps", "camera-fill", "org.gnome.Cheese org.gnome.Snapshot cheese accessories-camera kamoso")
tile("apps", "upc-scan", "org.gnome.SimpleScan simple-scan")
tile("apps", "crop", "applets-screenshooter org.gnome.Screenshot org.xfce.screenshooter spectacle org.kde.spectacle screengrab")
tile("apps", "key-fill", "org.gnome.seahorse.Application seahorse password-manager")
tile("apps", "puzzle-fill", "org.gnome.Extensions")
tile("apps", "pc-display-horizontal", "preferences-desktop-remote-desktop org.gnome.Connections remote-desktop")
tile("apps", "globe", "preferences-system-network org.gnome.nm-connection-editor")
tile("apps", "people-fill", "preferences-desktop-user system-users config-users")
tile("apps", "bell-fill", "preferences-desktop-notification org.xfce.notification")
tile("apps", "lock-fill", "preferences-desktop-screensaver org.xfce.ScreenSaver preferences-system-privacy system-lock-screen-app")
tile("apps", "battery-charging", "org.xfce.powermanager xfce4-power-manager preferences-system-power")
tile("apps", "bluetooth", "preferences-system-bluetooth blueman")
tile("apps", "window-stack", "preferences-system-windows org.xfce.xfwm4 org.xfce.workspaces")
sign("apps", "keyboard", "squeekboard onboard-panel input-keyboard-panel")

# menu groups, and the pages of the Control Centre
tile("categories", "code-slash", "applications-development gnome-devel package_development")
tile("categories", "mortarboard-fill", "applications-engineering applications-education")
tile("categories", "lightbulb-fill", "applications-science")
tile("categories", "briefcase-fill", "applications-office gnome-applications package_office")
tile("categories", "globe2", "applications-internet gnome-globe package_network stock_internet")
tile("categories", "collection-play-fill", "applications-multimedia gnome-multimedia package_multimedia")
tile("categories", "brush-fill", "applications-graphics gnome-graphics package_graphics")
tile("categories", "controller", "applications-games gnome-joystick package_games")
tile("categories", "grid-fill", "applications-other gnome-other applications-all")
tile("categories", "gear-wide-connected", "applications-system gnome-system package_system")
tile("categories", "tools", "applications-accessories gnome-util package_utilities")
tile("categories", "arrow-counterclockwise", "applications-utilities")
tile("categories", "gear-fill", "preferences-desktop gnome-control-center gnome-settings gtk-preferences")
tile("categories", "keyboard-fill", "preferences-desktop-peripherals input_devices_settings")

# devices
tile("devices", "pc-display", "computer gnome-dev-computer gnome-fs-client system")
tile("devices", "display-fill", "video-display")
tile("devices", "keyboard-fill", "input-keyboard keyboard")
tile("devices", "mouse-fill", "input-mouse mouse")
tile("devices", "controller", "input-gaming")
tile("devices", "tablet-fill", "input-tablet tablet")
tile("devices", "printer-fill", "printer printer-network i-network-printer")
tile("devices", "hdd-fill", "drive-harddisk drive-harddisk-system")
tile("devices", "device-ssd-fill", "drive-harddisk-solidstate")
tile("devices", "usb-drive-fill", "drive-removable-media drive-removable-media-usb drive-harddisk-usb")
tile("devices", "sd-card-fill", "media-removable media-flash media-flash-sd-mmc")
tile("devices", "disc-fill", "media-optical drive-optical")
tile("devices", "phone-fill", "phone stock_cell-phone")
tile("devices", "speaker-fill", "audio-card audio-speakers")
tile("devices", "headphones", "audio-headset audio-headphones")
tile("devices", "camera-fill", "camera-photo")
tile("devices", "camera-video-fill", "camera-web camera-video")
tile("devices", "battery-half", "battery")

# files
sheet(None, "text-x-preview gnome-fs-regular gtk-file file empty misc unknown application-octet-stream")
sheet("file-text", "text-x-generic ascii txt txt2 gnome-mime-text mime_ascii package_editors text-plain text-x-log")
sheet("layout-text-window", "text-x-generic-template template_source x-office-document-template")
sheet("terminal", "text-x-script shellscript stock_script gnome-mime-application-x-shellscript gnome-mime-text-x-csh "
      "gnome-mime-text-x-sh gnome-mime-text-x-zsh gnome-mime-application-x-perl")
sheet("globe2", "text-html html www gnome-mime-text-html gnome-mime-application-xhtml+xml gnome-mime-application-x-php "
      "gnome-mime-text-vnd.wap.wml gnome-mime-application-vnd.oasis.opendocument.text-web")
sheet("image", "image-x-generic image gnome-mime-image gnome-mime-application-x-killustrator")
sheet("music-note-beamed", "audio-x-generic sound gnome-mime-audio gnome-mime-application-ogg")
sheet("film", "video-x-generic video gnome-mime-video gnome-mime-application-vnd.rn-realmedia "
      "gnome-mime-application-vnd.rn-realmedia-secure gnome-mime-application-vnd.rn-realmedia-vbr gnome-mime-application-x-shockwave-flash")
sheet("archive", "package-x-generic package tar tgz folder_tar gnome-package " + " ".join(
    "gnome-mime-application-" + n for n in "x-7z-compressed x-archive x-arj x-bzip x-bzip-compressed-tar x-compress "
    "x-compressed-tar x-cpio x-cpio-compressed x-gzip x-jar x-lha x-lhz x-lzma x-lzma-compressed-tar x-rar x-stuffit "
    "x-tar x-tarz zip".split()))
sheet("box-seam", "deb gnome-mime-application-x-deb gnome-mime-application-x-rpm")
sheet("file-richtext", "x-office-document document wordprocessing package_wordprocessing " + " ".join(
    "gnome-mime-application-" + n for n in "msword pdf postscript rtf vnd.oasis.opendocument.text vnd.stardivision.writer "
    "vnd.sun.xml.writer wordperfect x-abiword x-applix-word x-dvi x-gzpostscript x-kword x-scribus x-tex".split()))
sheet("table", "x-office-spreadsheet x-office-spreadsheet-template")
sheet("easel", "x-office-presentation x-office-presentation-template")
sheet("vector-pen", "x-office-drawing x-office-drawing-template")
sheet("calendar3", "x-office-calendar")
sheet("fonts", "font-x-generic " + " ".join("gnome-mime-application-x-font-" + n for n in
      "afm bdf linux-psf pcf sunos-news ttf".split()) + " gnome-mime-x-font-afm")
sheet("puzzle", "application-x-addon")
sheet("gear", "application-x-executable binary exec gnome-fs-executable gnome-mime-application-x-executable "
      "gnome-mime-application-x-ms-dos-executable application-x-sharedlib application-x-desktop application-x-appimage")
sheet("disc", "application-x-cd-image application-x-iso9660-image application-x-raw-disk-image application-vnd.efi.iso application-vnd.efi.img")
sheet("shield-lock", "application-certificate application-pgp-keys application-pgp-encrypted")
lettered("PDF", "application-pdf")
lettered("PY", "text-x-python text-x-python3 application-x-python-bytecode gnome-mime-text-x-python gnome-mime-application-x-python-bytecode")
lettered("SH", "application-x-shellscript")
lettered("C", "text-x-csrc")
lettered("H", "text-x-chdr text-x-c++hdr")
lettered("C++", "text-x-c++src")
lettered("RS", "text-rust text-x-rust")
lettered("GO", "text-x-go")
lettered("JAVA", "text-x-java")
lettered("JS", "application-javascript text-javascript application-x-javascript")
lettered("TS", "application-typescript text-x-typescript")
lettered("CSS", "text-css")
lettered("MD", "text-markdown text-x-markdown")
lettered("JSON", "application-json")
lettered("YAML", "application-yaml application-x-yaml")
lettered("TOML", "application-toml")
lettered("XML", "application-xml text-xml")
lettered("SQL", "application-sql text-x-sql")
lettered("DART", "application-vnd.dart text-x-dart")
lettered("DEB", "application-vnd.debian.binary-package application-x-deb")
lettered("RPM", "application-x-rpm")
lettered("APK", "application-vnd.android.package-archive")
lettered("STL", "model-stl model-x.stl-ascii model-x.stl-binary application-sla")
lettered("SVG", "image-svg+xml")

# the bar at the top
FULL = ("wifi", .26)
level("status", "network-wireless-connected-00 nm-signal-00", FULL)
level("status", "network-wireless-connected-25 nm-signal-25", FULL, ("wifi-dot", 1))
level("status", "network-wireless-connected-50 nm-signal-50", FULL, ("wifi-1", 1))
level("status", "network-wireless-connected-75 nm-signal-75", FULL, ("wifi-2", 1))
level("status", "network-wireless-connected-100 nm-signal-100 nm-adhoc nm-device-wireless", ("wifi", 1))
level("status", "network-idle connect_established gnome-netstatus-idle", ("ethernet", .55))
level("status", "network-transmit-receive nm-device-wired connect_creating gnome-netstatus-txrx", ("ethernet", 1))
level("status", "network-transmit gnome-netstatus-tx", ("ethernet", .8))
level("status", "network-receive gnome-netstatus-rx", ("ethernet", .66))
level("status", "network-offline nm-no-connection connect_no gnome-netstatus-disconn", ("wifi-off", .7))
put("status", "network-vpn-lock nm-vpn-active-lock", I.corner("shield-lock-fill", ACCENT))
level("status", "nm-device-wwan", ("reception-4", 1))
sign("status", "lock-fill", "network-wireless-encrypted nm-secure-lock", 13)
sign("status", "exclamation-triangle", "nm-insecure-warn", 14, WARN)
sign("status", "broadcast", "network-wireless-hotspot")
put("status", "network-5g", I.word_sign(letters("5"), ))
put("status", "network-6g", I.word_sign(letters("6")))
sign("status", "bluetooth", "bluetooth")
sign("status", "bluetooth", "bluetooth-active", 16, ACCENT)
level("status", "bluetooth-inactive", ("bluetooth", .38))
sign("status", "link-45deg", "bluetooth-online", 16, ACCENT)
level("status", "bluetooth-offline", ("link-45deg", .4))
level("status", "audio-volume-high stock_volume stock_volume-max", ("volume-up", 1))
level("status", "audio-volume-medium stock_volume-med", ("volume-up", 1, (1, 2)), ("volume-up", .26, (0,)))
level("status", "audio-volume-low stock_volume-min", ("volume-up", 1, (2,)), ("volume-up", .26, (0, 1)))
level("status", "audio-volume-silent stock_volume-0", ("volume-up", .26, (0, 1)), ("volume-up", .6, (2,)))
level("status", "audio-volume-muted stock_volume-mute", ("volume-mute", .7))
sign("status", "mic", "audio-input-microphone microphone-sensitivity-high")
level("status", "audio-input-mic-muted microphone-sensitivity-muted", ("mic-mute", .7))
sign("status", "cloud-arrow-down", "update-avail software-update-available", 16, ACCENT)
sign("status", "eject", "plugin-eject")
sign("status", "lightning-charge", "under-volt", 16, WARN)

# messages
tile("status", "question-lg", "dialog-question", 32, ACCENT)
tile("status", "info-lg", "dialog-information dialog-info", 34, ACCENT)
tile("status", "exclamation-triangle-fill", "dialog-warning", 28, WARN)
tile("status", "x-octagon-fill", "dialog-error", 28, BAD)
tile("status", "key-fill", "dialog-password")
tile("status", "check-lg", "dialog-ok-apply", 32, GOOD)
tile("status", "person-fill", "avatar-default", 36)
sign("status", "image", "image-missing", 13, "#8d8d96")
sign("status", "three-dots", "image-loading", 13, "#8d8d96")

# what one can do
tile("actions", "box-arrow-in-right", "system-run gnome-run gtk-execute")
tile("actions", "power", "system-shutdown gnome-shutdown")
tile("actions", "box-arrow-right", "system-log-out gnome-logout gnome-session-logout")
tile("actions", "arrow-clockwise", "system-reboot system-restart")
tile("actions", "lock-fill", "system-lock-screen")
tile("actions", "moon-fill", "system-suspend system-hibernate")
tile("actions", "person-fill", "system-switch-user")
for drawing, names in {
    "arrow-left": "go-previous", "arrow-right": "go-next", "arrow-up": "go-up", "arrow-down": "go-down", "house": "go-home",
    "chevron-bar-up": "go-top", "chevron-bar-down": "go-bottom", "chevron-bar-left": "go-first", "chevron-bar-right": "go-last",
    "box-arrow-in-right": "go-jump", "window-plus": "fm-new window-new", "plus-square": "tab-new", "folder-plus": "folder-new",
    "grid": "fm-icons view-grid", "list-ul": "fm-details view-list", "eject": "media-eject player-eject",
    "copy": "edit-copy gtk-copy", "clipboard": "edit-paste gtk-paste", "scissors": "edit-cut gtk-cut", "trash3": "edit-delete user-trash-action",
    "search": "edit-find system-search filefind find gnome-searchtool gtk-find search stock_search",
    "folder2-open": "document-open", "floppy": "document-save", "save2": "document-save-as", "file-earmark-plus": "document-new",
    "file-earmark-ruled": "document-page-setup", "printer": "document-print", "arrow-counterclockwise": "document-revert edit-undo",
    "arrow-clockwise": "edit-redo view-refresh", "backspace": "edit-clear", "info-circle": "help-about", "x-lg": "window-close gtk-close document-close",
    "box-arrow-right": "application-exit", "plus-lg": "list-add", "dash-lg": "list-remove", "zoom-in": "zoom-in", "zoom-out": "zoom-out",
    "aspect-ratio": "zoom-fit-best", "arrows-fullscreen": "zoom-original view-fullscreen", "layout-sidebar": "view-sidetree sidebar-show",
    "funnel": "view-filter", "sort-down": "view-sort-ascending", "sort-up": "view-sort-descending", "arrow-left-right": "gtk-convert",
    "eyedropper": "gtk-select-color", "arrow-90deg-left": "object-rotate-left", "arrow-90deg-right": "object-rotate-right",
    "stop-circle": "process-stop", "check-lg": "dialog-ok object-select", "x-circle": "dialog-cancel", "pencil": "document-edit",
    "sliders": "document-properties configure", "play": "media-playback-start", "pause": "media-playback-pause", "stop": "media-playback-stop",
    "skip-end": "media-skip-forward", "skip-start": "media-skip-backward", "nut": "geany-build", "floppy2": "geany-save-all",
    "file-zip": "xarchiver-add", "box-arrow-up": "xarchiver-extract",
}.items():
    sign("actions", drawing, names)

emblem("arrow-up-right", "emblem-symbolic-link")
emblem("check-lg", "emblem-default emblem-ok-symbolic-badge", GOOD)
emblem("lock-fill", "emblem-readonly")
emblem("x-lg", "emblem-unreadable", BAD)
emblem("exclamation-lg", "emblem-important", WARN)
emblem("people-fill", "emblem-shared")
emblem("arrow-repeat", "emblem-synchronizing")

# LibreOffice, which the stock theme dresses as well
for part, drawing in {"writer": "file-text-fill", "calc": "table", "impress": "easel-fill", "draw": "vector-pen",
                      "base": "database-fill", "math": "plus-slash-minus"}.items():
    tile("apps", drawing, f"libreoffice-{part} libreoffice{part}")
tile("apps", "files", "libreoffice-main libreoffice-startcenter libreoffice")

INDEX = """[Icon Theme]
Name=Orion
Comment=Slate, a hairline of light, and the star
Inherits=PiXtrix,Adwaita,AdwaitaLegacy,breeze-dark,hicolor
Example=folder
FollowsColorScheme=false
Directories={}
"""


def main():
    used = I.used
    if "--check" in sys.argv:
        print(len(icons), "icons,", len(used), "signs")
        return
    wanted = set()
    for key, drawing in icons.items():
        path = os.path.join(OUT, "scalable", key + ".svg")
        wanted.add(os.path.normcase(path))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(drawing)
    contexts = sorted({k.split("/")[0] for k in icons})
    for context in contexts:
        folder_ = os.path.join(OUT, "scalable", context)
        for name in os.listdir(folder_):
            if name.endswith(".svg") and os.path.normcase(os.path.join(folder_, name)) not in wanted:
                os.unlink(os.path.join(folder_, name))
    title = {"apps": "Applications", "mimetypes": "MimeTypes"}
    with open(os.path.join(OUT, "index.theme"), "w", encoding="utf-8", newline="\n") as f:
        f.write(INDEX.format(",".join("scalable/" + c for c in contexts)))
        for c in contexts:
            f.write(f"\n[scalable/{c}]\nSize=48\nMinSize=8\nMaxSize=512\nType=Scalable\nContext={title.get(c, c.capitalize())}\n")
    print(len(icons), "icons in", len(contexts), "groups,", len(used), "signs")


if __name__ == "__main__":
    main()
