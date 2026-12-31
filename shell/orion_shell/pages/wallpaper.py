"""The page Wallpaper: the wallpaper chooser as a part of the settings window."""
from ..chooser import Chooser

TITLE = "Wallpaper"
SIGN = "images"
NAMES = ("wallpaper.set", "wallpaper.file", "wallpaper.mode", "wallpaper.change", "wallpaper.folder")
WORDS = ("background desktop picture image photo own 4k deck 800x480 size download how it fills the screen fill fit stretch center tile "
         "change by itself every hour day login random slideshow folder add")
FILLS = True
FOOT = False


def build(core):
    return Chooser(core)
