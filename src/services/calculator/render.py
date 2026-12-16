"""The PNG drawing of a construction: the picture the bot sends with a calculator lead and the CRM's "Rasmni yuklab
olish". It copies the SVG of static/js/calc.js (draw(), leafMarkup(), symbol(), handle(), dimLine()) part by part:
the same profile widths (frame 60 mm, half an impost 40 mm, sash 55 mm overlapping the frame by 10 mm), the same
leaf rectangles (schema.walk), the same opening symbols (dashed lines from the two hinge-side corners to the middle
of the handle side; a tilt from the two bottom corners to the top middle; tilt-turn both), the same handles (a
window sash: a small rounded bar in the middle of its handle side, a "tilt" sash: at the top; a door leaf: a lever
1000 mm above its bottom) and the same dimension chains (total width above, total height on the left, the parts'
widths under and heights on the right when there is more than one part). Only sizes and labels: never a price.

Drawn at 2x and scaled down (Pillow's lines are not anti-aliased), then stored as a 64-colour PNG: about 20-40 KB.
The font is Pillow's built-in scalable one (ImageFont.load_default(size=...), Pillow >= 10.1): no font files. It
has no "×" or "–" glyph, so the picture writes "140 x 200" (NO_GLYPH)."""
import io
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from src.services.calculator import schema
from src.services.calculator.geometry import panel_height

FRAME, IMPOST, SASH, OVERLAP = 60, 40, 55, 10  # mm, as calc.js
MARGIN = 90  # px around the drawing for the dimension lines
FOOTER = 56  # px under the bottom margin for the label line
MAX_HEIGHT = 1500  # px: a tall door is scaled down so the picture stays readable on a phone
SUPER = 2  # drawn at 2x, then scaled down (anti-aliasing)

WHITE = (255, 255, 255)
INK = (23, 33, 40)  # --color-ink oklch(24% 0.02 240)
MUTED = (76, 87, 95)  # --color-muted oklch(45% 0.02 240)
GLASS = (208, 237, 250)  # --cz-glass oklch(93% 0.035 225)
PANEL = (212, 216, 219)  # --cz-panel oklch(88% 0.006 240)
HATCH = (159, 166, 171)  # MUTED at 45 % on PANEL (.cz-hatch opacity)
PROFILE = WHITE  # --cz-profile: the card colour

# the built-in font has no glyph for these: the closest ASCII one is drawn instead of an empty box
NO_GLYPH = str.maketrans({"×": "x", "–": "-", "—": "-", "ʻ": "'", "ʼ": "'", "‘": "'", "`": "'"})

# any limits pass: a stored lead is drawn even after the admin changed the calculator's limits
ANY_SIZE = schema.Limits(min_side=1, max_width=10 ** 6, max_height=10 ** 6, min_leaf=1)


@lru_cache(maxsize=8)
def font(size):
    return ImageFont.load_default(size=size)


def as_construction(construction):
    if isinstance(construction, schema.Construction):
        return construction
    return schema.validate(construction, ANY_SIZE)


def dashed_line(draw, start, end, *, dash, gap, fill, width):
    """A straight dashed line (Pillow has none): dash/gap in pixels along the line."""
    (x1, y1), (x2, y2) = start, end
    length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
    if not length:
        return
    dx, dy = (x2 - x1) / length, (y2 - y1) / length
    at = 0.0
    while at < length:
        stop = min(at + dash, length)
        draw.line([(x1 + dx * at, y1 + dy * at), (x1 + dx * stop, y1 + dy * stop)], fill=fill, width=width)
        at = stop + gap


class Canvas:
    """Millimetre coordinates of the construction -> pixels of the (super-sampled) image."""

    def __init__(self, c, width_px):
        self.c = c
        drawing_w = width_px - 2 * MARGIN
        drawing_h = MAX_HEIGHT - 2 * MARGIN - FOOTER
        self.k = min(drawing_w / c.width, drawing_h / c.height)  # px per mm
        self.s = 1 / self.k  # mm per px: calc.js's "s" (its handle and label sizes depend on it)
        self.width = width_px
        self.height = round(c.height * self.k) + 2 * MARGIN + FOOTER
        self.left = (width_px - c.width * self.k) / 2
        self.top = MARGIN
        self.image = Image.new("RGB", (self.width * SUPER, self.height * SUPER), WHITE)
        self.draw = ImageDraw.Draw(self.image)

    def px(self, x, y):
        return ((self.left + x * self.k) * SUPER, (self.top + y * self.k) * SUPER)

    def rect(self, x, y, w, h, fill, outline=INK, line=1.0):
        if w <= 0 or h <= 0:
            return
        x1, y1 = self.px(x, y)
        x2, y2 = self.px(x + w, y + h)
        self.draw.rectangle([x1, y1, x2, y2], fill=fill, outline=outline, width=max(1, round(line * SUPER)))

    def pill(self, x, y, w, h):
        x1, y1 = self.px(x, y)
        x2, y2 = self.px(x + w, y + h)
        self.draw.rounded_rectangle([x1, y1, x2, y2], radius=min(x2 - x1, y2 - y1) / 2, fill=INK)

    def dashed(self, points):
        pixels = [self.px(x, y) for x, y in points]
        for start, end in zip(pixels, pixels[1:]):
            dashed_line(self.draw, start, end, dash=7 * SUPER, gap=5 * SUPER, fill=INK, width=round(1.25 * SUPER))

    def line_px(self, x1, y1, x2, y2, color=MUTED, width=1):
        self.draw.line([(x1 * SUPER, y1 * SUPER), (x2 * SUPER, y2 * SUPER)], fill=color, width=width * SUPER)

    def text_px(self, x, y, value, size, color=MUTED, rotate=False, halo=None):
        """Text centred on (x, y) in output pixels; rotate: read from bottom to top (the SVG's rotate(-90))."""
        face = font(size * SUPER)
        value = value.translate(NO_GLYPH)
        box = face.getbbox(value)
        w, h = box[2] - box[0], box[3] - box[1]
        pad = 4 * SUPER
        piece = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
        ImageDraw.Draw(piece).text((pad - box[0], pad - box[1]), value, font=face, fill=color,
                                   stroke_width=2 * SUPER if halo else 0, stroke_fill=halo)
        if rotate:
            piece = piece.rotate(90, expand=True)
        self.image.paste(piece, (round(x * SUPER - piece.width / 2), round(y * SUPER - piece.height / 2)), piece)


def symbol(cv, open_, x, y, w, h):
    left, turn = open_.endswith("_left"), open_ not in ("fixed", "tilt")
    if turn:
        hinge, handle_x = (x, x + w) if left else (x + w, x)
        cv.dashed([(hinge, y), (handle_x, y + h / 2), (hinge, y + h)])
    if open_ == "tilt" or open_.startswith("tilt_turn"):
        cv.dashed([(x, y + h), (x + w / 2, y), (x + w, y + h)])


def handle(cv, open_, sash, leaf_bottom):
    s = cv.s
    t, length, left = max(26, 4 * s), max(110, 15 * s), open_.endswith("_left")
    sx, sy, sw, sh = sash
    hx = sx + sw - SASH / 2 if left else sx + SASH / 2
    if open_ == "tilt":
        cv.pill(sx + sw / 2 - length / 2, sy + SASH / 2 - t / 2, length, t)
    elif open_ in schema.DOOR_OPENS:
        hy = leaf_bottom - 1000 if sh > 1400 else sy + sh / 2
        plate, lever = max(200, 24 * s), max(150, 18 * s)  # the lever points to the middle of the leaf
        cv.pill(hx - t / 2, hy - plate / 2, t, plate)
        cv.pill(hx - lever if left else hx, hy - t / 2, lever, t)
    else:
        cv.pill(hx - t / 2, sy + sh / 2 - length / 2, t, length)


def hatched(cv, x, y, w, h):
    """The panel: grey with 45° lines every 9 px (the SVG pattern)."""
    cv.rect(x, y, w, h, PANEL)
    x1, y1 = cv.px(x, y)
    x2, y2 = cv.px(x + w, y + h)
    step = 9 * SUPER * 2 ** 0.5
    inner = cv.image.crop((round(x1) + 1, round(y1) + 1, round(x2) - 1, round(y2) - 1))
    if inner.width <= 0 or inner.height <= 0:
        return
    pen = ImageDraw.Draw(inner)
    offset = -inner.height
    while offset < inner.width:
        pen.line([(offset, inner.height), (offset + inner.height, 0)], fill=HATCH, width=SUPER)
        offset += step
    cv.image.paste(inner, (round(x1) + 1, round(y1) + 1))


def leaf(cv, x, y, w, h, item):
    c = cv.c
    left = FRAME if x == 0 else IMPOST
    right = FRAME if x + w == c.width else IMPOST
    top = FRAME if y == 0 else IMPOST
    bottom = FRAME if y + h == c.height else IMPOST
    gx, gy, gw, gh = x + left, y + top, w - left - right, h - top - bottom
    sash = None
    if item.open != "fixed":
        sash = (gx - OVERLAP, gy - OVERLAP, gw + 2 * OVERLAP, gh + 2 * OVERLAP)
        cv.rect(*sash, PROFILE, line=1.5)
        gx, gy, gw, gh = sash[0] + SASH, sash[1] + SASH, sash[2] - 2 * SASH, sash[3] - 2 * SASH
    if item.fill == "glass":
        cv.rect(gx, gy, gw, gh, GLASS)
    elif item.fill == "panel":
        hatched(cv, gx, gy, gw, gh)
    else:
        cut = y + h - panel_height(h)
        cv.rect(gx, gy, gw, cut - 25 - gy, GLASS)
        hatched(cv, gx, cut + 25, gw, gy + gh - cut - 25)
    symbol(cv, item.open, gx, gy, gw, gh)
    if sash is not None:
        handle(cv, item.open, sash, y + h)
    return gx, gy, gw, gh


def size_label(cv, x, w, glass, mm_w, mm_h):
    """The part's "70 × 140" near the bottom of its glass, when it fits (calc.js: two lines when narrow)."""
    gx, gy, gw, gh = glass
    one, size = f"{schema.cm(mm_w)} × {schema.cm(mm_h)}", 15
    room = gw * cv.k - 8
    cx = cv.left + (x + w / 2) * cv.k
    bottom = cv.top + (gy + gh) * cv.k
    if room >= len(one) * 8:
        cv.text_px(cx, bottom - 14, one, size, INK, halo=GLASS)
    elif room >= 34:
        cv.text_px(cx, bottom - 32, schema.cm(mm_w), size, INK, halo=GLASS)
        cv.text_px(cx, bottom - 14, f"× {schema.cm(mm_h)}", size, INK, halo=GLASS)


def edges(items, pos, size):
    return sorted({item[pos] for item in items} | {item[pos] + item[size] for item in items})


def dim_chain(cv, stops, at, vertical, gap):
    """A dimension chain in output pixels: the line at `at`, a tick at every stop, one label per segment."""
    tick, size = 6, 20
    for index, stop in enumerate(stops):
        p = (cv.top if vertical else cv.left) + stop * cv.k
        if vertical:
            cv.line_px(at - tick, p, at + tick, p)
        else:
            cv.line_px(p, at - tick, p, at + tick)
        if index:
            prev = (cv.top if vertical else cv.left) + stops[index - 1] * cv.k
            label = schema.cm(stop - stops[index - 1])
            if vertical:
                cv.line_px(at, prev, at, p)
                cv.text_px(at + gap, (prev + p) / 2, label, size, rotate=True)
            else:
                cv.line_px(prev, at, p, at)
                cv.text_px((prev + p) / 2, at + gap, label, size)


def render_png(construction, *, width_px=1000, label="") -> bytes:
    """PNG bytes of the construction (a schema.Construction or its JSON). label: the footer's model name (the
    ready model's name, else the kind)."""
    c = as_construction(construction)
    cv = Canvas(c, width_px)
    cv.rect(0, 0, c.width, c.height, PROFILE, line=2.5)
    rows = [item for item in schema.walk(c.root, 0, 0, c.width, c.height) if isinstance(item[5], schema.Leaf)]
    for _path, x, y, w, h, item in rows:
        glass = leaf(cv, x, y, w, h, item)
        size_label(cv, x, w, glass, w, h)
    for _path, x, y, w, h, split in c.splits():
        at = 0
        for size in split.sizes[:-1]:
            at += size
            if split.dir == "v":
                p = x + at
                a, b = y + (FRAME if y == 0 else 0), y + h - (FRAME if y + h == c.height else 0)
                cv.rect(p - IMPOST, a, 2 * IMPOST, b - a, PROFILE, line=1.5)
            else:
                p = y + at
                a, b = x + (FRAME if x == 0 else 0), x + w - (FRAME if x + w == c.width else 0)
                cv.rect(a, p - IMPOST, b - a, 2 * IMPOST, PROFILE, line=1.5)
    cv.rect(0, 0, c.width, c.height, None, line=2.5)  # the frame's outline over the imposts' ends

    leaves = [{"x": x, "y": y, "w": w, "h": h} for _p, x, y, w, h, _i in rows]
    bottom = edges([lf for lf in leaves if lf["y"] + lf["h"] == c.height], "x", "w")
    right = edges([lf for lf in leaves if lf["x"] + lf["w"] == c.width], "y", "h")
    frame_left, frame_right = cv.left, cv.left + c.width * cv.k
    frame_top, frame_bottom = cv.top, cv.top + c.height * cv.k
    dim_chain(cv, [0, c.width], frame_top - 36, False, -18)
    dim_chain(cv, [0, c.height], frame_left - 40, True, -20)
    if len(bottom) > 2:
        dim_chain(cv, bottom, frame_bottom + 30, False, 20)
    if len(right) > 2:
        dim_chain(cv, right, frame_right + 34, True, 22)

    title = label or schema.KINDS[c.kind]
    footer = f"{title} · {schema.cm(c.width)} × {schema.cm(c.height)} sm · {c.qty} dona"
    cv.text_px(cv.width / 2, cv.height - FOOTER / 2 - 4, footer, 24, INK)

    image = cv.image.resize((cv.width, cv.height), Image.BOX)
    image = image.quantize(colors=64, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()
