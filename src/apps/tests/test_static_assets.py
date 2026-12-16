"""The UI must work with the internet cable unplugged: no CDN, nothing loaded from another host (the public site's font is
self-hosted in static/fonts/), and the bundles stay within their budgets."""
import hashlib
import os
import re

from django.conf import settings
from django.test import SimpleTestCase

BASE_DIR = settings.BASE_DIR
# Keep public-site utilities out of the shared CRM build.
CRM_APP_CSS_SHA256 = "5ca697d76a323bcc27230a5338173eca4e04c06cdd82d62b21939474b56d90bc"
UI_DIRS = [
    os.path.join(BASE_DIR, "templates"),
    os.path.join(BASE_DIR, "static", "js"),
    os.path.join(BASE_DIR, "static", "css"),
    os.path.join(BASE_DIR, "static", "vendor"),
]
# WeasyPrint templates are not loaded by the browser
EXCLUDED_DIRS = [os.path.join(BASE_DIR, "templates", "docs")]
# something the browser would fetch from another host
EXTERNAL = re.compile(
    r"""(src\s*=\s*["']https?://|href\s*=\s*["']https?://[^"']*\.(css|js|woff2?|ttf|otf)\b|"""
    r"""@import\s+url\(\s*["']?https?://|url\(\s*["']?https?://)""",
    re.IGNORECASE,
)
# text links to external sites (comments in vendor files, <a href> to a website) are fine
LICENSE_COMMENT = re.compile(r"(/\*!?[\s\S]*?\*/|^\s*//.*$)", re.MULTILINE)


def ui_files():
    for root_dir in UI_DIRS:
        for root, _dirs, files in os.walk(root_dir):
            if any(root.startswith(ex) for ex in EXCLUDED_DIRS):
                continue
            for name in files:
                if name.endswith((".html", ".js", ".css")):
                    yield os.path.join(root, name)


class NoExternalUrlsInUiTests(SimpleTestCase):
    def test_no_external_urls_in_ui(self):
        offenders = []
        for path in ui_files():
            with open(path, encoding="utf-8", errors="replace") as f:
                text = LICENSE_COMMENT.sub("", f.read())
            for match in EXTERNAL.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                offenders.append(f"{os.path.relpath(path, BASE_DIR)}:{line}: {match.group(0)}")
        self.assertEqual(offenders, [], "external URL in UI assets:\n" + "\n".join(offenders))

    def test_vendor_files_present(self):
        for rel in (
            "static/vendor/jquery/3.7.1/jquery.min.js",
            "static/vendor/jquery/3.7.1/LICENSE.txt",
            "static/vendor/chartjs/4.5.1/chart.umd.min.js",
            "static/vendor/chartjs/4.5.1/LICENSE.md",
            "static/vendor/bootstrap-icons/1.13.1/bootstrap-icons.min.css",
            "static/vendor/bootstrap-icons/1.13.1/fonts/bootstrap-icons.woff2",
            "static/vendor/bootstrap-icons/1.13.1/LICENSE",
        ):
            self.assertTrue(os.path.isfile(os.path.join(BASE_DIR, rel)), rel)

    def test_icon_css_uses_only_local_woff2(self):
        with open(os.path.join(BASE_DIR, "static/vendor/bootstrap-icons/1.13.1/bootstrap-icons.min.css"),
                  encoding="utf-8") as f:
            css = f.read()
        self.assertIn('url("fonts/bootstrap-icons.woff2")', css)
        self.assertNotIn(".woff\"", css)
        self.assertNotIn("?", css.split("}")[0], "font url must not carry a cache-busting query")


class BuiltCssTests(SimpleTestCase):
    def test_built_css_present_and_small(self):
        """static/css/app.css is built by scripts/build_css.sh and committed (the client never builds CSS)."""
        path = os.path.join(BASE_DIR, "static", "css", "app.css")
        self.assertTrue(os.path.isfile(path), "run scripts/build_css.sh and commit static/css/app.css")
        size = os.path.getsize(path)
        # 160 KB (was 150): app.css was already 148.9 KB, the responsive layout needs room for its classes
        self.assertLessEqual(size, 160 * 1024, f"app.css is {size} bytes; keep the UI CSS under 160 KB")
        with open(path, encoding="utf-8") as f:
            css = f.read()
        self.assertIn("tailwindcss", css[:200])
        self.assertIn("data-theme=ekopen", css, "the DaisyUI theme 'ekopen' must be in the built CSS")


    def test_site_css_present_and_small(self):
        """static/css/site.css: the public site's own bundle (frontend/site.css), also built and committed."""
        path = os.path.join(BASE_DIR, "static", "css", "site.css")
        self.assertTrue(os.path.isfile(path), "run scripts/build_css.sh and commit static/css/site.css")
        size = os.path.getsize(path)
        self.assertLessEqual(size, 45 * 1024, f"site.css is {size} bytes; keep the public CSS under 45 KB")
        with open(path, encoding="utf-8") as f:
            css = f.read()
        self.assertIn("tailwindcss", css[:200])
        self.assertIn("--color-brand", css)
        self.assertIn("--color-flame", css)
        self.assertNotIn("data-theme=ekopen", css, "the CRM theme must not reach the public bundle")
        with open(os.path.join(BASE_DIR, "static", "css", "app.css"), encoding="utf-8") as f:
            app_css = f.read()
        for public_only in (".work-grid", ".theme-night", ".lightbox", "--color-flame", ".story-stage", "Onest"):
            self.assertNotIn(public_only, app_css, "public-site classes must not reach the CRM bundle")

    def test_crm_bundle_matches_checked_in_design_snapshot(self):
        """Update the snapshot with an intentional CRM CSS rebuild to catch stray public-site changes."""
        with open(os.path.join(BASE_DIR, "static", "css", "app.css"), "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(digest, CRM_APP_CSS_SHA256)

    def test_site_js_small_and_dependency_free(self):
        path = os.path.join(BASE_DIR, "static", "js", "site.js")
        size = os.path.getsize(path)
        self.assertLessEqual(size, 12 * 1024, f"site.js is {size} bytes; keep the public JS under 12 KB")
        with open(path, encoding="utf-8") as f:
            js = f.read()
        self.assertNotIn("jQuery", js)
        self.assertNotIn("$(", js)
        self.assertNotIn("addEventListener('scroll', update)", js, "the scroll listener must be passive")
        self.assertLessEqual(os.path.getsize(os.path.join(BASE_DIR, "static", "js", "calc.js")), 31 * 1024)

    def test_site_font_files_licence_and_budget(self):
        """Onest (SIL OFL 1.1), self-hosted: three woff2 subsets of at most 60 KB together, the licence next to them,
        and only the Latin subset preloaded."""
        fonts = os.path.join(BASE_DIR, "static", "fonts")
        names = ("onest-latin.woff2", "onest-latin-ext.woff2", "onest-cyrillic.woff2")
        total = 0
        for name in names:
            path = os.path.join(fonts, name)
            self.assertTrue(os.path.isfile(path), name)
            with open(path, "rb") as f:
                self.assertEqual(f.read(4), b"wOF2", name)
            total += os.path.getsize(path)
        self.assertLessEqual(total, 60 * 1024, f"fonts are {total} bytes")
        with open(os.path.join(fonts, "OFL-Onest.txt"), encoding="utf-8") as f:
            self.assertIn("SIL Open Font License", f.read())
        with open(os.path.join(BASE_DIR, "frontend", "site.css"), encoding="utf-8") as f:
            source = f.read()
        self.assertEqual(source.count("font-display: swap"), 3)
        with open(os.path.join(BASE_DIR, "templates", "public", "base.html"), encoding="utf-8") as f:
            base = f.read()
        self.assertEqual(base.count('rel="preload" href="{% static \'fonts/'), 1)
        self.assertIn("fonts/onest-latin.woff2", base)

    def test_decorative_images_budget(self):
        """Images added to static/ for the public site's decoration (favicons): 30 KB at most; the rest is inline SVG."""
        paths = [os.path.join(BASE_DIR, "static", name) for name in ("public-favicon.svg", "public-apple-touch-icon.png")]
        self.assertLessEqual(sum(os.path.getsize(p) for p in paths), 30 * 1024)


class IconSubsetTests(SimpleTestCase):
    def test_icon_subset_covers_templates(self):
        """Every bi-* icon used by a template must be in the generated static/css/icons.css (scripts/build_icons.py)."""
        with open(os.path.join(BASE_DIR, "static", "css", "icons.css"), encoding="utf-8") as f:
            css = f.read()
        self.assertTrue(os.path.isfile(os.path.join(BASE_DIR, "static", "fonts", "bootstrap-icons-subset.woff2")))
        used = set()
        for path in ui_files():
            if not path.endswith(".html"):
                continue
            with open(path, encoding="utf-8") as f:
                used.update(re.findall(r"\bbi-([a-z0-9-]+)", f.read()))
        missing = sorted(name for name in used if f".bi-{name}::before" not in css)
        self.assertEqual(missing, [], "run: python scripts/build_icons.py and commit static/css/icons.css + the font")
