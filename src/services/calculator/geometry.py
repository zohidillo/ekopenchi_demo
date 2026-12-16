"""Material quantities of ONE item of a checked construction (qty is applied by pricing.py).

Everything is summed in integer millimetres (mm, mm²) and converted once at the end: lengths to metres and areas
to square metres as Decimal quantised to 0.001. The keys are exactly CalcQuantity's choices."""
from decimal import ROUND_HALF_UP, Decimal

from src.services.calculator.schema import DOOR_OPENS, HALF_PANEL_MAX_MM, TURN_OPENS

STEP = Decimal("0.001")
MM_PER_M = Decimal(1000)
MM2_PER_M2 = Decimal(1_000_000)


def metres(mm):
    return (Decimal(mm) / MM_PER_M).quantize(STEP, rounding=ROUND_HALF_UP)


def square_metres(mm2):
    return (Decimal(mm2) / MM2_PER_M2).quantize(STEP, rounding=ROUND_HALF_UP)


def panel_height(leaf_height):
    """The panel of a "half_panel" door leaf: min(700, half the leaf height) mm, at the bottom of the leaf."""
    return min(HALF_PANEL_MAX_MM, leaf_height // 2)


def _area(width, height, inset):
    return max(0, width - 2 * inset) * max(0, height - 2 * inset)


def measure(construction, settings):
    """{"frame_length_m": Decimal("5.600"), ...} for one item. settings: SiteSettings (calc_glass_inset_mm)."""
    inset = settings.calc_glass_inset_mm
    width, height = construction.width, construction.height
    frame = 2 * (width + height)
    impost = 0
    for _path, _x, _y, w, h, split in construction.splits():
        impost += (len(split.items) - 1) * (h if split.dir == "v" else w)

    window_sash = door_sash = glass = panel = bead = 0
    turn = tilt = doors = 0
    for _path, _x, _y, w, h, leaf in construction.leaves():
        perimeter = 2 * (w + h)
        if leaf.open in DOOR_OPENS:
            door_sash += perimeter
            doors += 1
        elif leaf.open != "fixed":
            window_sash += perimeter
        if leaf.open in TURN_OPENS:
            turn += 1
        elif leaf.open == "tilt":
            tilt += 1
        if leaf.fill == "glass":
            glass += _area(w, h, inset)
        elif leaf.fill == "panel":
            panel += _area(w, h, inset)
        else:  # half_panel: glass on top, the panel at the bottom of the same leaf
            bottom = panel_height(h)
            glass += _area(w, h - bottom, inset)
            panel += _area(w, bottom, inset)
        bead += 2 * (max(0, w - 2 * inset) + max(0, h - 2 * inset))

    return {
        "frame_length_m": metres(frame),
        "impost_length_m": metres(impost),
        "window_sash_length_m": metres(window_sash),
        "door_sash_length_m": metres(door_sash),
        "profile_total_length_m": metres(frame + impost + window_sash + door_sash),
        "glass_area_m2": square_metres(glass),
        "panel_area_m2": square_metres(panel),
        "seal_length_m": metres(frame + window_sash + door_sash),
        "bead_length_m": metres(bead),
        "turn_sash_count": Decimal(turn),
        "tilt_sash_count": Decimal(tilt),
        "door_leaf_count": Decimal(doors),
        "item_count": Decimal(1),
        "area_m2": square_metres(width * height),
    }
