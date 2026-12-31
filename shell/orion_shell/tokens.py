"""Colours, sizes and timings."""

# Surfaces, from the page to things that float above it
BG = "#09090b"
BG2 = "#0f0f12"
CARD = "#111115"
RAISED = "#16161c"
SELECT = "#1a2535"

# Text
TEXT = "#f4f4f5"
MUTED = "#9a9aa3"
DIM = "#71717a"
FAINT = "#3f3f46"

# The accent is starlight: a hairline, a dot, a 10 % wash. Never a large solid fill.
ACCENT = "#a8ccd8"
ACCENT2 = "#7cb8ce"

# Status, pulled towards the neutral ramp
GOOD = "#9dbfab"
WARN = "#cdb98a"
BAD = "#cf9a9a"

BORDER = (1, 1, 1, .06)
BORDER_SOFT = (1, 1, 1, .10)
BORDER_ACCENT = (160 / 255, 210 / 255, 230 / 255, .20)

SERIF = "Orion Display"
SANS = "Orion Sans"
MONO = "Orion Mono"

# Radii
R_TAG, R_SMALL, R_BUTTON, R_CARD, R_LARGE = 2, 8, 10, 12, 14

# Motion in milliseconds; the curve is cubic-bezier(.22, 1, .36, 1)
FAST, MEDIUM, SLOW = 200, 300, 420

# The four-point star in a box of 256
STAR = ((128, 2), (153.6, 102.4), (254, 128), (153.6, 153.6), (128, 254), (102.4, 153.6), (2, 128), (102.4, 102.4))


def rgb(colour):
    """'#a8ccd8' -> (r, g, b) from 0 to 1."""
    return tuple(int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))


def rgba(colour, alpha=1.0):
    """'#a8ccd8', .1 -> (r, g, b, a) for cairo."""
    return rgb(colour) + (alpha,)


def css(colour, alpha):
    """'#a8ccd8', .1 -> 'rgba(168,204,216,0.1)' for a style sheet."""
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha:g})"
