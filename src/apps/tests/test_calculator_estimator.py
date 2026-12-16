"""Calculator backend: construction validation (schema.py and the shared fixtures), quantities (geometry.py) and the
price (pricing.py): bars per CRM product, waste, qty, markup, rounding, "not configured" and the query budget.
Every expected number is worked out by hand in the comment next to it."""
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.test import TestCase
from django.utils import timezone

import src.core.models as core_models
import src.documents.models as document_models
from src.services.calculator import geometry, pricing, schema

FIXTURES = Path(schema.__file__).resolve().parent / "fixtures"
ALL_KINDS = ["window", "door", "balcony"]


def leaf(open_="fixed", fill="glass"):
    return {"t": "leaf", "open": open_, "fill": fill}


def split(direction, sizes, items):
    return {"t": "split", "dir": direction, "sizes": sizes, "items": items}


def data(kind="window", width=1000, height=1000, root=None, qty=1):
    return {"v": 1, "kind": kind, "width": width, "height": height, "qty": qty, "root": root or leaf()}


def build(**kwargs):
    return schema.validate(data(**kwargs))


def product_with_price(name, price):
    product = core_models.Product.objects.create(name=name)
    document_models.Warehouse.objects.create(product=product, quantity=Decimal("10"), sell_price=Decimal(price))
    return product


def line(name, key, *, product=None, price=None, unit_length=None, kinds=None, waste="0", factor="1", group="other"):
    return core_models.CalcComponent.objects.create(
        name=name, group=group, quantity_key=key, kinds=kinds or ALL_KINDS, factor=Decimal(factor),
        waste_percent=Decimal(waste), unit_length_m=Decimal(unit_length) if unit_length else None,
        price_source="product" if product else "manual", product=product,
        manual_price=Decimal(price) if price is not None else None, is_active=True)


class ValidationTests(TestCase):
    def assertError(self, message, path, **kwargs):
        with self.assertRaises(schema.ConstructionError) as caught:
            schema.validate(data(**{k: v for k, v in kwargs.items() if k in ("kind", "width", "height", "root", "qty")})
                            if "raw" not in kwargs else kwargs["raw"])
        self.assertEqual((caught.exception.message, caught.exception.path), (message, path))

    def test_each_rule_has_its_exact_message(self):
        self.assertError("Qismlar eni yig'indisi 90 sm bo'lishi kerak (hozir 85 sm).", "root.sizes", width=900,
                         root=split("v", [400, 450], [leaf(), leaf()]))
        self.assertError("Har bir bo'lakning eni va bo'yi kamida 30 sm bo'lsin.", "root.items[0]", width=900,
                         root=split("v", [250, 650], [leaf(), leaf()]))
        deep = split("v", [1000, 1000], [split("h", [1000, 1000], [split("v", [500, 500], [
            split("h", [500, 500], [leaf(), leaf()]), leaf()]), leaf()]), leaf()])
        self.assertError("Bo'lish chuqurligi 3 darajadan oshmasin.", "root.items[0].items[0].items[0]",
                         width=2000, height=2000, root=deep)
        column = split("h", [1200, 1200], [leaf(), leaf()])
        nine = split("v", [800] * 4, [column, column, column, split("h", [800] * 3, [leaf()] * 3)])
        self.assertError("Bo'laklar soni 8 tadan oshmasin.", "root.items[3].items[2]", width=3200, height=2400,
                         root=nine)
        self.assertError("Eshik tabaqasi faqat eshik yoki balkon blokida bo'ladi.", "root.open", height=2000,
                         root=leaf("door_left"))
        self.assertError("Eshik tabaqasi pastgacha tushishi kerak (pastki qismda bo'lsin).", "root.items[0].open",
                         kind="door", height=2000, root=split("h", [1500, 500], [leaf("door_left"), leaf()]))
        self.assertError("Panel faqat eshik yoki balkon blokida bo'ladi.", "root.fill", root=leaf(fill="panel"))
        self.assertError("Noma'lum maydon: color.", "color", raw=dict(data(), color="oq"))
        self.assertError("Soni 1 dan 20 gacha bo'lsin.", "qty", qty=0)
        self.assertError("Eni 30–350 sm oralig'ida bo'lsin.", "width", width=3600)
        self.assertError("\"Pasti panel\" faqat eshik tabaqasida bo'ladi.", "root.fill", kind="door",
                         root=leaf("fixed", "half_panel"))
        self.assertError("O'lcham butun son (mm) bo'lsin.", "width", width=True)
        self.assertError("Ochilish turi noto'g'ri.", "root.open", root=leaf(["fixed"]))
        self.assertError("Ma'lumot noto'g'ri: obyekt kutilgan.", "", raw=[1, 2])

    def test_limits_come_from_the_settings(self):
        site = core_models.SiteSettings.get_solo()
        site.calc_max_width_mm, site.calc_min_leaf_mm = 1200, 400
        with self.assertRaises(schema.ConstructionError) as caught:
            schema.validate(data(width=1300), site)
        self.assertEqual(caught.exception.message, "Eni 30–120 sm oralig'ida bo'lsin.")
        with self.assertRaises(schema.ConstructionError) as caught:
            schema.validate(data(root=split("v", [350, 650], [leaf(), leaf()])), site)
        self.assertEqual(caught.exception.message, "Har bir bo'lakning eni va bo'yi kamida 40 sm bo'lsin.")

    def test_shared_fixtures(self):
        """The same files are run through static/js/calc-model.js by tools/test_calc_model.mjs."""
        files = sorted(FIXTURES.glob("*.json"))
        self.assertGreaterEqual(len(files), 20)
        for path in files:
            case = json.loads(path.read_text(encoding="utf-8"))
            with self.subTest(path.name):
                if case["error"] is None:
                    construction = schema.validate(case["construction"])
                    self.assertEqual(schema.to_data(construction), case["construction"])
                else:
                    with self.assertRaises(schema.ConstructionError) as caught:
                        schema.validate(case["construction"])
                    self.assertEqual({"message": caught.exception.message, "path": caught.exception.path},
                                     case["error"])


class GeometryTests(TestCase):
    def setUp(self):
        self.site = core_models.SiteSettings.get_solo()  # glass inset 50 mm

    def test_d_window_fixed_and_tilt_turn(self):
        q = geometry.measure(build(width=1300, height=1400, root=split(
            "v", [650, 650], [leaf(), leaf("tilt_turn_right")])), self.site)
        self.assertEqual(q["frame_length_m"], Decimal("5.400"))  # 2 × (1.3 + 1.4)
        self.assertEqual(q["impost_length_m"], Decimal("1.400"))  # one vertical impost, 1.4 m high
        self.assertEqual(q["window_sash_length_m"], Decimal("4.100"))  # only the opening leaf: 2 × (0.65 + 1.4)
        self.assertEqual(q["turn_sash_count"], 1)
        self.assertEqual(q["tilt_sash_count"], 0)
        self.assertEqual(q["glass_area_m2"], Decimal("1.430"))  # 2 × (0.65 − 0.1) × (1.4 − 0.1) = 2 × 0.715
        self.assertEqual(q["bead_length_m"], Decimal("7.400"))  # 2 × 2 × (0.55 + 1.3)
        self.assertEqual(q["seal_length_m"], Decimal("9.500"))  # frame 5.4 + sash 4.1
        self.assertEqual(q["profile_total_length_m"], Decimal("10.900"))  # 5.4 + 1.4 + 4.1
        self.assertEqual(q["area_m2"], Decimal("1.820"))
        self.assertEqual(q["item_count"], 1)

    def test_f_double_door_and_half_panel(self):
        q = geometry.measure(build(kind="door", width=1400, height=2000, root=split(
            "v", [700, 700], [leaf("door_left", "half_panel"), leaf("door_right")])), self.site)
        self.assertEqual(q["door_leaf_count"], 2)
        self.assertEqual(q["door_sash_length_m"], Decimal("10.800"))  # 2 × 2 × (0.7 + 2.0)
        self.assertEqual(q["window_sash_length_m"], 0)
        # half panel: panel 700 mm (min(700, 1000)); glass part 1300 mm high
        self.assertEqual(q["panel_area_m2"], Decimal("0.360"))  # (0.7 − 0.1) × (0.7 − 0.1)
        self.assertEqual(q["glass_area_m2"], Decimal("1.860"))  # 0.6 × 1.2 + 0.6 × 1.9 = 0.72 + 1.14

    def test_tilt_and_nested_imposts(self):
        q = geometry.measure(build(width=1300, height=1400, root=split("v", [650, 650], [
            leaf(), split("h", [450, 950], [leaf("tilt"), leaf()])])), self.site)
        self.assertEqual(q["impost_length_m"], Decimal("2.050"))  # 1.4 (vertical) + 0.65 (horizontal)
        self.assertEqual(q["tilt_sash_count"], 1)
        self.assertEqual(q["window_sash_length_m"], Decimal("2.200"))  # 2 × (0.65 + 0.45)


class EstimateTests(TestCase):
    def setUp(self):
        self.site = core_models.SiteSettings.get_solo()  # markup 30 %, rounding up to 10 000
        self.frame = product_with_price("Rom profili", "210000")  # one 6 m bar

    def frame_line(self, **kwargs):
        return line("Rom profili", "frame_length_m", product=self.frame, unit_length="6", group="profile", **kwargs)

    def test_a_one_square_metre_window_is_one_bar(self):
        self.frame_line()
        result = pricing.estimate(build(), detailed=True)
        # frame 4 m -> ceil(4 / 6) = 1 bar × 210 000 = 210 000; +30 % = 273 000; up to 10 000 -> 280 000
        (frame,) = result.lines
        self.assertEqual((frame.raw_total, frame.pieces, frame.cost), (Decimal("4.000"), 1, Decimal("210000.00")))
        self.assertEqual((result.subtotal, result.markup_amount, result.total),
                         (Decimal("210000.00"), Decimal("63000.00"), Decimal("273000.00")))
        self.assertEqual(result.price, 280000)
        self.assertEqual(result.price_text, "280 000 so'm")

    def test_b_impost_of_another_product_is_one_more_bar(self):
        self.frame_line()
        impost = product_with_price("Impost profili", "150000")
        line("Impost", "impost_length_m", product=impost, unit_length="6", group="profile")
        result = pricing.estimate(build(root=split("v", [500, 500], [leaf(), leaf()])), detailed=True)
        # frame 4 m -> 1 bar (210 000) + impost 1 m -> 1 bar (150 000) = 360 000; +30 % = 468 000 -> 470 000
        self.assertEqual([(l.pieces, l.cost) for l in result.lines],
                         [(1, Decimal("210000.00")), (1, Decimal("150000.00"))])
        self.assertEqual(result.price, 470000)

    def test_c_impost_of_the_same_product_shares_the_bars(self):
        self.frame_line()
        line("Impost", "impost_length_m", product=self.frame, unit_length="6", group="profile")
        result = pricing.estimate(build(root=split("v", [500, 500], [leaf(), leaf()])), detailed=True)
        # frame 4 m + impost 1 m = 5 m of one product -> ceil(5 / 6) = 1 bar = 210 000; +30 % -> 280 000
        (group,) = result.lines
        self.assertEqual(group.name, "Rom profili + Impost")
        self.assertEqual([p.raw_total for p in group.parts], [Decimal("4.000"), Decimal("1.000")])
        self.assertEqual((group.raw_total, group.pieces), (Decimal("5.000"), 1))
        self.assertEqual(result.price, 280000)

    def test_e_waste_can_add_a_bar(self):
        door = build(kind="door", width=900, height=1900, root=leaf("door_left"))
        component = self.frame_line()
        result = pricing.estimate(door, detailed=True)
        # frame 2 × (0.9 + 1.9) = 5.6 m, 0 % waste -> ceil(5.6 / 6) = 1 bar -> 210 000 × 1.3 = 273 000 -> 280 000
        self.assertEqual((result.lines[0].raw_total, result.lines[0].pieces, result.price),
                         (Decimal("5.600"), 1, 280000))
        component.waste_percent = Decimal("10")
        component.save()
        result = pricing.estimate(door, detailed=True)
        # 5.6 × 1.1 = 6.16 m -> 2 bars = 420 000 × 1.3 = 546 000 -> 550 000: waste on bar profiles costs a bar
        self.assertEqual((result.lines[0].raw_total, result.lines[0].pieces, result.price),
                         (Decimal("6.160"), 2, 550000))

    def test_f_double_door_counts_two_door_fittings(self):
        line("Eshik furniturasi", "door_leaf_count", price="450000", kinds=["door", "balcony"], group="fittings")
        result = pricing.estimate(build(kind="door", width=1400, height=2000, root=split(
            "v", [700, 700], [leaf("door_left"), leaf("door_right")])), detailed=True)
        # 2 leaves × 450 000 = 900 000; +30 % = 1 170 000 (already a multiple of 10 000)
        self.assertEqual((result.lines[0].raw_total, result.price), (Decimal("2.000"), 1170000))

    def test_g_markup_and_rounding_come_from_the_settings(self):
        line("Oyna", "glass_area_m2", price="100000", group="glass")
        # glass (1.0 − 0.1)² = 0.81 m² × 100 000 = 81 000; +30 % = 105 300 -> up to 10 000 = 110 000
        self.assertEqual(pricing.estimate(build()).price, 110000)
        self.site.calc_markup_percent, self.site.calc_round_to = Decimal("0"), 1000
        self.site.save()
        # 81 000 + 0 % = 81 000, already a multiple of 1 000
        self.assertEqual(pricing.estimate(build()).price, 81000)
        self.site.calc_markup_percent, self.site.calc_round_to = Decimal("12.5"), 5000
        self.site.save()
        # 81 000 × 1.125 = 91 125 -> up to 5 000 = 95 000
        self.assertEqual(pricing.estimate(build()).price, 95000)

    def test_h_qty_multiplies_before_rounding_to_bars(self):
        self.frame_line()
        result = pricing.estimate(build(qty=3), detailed=True)
        # 3 × 4 m = 12 m -> 2 bars (not 3 × 1 bar) = 420 000 × 1.3 = 546 000 -> 550 000
        self.assertEqual((result.lines[0].raw_total, result.lines[0].pieces, result.price),
                         (Decimal("12.000"), 2, 550000))

    def test_i_a_line_without_price_stops_the_estimate(self):
        self.assertEqual(pricing.estimate(build()).reason, "not_configured")  # no active line at all
        self.frame_line()
        line("Oyna", "glass_area_m2", price="100000", group="glass")
        self.assertTrue(pricing.estimate(build()).ok)
        no_stock_price = product_with_price("Eshik profili", "0")
        line("Eshik profili", "door_sash_length_m", product=no_stock_price, unit_length="6", kinds=["door"])
        self.assertTrue(pricing.estimate(build()).ok)  # a door-only line does not apply to a window
        result = pricing.estimate(build(kind="door", width=900, height=2000, root=leaf("door_left")), detailed=True)
        self.assertEqual((result.ok, result.reason, result.price, result.lines), (False, "not_configured", None, []))
        self.assertEqual(result.missing, ["Eshik profili"])
        unknown = core_models.Product.objects.create(name="Omborda yo'q")
        line("Armatura", "profile_total_length_m", product=unknown)
        self.assertEqual(pricing.estimate(build()).reason, "not_configured")

    def test_inactive_lines_do_not_count(self):
        self.frame_line()
        glass = line("Oyna", "glass_area_m2", price="100000")
        core_models.CalcComponent.objects.filter(pk=glass.pk).update(is_active=False)
        self.assertEqual(pricing.estimate(build()).price, 280000)

    def test_j_configuration_takes_at_most_three_queries(self):
        self.frame_line()
        line("Oyna", "glass_area_m2", price="100000", group="glass")
        construction = build()
        with self.assertNumQueries(3):  # settings, active lines + products, warehouse prices
            self.assertTrue(pricing.estimate(construction, detailed=True).ok)
        with self.assertNumQueries(2):  # the page already has the settings
            self.assertTrue(pricing.estimate(construction, site=self.site).ok)

    def test_price_rule_uses_the_purchase_row_of_the_product(self):
        """Several warehouse rows: the one purchases add stock to (newest added_at), as in the sale form."""
        old = document_models.Warehouse.objects.get(product=self.frame)
        newer = document_models.Warehouse.objects.create(product=self.frame, sell_price=Decimal("240000"))
        document_models.Warehouse.objects.filter(pk=old.pk).update(added_at=timezone.now() - timedelta(days=30))
        self.assertEqual(pricing.product_prices([self.frame.pk]), {self.frame.pk: Decimal("240000.00")})
        self.assertEqual(document_models.Warehouse.objects.filter(product=self.frame).first(), newer)
        self.frame_line()
        # 1 bar × 240 000 × 1.3 = 312 000 -> 320 000
        self.assertEqual(pricing.estimate(build()).price, 320000)

    def test_readiness_lists_what_is_missing(self):
        checks = pricing.readiness(self.site)
        self.assertEqual([ok for ok, _title, _problems in checks], [False, True, True, True])
        self.assertEqual([text for text, _url in checks[0][2]],
                         ["Deraza: faol material yo'q", "Eshik: faol material yo'q", "Balkon bloki: faol material yo'q"])
        component = self.frame_line()
        core_models.CalcComponent.objects.filter(pk=component.pk).update(manual_price=None)
        no_price = product_with_price("Eshik profili", "0")
        door = line("Eshik profili", "door_sash_length_m", product=no_price, unit_length="6")
        core_models.CalcTemplate.objects.filter(kind="balcony").update(is_active=False)
        with self.assertNumQueries(3):  # lines + products, warehouse prices, template kinds
            checks = pricing.readiness(self.site)
        self.assertEqual([ok for ok, _title, _problems in checks], [True, True, False, False])
        self.assertEqual(checks[2][2], [("Balkon bloki: faol model yo'q", "/site/calculator/templates/")])
        self.assertEqual(checks[3][2], [("Eshik profili: \"Eshik profili\" omborda sotish narxi yo'q",
                                         f"/site/calculator/components/{door.pk}/update/")])
