import pathlib
import re

from django.contrib.auth import get_user_model

from src.apps.tests.base import WebFixtureTestCase

# fixed colours are forbidden in the UI: only DaisyUI tokens (bg-base-100, text-base-content, border-base-300, ...)
PALETTE = "white|black|gray|slate|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose"
FIXED_COLOUR = re.compile(
    rf"\b(?:bg|text|border|ring|outline|fill|stroke|from|via|to|divide|placeholder|decoration|shadow)-(?:{PALETTE})\b"
    r"|#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![\w-])"  # "#add-more" (an id) is not a colour
    r"|\brgba?\(|\bhsla?\(",
)


def ui_files():
    """Templates of the web UI and the page JS; templates/docs/ (the waybill PDF) is paper and stays light."""
    files = [p for p in pathlib.Path("templates").rglob("*.html") if "docs" not in p.parts]
    files += list(pathlib.Path("static/js").glob("*.js"))
    return files


class DarkModeTests(WebFixtureTestCase):
    def test_no_hardcoded_colours_in_templates(self):
        found = []
        for path in ui_files():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                # app.js turns theme tokens into rgb() for Chart.js: that is the one allowed place
                for match in FIXED_COLOUR.finditer(line):
                    text = match.group(0)
                    if path.name == "app.js" and text.startswith("rgb"):
                        continue
                    found.append(f"{path}:{number}: {text}")
        self.assertEqual(found, [])

    def test_waybill_templates_stay_outside_the_theme(self):
        for path in pathlib.Path("templates/docs").glob("*.html"):
            text = path.read_text(encoding="utf-8")
            with self.subTest(path=str(path)):
                self.assertNotIn("{% extends", text)
                self.assertNotIn("data-theme", text)
                self.assertNotIn("css/app.css", text)
                self.assertNotIn("prefers-color-scheme", text)

    def test_theme_is_saved_on_the_user(self):
        for theme in ("dark", "light", "system"):
            with self.subTest(theme=theme):
                response = self.client.post("/api/settings/theme/", {"theme": theme}, content_type="application/json")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"theme": theme})
                self.user.refresh_from_db()
                self.assertEqual(self.user.theme, theme)

        response = self.client.post("/api/settings/theme/", {"theme": "pink"}, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.json()), {"detail", "fields"})
        self.assertIn("theme", response.json()["fields"])
        self.user.refresh_from_db()
        self.assertEqual(self.user.theme, "system")

        self.client.logout()
        response = self.client.post("/api/settings/theme/", {"theme": "dark"}, content_type="application/json")
        self.assertIn(response.status_code, (401, 403))

    def test_page_starts_in_the_saved_theme_without_a_flash(self):
        get_user_model().objects.filter(pk=self.user.pk).update(theme="dark")
        page = self.client.get("/home").content.decode()
        self.assertIn('data-theme="ekopen-dark" data-theme-pref="dark"', page)
        # the theme script runs before the stylesheet is applied
        head = page[:page.index("</head>")]
        self.assertLess(head.index("dataset.theme"), head.index("css/app.css"))
        self.assertIn("data-theme-toggle", page)

        get_user_model().objects.filter(pk=self.user.pk).update(theme="system")
        page = self.client.get("/home").content.decode()
        self.assertIn('data-theme-pref="system"', page)
        self.assertIn("prefers-color-scheme: dark", page)

        # the login page has no server value: this browser's choice or the system one
        self.client.logout()
        page = self.client.get("/").content.decode()
        self.assertNotIn("data-theme-pref", page)
        self.assertIn("data-theme-toggle", page)

    def test_stylesheet_has_both_themes_and_a_light_print(self):
        css = pathlib.Path("static/css/app.css").read_text(encoding="utf-8")
        self.assertIn("[data-theme=ekopen]", css)
        self.assertIn("[data-theme=ekopen-dark]", css)
        self.assertIn("color-scheme:dark", css)
        self.assertRegex(css, r"@media print\{[^@]*color-scheme:light")
        icons = pathlib.Path("static/css/icons.css").read_text(encoding="utf-8")
        for name in ("bi-sun", "bi-moon-stars"):
            self.assertIn(f".{name}:", icons)
