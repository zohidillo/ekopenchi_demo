"""The construction format of the door and window calculator: what the browser sends and what CalcTemplate stores.

All sizes are integers in millimetres (the page shows centimetres). A construction is
    {"v": 1, "kind": "door", "width": 900, "height": 1900, "qty": 1, "root": <node>}
and a node is either a leaf {"t": "leaf", "open": ..., "fill": ...} or a split
{"t": "split", "dir": "v" | "h", "sizes": [...], "items": [<node>, ...]} with 2-4 items whose sizes add up exactly to
the parent's size along the split axis ("v": the parts stand side by side, "h": they are stacked).

These rules are mirrored, message for message, in static/js/calc-model.js; the shared cases in fixtures/*.json are
checked by both (test_calculator_estimator.py and tools/test_calc_model.mjs). The checks run in one fixed pre-order
walk so both sides report the same first error with the same path ("root.items[1]")."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Tuple, Union

VERSION = 1
KINDS = {"window": "Deraza", "door": "Eshik", "balcony": "Balkon bloki"}
OPENS = {
    "fixed": "Ochilmaydi",
    "turn_left": "Oshiq-moshig'i chapda, o'ngdan ochiladi",
    "turn_right": "Oshiq-moshig'i o'ngda, chapdan ochiladi",
    "tilt_turn_left": "Ochiladi va qiyalaydi (oshiq-moshig'i chapda)",
    "tilt_turn_right": "Ochiladi va qiyalaydi (oshiq-moshig'i o'ngda)",
    "tilt": "Fortochka (tepadan qiyalaydi)",
    "door_left": "Eshik, oshiq-moshig'i chapda",
    "door_right": "Eshik, oshiq-moshig'i o'ngda",
}
FILLS = {"glass": "Oyna", "panel": "Panel", "half_panel": "Pasti panel"}
DOOR_OPENS = ("door_left", "door_right")
TURN_OPENS = ("turn_left", "turn_right", "tilt_turn_left", "tilt_turn_right")
DOOR_KINDS = ("door", "balcony")
SPLIT_DIRS = ("v", "h")

MAX_DEPTH = 3  # nested split levels: the root split is level 1
MAX_LEAVES = 8
MIN_ITEMS, MAX_ITEMS = 2, 4
MIN_QTY, MAX_QTY = 1, 20
HALF_PANEL_MAX_MM = 700  # the panel of a "half_panel" door leaf: min(700, leaf height // 2)

TOP_KEYS = ("v", "kind", "width", "height", "qty", "root")
SPLIT_KEYS = ("t", "dir", "sizes", "items")
LEAF_KEYS = ("t", "open", "fill")

E_OBJECT = "Ma'lumot noto'g'ri: obyekt kutilgan."
E_UNKNOWN = "Noma'lum maydon: {key}."
E_MISSING = "\"{key}\" maydoni yo'q."
E_VERSION = "Format versiyasi noto'g'ri (v = 1 bo'lishi kerak)."
E_KIND = "Turi noto'g'ri: deraza, eshik yoki balkon bloki bo'lsin."
E_INTEGER = "O'lcham butun son (mm) bo'lsin."
E_WIDTH = "Eni {low}–{high} sm oralig'ida bo'lsin."
E_HEIGHT = "Bo'yi {low}–{high} sm oralig'ida bo'lsin."
E_QTY = "Soni 1 dan 20 gacha bo'lsin."
E_NODE = "Bo'lak turi noto'g'ri."
E_DIR = "Bo'linish yo'nalishi noto'g'ri (v yoki h)."
E_ITEMS = "Bo'lak 2–4 qismga bo'linadi."
E_SIZES_COUNT = "Qismlar o'lchami soni qismlar soniga teng bo'lsin."
E_SIZES_SUM_V = "Qismlar eni yig'indisi {total} sm bo'lishi kerak (hozir {actual} sm)."
E_SIZES_SUM_H = "Qismlar bo'yi yig'indisi {total} sm bo'lishi kerak (hozir {actual} sm)."
E_DEPTH = "Bo'lish chuqurligi 3 darajadan oshmasin."
E_LEAVES = "Bo'laklar soni 8 tadan oshmasin."
E_LEAF_SMALL = "Har bir bo'lakning eni va bo'yi kamida {low} sm bo'lsin."
E_OPEN = "Ochilish turi noto'g'ri."
E_FILL = "To'ldirish turi noto'g'ri."
E_DOOR_KIND = "Eshik tabaqasi faqat eshik yoki balkon blokida bo'ladi."
E_DOOR_BOTTOM = "Eshik tabaqasi pastgacha tushishi kerak (pastki qismda bo'lsin)."
E_PANEL_KIND = "Panel faqat eshik yoki balkon blokida bo'ladi."
E_HALF_PANEL = "\"Pasti panel\" faqat eshik tabaqasida bo'ladi."


class ConstructionError(ValueError):
    """An Uzbek message for the visitor and the path of the offending part ("root.items[1]", "width")."""

    def __init__(self, message, path=""):
        super().__init__(message)
        self.message = message
        self.path = path


@dataclass(frozen=True)
class Limits:
    min_side: int = 300
    max_width: int = 3500
    max_height: int = 2800
    min_leaf: int = 300

    @classmethod
    def of(cls, settings):
        """Limits from SiteSettings (calc_* fields); Limits stay as they are; None gives the defaults."""
        if settings is None or isinstance(settings, cls):
            return settings or cls()
        return cls(settings.calc_min_side_mm, settings.calc_max_width_mm, settings.calc_max_height_mm,
                   settings.calc_min_leaf_mm)


@dataclass(frozen=True)
class Leaf:
    open: str
    fill: str

    @property
    def is_door(self):
        return self.open in DOOR_OPENS


@dataclass(frozen=True)
class Split:
    dir: str
    sizes: Tuple[int, ...]
    items: Tuple[Union["Split", Leaf], ...]


@dataclass(frozen=True)
class Construction:
    kind: str
    width: int
    height: int
    qty: int
    root: Union[Split, Leaf]

    def leaves(self):
        """[(path, x, y, w, h, leaf)] in millimetres, left to right and top to bottom (pre-order)."""
        return [item for item in walk(self.root, 0, 0, self.width, self.height) if isinstance(item[5], Leaf)]

    def splits(self):
        """[(path, x, y, w, h, split)] for every split, outermost first."""
        return [item for item in walk(self.root, 0, 0, self.width, self.height) if isinstance(item[5], Split)]


def walk(node, x, y, w, h, path="root"):
    yield path, x, y, w, h, node
    if isinstance(node, Split):
        offset = 0
        for index, (size, item) in enumerate(zip(node.sizes, node.items)):
            if node.dir == "v":
                yield from walk(item, x + offset, y, size, h, f"{path}.items[{index}]")
            else:
                yield from walk(item, x, y + offset, w, size, f"{path}.items[{index}]")
            offset += size


def cm(mm):
    """900 -> "90", 905 -> "90.5": sizes in messages are in centimetres, like the inputs."""
    return str(mm // 10) if mm % 10 == 0 else format(Decimal(mm) / 10, "f")


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def is_choice(value, options):
    return isinstance(value, str) and value in options


def _object(data, path, keys):
    if not isinstance(data, dict):
        raise ConstructionError(E_OBJECT, path)
    for key in data:
        if key not in keys:
            raise ConstructionError(E_UNKNOWN.format(key=key), f"{path}.{key}" if path else str(key))
    for key in keys:
        if key not in data:
            raise ConstructionError(E_MISSING.format(key=key), f"{path}.{key}" if path else key)


class _Validator:
    def __init__(self, kind, height, limits):
        self.kind = kind
        self.height = height
        self.limits = limits
        self.leaf_count = 0

    def node(self, data, path, x, y, w, h, depth):
        if not isinstance(data, dict):
            raise ConstructionError(E_OBJECT, path)
        node_type = data.get("t")
        if node_type == "split":
            return self.split(data, path, x, y, w, h, depth + 1)
        if node_type == "leaf":
            return self.leaf(data, path, y, w, h)
        raise ConstructionError(E_NODE, path)

    def split(self, data, path, x, y, w, h, depth):
        _object(data, path, SPLIT_KEYS)
        if depth > MAX_DEPTH:
            raise ConstructionError(E_DEPTH, path)
        direction = data["dir"]
        if not is_choice(direction, SPLIT_DIRS):
            raise ConstructionError(E_DIR, f"{path}.dir")
        items, sizes = data["items"], data["sizes"]
        if not isinstance(items, list) or not MIN_ITEMS <= len(items) <= MAX_ITEMS:
            raise ConstructionError(E_ITEMS, f"{path}.items")
        if not isinstance(sizes, list) or len(sizes) != len(items):
            raise ConstructionError(E_SIZES_COUNT, f"{path}.sizes")
        for index, size in enumerate(sizes):
            if not is_int(size):
                raise ConstructionError(E_INTEGER, f"{path}.sizes[{index}]")
        total = w if direction == "v" else h
        if sum(sizes) != total:
            message = E_SIZES_SUM_V if direction == "v" else E_SIZES_SUM_H
            raise ConstructionError(message.format(total=cm(total), actual=cm(sum(sizes))), f"{path}.sizes")
        nodes, offset = [], 0
        for index, (size, item) in enumerate(zip(sizes, items)):
            item_path = f"{path}.items[{index}]"
            if direction == "v":
                nodes.append(self.node(item, item_path, x + offset, y, size, h, depth))
            else:
                nodes.append(self.node(item, item_path, x, y + offset, w, size, depth))
            offset += size
        return Split(direction, tuple(sizes), tuple(nodes))

    def leaf(self, data, path, y, w, h):
        _object(data, path, LEAF_KEYS)
        self.leaf_count += 1
        if self.leaf_count > MAX_LEAVES:
            raise ConstructionError(E_LEAVES, path)
        if min(w, h) < self.limits.min_leaf:
            raise ConstructionError(E_LEAF_SMALL.format(low=cm(self.limits.min_leaf)), path)
        open_, fill = data["open"], data["fill"]
        if not is_choice(open_, OPENS):
            raise ConstructionError(E_OPEN, f"{path}.open")
        if not is_choice(fill, FILLS):
            raise ConstructionError(E_FILL, f"{path}.fill")
        if open_ in DOOR_OPENS:
            if self.kind not in DOOR_KINDS:
                raise ConstructionError(E_DOOR_KIND, f"{path}.open")
            if y + h != self.height:
                raise ConstructionError(E_DOOR_BOTTOM, f"{path}.open")
        if fill == "panel" and self.kind not in DOOR_KINDS:
            raise ConstructionError(E_PANEL_KIND, f"{path}.fill")
        if fill == "half_panel" and open_ not in DOOR_OPENS:
            raise ConstructionError(E_HALF_PANEL, f"{path}.fill")
        return Leaf(open_, fill)


def validate(data, settings=None) -> Construction:
    """The checked construction, or ConstructionError(message_uz, path). settings: SiteSettings, Limits or None."""
    limits = Limits.of(settings)
    _object(data, "", TOP_KEYS)
    if data["v"] != VERSION or not is_int(data["v"]):
        raise ConstructionError(E_VERSION, "v")
    kind = data["kind"]
    if not is_choice(kind, KINDS):
        raise ConstructionError(E_KIND, "kind")
    width, height, qty = data["width"], data["height"], data["qty"]
    if not is_int(width):
        raise ConstructionError(E_INTEGER, "width")
    if not limits.min_side <= width <= limits.max_width:
        raise ConstructionError(E_WIDTH.format(low=cm(limits.min_side), high=cm(limits.max_width)), "width")
    if not is_int(height):
        raise ConstructionError(E_INTEGER, "height")
    if not limits.min_side <= height <= limits.max_height:
        raise ConstructionError(E_HEIGHT.format(low=cm(limits.min_side), high=cm(limits.max_height)), "height")
    if not is_int(qty) or not MIN_QTY <= qty <= MAX_QTY:
        raise ConstructionError(E_QTY, "qty")
    root = _Validator(kind, height, limits).node(data["root"], "root", 0, 0, width, height, 0)
    return Construction(kind, width, height, qty, root)


def to_data(construction: Construction):
    """The JSON form of a checked construction (the inverse of validate)."""
    def node(item):
        if isinstance(item, Leaf):
            return {"t": "leaf", "open": item.open, "fill": item.fill}
        return {"t": "split", "dir": item.dir, "sizes": list(item.sizes), "items": [node(i) for i in item.items]}

    return {"v": VERSION, "kind": construction.kind, "width": construction.width, "height": construction.height,
            "qty": construction.qty, "root": node(construction.root)}
