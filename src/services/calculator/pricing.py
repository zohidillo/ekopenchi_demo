"""Backend price estimate: geometry -> material quantities -> whole bars -> so'm -> markup -> rounding.

The visitor only ever gets the final rounded price (src/apps/public/calculator.py); the material lines,
quantities, unit prices and the markup are for the admin's "Sinab ko'rish" page (detailed=True).

Price of a CRM product (the rule of the sale form): a sale line picks a warehouse row and takes its sell_price
(DocOrderItem.save). Purchases keep one row per product and add stock to Warehouse.objects.filter(product=...)
.first(), the newest row by added_at (Warehouse.Meta.ordering); when a product has several rows the calculator uses
that same row (newest added_at, then the highest id). Stock is not looked at: an estimate is not a sale. A price of
0 counts as "no price".

Configuration: at most 3 queries (settings, active lines with their products, the warehouse prices of those
products in one DISTINCT ON query); test_calculator_estimator.py asserts it."""
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Dict, List, Optional

import src.core.models as core_models
import src.documents.models as document_models
from src.services.calculator import geometry
from src.services.daily_summary import format_sum

NOT_CONFIGURED = "not_configured"
HUNDRED = Decimal(100)
MONEY = Decimal("0.01")
QUANTITY = Decimal("0.001")


@dataclass
class LinePart:
    """One material line inside a priced group (two lines share a group when they use the same product)."""

    name: str
    key: str
    key_label: str
    quantity: Decimal  # one item, before factor, qty and waste
    factor: Decimal
    waste_percent: Decimal
    raw_total: Decimal  # quantity × factor × qty × (1 + waste / 100)


@dataclass
class Line:
    """A priced group: one CRM product with one bar length, or one manual line."""

    name: str
    source: str  # "product" | "manual"
    parts: List[LinePart]
    raw_total: Decimal
    unit_length_m: Optional[Decimal]
    pieces: Optional[int]
    unit_price: Optional[Decimal]
    cost: Decimal = Decimal(0)


@dataclass
class Estimate:
    ok: bool
    price: Optional[int] = None
    reason: str = ""
    lines: List[Line] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)  # names of the applicable lines without a price
    subtotal: Decimal = Decimal(0)
    markup_percent: Decimal = Decimal(0)
    markup_amount: Decimal = Decimal(0)
    total: Decimal = Decimal(0)

    @property
    def price_text(self):
        return f"{format_sum(self.price)} so'm" if self.price is not None else ""


@dataclass
class Config:
    site: "core_models.SiteSettings"
    components: list
    prices: Dict[int, Decimal]


def product_prices(product_ids) -> Dict[int, Decimal]:
    """{product_id: sell_price} by the rule above, in one query; products without a warehouse row are missing."""
    product_ids = {pk for pk in product_ids if pk}
    if not product_ids:
        return {}
    rows = (document_models.Warehouse.objects.filter(product_id__in=product_ids)
            .order_by("product_id", "-added_at", "-id").distinct("product_id")
            .values_list("product_id", "sell_price"))
    return {product_id: Decimal(price or 0) for product_id, price in rows}


def load_config(kind=None, site=None) -> Config:
    """Active lines (only those of `kind` when given) with their product prices."""
    site = site or core_models.SiteSettings.get_solo()
    components = core_models.CalcComponent.objects.filter(is_active=True).select_related("product")
    if kind:
        components = components.filter(kinds__contains=[kind])
    components = list(components.order_by("group", "position", "id"))
    product = core_models.CalcComponent.PriceSource.PRODUCT
    prices = product_prices(c.product_id for c in components if c.price_source == product)
    return Config(site, components, prices)


def unit_price(component, prices) -> Optional[Decimal]:
    """The line's price per unit (per bar when unit_length_m is set), or None when it has none (0 counts as none)."""
    if component.price_source == core_models.CalcComponent.PriceSource.PRODUCT:
        price = prices.get(component.product_id) if component.product_id else None
    else:
        price = component.manual_price
    return price if price is not None and price > 0 else None


def round_up(value, step):
    """ceil(value / step) × step as an int (step >= 1)."""
    step = Decimal(max(1, int(step or 1)))
    return int((Decimal(value) / step).to_integral_value(rounding=ROUND_CEILING) * step)


def estimate(construction, *, detailed=False, site=None, config=None) -> Estimate:
    """The rounded price of `construction` (schema.Construction); Estimate(ok=False, reason="not_configured") when
    no active line applies or an applicable one has no price (never a partial price). detailed=True keeps the lines
    and the markup for the admin."""
    config = config or load_config(construction.kind, site)
    site = config.site
    components = [c for c in config.components if construction.kind in (c.kinds or [])]
    missing = [c.name for c in components if unit_price(c, config.prices) is None]
    if not components or missing:
        return Estimate(ok=False, reason=NOT_CONFIGURED, missing=missing if detailed else [])

    quantities = geometry.measure(construction, site)
    labels = dict(core_models.CalcQuantity.choices)
    groups: Dict[tuple, Line] = {}
    for component in components:
        quantity = quantities[component.quantity_key]
        raw = quantity * component.factor * construction.qty * (1 + component.waste_percent / HUNDRED)
        part = LinePart(component.name, component.quantity_key, labels.get(component.quantity_key, ""), quantity,
                        component.factor, component.waste_percent, raw)
        if component.price_source == core_models.CalcComponent.PriceSource.PRODUCT:
            key = ("product", component.product_id, component.unit_length_m)
            source = "product"
        else:
            key = ("manual", component.pk)
            source = "manual"
        line = groups.get(key)
        if line is None:
            groups[key] = Line(component.name, source, [part], raw, component.unit_length_m, None,
                               unit_price(component, config.prices))
        else:
            line.name = f"{line.name} + {component.name}"
            line.parts.append(part)
            line.raw_total += raw

    subtotal = Decimal(0)
    for line in groups.values():
        if line.unit_length_m:
            line.pieces = int((line.raw_total / line.unit_length_m).to_integral_value(rounding=ROUND_CEILING))
            line.cost = (line.pieces * line.unit_price).quantize(MONEY, rounding=ROUND_HALF_UP)
        else:
            line.cost = (line.raw_total * line.unit_price).quantize(MONEY, rounding=ROUND_HALF_UP)
        subtotal += line.cost

    markup_percent = site.calc_markup_percent
    markup_amount = (subtotal * markup_percent / HUNDRED).quantize(MONEY, rounding=ROUND_HALF_UP)
    total = subtotal + markup_amount
    result = Estimate(ok=True, price=round_up(total, site.calc_round_to))
    if detailed:
        for line in groups.values():
            line.raw_total = line.raw_total.quantize(QUANTITY, rounding=ROUND_HALF_UP)
            for part in line.parts:
                part.raw_total = part.raw_total.quantize(QUANTITY, rounding=ROUND_HALF_UP)
        result.lines = list(groups.values())
        result.subtotal, result.markup_percent = subtotal, markup_percent
        result.markup_amount, result.total = markup_amount, total
    return result


def readiness(site=None):
    """The "Tayyorlik" checklist of the admin page: [(ok, title, problems)] where problems are
    [(text, url)] links to fix. The calculator may be switched on only when every item is ok. 3 queries
    (plus the settings when not given)."""
    site = site or core_models.SiteSettings.get_solo()
    config = load_config(site=site)
    kinds = core_models.KIND_CHOICES
    product = core_models.CalcComponent.PriceSource.PRODUCT
    url = "/site/calculator/components/{}/update/".format

    no_lines = [label for kind, label in kinds if not any(kind in c.kinds for c in config.components)]
    no_price = [(f"{c.name}: narx kiritilmagan", url(c.pk)) for c in config.components
                if (c.price_source == product and not c.product_id)
                or (c.price_source != product and not (c.manual_price or 0) > 0)]
    no_stock_price = [(f"{c.name}: \"{c.product.name}\" omborda sotish narxi yo'q", url(c.pk))
                      for c in config.components
                      if c.price_source == product and c.product_id and unit_price(c, config.prices) is None]
    active_kinds = set(core_models.CalcTemplate.objects.filter(is_active=True).values_list("kind", flat=True)
                       .order_by().distinct())
    no_templates = [label for kind, label in kinds if kind not in active_kinds]
    return [
        (not no_lines, "Har bir tur uchun kamida bitta faol material bor",
         [(f"{label}: faol material yo'q", "/site/calculator/components/") for label in no_lines]),
        (not no_price, "Har bir faol materialning narxi kiritilgan", no_price),
        (not no_templates, "Har bir tur uchun kamida bitta faol model bor",
         [(f"{label}: faol model yo'q", "/site/calculator/templates/") for label in no_templates]),
        (not no_stock_price, "Ishlatilgan CRM mahsulotlarining omborda sotish narxi bor", no_stock_price),
    ]
