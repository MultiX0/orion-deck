"""The page Launcher: over the whole screen or as a card, and the size of its icons."""
import cairo

from .. import tokens as T, ui
from . import Page, dash, gate, sheet, small_bar, stamp, tile, words

TITLE = "Launcher"
SIGN = "grid"
NAMES = ("launcher.style", "launcher.icons", "launcher.order")
WORDS = {
    "Style": "full screen panel card menu start app grid list",
    "Order": "category categories group sort alphabet names",
    "Icon size": "larger smaller big small programs",
    "Open the launcher": "try show menu super key",
}


def automatic(core):
    """The size that launcher.py picks by itself for this screen."""
    area, size = core.monitor().get_geometry(), core.config["look.size"] / 100
    if core.config["launcher.style"] == "panel":
        return round(28 * size / 2) * 2
    room = min(area.width * .6, area.height)
    return round((48 if room < 600 else 64 if room < 1000 else 72 if room < 1400 else 96) * size / 4) * 4


def programs(core, count):
    """What stands in the dock comes first, then all others."""
    first = [app for app in map(core.apps.by_id, core.apps.pinned(core.config)) if app]
    return (first + [app for app in core.apps.visible if app not in first])[:count]


def full(page, cr, w, h):
    """Rows of the launcher as large as they are on the screen."""
    core, scale, size = page.core, page.stage.get_scale_factor(), page.core.config["look.size"] / 100
    icon = page.value("launcher.icons") or automatic(core)
    cr.set_source_rgba(*T.rgba(T.BG, .86))
    cr.paint()
    wide = icon + 88 * size
    columns = max(2, int((w - 32) / wide))
    wide = (w - 32) / columns
    line = ui.layout("Orion", 13 * size).get_pixel_size()[1]
    high = icon + 4 + line + 34
    single = 22 + high + icon * .7 > h
    top = round((h - icon - 4 - line) / 2) if single else 22
    for n, app in enumerate(programs(core, columns if single else columns * 3)):
        x, y = round(16 + n % columns * wide), top + n // columns * high
        if y > h:
            break
        cr.set_source_surface(core.icons.app(app, icon, scale), x + round((wide - icon) / 2), y)
        cr.paint()
        name = app.get_display_name()
        words(cr, name, x + wide / 2, y + icon + 4 + line / 2, 13 * size, .5,
              width=min(wide - 16, ui.layout(name, 13 * size).get_pixel_size()[0] + 1))
    if not single:
        fade(cr, w, h)


def fade(cr, w, h, high=44):
    """The next row goes under in the dark, as it does in the launcher."""
    shade = cairo.LinearGradient(0, h - high, 0, h)
    shade.add_color_stop_rgba(0, *T.rgba(T.BG, 0))
    shade.add_color_stop_rgba(1, *T.rgba(T.BG, .96))
    cr.rectangle(0, h - high, w, high)
    cr.set_source(shade)
    cr.fill()


def panel(page, cr, w, h):
    """The card in its place beside the star, cut off at the edge of the picture."""
    core, scale, size = page.core, page.stage.get_scale_factor(), page.core.config["look.size"] / 100
    icon = min(page.value("launcher.icons"), 40) or automatic(core)
    left, top, wide = round((w - 400) / 2), 18, 400
    ui.plate(cr, left, top, wide, h, T.R_LARGE, .94)
    ui.rounded(cr, left + 12.5, top + 12.5, wide - 25, 39, T.R_BUTTON)
    cr.set_source_rgb(*T.rgb(T.CARD))
    cr.fill_preserve()
    cr.set_source_rgba(1, 1, 1, .08)
    cr.set_line_width(1)
    cr.stroke()
    cr.set_source_surface(ui.sign_surface("search", 15, scale, T.MUTED), left + 27, top + 24)
    cr.paint()
    words(cr, "Search programs", left + 52, top + 32, 14 * size, colour=T.DIM)
    line = round(max(icon + 12, 22 * size + 18))
    for n, app in enumerate(programs(core, 6)):
        y = top + 60 + n * line
        cr.set_source_surface(core.icons.app(app, icon, scale), left + 24, y + (line - icon) // 2)
        cr.paint()
        words(cr, app.get_display_name(), left + 24 + icon + 14, y + line / 2, 14 * size)


def full_picture(page):
    def paint(cr, w, h):
        stamp(cr, w, h)
        cr.set_source_rgba(*T.rgba(T.BG, .74))
        cr.paint()
        words(cr, "Orion", 14, 14, 11, family=T.SERIF)
        sheet(cr, round(w / 2) - 45, 8, 90, 12, 4, .9, .16, T.CARD)
        dash(cr, round(w / 2) - 38, 13, 24, 2, .3)
        columns = max(4, int((w - 40) / 44))
        gap = (w - 28) / columns
        for n in range(columns * 3):
            x, y = round(14 + (n % columns + .5) * gap), 32 + n // columns * 30
            if y + 20 < h - 14:
                tile(cr, x - 7, y, 14)
                dash(cr, x - 8, y + 18, 16, 2, .34)
        ui.star(cr, 18, h - 11, 9)
        for n in range(4):
            dash(cr, w - 18 - n * 11, h - 13, 5, 5, .5)
    return paint


def panel_picture(page):
    def paint(cr, w, h):
        gate(cr, 0, 0, w, h, 11)
        cr.clip()
        page.core.backdrop.paint(cr, w, h, "center", 0, .8)
        small_bar(cr, w, h, "top", 9)
        x, y, wide, high = 8, h - 98, 86, 90
        sheet(cr, x, y, wide, high, 5, .97, .26)
        sheet(cr, x + 6, y + 6, wide - 12, 11, 3, .9, .16, T.CARD)
        for n, part in enumerate((.62, .44, .70, .52)):
            tile(cr, x + 8, y + 23 + n * 13, 8)
            dash(cr, x + 21, y + 26 + n * 13, round((wide - 32) * part), 2, .42)
        ui.star(cr, x + 12, y + high - 9, 8)
        for n in range(3):
            dash(cr, x + wide - 13 - n * 9, y + high - 11, 4, 4, .5)
    return paint


def build(core):
    page = Page(core)

    def paint(cr, w, h):
        core.backdrop.paint(cr, w, h, "left", 1.0, .6)
        (full if page.value("launcher.style") == "full" else panel)(page, cr, w, h)
    page.set_stage(paint)
    page.section("Style", page.picks("launcher.style", (
        ("full", "Full screen", full_picture(page)), ("panel", "Card", panel_picture(page))), 220, 124, 2, {
            "full": "All programs over the whole screen.", "panel": "A list in a card beside the star."}))
    size = page.slider("launcher.icons", "Icon size", lambda v: "%d px" % v, automatic=lambda: automatic(core), step=4)
    order = page.segments("launcher.order", "Order", (("categories", "Categories"), ("names", "A to Z")))
    look = page.action("Open the launcher", "Open", lambda: opened())

    def opened():
        def ended(worked, _lines):
            look.say("" if worked else "It opens from the dock, and the dock is not running.")
        if not core.orion("menu", done=ended):
            ended(False, [])
    page.section("Programs", ui.card(size, order, look))
    return page
