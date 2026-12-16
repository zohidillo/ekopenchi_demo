"""src/services/calculator/render.py: every valid shared fixture and default template renders to a PNG of the
expected size, the door handle is on the correct side, and one drawing takes well under a second."""
import io
import json
import time
from pathlib import Path

from django.test import SimpleTestCase, TestCase
from PIL import Image

import src.core.models as core_models
from src.services.calculator import render, schema

FIXTURES = Path(schema.__file__).resolve().parent / "fixtures"
DOOR = {"v": 1, "kind": "door", "width": 900, "height": 2000, "qty": 1,
        "root": {"t": "leaf", "open": "door_left", "fill": "glass"}}


def opened(png):
    return Image.open(io.BytesIO(png)).convert("RGB")


def dark(pixel):
    return sum(pixel) < 200  # the handle is INK (23, 33, 40); glass, profile and the background are light


class RenderFixturesTests(SimpleTestCase):
    def test_every_valid_fixture_renders(self):
        cases = [json.loads(path.read_text()) for path in sorted(FIXTURES.glob("*.json"))]
        valid = [case for case in cases if not case.get("error")]
        self.assertGreaterEqual(len(valid), 10)
        for case in valid:
            construction = schema.validate(case["construction"])
            png = render.render_png(construction, label=case["name"])
            self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
            canvas = render.Canvas(construction, 1000)
            self.assertEqual(opened(png).size, (1000, canvas.height), case["name"])
            self.assertLess(len(png), 150 * 1024, case["name"])

    def test_json_and_width(self):
        png = render.render_png(DOOR, width_px=600)
        self.assertEqual(opened(png).size[0], 600)

    def door_handle(self, open_):
        data = dict(DOOR, root={"t": "leaf", "open": open_, "fill": "glass"})
        construction = schema.validate(data)
        canvas = render.Canvas(construction, 1000)
        image = opened(render.render_png(construction))
        # calc.js handle(): the plate stands SASH/2 inside the sash on the handle side, 1000 mm above the bottom
        sash_x, sash_w = render.FRAME - render.OVERLAP, 900 - 2 * render.FRAME + 2 * render.OVERLAP
        right_x = sash_x + sash_w - render.SASH / 2
        left_x = sash_x + render.SASH / 2
        y = 2000 - 1000 + 60  # a little below the lever, on the plate

        def pixel(x_mm):
            return image.getpixel((round(canvas.left + x_mm * canvas.k), round(canvas.top + y * canvas.k)))
        return pixel(right_x), pixel(left_x)

    def test_door_left_has_its_handle_on_the_right(self):
        right, left = self.door_handle("door_left")
        self.assertTrue(dark(right), right)
        self.assertFalse(dark(left), left)

    def test_door_right_has_its_handle_on_the_left(self):
        right, left = self.door_handle("door_right")
        self.assertFalse(dark(right), right)
        self.assertTrue(dark(left), left)

    def test_no_price_on_the_picture_inputs(self):
        # render_png takes only the construction and a label: nothing else can reach the picture
        self.assertEqual(render.render_png.__code__.co_varnames[:render.render_png.__code__.co_argcount +
                                                               render.render_png.__code__.co_kwonlyargcount],
                         ("construction", "width_px", "label"))

    def test_speed(self):
        construction = schema.validate(json.loads((FIXTURES / "template_8.json").read_text())["construction"])
        render.render_png(construction)  # the font is loaded once per process
        timings = []
        for _ in range(3):  # the best of three: a parallel test run shares the CPU
            started = time.perf_counter()
            render.render_png(construction)
            timings.append(time.perf_counter() - started)
        self.assertLess(min(timings), 0.3, f"{min(timings) * 1000:.0f} ms")  # ~100-150 ms on the dev machine


class RenderDefaultTemplatesTests(TestCase):
    def test_default_templates(self):
        templates = list(core_models.CalcTemplate.objects.all())
        self.assertEqual(len(templates), 8)  # 0022_calculator_defaults
        for template in templates:
            png = render.render_png(template.structure, label=template.name)
            self.assertEqual(opened(png).size[0], 1000)
            self.assertLess(len(png), 150 * 1024)
