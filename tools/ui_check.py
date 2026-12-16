"""Headless-browser check of every web page (dev only; needs requirements-dev.txt + `playwright install chromium`).

    python tools/ui_check.py --out-dir /tmp/ui_after
    python tools/ui_check.py --offline --out-dir /tmp/ui_after_offline
    python tools/ui_check.py --flows --out-dir /tmp/ui_after_flows     # also exercises the key page JS
    python tools/ui_check.py --theme dark --contrast --out-dir /tmp/ui_dark   # every page in the dark theme + WCAG AA
    python tools/ui_check.py --viewport 1280x720 --layout --out-dir /tmp/ui_hd   # HD laptop: no sideways scroll,
                                                                                 # main buttons on the screen
    UI_CHECK_CHROMIUM=/opt/pw-browsers/chromium python tools/ui_check.py ...    # a preinstalled Chromium binary
    python tools/ui_check.py --viewports phone-s,laptop-hd --themes light --out-dir /tmp/ui_resp   # responsive check
    python tools/ui_check.py --site --out-dir /home/server/ekopen_ui_measure/public_site   # the public site (below)
    python tools/ui_check.py --site --contrast --layout --motion --flows --out-dir /tmp/site_all   # everything

Viewports (--viewports, default all six): phone-s 360x740, phone-l 414x896, tablet 768x1024, laptop-hd 1366x768,
laptop-hd-s 1280x720, desktop 1920x1080 (or any WxH); below 1024 px the browser is a touch device (has_touch).
Themes (--themes, default light,dark). Every page is visited at
every viewport x theme; screenshots go to <out-dir>/<viewport>/<theme>/<page>.png and each page records the responsive
check: sideways page scroll, elements wider than the window, and on phone widths (< 640) tap targets under 44x44 and
inputs with a font under 16 px (iOS zooms into those).

What it does:
  * django.setup() with the dev settings on DB_NAME (default ekopen_ui), seeds ids with tools/seed_ui_data.py,
    logs the "ui_check" superuser in with Client.force_login() (no password typed) and hands the
    sessionid cookie to the browser;
  * runs collectstatic and starts `runserver 127.0.0.1:8098 --noreload` with DEBUG=False (WhiteNoise serves
    static exactly like on the client);
  * walks every web URL of the resolver (skips admin/, api/, static, media, __debug__, logout and POST-only
    endpoints), fills <int:pk> with the seeded ids;
  * per page records HTTP status, request count, transferred bytes (total and per type), DOMContentLoaded/load,
    console errors, failed requests and requests to hosts other than 127.0.0.1, and saves a full-page screenshot;
  * --offline aborts every request whose host is not 127.0.0.1 (the laptop without internet);
  * writes <out-dir>/report.json and prints a summary table.

--site: the public site on http://sayt.localhost:<port> (sayt.localhost is 127.0.0.1 in Chromium, no DNS needed) at
360x740, 414x896, 768x1024, 1366x768 and 1920x1080, in every --themes colour scheme (the site follows the device):
home, works (all and one category), a work page, the calculator, the thank-you page, a 404 and the closed page
(SiteSettings.is_site_enabled switched off for that visit); screenshots in <out-dir>/<viewport>/<theme>/. Per page: no
sideways scroll, no console error, no request to another host, every <img> with width/height/alt, exactly one <h1>, a
canonical link, the sticky call bar visible on phones only, the first screen's call button inside the window, CLS
(layout shifts while loading and scrolling through the page) at most 0.01; plus the LCP element, the long tasks and
the first-load bytes without images. --contrast adds WCAG AA of every text (under the soft glows of .mesh /
.night-band against the strongest glow colour), --layout the elements wider than the window, tap targets under 44 px
and inputs under 16 px on phones. Then the CRM "Sayt" pages (works, settings, the calculator's settings, materials,
models and "Sinab ko'rish") as the admin in both themes, and a seller gets 403 on them.
--site --motion (motion_checks): reduced motion and JavaScript off show every text, screenshots of the home page while
scrolling and of "Deraza qanday yasaladi" (<out-dir>/scroll/, <out-dir>/build_story/), and phone-s with the CPU 4x
slower: long tasks while loading, frames while scrolling.
--site --flows also runs the calculator flows (calc_flows): the owner's double door at 360x740, 414x896 and 1366x768
light, 360x740 and 1366x768 dark (choose "Eshik 1 tabaqali", 90x190, split, door_left + door_right, drag the impost,
undo, a too small width without a request, the ?m= link, the admin's breakdown with the same price; no public price
is a problem); screenshots in <out-dir>/flows/. --site --flows also runs the lead flows (lead_flows): the
calculator's "Menga qo'ng'iroq qiling" dialog (too fast, sent, duplicate), the home form without JS, a work page's
form, and the CRM "Arizalar" pages (badge, list, drawing, "Sinab ko'rish", status change); screenshots in
<out-dir>/flows/.
--site --render-pairs renders every active ready model twice, the bot's PNG (src/services/calculator/render.py) and
the browser's SVG (a screenshot of the drawing on /kalkulyator/?m=...), and saves them side by side in
<out-dir>/render/<n>-<model>.png to compare symbols, handles and labels by eye (with --no-pages: only that).
"""
import argparse
import io
import json
import os
import socket
import subprocess
import sys
import time
from contextlib import redirect_stdout
from urllib.parse import urlsplit

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

HOST = "127.0.0.1"
PORT = int(os.environ.get("UI_CHECK_PORT", "8098"))
SKIP_PREFIXES = ("admin/", "api/", "static", "media", "__debug__", "api-auth/")
# GET on these is not a page (405 / redirect); the walker lists them as "skipped"
SKIP_EXACT = {"logout", "payments/manual-debt/delete/<int:pk>", "document/warehouse/update/<int:pk>",
              "customers/<int:pk>/telegram", "site/works/<int:pk>/delete/", "site/works/<int:pk>/toggle/",
              "site/works/photos/<int:pk>/", "site/calculator/components/<int:pk>/delete/",
              "site/calculator/templates/<int:pk>/delete/", "site/calculator/estimate/",
              "site/leads/<int:pk>/status/", "site/leads/<int:pk>/note/", "site/leads/<int:pk>/customer/",
              "site/leads/<int:pk>/deliveries/<int:delivery_pk>/resend/", "site/leads/<int:pk>/delete/",
              "site/leads/<int:pk>/drawing.png"}
# DRF API documentation (drf-yasg), not the CRM UI: measured, but not part of the acceptance
API_DOCS = {"docs/", "swagger/"}
# route name -> key printed by tools/seed_ui_data.py
PK_BY_NAME = {
    "customer-detail": "customer",
    "customer-update": "customer",
    "customer-telegram-notifications": "tg_customer_linked",
    "customer-payment-update": "customer_payment",
    "organization-payment-update": "organization_payment",
    "product-update": "product",
    "category-update": "category",
    "measurement-update": "measurement",
    "doc_purchase_update": "purchase",
    "doc_purchase_return_update": "purchase_return",
    "order-update": "completed_order",
    "waybill-test": "completed_order",
    "order-return-update": "order_return",
    "site-work-update": "site_work",
    "calc-component-update": "calc_component",
    "calc-template-update": "calc_template",
    "site-lead-detail": "site_lead",
    "site-lead-drawing": "site_lead",
}
# extra pages beyond the resolver walk: the same route with another object
EXTRA_PAGES = [
    ("order-update", "pending_order", "document/sales/update/<pending>"),
    # customer bot: the customer page and the receipt page in each Telegram state ("customer" itself is unlinked)
    ("customer-detail", "tg_customer_linked", "customers/<tg linked>"),
    ("customer-detail", "tg_customer_blocked", "customers/<tg blocked>"),
    ("customer-detail", "tg_customer_unlinked", "customers/<tg unlinked, request matches>"),
    ("order-update", "tg_linked_order", "document/sales/update/<tg linked>"),
    ("order-update", "tg_blocked_order", "document/sales/update/<tg blocked>"),
]
# extra pages with a query string
EXTRA_PATHS = [
    ("customers/list?telegram=linked", "/customers/list?telegram=linked"),
    ("customers/telegram-requests/?status=rejected", "/customers/telegram-requests/?status=rejected"),
]


def setup_django(db_name):
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.development")
    os.environ["DB_NAME"] = db_name
    os.environ["DEBUG"] = "False"  # like the client: no debug toolbar, no debug logging
    import django

    django.setup()


def seed_ids():
    """Runs tools/seed_ui_data.py in-process (idempotent) and returns its key=id lines as a dict."""
    buf = io.StringIO()
    with open(os.path.join(BASE_DIR, "tools", "seed_ui_data.py"), encoding="utf-8") as f:
        code = compile(f.read(), "seed_ui_data.py", "exec")
    with redirect_stdout(buf):
        exec(code, {"__name__": "seed_ui_data"})
    ids = {}
    for line in buf.getvalue().splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            ids[key.strip()] = int(value)
    return ids


def session_cookie():
    from django.contrib.auth import get_user_model
    from django.test import Client

    user = get_user_model().objects.get(username="ui_check")
    client = Client()
    client.force_login(user)
    return client.cookies["sessionid"].value


def set_user_theme(theme):
    """Sets CustomUser.theme of the ui_check user, returns the previous value."""
    from django.contrib.auth import get_user_model

    users = get_user_model().objects.filter(username="ui_check")
    old = users.values_list("theme", flat=True).first()
    users.update(theme=theme)
    return old


def walk_urls():
    """Yields (name, route) for every web route of the resolver, e.g. ("order-update", "document/sales/update/<int:pk>")."""
    from django.urls import URLPattern, URLResolver, get_resolver

    def rec(patterns, prefix):
        for p in patterns:
            route = prefix + str(p.pattern)
            if isinstance(p, URLResolver):
                yield from rec(p.url_patterns, route)
            elif isinstance(p, URLPattern):
                yield p.name, route

    yield from rec(get_resolver().url_patterns, "")


def page_list(ids):
    """Returns [(label, path, status_note)] of the pages to visit."""
    pages, skipped = [], []
    for name, route in walk_urls():
        if route.startswith(SKIP_PREFIXES) or route.startswith("^"):
            continue
        if route in SKIP_EXACT:
            skipped.append(route)
            continue
        if "<int:pk>" in route:
            key = PK_BY_NAME.get(name)
            if key is None or key not in ids:
                skipped.append(route + " (no id)")
                continue
            path = route.replace("<int:pk>", str(ids[key]))
        else:
            path = route
        pages.append((route, "/" + path))
    for name, key, label in EXTRA_PAGES:
        route = next(r for n, r in walk_urls() if n == name)
        pages.append((label, "/" + route.replace("<int:pk>", str(ids[key]))))
    pages.extend(EXTRA_PATHS)
    return pages, skipped


def wait_port(timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        with socket.socket() as s:
            s.settimeout(1)
            if s.connect_ex((HOST, PORT)) == 0:
                return True
        time.sleep(0.3)
    return False


class FakeTelegram:
    """A local stand-in for api.telegram.org (--flows only): answers ok to every Bot API call and remembers them.
    The server process reaches it through TELEGRAM_API_URL; nothing goes to the real Telegram. `down = True`: every
    call is dropped without an answer (the laptop without internet)."""

    PORT = PORT + 1

    def __init__(self):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        calls = self.calls = []
        fake = self
        self.down = False

        class Handler(BaseHTTPRequestHandler):
            def _answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                if fake.down:
                    self.close_connection = True
                    return
                calls.append((self.command, self.path.rsplit("/", 1)[-1], body))
                payload = b'{"ok": true, "result": {"message_id": 1, "username": "ui_check_bot"}}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_POST = _answer

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer((HOST, self.PORT), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://{HOST}:{self.PORT}"

    def sent(self, method):
        return [body for _, name, body in self.calls if name == method]

    def close(self):
        self.server.shutdown()


def start_server(db_name, telegram_url=None):
    env = dict(os.environ, DEBUG="False", DB_NAME=db_name, DJANGO_SETTINGS_MODULE="config.settings.development",
               PYTHONUNBUFFERED="1", PUBLIC_SITE_HOSTS=SITE_HOST, PUBLIC_SITE_URL=f"http://{SITE_HOST}:{PORT}")
    if telegram_url:
        env["TELEGRAM_API_URL"] = telegram_url
    subprocess.run([sys.executable, "manage.py", "collectstatic", "--noinput"], cwd=BASE_DIR, env=env,
                   check=True, stdout=subprocess.DEVNULL)
    proc = subprocess.Popen(
        [sys.executable, "manage.py", "runserver", f"{HOST}:{PORT}", "--noreload"],
        cwd=BASE_DIR, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not wait_port():
        proc.terminate()
        raise SystemExit(f"runserver did not open {HOST}:{PORT}")
    return proc


SITE_HOST = "sayt.localhost"  # resolves to 127.0.0.1 in Chromium: the public site without DNS
TYPE_MAP = {"stylesheet": "css", "script": "js", "font": "font", "image": "img", "document": "html"}


class PageRecorder:
    """Collects network/console facts of one page visit. allowed_hosts: hosts that are not "external"."""

    def __init__(self, page, offline, allowed_hosts=(HOST,)):
        self.page = page
        self.allowed_hosts = set(allowed_hosts)
        self.reset()
        page.on("console", self._console)
        page.on("pageerror", lambda err: self.console_errors.append(f"pageerror: {err}"))
        page.on("request", self._request)
        page.on("requestfinished", self._finished)
        page.on("requestfailed", self._failed)
        if offline:
            page.route("**/*", self._route_offline)

    def reset(self):
        self.console_errors, self.failed, self.external = [], [], []
        self.requests, self.bytes_total, self.bytes_by_type, self.bytes_by_url = 0, 0, {}, {}

    def _console(self, msg):
        if msg.type == "error":
            self.console_errors.append(msg.text)

    def _request(self, req):
        self.requests += 1
        host = urlsplit(req.url).hostname
        if host not in self.allowed_hosts and not req.url.startswith("data:"):
            self.external.append(req.url)

    def _finished(self, req):
        try:
            size = max(req.sizes()["responseBodySize"], 0)  # -1 when the browser cannot tell (e.g. CDN cache)
        except Exception:
            size = 0
        kind = TYPE_MAP.get(req.resource_type, "other")
        self.bytes_by_url[req.url] = size
        self.bytes_total += size
        self.bytes_by_type[kind] = self.bytes_by_type.get(kind, 0) + size

    def _failed(self, req):
        self.failed.append(f"{req.url} ({req.failure})")

    def _route_offline(self, route, req):
        if urlsplit(req.url).hostname in self.allowed_hosts:
            route.continue_()
        else:
            route.abort("internetdisconnected")

    def timings(self):
        return self.page.evaluate(
            "() => { const t = performance.getEntriesByType('navigation')[0];"
            " return t ? {dcl: Math.round(t.domContentLoadedEventEnd - t.startTime),"
            " load: Math.round(t.loadEventEnd - t.startTime)} : {dcl: null, load: null}; }")


def launch_browser(pw):
    """Playwright's bundled Chromium when `playwright install chromium` succeeded, otherwise the system
    Google Chrome (channel="chrome") — same engine, no 190 MB download."""
    try:
        return pw.chromium.launch()
    except Exception:
        if os.environ.get("UI_CHECK_CHROMIUM"):  # e.g. /opt/pw-browsers/chromium in a cloud container
            return pw.chromium.launch(executable_path=os.environ["UI_CHECK_CHROMIUM"])
        return pw.chromium.launch(channel="chrome")


def slug(path):
    return path.strip("/").replace("/", "_") or "login"


# WCAG AA check of every visible text in the page: its colour against the real background under it (the first opaque
# layer of its ancestors, semi-transparent layers composited on top). Disabled controls are exempt (WCAG 1.4.3).
CONTRAST_JS = r"""
() => {
  const c = document.createElement('canvas'); c.width = c.height = 1;
  const x = c.getContext('2d', {willReadFrequently: true});
  const rgba = color => { x.clearRect(0, 0, 1, 1); x.fillStyle = 'rgba(0,0,0,0)'; x.fillStyle = color; x.fillRect(0, 0, 1, 1);
                          const d = x.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const over = (top, under) => { const a = top[3]; return [0, 1, 2].map(i => top[i] * a + under[i] * (1 - a)).concat(1); };
  const lum = c => { const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
                     return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const ratio = (a, b) => { const l1 = lum(a), l2 = lum(b); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };
  // every background the text can sit on: the plain one and, under the public site's soft glows (.mesh,
  // .night-band: radial gradients of theme tokens), each glow colour at full strength (the worst spot)
  const GLOW = /(?:rgba?|oklch|oklab|lab|lch|color)\([^()]*\)/g;
  function backgrounds(el) {
    const layers = []; let glows = [], glowAt = -1;
    for (let n = el; n; n = n.parentElement) {
      const cs = getComputedStyle(n);
      if (cs.backgroundImage !== 'none' && !n.classList.contains('login-bg')) {
        if (!n.matches('.mesh, .night-band')) return null;  // picture: not measurable
        if (glowAt < 0) { glowAt = layers.length; glows = (cs.backgroundImage.match(GLOW) || []).map(rgba).filter(c => c[3] > 0); }
      }
      const bg = rgba(cs.backgroundColor);
      if (bg[3] > 0) { layers.push(bg); if (bg[3] >= 1) break; }
    }
    let base = rgba(getComputedStyle(document.body).backgroundColor);
    if (base[3] < 1) base = [255, 255, 255, 1];
    const at = glowAt < 0 ? 0 : glowAt;
    for (let i = layers.length - 1; i >= at; i--) base = over(layers[i], base);
    return [null].concat(glows).map(g => { let r = g ? over(g, base) : base;
      for (let i = at - 1; i >= 0; i--) r = over(layers[i], r); return r; });
  }
  const fails = []; let checked = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  while (walker.nextNode()) {
    const node = walker.currentNode; const el = node.parentElement;
    if (!el || seen.has(el) || !node.textContent.trim()) continue;
    seen.add(el);
    if (el.closest('script,style,template,noscript,[hidden],[aria-hidden="true"],dialog:not([open]),.hidden')) continue;
    if (el.closest('[disabled],.btn-disabled,[aria-disabled="true"],.tab-disabled')) continue;
    const rect = el.getBoundingClientRect(); if (!rect.width || !rect.height) continue;
    const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || cs.display === 'none' || +cs.opacity === 0) continue;
    const bgs = backgrounds(el); if (!bgs) continue;
    let opacity = 1; for (let n = el; n; n = n.parentElement) opacity *= +getComputedStyle(n).opacity;
    const fgRaw = rgba(cs.color);
    const size = parseFloat(cs.fontSize); const bold = +cs.fontWeight >= 700;
    const need = (size >= 24 || (bold && size >= 18.66)) ? 3 : 4.5;
    let r = Infinity, fg = null, bg = null;
    for (const b of bgs) { const f = over([fgRaw[0], fgRaw[1], fgRaw[2], fgRaw[3] * opacity], b), q = ratio(f, b);
                           if (q < r) { r = q; fg = f; bg = b; } }
    checked++;
    if (r < need - 0.01) fails.push({text: node.textContent.trim().slice(0, 40), ratio: +r.toFixed(2), need,
      tag: el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/).slice(0, 3).join('.') : ''),
      fg: 'rgb(' + fg.slice(0, 3).map(Math.round).join(',') + ')', bg: 'rgb(' + bg.slice(0, 3).map(Math.round).join(',') + ')'});
  }
  return {checked, failed: fails.length, samples: fails.slice(0, 15)};
}
"""


# Small-screen layout check: the page must not scroll sideways, and its main buttons must be inside the first screen
# (x inside the window; y inside it as well, except in-page buttons of a page taller than the screen, which only need
# to be reachable). Buttons: the primary one in the top bar, the page-head actions, and a sticky action bar /
# sticky totals bar (these must be on the first screen whatever the page height).
LAYOUT_JS = r"""
() => {
  const vw = window.innerWidth, vh = window.innerHeight, d = document.documentElement;
  const visible = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && !el.closest('dialog:not([open]),.hidden'); };
  const out = [];
  const check = (sel, needY) => document.querySelectorAll(sel).forEach(el => {
    if (!visible(el)) return;
    const r = el.getBoundingClientRect();
    const okX = r.left >= -0.5 && r.right <= vw + 0.5;
    const okY = !needY || (r.top >= -0.5 && r.bottom <= vh + 0.5);
    if (!okX || !okY) out.push({sel, text: el.textContent.trim().replace(/\s+/g, ' ').slice(0, 40),
      rect: [r.left, r.top, r.right, r.bottom].map(Math.round)});
  });
  window.scrollTo(0, 0);
  check('.topbar .btn-primary', true);
  check('.page-head .page-actions .btn', false);
  check('.action-bar .btn-primary, .sticky-total .btn-primary', true);
  const wide = [...document.querySelectorAll('body *')].filter(el => {
      const r = el.getBoundingClientRect(); return r.right > vw + 1 && visible(el) && !el.closest('.overflow-x-auto,.overflow-auto,.table-wrap,.drawer-side');
    }).slice(0, 5).map(el => el.tagName.toLowerCase() + (typeof el.className === 'string' && el.className ? '.' + el.className.trim().split(/\s+/).slice(0, 3).join('.') : ''));
  return {viewport: [vw, vh], scroll_width: d.scrollWidth, h_scroll: d.scrollWidth > d.clientWidth + 1,
          font_size: getComputedStyle(d).fontSize, rail: d.dataset.rail || null, off_screen: out, too_wide: wide};
}
"""


VIEWPORTS = {
    "phone-s": (360, 740),
    "phone-l": (414, 896),
    "tablet": (768, 1024),
    "laptop-hd": (1366, 768),
    "laptop-hd-s": (1280, 720),
    "desktop": (1920, 1080),
}
PHONE_MAX_WIDTH = 639  # below Tailwind's sm: the 44 px tap target and 16 px input rules apply

# Responsive check of one page at the current window size. Tap targets: a checkbox / radio inside a <label> counts
# with the label's box (tapping the label toggles it). Links inside running text (a <p> / sentence with other text
# around them) are reported apart as "inline" and are not counted (WCAG 2.5.8 exception).
RESPONSIVE_JS = r"""
(phone) => {
  const d = document.documentElement, vw = d.clientWidth;
  const name = el => el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
    (typeof el.className === 'string' && el.className.trim() ? '.' + el.className.trim().split(/\s+/).slice(0, 4).join('.') : '');
  const shown = el => { if (el.closest('dialog:not([open]),[hidden],template')) return false;
    const r = el.getBoundingClientRect(); if (r.width <= 0 || r.height <= 0) return false;
    const cs = getComputedStyle(el); return cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity !== 0; };
  const scrollBox = el => { for (let n = el.parentElement; n && n !== document.body; n = n.parentElement) {
      const o = getComputedStyle(n).overflowX; if (o === 'auto' || o === 'scroll' || o === 'hidden') return true; } return false; };
  const wide = [];
  for (const el of document.querySelectorAll('body *')) {
    if (wide.length >= 10) break;
    const r = el.getBoundingClientRect();
    if (r.right > vw + 1 && shown(el) && !scrollBox(el) && !el.closest('.drawer-side')) wide.push(name(el) + ' right=' + Math.round(r.right));
  }
  const small = [], inline = [], smallInputs = [];
  if (phone) {
    for (const el of document.querySelectorAll('a[href], button, input[type=checkbox], input[type=radio], select, [role=button], summary')) {
      if (!shown(el) || el.closest('.drawer-side')) continue;
      let box = el;
      if (el.matches('input') && el.closest('label')) box = el.closest('label');
      const r = box.getBoundingClientRect();
      if (r.width >= 43.5 && r.height >= 43.5) continue;
      const text = (el.innerText || el.value || el.getAttribute('aria-label') || '').trim().replace(/\s+/g, ' ').slice(0, 30);
      const parent = el.parentElement;
      const inText = el.matches('a') && getComputedStyle(el).display === 'inline' && parent &&
        [...parent.childNodes].some(n => n !== el && n.nodeType === 3 && n.textContent.trim().length > 1);
      (inText ? inline : small).push({el: name(el), text, size: [Math.round(r.width), Math.round(r.height)]});
    }
    for (const el of document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=submit]):not([type=button]), select, textarea')) {
      if (!shown(el)) continue;
      const fs = parseFloat(getComputedStyle(el).fontSize);
      if (fs < 15.95) smallInputs.push({el: name(el) + (el.name ? '[name=' + el.name + ']' : ''), font: fs});
    }
  }
  return {viewport: [vw, window.innerHeight], h_overflow: d.scrollWidth > vw, scroll_width: d.scrollWidth,
          wide, small_targets: small.length, small_samples: small.slice(0, 10), inline_links: inline.length,
          inline_samples: inline.slice(0, 5), small_inputs: smallInputs.length, small_input_samples: smallInputs.slice(0, 10)};
}
"""


def visit(page, rec, base, label, path, out_dir, contrast=False, layout=False):
    rec.reset()
    url = base + path
    try:
        response = page.goto(url, wait_until="load", timeout=60000)
        page.wait_for_load_state("networkidle", timeout=15000)
    except Exception as e:  # keep going, record the problem
        return {"label": label, "path": path, "status": None, "error": str(e)[:300],
                "console_errors": rec.console_errors, "failed_requests": rec.failed, "external_requests": rec.external}
    chain, r = [], response
    while r is not None and r.request.redirected_from is not None:
        r = r.request.redirected_from.response()
        if r is not None:
            chain.append(f"{r.status} {urlsplit(r.url).path}")
    timings = rec.timings()
    responsive = page.evaluate(RESPONSIVE_JS, page.viewport_size["width"] <= PHONE_MAX_WIDTH)
    page.screenshot(path=os.path.join(out_dir, slug(path) + ".png"), full_page=True)
    contrast_report = page.evaluate(CONTRAST_JS) if contrast else None
    layout_report = None
    if layout:
        layout_report = page.evaluate(LAYOUT_JS)
        page.screenshot(path=os.path.join(out_dir, slug(path) + ".screen.png"))  # what the first screen shows
    return {
        "responsive": responsive,
        "contrast": contrast_report,
        "layout": layout_report,
        "label": label,
        "path": path,
        "status": response.status if response else None,
        "final_url": urlsplit(page.url).path,
        "redirects": chain,
        "requests": rec.requests,
        "bytes_total": rec.bytes_total,
        "bytes_by_type": rec.bytes_by_type,
        "dcl_ms": timings["dcl"],
        "load_ms": timings["load"],
        "console_errors": list(rec.console_errors),
        "failed_requests": list(rec.failed),
        "external_requests": sorted(set(rec.external)),
    }


def run_flows(page, rec, base, ids, out_dir, telegram=None):
    """Exercises the key page JS (ids / js-* hooks of the redesigned pages). `telegram`: the FakeTelegram the
    server talks to (the "Telegramga yuborish" flows)."""
    results = []

    def step(name, fn):
        rec.reset()
        try:
            fn()
            ok, detail = True, ""
        except Exception as e:
            ok, detail = False, str(e)[:300]
        results.append({"flow": name, "ok": ok, "detail": detail, "console_errors": list(rec.console_errors),
                        "failed_requests": list(rec.failed), "external_requests": sorted(set(rec.external))})
        page.screenshot(path=os.path.join(out_dir, "flow_" + name + ".png"), full_page=True)

    phone = page.viewport_size["width"] < 768  # below md: cards, bottom sheets, the drawer

    def pick(selector, text):
        """Types into a combobox and presses Enter on the first match (a field in a closed phone sheet is shown first)."""
        if selector.startswith("#"):
            page.evaluate("s => Ekopen.revealField(document.querySelector(s))", selector)
        page.fill(selector, "")
        page.type(selector, text, delay=20)
        page.wait_for_selector(".combo-list:not(.hidden) .combo-option", timeout=15000)
        page.press(selector, "Enter")

    def order_form_one_step_sale():
        import src.documents.models as doc_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"  # Playwright's sync API runs inside an event loop
        before = doc_models.DocOrder.objects.filter(is_completed=True).count()
        page.goto(base + "/document/sales/create", wait_until="networkidle")
        pick("#customer-search", "UI-check hari")
        assert page.input_value("#customer-select") == str(ids["customer"]), "customer was not chosen"
        pick('input.line-search >> nth=0', "UI-check mahsulot 1")
        assert page.input_value('input[name="form-0-product"]') == str(ids["warehouse"]), "product was not chosen"
        page.fill('input[name="form-0-quantity"]', "2")
        page.press('input[name="form-0-quantity"]', "Enter")  # Enter adds the next row
        page.wait_for_selector('input[name="form-1-product"]', state="attached", timeout=5000)
        assert page.input_value('input[name="form-TOTAL_FORMS"]') == "2", "TOTAL_FORMS is not 2"
        total = page.text_content("aside [data-lines-total]")
        assert total == "20,000.00", f"live total is {total!r}"
        page.click("#fill_full_amount")
        assert page.input_value("#id_paid_amount") == "20000.00", "full amount was not filled"
        page.click("#complete-sale")
        page.wait_for_selector("#confirm-dialog[open]", timeout=5000)
        page.click("[data-confirm-ok]")
        # the receipt page of this sale opens at once, with the waybill PDF and Telegram buttons
        page.wait_for_url("**/document/sales/update/*", timeout=15000)
        after = doc_models.DocOrder.objects.filter(is_completed=True).count()
        assert after == before + 1, f"completed orders {before} -> {after}"
        order = doc_models.DocOrder.objects.filter(is_completed=True).order_by("-id").first()
        assert page.url.endswith(f"/document/sales/update/{order.id}"), f"opened {page.url}"
        assert page.locator(".download-waybill").is_visible(), "no waybill PDF button on the receipt page"
        assert page.locator(".js-send-telegram").is_visible(), "no Telegram button on the receipt page"
        assert order.waybill_number in page.text_content("h1"), "receipt title has no waybill number"
        page.wait_for_selector("#toast-root .alert-success", timeout=5000)

    def order_form_server_error_keeps_lines():
        import src.documents.models as doc_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"  # Playwright's sync API runs inside an event loop
        orders = doc_models.DocOrder.objects.count()
        page.goto(base + "/document/sales/create", wait_until="networkidle")
        pick("#customer-search", "UI-check hari")
        pick('input.line-search >> nth=0', "UI-check mahsulot 1")
        page.fill('input[name="form-0-quantity"]', "3")
        # another cashier sells the stock after the page was loaded: only the server can see it
        warehouse = doc_models.Warehouse.objects.get(pk=ids["warehouse"])
        stock = warehouse.quantity
        doc_models.Warehouse.objects.filter(pk=warehouse.pk).update(quantity=1)
        try:
            page.click("#complete-sale")
            page.wait_for_selector("#confirm-dialog[open]", timeout=5000)
            page.click("[data-confirm-ok]")
            page.wait_for_selector("tr.line .line-error[data-server]", timeout=15000)
            assert "/document/sales/create" in page.url, f"moved to {page.url}"
            assert page.input_value("#customer-select") == str(ids["customer"]), "customer was lost"
            assert "UI-check" in page.input_value("#customer-search"), "customer name was lost"
            assert page.input_value('input[name="form-0-product"]') == str(ids["warehouse"]), "line was lost"
            assert page.input_value('input[name="form-0-quantity"]') == "3", "quantity was lost"
            # the row now carries the real stock (1): the message under it is the server's or the page's own
            error = page.text_content("tr.line .line-error")
            assert "Omborda" in error and page.is_visible("tr.line .line-error"), f"no stock error: {error!r}"
            assert page.locator('input[name="form-0-quantity"].input-error').count() == 1, "quantity not marked"
            page.wait_for_selector("#toast-root .alert-error", timeout=5000)
            assert doc_models.DocOrder.objects.count() == orders, "a document was written"
        finally:
            doc_models.Warehouse.objects.filter(pk=warehouse.pk).update(quantity=stock)

    def customer_search_full_name_and_phone():
        page.goto(base + "/document/sales/create", wait_until="networkidle")
        pick("#customer-search", "haridor UI-check")
        assert page.input_value("#customer-select") == str(ids["customer"]), "not found by 'surname name'"
        page.fill("#customer-search", "")
        page.dispatch_event("#customer-search", "input")
        pick("#customer-search", "+998 00 000 00 00")
        assert page.input_value("#customer-select") == str(ids["customer"]), "not found by phone with spaces"

    def order_form_duplicate_product_blocked():
        page.goto(base + "/document/sales/create", wait_until="networkidle")
        pick('input.line-search >> nth=0', "UI-check mahsulot 1")
        page.fill('input[name="form-0-quantity"]', "1")
        page.click("#add-more")
        page.fill('input.line-search >> nth=1', "")
        page.type('input.line-search >> nth=1', "UI-check mahsulot 1", delay=20)
        page.wait_for_selector('.combo-list:not(.hidden) .combo-option[aria-disabled="true"]', timeout=15000)
        page.press('input.line-search >> nth=1', "Enter")
        assert page.input_value('input[name="form-1-product"]') == "", "the same product was chosen twice"
        page.wait_for_selector("#toast-root .alert-warning", timeout=5000)

    def order_form_stock_limit_shown():
        page.goto(base + "/document/sales/create", wait_until="networkidle")
        pick('input.line-search >> nth=0', "UI-check mahsulot 2")
        page.fill('input[name="form-0-quantity"]', "100000")
        page.wait_for_selector('input[name="form-0-quantity"].input-error', timeout=5000)
        assert "Omborda faqat" in page.text_content("tr.line .line-error"), "no stock message"

    def command_palette_opens_and_navigates():
        page.goto(base + "/home", wait_until="networkidle")
        page.keyboard.press("Control+k")
        page.wait_for_selector("#cmd-palette[open]", timeout=5000)
        page.type("[data-cmd-input]", "omborxona", delay=20)
        page.keyboard.press("Enter")
        page.wait_for_url("**/document/warehouse/list", timeout=10000)

    def completed_order_has_telegram_button():
        page.goto(base + f"/document/sales/update/{ids['completed_order']}", wait_until="networkidle")
        assert page.locator(".js-send-telegram").count() >= 1, "no .js-send-telegram button"
        assert page.locator(".download-waybill").count() >= 1, "no waybill button"

    def return_form_waybill_search_fills_products():
        import src.documents.models as doc_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"  # Playwright's sync API runs inside an event loop
        waybill = doc_models.DocOrder.objects.get(pk=ids["completed_order"]).waybill_number
        # the completed sale page links here with ?waybill=: the order's products load by themselves
        page.goto(base + f"/document/sales-return/create?waybill={waybill}", wait_until="networkidle")
        page.wait_for_selector('#return-lines input[name="form-0-quantity"]', timeout=15000)
        assert page.input_value("#id_waybill_number") == waybill, "waybill was not prefilled"
        assert not page.is_disabled('input[name="form-0-quantity"]'), "quantity is disabled"

    def payment_form_customer_loads_orders():
        page.goto(base + "/payments/customer/create", wait_until="networkidle")
        pick("#customer-search", "UI-check hari")
        assert page.input_value("#customer") == str(ids["customer"]), "customer was not chosen"
        page.wait_for_selector('input[name="doc_order"]', state="attached", timeout=15000)

    def order_form_quick_customer_created():
        import time
        import src.core.models as core_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        stamp = str(int(time.time()))[-6:]
        page.goto(base + "/document/sales/create", wait_until="networkidle")
        # nothing matches: the only row is "+ Yangi haridor qo'shish", Enter opens the dialog with the typed name
        pick("#customer-search", f"Tezkor Mijoz{stamp}")
        page.wait_for_selector("#quick-customer-dialog[open]", timeout=5000)
        assert page.input_value("#quick-customer-first-name") == "Tezkor", "typed name was not carried over"
        assert page.evaluate("document.activeElement.id") == "quick-customer-phone", "focus is not on the empty field"
        page.fill("#quick-customer-phone", f"+998 77 {stamp}")
        page.press("#quick-customer-phone", "Enter")
        page.wait_for_selector("#quick-customer-dialog[open]", state="detached", timeout=10000)
        page.wait_for_function("document.getElementById('customer-select').value !== ''", timeout=5000)
        customer = core_models.Customer.objects.get(pk=page.input_value("#customer-select"))
        assert customer.get_full_name == f"Tezkor Mijoz{stamp}", f"created {customer.get_full_name!r}"
        assert page.input_value("#customer-search") == customer.get_full_name, "new customer is not shown"
        assert "/document/sales/create" in page.url, f"left the sale form: {page.url}"
        page.wait_for_selector("#toast-root .alert-success", timeout=5000)
        # Esc closes the dialog without creating anything
        count = core_models.Customer.objects.count()
        page.click("#quick-customer-open")
        page.wait_for_selector("#quick-customer-dialog[open]", timeout=5000)
        page.keyboard.press("Escape")
        page.wait_for_selector("#quick-customer-dialog[open]", state="detached", timeout=5000)
        assert core_models.Customer.objects.count() == count, "Esc created a customer"

    def list_sorted_by_column():
        page.goto(base + "/document/sales/list?status=completed", wait_until="networkidle")
        if phone:
            # phones: cards and the "Saralash" select with the same orders as the column headers
            def card_totals():
                return [float(t.replace(",", "")) for t in page.locator(".m-list .m-card-value").all_text_contents()]

            page.select_option(".m-sort", label="Saralash: summa (kattasi avval)")
            page.wait_for_url("**o=-total_sum**", timeout=10000)
            assert "status=completed" in page.url, f"filter was lost: {page.url}"
            values = card_totals()
            assert values and values == sorted(values, reverse=True), f"not descending: {values[:5]}"
            return
        page.click('th a.sort-link:has-text("Summa")')
        page.wait_for_url("**o=-total_sum**", timeout=10000)
        assert "status=completed" in page.url, f"filter was lost: {page.url}"
        assert page.get_attribute('th[aria-sort]', "aria-sort") == "descending", "no active sort header"

        def totals():
            cells = page.locator("table.table-data tbody tr td:nth-child(6)")  # the "Summa" column
            return [float(t.replace(",", "")) for t in cells.all_text_contents() if t.strip()]

        values = totals()
        assert values and values == sorted(values, reverse=True), f"not descending: {values[:5]}"
        page.click('th a.sort-link:has-text("Summa")')  # the active column flips the direction
        page.wait_for_url("**o=total_sum**", timeout=10000)
        values = totals()
        assert values == sorted(values), f"not ascending: {values[:5]}"

    def warehouse_price_error_under_field():
        import src.documents.models as doc_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        warehouse = doc_models.Warehouse.objects.get(pk=ids["warehouse"])
        price = warehouse.sell_price
        page.goto(base + "/document/warehouse/list?search=UI-check", wait_until="networkidle")
        if phone:
            # phones: the card's pencil opens one price dialog (same endpoint)
            page.click(f'.js-price-open[data-id="{warehouse.pk}"]')
            page.wait_for_selector("#price-dialog[open]", timeout=5000)
            page.fill("#price-dialog-input", "1.234")
            page.press("#price-dialog-input", "Enter")
            page.wait_for_selector("#toast-root .alert-error", timeout=10000)
            assert page.locator("#price-dialog-input.input-error").count() == 1, "price input is not marked"
            assert doc_models.Warehouse.objects.get(pk=warehouse.pk).sell_price == price, "a wrong price was saved"
            page.fill("#price-dialog-input", str(price))
            page.press("#price-dialog-input", "Enter")
            page.wait_for_selector("#toast-root .alert-success", timeout=10000)
            page.wait_for_selector("#price-dialog[open]", state="detached", timeout=5000)
            return
        row = page.locator(f'tr[data-id="{warehouse.pk}"]')
        row.locator(".price-view").click()
        row.locator(".price-input").fill("1.234")  # 3 decimals: only the server refuses it
        row.locator(".price-input").press("Enter")
        row.locator("[data-api-error]").wait_for(timeout=10000)
        assert "Narx" in row.locator("[data-api-error]").text_content(), "server message is not under the price"
        assert row.locator(".price-input.input-error").count() == 1, "price input is not marked"
        page.wait_for_selector("#toast-root .alert-error", timeout=5000)
        assert doc_models.Warehouse.objects.get(pk=warehouse.pk).sell_price == price, "a wrong price was saved"
        row.locator(".price-input").fill(str(price))
        row.locator(".price-input").press("Enter")
        page.wait_for_selector("#toast-root .alert-success", timeout=10000)
        assert row.locator("[data-api-error]").count() == 0, "old error stayed"

    def return_completed_on_create_page():
        import src.documents.models as doc_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        # the sale of order_form_one_step_sale (2 x UI-check mahsulot 1), completed in this run
        order = (doc_models.DocOrder.objects.filter(is_completed=True, items__product_id=ids["warehouse"])
                 .exclude(return_order__isnull=False).order_by("-id").first())
        assert order is not None, "no completed sale to return"
        stock = doc_models.Warehouse.objects.get(pk=ids["warehouse"]).quantity
        page.goto(base + f"/document/sales-return/create?waybill={order.waybill_number}", wait_until="networkidle")
        page.wait_for_selector('#return-lines input[name="form-0-quantity"]', timeout=15000)
        page.evaluate("Ekopen.revealField(document.getElementById('id_reason'))")  # phones: the summary sheet
        page.wait_for_selector("#order-money:not(.hidden)", timeout=10000)
        page.fill('input[name="form-0-quantity"]', "1")
        page.fill('input[name="reason"]', "UI-check: bir bosqichda qaytarish")
        cash = page.text_content("#cash-back")
        page.click("#complete-return")
        page.wait_for_selector("#confirm-dialog[open]", timeout=5000)
        assert cash in page.text_content("[data-confirm-text]"), "confirm text has no cash-back sum"
        page.click("[data-confirm-ok]")
        page.wait_for_url("**/document/sales-return/update/*", timeout=15000)
        ret = doc_models.DocOrderReturn.objects.filter(doc_order=order).order_by("-id").first()
        assert ret is not None and ret.returned and ret.status == "completed", "return is not completed"
        assert doc_models.Warehouse.objects.get(pk=ids["warehouse"]).quantity == stock + 1, "stock did not come back"
        page.wait_for_selector("#toast-root .alert-success", timeout=5000)

    def payment_form_prefilled_from_receipt():
        import src.documents.models as doc_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        order = (doc_models.DocOrder.objects.filter(is_completed=True, customer_id=ids["customer"])
                 .order_by("-id").first())
        paid = order.paid_amount
        doc_models.DocOrder.objects.filter(pk=order.pk).update(paid_amount=0)  # a debt for the page to offer
        try:
            page.goto(base + f"/document/sales/update/{order.pk}", wait_until="networkidle")
            page.click('a:has-text("To\'lov qabul qilish")')
            page.wait_for_url("**/payments/customer/create?customer=*", timeout=10000)
            assert page.input_value("#customer") == str(ids["customer"]), "customer is not chosen"
            assert page.input_value("#customer-search"), "customer name is empty"
            page.wait_for_selector(f'input[name="doc_order"][value="{order.pk}"]:checked', state="attached",
                                   timeout=15000)
        finally:
            doc_models.DocOrder.objects.filter(pk=order.pk).update(paid_amount=paid)

    def waybill_built_in_background_after_sale():
        import time
        import src.documents.models as doc_models
        from src.services.waybill import waybill_file_path

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        order = doc_models.DocOrder.objects.filter(is_completed=True).order_by("-id").first()
        deadline = time.time() + 20
        while time.time() < deadline:
            order.refresh_from_db()
            if order.waybill_path:
                break
            time.sleep(0.25)
        assert order.waybill_path, "the background build did not store a waybill"
        assert os.path.isfile(waybill_file_path(order.waybill_path)), "waybill file is missing"
        page.goto(base + f"/document/sales/update/{order.pk}", wait_until="networkidle")
        started = time.time()
        with page.context.expect_page(timeout=15000) as tab:
            page.click(".download-waybill")
        # the page opens an empty tab inside the click and points it at the PDF when the server answers
        tab.value.wait_for_url("**/*.pdf", timeout=15000, wait_until="commit")
        print(f"waybill click -> PDF opened: {time.time() - started:.2f} s (order {order.pk})")
        tab.value.close()

    def theme_toggle_saved_without_reload():
        from django.contrib.auth import get_user_model

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        users = get_user_model().objects.filter(username="ui_check")
        saved = users.values_list("theme", flat=True).first()
        try:
            page.goto(base + "/home", wait_until="networkidle")
            page.wait_for_function("typeof Chart !== 'undefined' && Chart.defaults.color", timeout=10000)
            before = page.get_attribute("html", "data-theme")
            chart_color = page.evaluate("Chart.defaults.color")
            page.evaluate("window.__noReload = true")
            page.click(".topbar [data-theme-toggle]")
            after = page.get_attribute("html", "data-theme")
            assert after != before and after in ("ekopen", "ekopen-dark"), f"theme {before} -> {after}"
            assert page.evaluate("window.__noReload === true"), "the page was reloaded"
            page.wait_for_function(f"Chart.defaults.color !== {chart_color!r}", timeout=5000)  # chart redrawn
            expected = "dark" if after == "ekopen-dark" else "light"
            deadline = time.time() + 5
            while time.time() < deadline and users.values_list("theme", flat=True).first() != expected:
                time.sleep(0.1)
            assert users.values_list("theme", flat=True).first() == expected, "CustomUser.theme was not saved"
            # the next page starts in the saved theme: data-theme is already right in the server HTML
            html = page.request.get(base + "/document/sales/list").text()
            assert f'data-theme="{after}"' in html or expected == "light", "server HTML ignores the saved theme"
            page.goto(base + "/document/sales/list", wait_until="load")
            assert page.get_attribute("html", "data-theme") == after, "theme lost after navigation"
        finally:
            users.update(theme=saved)

    def sale_form_total_and_button_on_screen():
        # a long sale on a short screen: whatever the scroll, the total and "Sotuvni yakunlash" stay on the screen
        page.goto(base + "/document/sales/create", wait_until="networkidle")
        # 15 rows; the API instead of clicks: the open product list of a new row covers the "Qator qo'shish" button
        page.evaluate("() => { const t = document.querySelector('[data-lines]'); for (let i = 0; i < 14; i++) t.linesApi.addRow(false); }")
        assert page.locator("tr.line").count() >= 15, "rows were not added"
        page.evaluate("document.getElementById('due-date-field').hidden = false")  # the tallest side panel (a debt)
        vh = page.viewport_size["height"]

        def on_screen(selector):
            boxes = [b for b in (el.bounding_box() for el in page.locator(selector).all() if el.is_visible()) if b]
            return any(b["y"] >= 0 and b["y"] + b["height"] <= vh for b in boxes)

        for where in ("0", "document.body.scrollHeight / 2", "document.body.scrollHeight"):
            page.evaluate(f"window.scrollTo(0, {where})")
            page.wait_for_timeout(100)
            assert on_screen("#complete-sale"), f"button off screen at scroll {where}"
            assert on_screen("aside [data-lines-total]"), f"total off screen at scroll {where}"
        page.screenshot(path=os.path.join(out_dir, "flow_sale_form_long_scrolled.png"))

    def sidebar_rail_default_and_remembered():
        page.goto(base + "/home", wait_until="networkidle")
        if page.viewport_size["width"] < 1024:
            # no rail below lg: the drawer opens from the top bar and Esc closes it
            page.click(".topbar label[for=sidebarMenu]")
            page.wait_for_selector(".drawer-side .sidebar a[href='/document/sales/list']", state="visible", timeout=5000)
            page.keyboard.press("Escape")
            page.wait_for_function("!document.getElementById('sidebarMenu').checked", timeout=5000)
            return
        page.evaluate("localStorage.removeItem('ekopen.rail')")
        try:
            page.reload(wait_until="networkidle")
            narrow = page.evaluate("window.innerWidth < 1440")
            rail = page.get_attribute("html", "data-rail")
            assert rail == ("1" if narrow else "0"), f"default rail {rail} at width {page.viewport_size['width']}"
            assert page.evaluate("localStorage.getItem('ekopen.rail')") is None, "the default was stored as a choice"
            page.click(".topbar [data-rail-toggle]")
            page.reload(wait_until="networkidle")
            assert page.get_attribute("html", "data-rail") == ("0" if narrow else "1"), "the user's choice was lost"
        finally:
            page.evaluate("localStorage.removeItem('ekopen.rail')")

    def customer_link_pending_request():
        import src.core.models as core_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        page.goto(base + "/customers/telegram-requests/", wait_until="networkidle")
        card = page.locator("article", has_text="Yangi Haridor")
        assert card.locator("text=Mos keldi:").count() == 1, "no phone suggestion on the card"
        assert card.locator("input[name=customer]").input_value() == str(ids["tg_customer_unlinked"]), \
            "the suggested customer is not pre-selected"
        card.locator('button[value="link"]').click()
        page.wait_for_url("**/customers/telegram-requests/", timeout=10000)
        page.wait_for_selector("#toast-root .alert-success", timeout=5000)
        link = core_models.CustomerTelegram.objects.filter(customer_id=ids["tg_customer_unlinked"]).first()
        assert link is not None and link.chat_id == 999000203, "the customer was not linked"
        assert core_models.CustomerNotification.objects.filter(
            customer_id=ids["tg_customer_unlinked"], kind="linked").exists(), "no 'Siz … ulandingiz' message queued"
        assert page.locator("article", has_text="Yangi Haridor").count() == 0, "the linked request is still listed"

    def customer_unlink_from_customer_page():
        import src.core.models as core_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        page.goto(base + f"/customers/{ids['tg_customer_unlinked']}#telegram", wait_until="networkidle")
        page.click('#telegram button[value="unlink"]')
        page.wait_for_selector("#confirm-dialog[open]", timeout=5000)
        page.click("[data-confirm-ok]")
        page.wait_for_url(f"**/customers/{ids['tg_customer_unlinked']}*", timeout=10000)
        page.wait_for_selector("#telegram >> text=Ulanmagan", timeout=5000)
        assert not core_models.CustomerTelegram.objects.filter(customer_id=ids["tg_customer_unlinked"]).exists()
        request = core_models.TelegramLinkRequest.objects.get(chat_id=999000203)
        assert request.status == "pending", f"request is {request.status}, not back to pending"

    def send_waybill_to_linked_customer():
        assert telegram is not None, "no fake Telegram"
        before = len(telegram.sent("sendDocument"))
        page.goto(base + f"/document/sales/update/{ids['tg_linked_order']}", wait_until="networkidle")
        page.wait_for_selector(".js-send-telegram:not([disabled])", timeout=10000)
        page.click(".js-send-telegram")
        page.wait_for_selector("#toast-root .alert-success", timeout=15000)
        sent = telegram.sent("sendDocument")
        assert len(sent) == before + 1, "no sendDocument reached Telegram"
        assert b"999000201" in sent[-1], "the PDF did not go to the customer's chat"

    def send_waybill_offline_is_queued():
        import src.core.models as core_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        assert telegram is not None, "no fake Telegram"
        order_id = ids["tg_linked_order"]
        before = core_models.CustomerNotification.objects.filter(doc_order_id=order_id, status="pending").count()
        telegram.down = True
        try:
            page.goto(base + f"/document/sales/update/{order_id}", wait_until="networkidle")
            page.wait_for_selector(".js-send-telegram:not([disabled])", timeout=10000)
            page.click(".js-send-telegram")
            toast = page.wait_for_selector("#toast-root .alert-warning", timeout=15000)
            text = toast.inner_text()
            assert "Internet yo'q — yuk xati navbatga qo'yildi, internet kelganda yuboriladi." in text, \
                f"toast says {text!r}"
            note = "Internet yo'q — bosilsa yuk xati navbatga qo'yiladi, internet kelganda yuboriladi"
            page.wait_for_function(f"document.querySelector('.js-tg-tip').dataset.tip === {note!r}", timeout=10000)
            assert not page.is_disabled(".js-send-telegram"), "the button is disabled without internet"
            after = core_models.CustomerNotification.objects.filter(doc_order_id=order_id, status="pending").count()
            assert after == before + 1, "the waybill was not queued"
        finally:
            telegram.down = False

    def send_button_disabled_for_unlinked_customer():
        page.goto(base + f"/document/sales/update/{ids['completed_order']}", wait_until="networkidle")
        page.wait_for_function("document.querySelector('.js-tg-tip').dataset.tip !== 'Tekshirilmoqda…'", timeout=10000)
        assert page.is_disabled(".js-send-telegram"), "the button is enabled for an unlinked customer"
        tip = page.get_attribute(".js-tg-tip", "data-tip")
        assert tip == "Haridor hali botga ulanmagan", f"tooltip says {tip!r}"
        page.hover(".js-tg-tip")
        page.wait_for_timeout(300)
        assert page.locator("text=Telegram: ulanmagan").count() == 1, "no 'Telegram: ulanmagan' badge"

    def phone_filter_sheet_and_count():
        if not phone:
            return
        page.goto(base + "/document/purchase/list?status=completed", wait_until="networkidle")
        badge = page.locator('[data-filter-count="purchase-filters"]')
        assert badge.is_visible() and badge.text_content() == "1", f"filter count {badge.text_content()!r}"
        assert not page.is_visible("#purchase-filters select[name=status]"), "the sheet is open before a tap"
        page.click('[data-sheet-open="purchase-filters"]')
        page.wait_for_selector("#purchase-filters select[name=status]", state="visible", timeout=5000)
        page.keyboard.press("Escape")
        page.wait_for_selector("#purchase-filters select[name=status]", state="hidden", timeout=5000)

    def phone_sale_line_stepper_and_sheet():
        if not phone:
            return
        page.goto(base + "/document/sales/create", wait_until="networkidle")
        pick('input.line-search >> nth=0', "UI-check mahsulot 1")
        page.click('tr.line >> nth=0 >> [data-step="1"]')
        assert page.input_value('input[name="form-0-quantity"]') == "2", "+ did not add 1"
        assert page.text_content(".sheet-toggle [data-lines-total]") == "20,000.00", "the bar total did not follow"
        assert not page.is_visible("#id_paid_amount"), "the summary sheet is open before a tap"
        page.click(".sheet-toggle")
        page.wait_for_selector("#id_paid_amount", state="visible", timeout=5000)
        page.click(".sheet-toggle")
        page.wait_for_selector("#id_paid_amount", state="hidden", timeout=5000)
        # completing without a customer opens the sheet at the customer field
        page.click("#complete-sale")
        page.wait_for_selector("#customer-search.input-error", state="visible", timeout=5000)

    def sale_without_customer_then_completed():
        """F4: "Yakunlash" without a customer is never silent (the phone sheet opens at the customer field, its error
        and a toast show); a customer and a partial payment chosen in the sheet complete the sale."""
        import src.documents.models as doc_models

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        before = doc_models.DocOrder.objects.filter(is_completed=True).count()
        page.goto(base + "/document/sales/create", wait_until="networkidle")
        if phone:
            status = page.locator(".sheet-open-row [data-sheet-status]")
            assert status.is_visible() and "Haridor tanlanmagan" in status.inner_text(), "the bar does not say no customer"
            assert page.is_visible(".sheet-open-row"), "no 'Haridor va to'lov' button"
        pick('input.line-search >> nth=0', "UI-check mahsulot 1")
        page.press('input[name="form-0-quantity"]', "Enter")
        page.wait_for_selector('input[name="form-1-product"]', state="attached", timeout=5000)
        pick('input.line-search >> nth=1', "UI-check mahsulot 2")
        assert page.text_content("aside [data-lines-total]") == "15,000.00", "total is not 15 000"
        page.click("#complete-sale")
        page.wait_for_selector("#customer-error:not(.hidden)", state="visible", timeout=5000)
        assert page.is_visible("#customer-search.input-error"), "the customer field is not marked"
        page.wait_for_selector("#toast-root .alert-error >> text=haridorni tanlang", timeout=5000)
        if phone:
            assert page.evaluate("document.getElementById('sale-summary').classList.contains('is-open')"), "sheet closed"
        assert page.evaluate("document.activeElement.id") == "customer-search", "the cursor is not in the customer field"
        assert not page.is_visible("#confirm-dialog[open]"), "confirm opened without a customer"
        pick("#customer-search", "UI-check hari")
        assert page.input_value("#customer-select") == str(ids["customer"]), "customer was not chosen"
        assert page.is_hidden("#customer-error"), "the customer error stays after choosing"
        page.fill("#id_paid_amount", "5000")
        if phone:
            assert "UI-check haridor" in page.inner_text(".sheet-open-row [data-sheet-status]"), "bar has no customer name"
        page.click("#complete-sale")
        page.wait_for_selector("#confirm-dialog[open]", timeout=5000)
        page.click("[data-confirm-ok]")
        page.wait_for_url("**/document/sales/update/*", timeout=15000)
        after = doc_models.DocOrder.objects.filter(is_completed=True).count()
        assert after == before + 1, f"completed orders {before} -> {after}"
        order = doc_models.DocOrder.objects.filter(is_completed=True).order_by("-id").first()
        assert order.customer_id == ids["customer"], "wrong customer"
        assert order.paid_amount == 5000 and order.total_sum == 15000, f"paid {order.paid_amount} / {order.total_sum}"

    def purchase_saved_and_written_to_warehouse():
        """F4 for the purchase form: an empty price is caught in the browser, then save -> paid amount in the sheet
        -> "Kirim qilish" -> confirm: the stock grows."""
        import src.core.models as core_models
        import src.documents.models as doc_models
        from django.db.models import Sum

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        product = core_models.Product.objects.get(name="UI-check mahsulot 1")
        stock = doc_models.Warehouse.objects.filter(product=product).aggregate(q=Sum("quantity"))["q"] or 0
        page.goto(base + "/document/purchase/create", wait_until="networkidle")
        pick('input.line-search >> nth=0', "UI-check mahsulot 1")
        page.fill('input[name="form-0-quantity"]', "3")
        page.click("#purchase-summary .sheet-foot .btn-primary")
        page.wait_for_selector("tr.line .line-error:not(.hidden) >> text=Narxni kiriting", timeout=5000)
        assert "/document/purchase/create" in page.url, "posted with an empty price"
        page.fill('input[name="form-0-purchase_price"]', "7000")
        if phone:
            page.click(".sheet-open-row")
            page.wait_for_selector("#id_supplier", state="visible", timeout=5000)
        page.fill("#id_supplier", "UI-check zavod")
        if phone:
            assert "UI-check zavod" in page.inner_text("[data-sheet-status]"), "the bar does not show the supplier"
        page.click("#purchase-summary .sheet-foot .btn-primary")
        page.wait_for_url("**/document/purchase/update/*", timeout=15000)
        if phone:
            assert not page.is_visible("#id_paid_amount"), "the sheet is open before a tap"
        page.evaluate("Ekopen.revealField(document.getElementById('id_paid_amount'))")
        page.fill("#id_paid_amount", "1000")
        page.click("#complete-purchase")
        page.wait_for_selector("#confirm-dialog[open]", timeout=5000)
        page.click("[data-confirm-ok]")
        page.wait_for_load_state("networkidle")
        purchase = doc_models.DocPurchase.objects.order_by("-id").first()
        assert purchase.status == "completed" and purchase.supplier == "UI-check zavod", f"purchase {purchase.status}"
        assert purchase.paid_amount == 1000, f"paid {purchase.paid_amount}"
        now = doc_models.Warehouse.objects.filter(product=product).aggregate(q=Sum("quantity"))["q"] or 0
        assert now == stock + 3, f"stock {stock} -> {now}"

    def many_rows_customer():
        """A customer with 25 payments, 25 manual debts and 25 Telegram messages (created once)."""
        import src.core.models as core_models
        from django.utils import timezone
        from src.services.manual_debt import create_manual_debt
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.get(username="ui_check")
        customer, created = core_models.Customer.objects.get_or_create(
            first_name="UI-check", last_name="ko'p yozuv", defaults={"phone_number": "+998000000099", "created_by": user})
        if created:
            for i in range(25):
                create_manual_debt(customer=customer, amount=1000 + i, debt_date=timezone.localdate(),
                                   note=f"UI-check qarz {i}", user=user)
                core_models.PaymentHistory.objects.create(customer=customer, amount=10 + i, payment_type="payment",
                                                          old_debt=True, created_by=user)
                core_models.CustomerNotification.objects.create(customer=customer, kind="payment", status="sent")
            core_models.CustomerDebt.objects.filter(customer=customer).update(
                total_debt=sum(1000 + i for i in range(25)) - sum(10 + i for i in range(25)))
        return customer

    def customer_page_card_and_more_links():
        """F1 + F2: the debt card lines add up to the big number (and to debt_breakdown); each "Ko'proq ko'rish"
        opens its list filtered by the customer, 20 rows, the customer shown as the filter."""
        from decimal import Decimal
        from src.services.customer_debt import debt_breakdown

        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        customer = many_rows_customer()
        detail = base + f"/customers/{customer.pk}"
        page.goto(detail, wait_until="networkidle")
        num = lambda t: Decimal(t.replace(",", "").replace("so'm", "").strip())
        lines = {el.get_attribute("data-debt-line"): num(el.inner_text()) for el in page.locator("[data-debt-line]").all()}
        big = num(page.locator(".kpi-value").first.inner_text())
        b = debt_breakdown(customer)
        assert big == b.total, f"big number {big} != {b.total}"
        assert sum(lines.values()) == big, f"lines {lines} do not add up to {big}"
        assert lines.get("purchases") == b.from_purchases, f"Xariddan {lines.get('purchases')} != {b.from_purchases}"
        links = page.locator("[data-more-link]")
        assert links.count() == 3, f"{links.count()} 'Ko'proq ko'rish' links"
        hrefs = [a.get_attribute("href") for a in links.all()]
        for href in hrefs:
            page.goto(base + href, wait_until="networkidle")
            rows = page.locator(".m-list > article" if phone else ".table-wrap tbody tr")
            assert rows.count() == 20, f"{href}: {rows.count()} rows"
            if "telegram-xabarlar" in href:
                assert "ko'p yozuv" in page.inner_text("h1"), f"{href}: no customer name in the title"
            elif phone:
                assert "ko'p yozuv" in page.inner_text("[data-customer-chip]"), f"{href}: no customer chip"
            else:
                chosen = page.eval_on_selector("select[name=customer]", "s => s.options[s.selectedIndex].text")
                assert "ko'p yozuv" in chosen, f"{href}: filter shows {chosen!r}"

    def manual_debt_from_customer_page():
        """F3: "Qo'lda qarz" on the customer page -> the customer is chosen -> save -> back, the new row on top."""
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
        customer = many_rows_customer()
        page.goto(base + f"/customers/{customer.pk}", wait_until="networkidle")
        page.click(".page-actions a[href^='/payments/manual-debt/create']")
        page.wait_for_url("**/payments/manual-debt/create**", timeout=10000)
        assert page.input_value("#customer-search") == "UI-check ko'p yozuv", "the customer is not chosen"
        assert page.input_value("input[name=customer]") == str(customer.pk), "hidden customer id is empty"
        note = f"UI-check flow {time.time():.0f}"
        page.fill("input[name=amount]", "777")
        page.fill("input[name=note]", note)
        page.click("#submit-button")
        page.wait_for_url(f"**/customers/{customer.pk}", timeout=10000)
        page.wait_for_selector("#toast-root .alert-success", timeout=5000)
        if phone:
            page.locator("details", has_text="Qo'lda qo'shilgan qarzlar").locator("summary").click()
        first = page.locator("details", has_text="Qo'lda qo'shilgan qarzlar").locator("tbody tr").first
        assert note in first.inner_text(), f"the new debt is not on top: {first.inner_text()!r}"

    step("sale_form_total_and_button_on_screen", sale_form_total_and_button_on_screen)
    step("phone_filter_sheet_and_count", phone_filter_sheet_and_count)
    step("phone_sale_line_stepper_and_sheet", phone_sale_line_stepper_and_sheet)
    step("sidebar_rail_default_and_remembered", sidebar_rail_default_and_remembered)
    step("order_form_one_step_sale", order_form_one_step_sale)
    step("waybill_built_in_background_after_sale", waybill_built_in_background_after_sale)
    step("theme_toggle_saved_without_reload", theme_toggle_saved_without_reload)
    step("order_form_server_error_keeps_lines", order_form_server_error_keeps_lines)
    step("customer_search_full_name_and_phone", customer_search_full_name_and_phone)
    step("order_form_duplicate_product_blocked", order_form_duplicate_product_blocked)
    step("order_form_stock_limit_shown", order_form_stock_limit_shown)
    step("command_palette_opens_and_navigates", command_palette_opens_and_navigates)
    step("completed_order_has_telegram_button", completed_order_has_telegram_button)
    step("return_form_waybill_search_fills_products", return_form_waybill_search_fills_products)
    step("payment_form_customer_loads_orders", payment_form_customer_loads_orders)
    step("order_form_quick_customer_created", order_form_quick_customer_created)
    step("list_sorted_by_column", list_sorted_by_column)
    step("warehouse_price_error_under_field", warehouse_price_error_under_field)
    step("return_completed_on_create_page", return_completed_on_create_page)
    step("payment_form_prefilled_from_receipt", payment_form_prefilled_from_receipt)
    step("customer_link_pending_request", customer_link_pending_request)
    step("customer_unlink_from_customer_page", customer_unlink_from_customer_page)
    step("send_waybill_to_linked_customer", send_waybill_to_linked_customer)
    step("send_waybill_offline_is_queued", send_waybill_offline_is_queued)
    step("send_button_disabled_for_unlinked_customer", send_button_disabled_for_unlinked_customer)
    step("sale_without_customer_then_completed", sale_without_customer_then_completed)
    step("purchase_saved_and_written_to_warehouse", purchase_saved_and_written_to_warehouse)
    step("customer_page_card_and_more_links", customer_page_card_and_more_links)
    step("manual_debt_from_customer_page", manual_debt_from_customer_page)
    return results


def parse_viewports(text):
    """"phone-s,laptop-hd" or "1280x720" -> [(name, {"width", "height"})]."""
    result = []
    for item in [v.strip() for v in text.split(",") if v.strip()]:
        if item in VIEWPORTS:
            width, height = VIEWPORTS[item]
        else:
            width, height = (int(v) for v in item.lower().split("x"))
        result.append((item, {"width": width, "height": height}))
    return result


SITE_VIEWPORTS = "phone-s,phone-l,tablet,laptop-hd,desktop"

# One public page: one <h1>, a canonical link, every <img> with width/height/alt, the call bar on phones only.
SITE_JS = r"""
() => {
  const d = document.documentElement, vw = d.clientWidth;
  const imgs = [...document.querySelectorAll('img')];
  const bad = imgs.filter(i => !i.getAttribute('width') || !i.getAttribute('height') || !i.hasAttribute('alt'))
                  .map(i => i.currentSrc || i.src);
  const bar = document.querySelector('[data-call-bar]');
  const barShown = !!bar && getComputedStyle(bar).display !== 'none' && bar.getBoundingClientRect().height > 0;
  return {h_overflow: d.scrollWidth > vw, scroll_width: d.scrollWidth, h1: document.querySelectorAll('h1').length,
          canonical: (document.querySelector('link[rel=canonical]') || {}).href || null, images: imgs.length,
          images_bad: bad, call_bar: bar ? barShown : null, lang: d.lang};
}
"""

LCP_JS = r"""
() => new Promise(resolve => {
  let last = null;
  new PerformanceObserver(list => { last = list.getEntries().at(-1); }).observe({type: 'largest-contentful-paint', buffered: true});
  setTimeout(() => resolve(last ? {tag: last.element ? last.element.tagName.toLowerCase() : null, url: last.url || null,
                                    time_ms: Math.round(last.startTime), area: last.size} : null), 500);
})
"""


# Recorded from the first byte of every public page (an init script): layout shifts not caused by input (CLS) and
# long tasks (> 50 ms on the main thread).
PERF_INIT_JS = r"""
window.__perf = {cls: 0, shifts: [], long: []};
try {
  new PerformanceObserver(list => { for (const e of list.getEntries()) if (!e.hadRecentInput) {
    window.__perf.cls += e.value;
    window.__perf.shifts.push((e.sources || []).map(s => s.node ? s.node.nodeName + '.' + (s.node.className || '') : '?').join(',').slice(0, 80));
  } }).observe({type: 'layout-shift', buffered: true});
  new PerformanceObserver(list => { for (const e of list.getEntries()) window.__perf.long.push(Math.round(e.duration)); })
    .observe({type: 'longtask', buffered: true});
} catch (e) {}
"""
PERF_JS = "() => ({cls: +window.__perf.cls.toFixed(4), shifts: window.__perf.shifts.slice(0, 5), long_tasks: window.__perf.long})"

# Scrolls down the page a screen at a time (lazy images load, scroll animations run, CLS counts), then back up.
SCROLL_THROUGH_JS = r"""
async () => {
  const pause = ms => new Promise(r => setTimeout(r, ms));
  for (let y = 0; y < document.documentElement.scrollHeight; y += Math.round(innerHeight * 0.8)) {
    window.scrollTo({top: y, behavior: 'instant'}); await pause(60);
  }
  window.scrollTo({top: 0, behavior: 'instant'}); await pause(200);
}
"""

# The public site's first screen: on phones the bottom action bar (call / price / Telegram) is inside the window,
# on wider screens the header's phone button is.
SITE_FIRST_SCREEN_JS = r"""
() => {
  const vw = innerWidth, vh = innerHeight, phone = vw < 768;
  const el = document.querySelector(phone ? '[data-action-bar]' : '.site-header a[href^="tel:"]');
  if (!el) return {selector: phone ? 'action bar' : 'header phone', present: false};
  const r = el.getBoundingClientRect();
  return {selector: phone ? 'action bar' : 'header phone', present: true,
          inside: r.width > 0 && r.left >= -0.5 && r.right <= vw + 0.5 && r.top >= -0.5 && r.bottom <= vh + 0.5,
          rect: [r.left, r.top, r.right, r.bottom].map(Math.round)};
}
"""

# Texts a visitor cannot see: opacity (with the ancestors') under 0.99 or visibility hidden. [hidden] parts (the
# phone menu, the theme switch without JS), closed dialogs / <details> answers, screen-reader-only texts and disabled
# controls (dimmed on purpose) are left out.
HIDDEN_TEXT_JS = r"""
() => {
  const out = []; let checked = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Set();
  while (walker.nextNode()) {
    const el = walker.currentNode.parentElement;
    if (!el || seen.has(el) || !walker.currentNode.textContent.trim()) continue;
    seen.add(el);
    if (el.closest('script,style,template,noscript,[hidden],dialog:not([open]),details:not([open]) > :not(summary),.sr-only,[aria-hidden="true"],[disabled]')) continue;
    const r = el.getBoundingClientRect(); if (!r.width || !r.height) continue;
    checked++;
    let opacity = 1; for (let n = el; n; n = n.parentElement) opacity *= +getComputedStyle(n).opacity;
    if (opacity < 0.99 || getComputedStyle(el).visibility === 'hidden')
      out.push(el.tagName.toLowerCase() + ' "' + walker.currentNode.textContent.trim().slice(0, 30) + '" ' + opacity.toFixed(2));
  }
  return {checked, hidden: out.length, samples: out.slice(0, 8)};
}
"""
# (longhands on purpose: Tailwind scans this file too, and the bare shorthand would add a utility class to app.css)
NO_MOTION_CSS = "*, *::before, *::after { animation: none !important; transition-duration: 0s !important; }"


def site_pages(ids):
    return [
        ("home", "/"),
        ("works", "/ishlar/"),
        ("works-window", "/ishlar/?tur=window"),
        ("work", f"/ishlar/{ids['site_work']}-x/"),  # wrong slug on purpose: the 301 lands on the real URL
        ("calculator", "/kalkulyator/"),
        ("thanks", "/ariza/rahmat/"),
        ("404", "/bunday-sahifa-yoq/"),
        ("closed", "/"),
    ]


def site_visits(browser, args, out_dir, site_base, ids, vp_name, viewport, theme):
    """Every public page at one viewport in one colour scheme, each in a fresh context (a first visit, cold cache,
    like a visitor from Google). Screenshots: <out-dir>/<viewport>/<theme>/<page>.png."""
    import src.core.models as core_models

    run_dir = os.path.join(out_dir, vp_name, theme)
    os.makedirs(run_dir, exist_ok=True)
    phone = viewport["width"] < 768
    rows = []
    for label, path in site_pages(ids):
        ctx = browser.new_context(viewport=viewport, has_touch=viewport["width"] < 1024, color_scheme=theme)
        ctx.add_init_script(PERF_INIT_JS)
        page = ctx.new_page()
        rec = PageRecorder(page, args.offline, allowed_hosts=(HOST, SITE_HOST))
        if label == "closed":
            core_models.SiteSettings.objects.filter(singleton_key=1).update(is_site_enabled=False)
        layout = contrast = None
        try:
            response = page.goto(site_base + path, wait_until="load", timeout=60000)
            page.wait_for_load_state("networkidle", timeout=15000)
            first_load = dict(rec.bytes_by_type)
            lcp = page.evaluate(LCP_JS)
            facts = page.evaluate(SITE_JS)
            first_screen = page.evaluate(SITE_FIRST_SCREEN_JS)
            page.evaluate(SCROLL_THROUGH_JS)  # lazy images in, every scroll animation once
            page.wait_for_load_state("networkidle", timeout=15000)
            perf = page.evaluate(PERF_JS)
            page.screenshot(path=os.path.join(run_dir, f"{label}.png"), full_page=True)
            if args.layout:
                layout = page.evaluate(RESPONSIVE_JS, viewport["width"] <= PHONE_MAX_WIDTH)
                page.screenshot(path=os.path.join(run_dir, f"{label}.screen.png"))
            if args.contrast:  # the resting design: no element caught in the middle of a fade
                page.add_style_tag(content=NO_MOTION_CSS)
                contrast = page.evaluate(CONTRAST_JS)
        finally:
            if label == "closed":
                core_models.SiteSettings.objects.filter(singleton_key=1).update(is_site_enabled=True)
        problems = []
        if facts["h_overflow"]:
            problems.append(f"sideways scroll ({facts['scroll_width']} px)")
        if facts["h1"] != 1:
            problems.append(f"{facts['h1']} <h1>")
        if not facts["canonical"]:
            problems.append("no canonical")
        if facts["images_bad"]:
            problems.append(f"img without width/height/alt: {facts['images_bad'][:3]}")
        if label != "closed" and facts["call_bar"] is not None and facts["call_bar"] != phone:
            problems.append(f"call bar {'hidden' if phone else 'shown'} at {viewport['width']} px")
        if label != "closed" and first_screen["present"] and not first_screen["inside"]:
            problems.append(f"{first_screen['selector']} not on the first screen {first_screen['rect']}")
        if perf["cls"] > 0.01:
            problems.append(f"CLS {perf['cls']} {perf['shifts'][:2]}")
        expected = {"404": 404, "closed": 503}.get(label)
        # Chromium logs the document's own 404 / 503 as a console error: that status is the point here
        errors = [e for e in rec.console_errors
                  if not (expected and e.endswith(f"status of {expected} ({'Not Found' if expected == 404 else 'Service Unavailable'})"))]
        if errors:
            problems.append(f"console: {errors[:3]}")
        if expected and (response is None or response.status != expected):
            problems.append(f"status {response.status if response else None}, expected {expected}")
        if rec.external:
            problems.append(f"external: {sorted(set(rec.external))[:3]}")
        if layout:
            if layout["wide"]:
                problems.append(f"wider than the window: {layout['wide'][:3]}")
            if layout["small_targets"]:
                problems.append(f"{layout['small_targets']} tap targets under 44 px: "
                                f"{[(x['el'][:30], x['text'], x['size']) for x in layout['small_samples'][:3]]}")
            if layout["small_inputs"]:
                problems.append(f"inputs under 16 px: {[x['el'][:40] for x in layout['small_input_samples'][:3]]}")
        if contrast and contrast["failed"]:
            problems.append(f"{contrast['failed']} texts below AA: "
                            f"{[(x['text'], x['ratio'], x['need']) for x in contrast['samples'][:3]]}")
        rows.append({
            "viewport": vp_name, "theme": theme, "label": label, "path": path,
            "status": response.status if response else None, "final_path": urlsplit(page.url).path,
            "bytes_first_load": first_load,
            "bytes_without_images": sum(v for k, v in first_load.items() if k != "img"),
            "lcp": lcp, "lcp_bytes": rec.bytes_by_url.get((lcp or {}).get("url") or "", None),
            "cls": perf["cls"], "long_tasks": perf["long_tasks"],
            "contrast_checked": contrast["checked"] if contrast else None,
            "facts": facts, "first_screen": first_screen, "problems": problems,
        })
        ctx.close()
    return rows


MOTION_PAGES = ("home", "works", "work", "calculator", "thanks", "404")
SCROLL_STOPS = (0, 15, 30, 45, 60, 75, 90)  # % of the home page's scroll range
STORY_STOPS = (10, 30, 50, 70, 95)  # % of "Deraza qanday yasaladi"'s pinned range
CPU_RATE = 4  # a cheap phone: DevTools' "4x slowdown"

# Scrolls from one point to another over `ms` like a finger would (one step per frame) and records every frame:
# the frames, the frames lost (intervals over 1.5 frames of 60 Hz), the long tasks meanwhile.
FRAMES_JS = r"""
async ([selector, ms]) => {
  const el = selector ? document.querySelector(selector) : null;
  const top = el ? el.getBoundingClientRect().top + scrollY : 0;
  const end = el ? top + el.offsetHeight - innerHeight : document.documentElement.scrollHeight - innerHeight;
  window.scrollTo({top, behavior: 'instant'});
  await new Promise(r => setTimeout(r, 300));
  const longBefore = window.__perf.long.length, times = [];
  await new Promise(resolve => {
    let start = null;
    const frame = now => {
      if (start === null) start = now;
      times.push(now);
      const t = Math.min(1, (now - start) / ms);
      window.scrollTo({top: top + (end - top) * t, behavior: 'instant'});
      if (t < 1) requestAnimationFrame(frame); else resolve();
    };
    requestAnimationFrame(frame);
  });
  let dropped = 0;
  for (let i = 1; i < times.length; i++) { const gap = times[i] - times[i - 1]; if (gap > 25) dropped += Math.round(gap / 16.667) - 1; }
  const seconds = (times.at(-1) - times[0]) / 1000;
  return {frames: times.length, fps: +(times.length / seconds).toFixed(1), dropped, px: Math.round(end - top),
          long_tasks: window.__perf.long.slice(longBefore)};
}
"""


def motion_checks(browser, out_dir, site_base, ids):
    """--site --motion: the animations are an extra, never a condition.
    1. prefers-reduced-motion and JavaScript off (phone-s, desktop): every text of every public page is visible
       (opacity 1); full-page screenshots in <out-dir>/reduced-motion/ and <out-dir>/no-js/.
    2. The home page at 0/15/30/45/60/75/90 % of its scroll and "Deraza qanday yasaladi" at 10/30/50/70/95 % of its
       pinned range, phone-s and desktop, light and dark: <out-dir>/scroll/ and <out-dir>/build_story/.
    3. phone-s with the CPU 4x slower (CDP Emulation.setCPUThrottlingRate): the long tasks while the home page loads,
       then the frames while scrolling through the build story and the whole page (a problem: a long task while
       scrolling or more than 5 % of the frames lost)."""
    result = {"passes": [], "cpu": [], "shots": 0}
    pages = [(label, path) for label, path in site_pages(ids) if label in MOTION_PAGES]
    for mode, options in (("reduced-motion", {"reduced_motion": "reduce"}), ("no-js", {"java_script_enabled": False})):
        folder = os.path.join(out_dir, mode)
        os.makedirs(folder, exist_ok=True)
        for vp_name, viewport in parse_viewports("phone-s,desktop"):
            ctx = browser.new_context(viewport=viewport, has_touch=viewport["width"] < 1024, **options)
            page = ctx.new_page()
            for label, path in pages:
                page.goto(site_base + path, wait_until="networkidle")
                page.screenshot(path=os.path.join(folder, f"{vp_name}-{label}.png"), full_page=True)
                hidden = page.evaluate(HIDDEN_TEXT_JS)
                problems = [f"{hidden['hidden']} texts not visible: {hidden['samples'][:3]}"] if hidden["hidden"] else []
                result["passes"].append({"mode": mode, "viewport": vp_name, "label": label, "checked": hidden["checked"],
                                         "problems": problems})
            ctx.close()

    for folder in ("scroll", "build_story"):
        os.makedirs(os.path.join(out_dir, folder), exist_ok=True)
    for vp_name, viewport in parse_viewports("phone-s,desktop"):
        for theme in ("light", "dark"):
            ctx = browser.new_context(viewport=viewport, has_touch=viewport["width"] < 1024, color_scheme=theme)
            page = ctx.new_page()
            page.goto(site_base + "/", wait_until="networkidle")
            page.evaluate(SCROLL_THROUGH_JS)
            for stop in SCROLL_STOPS:
                page.evaluate("p => window.scrollTo({top: (document.documentElement.scrollHeight - innerHeight) * p / 100,"
                              " behavior: 'instant'})", stop)
                page.wait_for_timeout(400)
                page.screenshot(path=os.path.join(out_dir, "scroll", f"{vp_name}-{theme}-{stop:02d}.png"))
                result["shots"] += 1
            for stop in STORY_STOPS:
                page.evaluate("p => { const s = document.querySelector('[data-story]'), top = s.getBoundingClientRect().top + scrollY;"
                              " window.scrollTo({top: top + (s.offsetHeight - innerHeight) * p / 100, behavior: 'instant'}); }", stop)
                page.wait_for_timeout(400)
                page.screenshot(path=os.path.join(out_dir, "build_story", f"{vp_name}-{theme}-{stop:02d}.png"))
                result["shots"] += 1
            ctx.close()

    (vp_name, viewport), = parse_viewports("phone-s")
    ctx = browser.new_context(viewport=viewport, has_touch=True)
    ctx.add_init_script(PERF_INIT_JS)
    page = ctx.new_page()
    cdp = ctx.new_cdp_session(page)
    cdp.send("Emulation.setCPUThrottlingRate", {"rate": CPU_RATE})
    page.goto(site_base + "/", wait_until="networkidle")
    page.wait_for_timeout(500)
    load_long = page.evaluate(PERF_JS)["long_tasks"]
    result["cpu"].append({"rate": CPU_RATE, "viewport": vp_name, "part": "page load", "frames": 0, "fps": 0, "dropped": 0,
                          "long_tasks": load_long, "problems": []})
    for part, selector, ms in (("build story", "[data-story]", 4000), ("whole page", None, 8000)):
        frames = page.evaluate(FRAMES_JS, [selector, ms])
        problems = []
        if frames["long_tasks"]:
            problems.append(f"long tasks while scrolling {frames['long_tasks']}")
        if frames["dropped"] > 0.05 * (frames["frames"] + frames["dropped"]):
            problems.append(f"{frames['dropped']} frames lost")
        result["cpu"].append({"rate": CPU_RATE, "viewport": vp_name, "part": part, **frames, "problems": problems})
    ctx.close()
    return result


def run_site(args):
    """--site: the public host, then the CRM "Sayt" pages (see the module docstring)."""
    out_dir = args.out_dir
    os.makedirs(out_dir, exist_ok=True)
    setup_django(args.db_name)
    ids = seed_ids()
    cookie = session_cookie()
    from django.contrib.auth import get_user_model
    from django.test import Client
    from playwright.sync_api import sync_playwright

    import src.core.models as core_models

    seller, _ = get_user_model().objects.get_or_create(username="ui_check_seller", defaults={"role": "seller"})
    seller_client = Client()
    seller_client.force_login(seller)
    seller_cookie = seller_client.cookies["sessionid"].value
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"  # the closed page is switched in the DB inside Playwright's loop

    viewports = parse_viewports(args.viewport or (args.viewports if args.viewports != ",".join(VIEWPORTS) else SITE_VIEWPORTS))
    themes = [args.theme] if args.theme else [t.strip() for t in args.themes.split(",") if t.strip()]
    server = start_server(args.db_name)
    site_base, crm_base = f"http://{SITE_HOST}:{PORT}", f"http://{HOST}:{PORT}"
    report = {"site": [], "crm": [], "seller": {}}
    old_theme = set_user_theme("light")
    try:
        with sync_playwright() as pw:
            browser = launch_browser(pw)
            if args.render_pairs:
                report["render_pairs"] = render_pairs(browser, out_dir, site_base)
            for vp_name, viewport in ([] if args.no_pages else viewports):
                for theme in themes:
                    report["site"].extend(site_visits(browser, args, out_dir, site_base, ids, vp_name, viewport, theme))
            if args.motion:
                report["motion"] = motion_checks(browser, out_dir, site_base, ids)

            for vp_name, viewport in ([] if args.no_pages else parse_viewports("phone-s,laptop-hd")):
                for theme in ("light", "dark"):
                    set_user_theme(theme)
                    run_dir = os.path.join(out_dir, "crm", vp_name, theme)
                    os.makedirs(run_dir, exist_ok=True)
                    ctx = browser.new_context(viewport=viewport, color_scheme=theme, has_touch=viewport["width"] < 1024)
                    ctx.add_cookies([{"name": "sessionid", "value": cookie, "domain": HOST, "path": "/"}])
                    page = ctx.new_page()
                    rec = PageRecorder(page, args.offline)
                    for path in ("/site/settings/", "/site/works/", f"/site/works/{ids['site_work']}/update/",
                                 "/site/calculator/", "/site/calculator/components/",
                                 f"/site/calculator/components/{ids['calc_component']}/update/",
                                 "/site/calculator/templates/", f"/site/calculator/templates/{ids['calc_template']}/update/",
                                 "/site/calculator/test/", "/site/leads/", f"/site/leads/{ids['site_lead']}/"):
                        result = visit(page, rec, crm_base, path, path, run_dir)
                        report["crm"].append({"viewport": vp_name, "theme": theme, "path": path,
                                              "status": result.get("status"),
                                              "h_overflow": (result.get("responsive") or {}).get("h_overflow"),
                                              "console_errors": result.get("console_errors"),
                                              "external": result.get("external_requests")})
                    ctx.close()

            ctx = browser.new_context()
            ctx.add_cookies([{"name": "sessionid", "value": seller_cookie, "domain": HOST, "path": "/"}])
            page = ctx.new_page()
            for path in ("/site/settings/", "/site/works/", "/site/calculator/", "/site/calculator/test/",
                         "/site/leads/", f"/site/leads/{ids['site_lead']}/"):
                report["seller"][path] = page.goto(crm_base + path).status
            if args.flows:
                report["calc_flows"] = calc_flows(browser, out_dir, site_base, crm_base, cookie, args.offline)
                report["lead_flows"] = lead_flows(browser, out_dir, site_base, crm_base, cookie, args.offline, ids)
            ctx.close()
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
        set_user_theme(old_theme)

    with open(os.path.join(out_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"{'viewport':10} {'theme':5} {'page':10} {'status':>6} {'final':24} {'no-img B':>8} {'LCP':>14} "
          f"{'CLS':>6} {'long':>5} problems")
    total = 0
    for row in report["site"]:
        lcp = row["lcp"] or {}
        lcp_text = f"{lcp.get('tag') or '-'} {lcp.get('time_ms', '')}ms" if lcp else "-"
        print(f"{row['viewport']:10} {row['theme']:5} {row['label']:10} {row['status']!s:>6} {row['final_path'][:24]:24} "
              f"{row['bytes_without_images']:>8} {lcp_text:>14} {row['cls']:>6} {max(row['long_tasks'], default=0):>5} "
              f"{'; '.join(row['problems']) or 'ok'}")
        total += len(row["problems"])
    motion = report.get("motion")
    if motion:
        for row in motion["passes"]:
            total += len(row["problems"])
            print(f"{row['mode']:13} {row['viewport']:10} {row['label']:10} {row['checked']:>4} texts  "
                  f"{'; '.join(row['problems']) or 'ok'}")
        for row in motion["cpu"]:
            total += len(row["problems"])
            print(f"cpu x{row['rate']} {row['viewport']:10} {row['part']:12} {row['frames']:>4} frames {row['fps']:>5} fps  "
                  f"dropped {row['dropped']:>3}  long tasks {row['long_tasks']}  {'; '.join(row['problems']) or 'ok'}")
        print(f"scroll screenshots: {motion['shots']} in {out_dir}/scroll and {out_dir}/build_story")
    for row in report["crm"]:
        bad = row["status"] != 200 or row["h_overflow"] or row["console_errors"] or row["external"]
        total += bool(bad)
        print(f"CRM {row['viewport']:10} {row['theme']:5} {row['path']:32} {row['status']} "
              f"{'PROBLEM' if bad else 'ok'}")
    for path, status in report["seller"].items():
        total += status != 403
        print(f"seller {path}: {status}")
    for row in report.get("calc_flows", []):
        total += len(row["problems"])
        print(f"calculator {row['viewport']:10} {row['theme']:5} price {row.get('price')!s:>16} "
              f"admin {row.get('admin_price')!s:>16} {row.get('response_ms')!s:>5} ms  "
              f"{'; '.join(row['problems']) or 'ok'}")
    for row in report.get("render_pairs", []):
        print(f"render {row['name']:28} PNG {row['png_bytes']:>6} B {row['png_ms']:>4} ms  {row['file']}")
    for row in report.get("lead_flows", []):
        total += len(row["problems"])
        print(f"leads {row['step']:28} {row.get('viewport', ''):10} {'; '.join(row['problems']) or 'ok'}")
    if "calc_flows" in report:
        print("calc.js {calc_js} B, calc-model.js {calc_model_js} B, calc-test.js {calc_test_js} B".format(**js_sizes()))
    print(f"TOTAL problems: {total}")


CALC_FLOW_VIEWPORTS = (("phone-s", "light"), ("phone-l", "light"), ("laptop-hd", "light"), ("phone-s", "dark"),
                       ("laptop-hd", "dark"))
CALC_DIMS_JS = "() => [...document.querySelectorAll('[data-calc-svg] .cz-dim-text')].map(t => t.textContent)"
# what the drawing shows: every part (size, opening, fill) and every dimension
CALC_PARTS_JS = ("() => [...document.querySelectorAll('[data-calc-svg] .cz-part')].map(g => g.getAttribute('aria-label'))"
                 ".concat([...document.querySelectorAll('[data-calc-svg] .cz-dim-text')].map(t => t.textContent))")
CALC_STATE_JS = "() => document.querySelector('[data-calc]').dataset.calcState"


def js_sizes():
    return {name.replace("-", "_").replace(".", "_"): os.path.getsize(os.path.join(BASE_DIR, "static", "js", name))
            for name in ("calc.js", "calc-model.js", "calc-test.js")}


def calc_flows(browser, out_dir, site_base, crm_base, cookie, offline):
    """--site --flows: the calculator as a visitor would use it (the owner's double door), then the admin's
    "Sinab ko'rish" with the same construction, in each row's colour scheme (the public site follows the device, the
    CRM page the user's theme). A row without a public price, or with a price other than the admin's, is a problem.
    Screenshots: <out-dir>/flows/<viewport>-<theme>-<step>.png."""
    shots = os.path.join(out_dir, "flows")
    os.makedirs(shots, exist_ok=True)
    rows = []
    for vp_name, theme in CALC_FLOW_VIEWPORTS:
        (_, viewport), = parse_viewports(vp_name)
        row = {"viewport": vp_name, "theme": theme, "problems": []}
        set_user_theme(theme)  # the CRM page follows the user's theme
        problems = row["problems"]
        shot = lambda page, step: page.screenshot(path=os.path.join(shots, f"{vp_name}-{theme}-{step}.png"))
        ctx = browser.new_context(viewport=viewport, has_touch=viewport["width"] < 1024, color_scheme=theme)
        ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=site_base)
        ctx.add_cookies([{"name": "sessionid", "value": cookie, "domain": HOST, "path": "/"}])
        page = ctx.new_page()
        rec = PageRecorder(page, offline, allowed_hosts=(HOST, SITE_HOST))
        posts = []
        page.on("request", lambda r: posts.append(r.url) if r.method == "POST" else None)

        def wait_price(target, other_than=None):
            # other_than: the price shown before a change, still "ok" until the new request is sent
            target.wait_for_function(
                f"(old) => ({CALC_STATE_JS})() === 'ok' && document.querySelector('[data-calc-price]').textContent !== old",
                arg=other_than, timeout=10000)
            return target.inner_text("[data-calc-price]")

        def close_sheet():
            if page.is_visible("[data-calc-sheet-close]"):
                page.click("[data-calc-sheet-close]")

        try:
            # 1. "Eshik 1 tabaqali", 90 x 190: the drawing keeps the ratio, the price comes
            page.goto(site_base + "/kalkulyator/", wait_until="networkidle")
            page.click("[data-calc-tabs] [data-kind=door]")
            page.click("button.cz-card:has-text('Eshik 1 tabaqali')")
            page.fill("[data-calc-width]", "90")
            page.fill("[data-calc-height]", "190")
            page.press("[data-calc-height]", "Tab")
            started = time.monotonic()
            single = wait_price(page)
            row["response_ms"] = int(page.get_attribute("[data-calc]", "data-calc-ms") or 0)
            row["wall_ms"] = int((time.monotonic() - started) * 1000)
            frame = page.evaluate("() => { const r = document.querySelector('[data-calc-svg] .cz-frame'); "
                                  "return [r.width.baseVal.value, r.height.baseVal.value]; }")
            if abs(frame[0] / frame[1] - 90 / 190) > 0.001:
                problems.append(f"frame ratio {frame}")
            shot(page, "1-door")
            # 2. split, door_left + door_right: two handles, another price
            page.click(".cz-part")
            page.click("[data-calc-split=v]")
            page.click("[data-open=door_left]")
            close_sheet()
            page.click('.cz-part[data-path="root.items[1]"]')
            page.click("[data-open=door_right]")
            close_sheet()
            try:
                double = wait_price(page, other_than=single)
            except Exception:  # the price really did not change: reported below
                double = wait_price(page)
            row["price"] = double
            handles = page.locator("[data-calc-svg] .cz-handle").count()
            if handles != 2:
                problems.append(f"{handles} handles, expected 2")
            if double == single:
                problems.append("price did not change after the split")
            shot(page, "2-double-door")
            # 3. drag the impost 10 cm left: 35 / 55, "Orqaga" gives 45 / 45 back
            page.locator(".cz-mullion").scroll_into_view_if_needed()
            box = page.locator(".cz-mullion").bounding_box()
            scale = page.evaluate("() => { const s = document.querySelector('[data-calc-svg]'); "
                                  "return s.viewBox.baseVal.width / s.getBoundingClientRect().width; }")
            x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x - 100 / scale, y, steps=8)
            page.mouse.up()
            dims = page.evaluate(CALC_DIMS_JS)
            if dims[-2:] != ["35", "55"]:
                problems.append(f"after the drag {dims}, expected 35 / 55")
            shot(page, "3-dragged")
            page.click("[data-calc-undo]")
            if page.evaluate(CALC_DIMS_JS)[-2:] != ["45", "45"]:
                problems.append(f"undo gave {page.evaluate(CALC_DIMS_JS)}")
            wait_price(page)
            # 4. a too small width: the inline error, no request
            sent = len(posts)
            page.fill("[data-calc-width]", "20")
            page.wait_for_timeout(700)
            error = page.inner_text("[data-calc-error]") if page.is_visible("[data-calc-error]") else ""
            if "Eni" not in error:
                problems.append(f"no inline error ({error!r})")
            if len(posts) != sent:
                problems.append("a price request was sent for an invalid size")
            shot(page, "4-error")
            page.fill("[data-calc-width]", "90")
            page.press("[data-calc-width]", "Tab")
            wait_price(page)
            # 5. the link restores the same construction
            page.click("[data-calc-copy]")
            link = page.url
            other = ctx.new_page()
            other.goto(link, wait_until="networkidle")
            restored = wait_price(other)
            if "?m=" not in link or other.evaluate(CALC_PARTS_JS) != page.evaluate(CALC_PARTS_JS):
                problems.append("the copied link did not restore the drawing")
            if restored != double:
                problems.append(f"restored price {restored} != {double}")
            other.close()
            facts = page.evaluate(SITE_JS)
            if facts["h_overflow"]:
                problems.append(f"sideways scroll ({facts['scroll_width']} px)")
            encoded = link.split("?m=", 1)[1]
            # 6. "Sinab ko'rish" with the same construction: the breakdown and the same final price
            admin = ctx.new_page()
            admin_rec = PageRecorder(admin, offline)
            admin.goto(crm_base + "/site/calculator/test/?m=" + encoded, wait_until="networkidle")
            admin.wait_for_selector("[data-calc-final]", timeout=10000)
            row["admin_price"] = admin.inner_text("[data-calc-final]")
            rows_count = admin.locator("[data-calc-breakdown] tr").count()
            if rows_count < 5:
                problems.append(f"breakdown has {rows_count} rows")
            # the public price must be there in every theme and equal the admin's for the same construction
            if not row.get("price") or not any(ch.isdigit() for ch in row["price"]):
                problems.append(f"no public price ({row.get('price')!r})")
            elif row["admin_price"] != row["price"]:
                problems.append(f"admin price {row['admin_price']} != public {row['price']}")
            if admin.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth"):
                problems.append("sideways scroll on the test page")
            admin.screenshot(path=os.path.join(shots, f"{vp_name}-{theme}-6-admin-test.png"), full_page=True)
            for recorder in (rec, admin_rec):
                if recorder.console_errors:
                    problems.append(f"console: {recorder.console_errors[:2]}")
                if recorder.external:
                    problems.append(f"external: {sorted(set(recorder.external))[:2]}")
        except Exception as error:  # a broken step is a problem of this run, the other viewports still run
            problems.append(f"{type(error).__name__}: {str(error).splitlines()[0][:160]}")
        finally:
            ctx.close()
        rows.append(row)
    return rows


LEAD_FLOW_VIEWPORTS = ("phone-s", "phone-l", "laptop-hd")
LEAD_TOO_FAST = "Iltimos, formani to'ldirib, qaytadan yuboring."


def lead_phone(viewport_index, step):
    """A fake number in the right format, different per viewport and step: +998 90 009 <v><s> 00."""
    return f"+998 90 009 {viewport_index}{step} 00"


def lead_flows(browser, out_dir, site_base, crm_base, cookie, offline, ids):
    """--site --flows: "call me back" as a visitor and as the admin (no bot runs: the deliveries stay pending).
    Per viewport: the calculator's dialog (too fast, then sent; the price and the drawing in the DB), the duplicate,
    the home "Aloqa" form without JS (-> /ariza/rahmat/) and a work page's form; then the CRM once: the badge, the
    list, the drawing, "Sinab ko'rish" with the same construction and a status change. Leads sent from 127.0.0.1
    are deleted before each viewport (the per-IP limit is 5 an hour). Screenshots: <out-dir>/flows/."""
    import src.core.models as core_models
    from src.core.models.site import normalize_uz_phone
    from src.services.site_leads import ip_hash

    Lead, Delivery = core_models.SiteLead, core_models.SiteLeadDelivery
    shots = os.path.join(out_dir, "flows")
    os.makedirs(shots, exist_ok=True)
    flagged = core_models.TelegramRecipient.objects.filter(is_active=True, receives_site_leads=True).count()
    rows, calc_lead_id = [], None
    for vi, vp_name in enumerate(LEAD_FLOW_VIEWPORTS, start=1):
        (_, viewport), = parse_viewports(vp_name)
        Lead.objects.filter(ip_hash=ip_hash("127.0.0.1")).delete()
        touch = viewport["width"] < 1024
        shot = lambda page, step: page.screenshot(path=os.path.join(shots, f"{vp_name}-{step}.png"))

        # 1-2. the calculator's dialog, then the same lead again
        row = {"step": "calculator + duplicate", "viewport": vp_name, "problems": []}
        problems = row["problems"]
        ctx = browser.new_context(viewport=viewport, has_touch=touch)
        page = ctx.new_page()
        rec = PageRecorder(page, offline, allowed_hosts=(HOST, SITE_HOST))
        phone = lead_phone(vi, 1)
        try:
            started = time.monotonic()
            page.goto(site_base + "/kalkulyator/", wait_until="load")
            page.click("[data-lead-open]")
            page.fill("#calc-lead-name", "Sinov Mijoz")
            page.fill("#calc-lead-phone", phone)
            page.click("[data-lead-dialog] [data-lead-submit]")
            page.wait_for_function("document.querySelector('[data-lead-dialog] [data-lead-alert]').textContent")
            alert = page.inner_text("[data-lead-dialog] [data-lead-alert]")
            if time.monotonic() - started < 3 and alert != LEAD_TOO_FAST:
                problems.append(f"sent at once, expected the too-fast answer: {alert!r}")
            shot(page, "1-too-fast")
            page.click("[data-lead-close]")
            page.click("[data-calc-tabs] [data-kind=door]")
            page.click("button.cz-card:has-text('Eshik 2 tabaqali')")
            page.fill("[data-calc-width]", "140")
            page.fill("[data-calc-height]", "200")
            page.press("[data-calc-height]", "Tab")
            page.click("[data-calc-qty-inc]")
            page.wait_for_function(f"({CALC_STATE_JS})() === 'ok'", timeout=10000)
            price = page.inner_text("[data-calc-price]")
            page.click("[data-lead-open]")
            summary = [page.inner_text(sel) for sel in ("[data-lead-model]", "[data-lead-size]", "[data-lead-price]")]
            if summary != ["Eshik 2 tabaqali", "140 × 200 sm · 2 dona", price]:
                problems.append(f"summary {summary}")
            if not page.locator("[data-lead-svg] .cz-frame").count():
                problems.append("no drawing in the dialog")
            if page.evaluate("document.activeElement.id") != "calc-lead-name":
                problems.append("focus is not on the name field")
            if page.input_value("#calc-lead-phone") != phone:
                problems.append(f"phone shown as {page.input_value('#calc-lead-phone')!r}")
            shot(page, "2-dialog")
            page.wait_for_timeout(max(0, int((started + 3.3 - time.monotonic()) * 1000)))
            page.click("[data-lead-dialog] [data-lead-submit]")
            page.wait_for_selector("[data-lead-dialog] [data-lead-done]:not([hidden])", timeout=10000)
            shot(page, "3-sent")
            leads = list(Lead.objects.filter(phone=normalize_uz_phone(phone)))
            if len(leads) != 1:
                problems.append(f"{len(leads)} leads in the DB")
            else:
                lead = leads[0]
                calc_lead_id = lead.pk
                shown = int("".join(ch for ch in price if ch.isdigit()) or 0)
                if lead.estimate_price is None or int(lead.estimate_price) != shown:
                    problems.append(f"estimate {lead.estimate_price} != public price {price}")
                pending = Delivery.objects.filter(lead=lead, status=Delivery.STATUS_PENDING).count()
                if pending != flagged:
                    problems.append(f"{pending} pending deliveries, expected {flagged}")
                if lead.template_name != "Eshik 2 tabaqali":
                    problems.append(f"template_name {lead.template_name!r}")
            page.keyboard.press("Escape")
            if page.evaluate("document.querySelector('[data-lead-dialog]').open"):
                problems.append("Esc did not close the dialog")
            if page.evaluate("document.activeElement.hasAttribute('data-lead-open')") is False:
                problems.append("focus did not return to the button")
            page.click("[data-calc-qty-inc]")
            page.click("[data-calc-qty-dec]")
            page.wait_for_function(f"({CALC_STATE_JS})() === 'ok'", timeout=10000)
            page.click("[data-lead-open]")
            page.click("[data-lead-dialog] [data-lead-submit]")
            page.wait_for_selector("[data-lead-dialog] [data-lead-done]:not([hidden])", timeout=10000)
            if Lead.objects.filter(phone=normalize_uz_phone(phone)).count() != 1:
                problems.append("the duplicate made a second lead")
            facts = page.evaluate(SITE_JS)
            if facts["h_overflow"]:
                problems.append(f"sideways scroll ({facts['scroll_width']} px)")
            errors = [e for e in rec.console_errors if "status of 400" not in e]  # the too-fast answer is a 400
            if errors:
                problems.append(f"console: {errors[:2]}")
            if rec.external:
                problems.append(f"external: {sorted(set(rec.external))[:2]}")
        except Exception as error:  # a broken step is a problem of this run, the other viewports still run
            problems.append(f"{type(error).__name__}: {str(error).splitlines()[0][:160]}")
        finally:
            ctx.close()
        rows.append(row)

        # 3. the home "Aloqa" form without JS
        row = {"step": "home form without JS", "viewport": vp_name, "problems": []}
        ctx = browser.new_context(viewport=viewport, has_touch=touch, java_script_enabled=False)
        page = ctx.new_page()
        try:
            started = time.monotonic()
            page.goto(site_base + "/", wait_until="load")
            page.fill("#aloqa-name", "Sinov Mijoz")
            page.fill("#aloqa-phone", lead_phone(vi, 2))
            page.wait_for_timeout(max(0, int((started + 3.3 - time.monotonic()) * 1000)))
            page.click("#aloqa [data-lead-submit]")
            page.wait_for_url("**/ariza/rahmat/", timeout=10000)
            if "Rahmat" not in page.inner_text("main"):
                row["problems"].append("no thank-you text")
            if not Lead.objects.filter(phone=normalize_uz_phone(lead_phone(vi, 2)), source="contact").exists():
                row["problems"].append("no contact lead in the DB")
            if page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth"):
                row["problems"].append("sideways scroll")
            page.screenshot(path=os.path.join(shots, f"{vp_name}-4-thanks-no-js.png"))
        except Exception as error:
            row["problems"].append(f"{type(error).__name__}: {str(error).splitlines()[0][:160]}")
        finally:
            ctx.close()
        rows.append(row)

        # 4. a work page's form (with JS)
        row = {"step": "work page form", "viewport": vp_name, "problems": []}
        ctx = browser.new_context(viewport=viewport, has_touch=touch)
        page = ctx.new_page()
        rec = PageRecorder(page, offline, allowed_hosts=(HOST, SITE_HOST))
        try:
            started = time.monotonic()
            page.goto(f"{site_base}/ishlar/{ids['site_work']}-x/", wait_until="load")
            page.fill("#ish-name", "Sinov Mijoz")
            page.fill("#ish-phone", lead_phone(vi, 3))
            page.wait_for_timeout(max(0, int((started + 3.3 - time.monotonic()) * 1000)))
            page.click("#ish-name >> xpath=ancestor::form//button[@data-lead-submit]")
            page.wait_for_selector("[data-lead-done]:not([hidden])", timeout=10000)
            lead = Lead.objects.filter(phone=normalize_uz_phone(lead_phone(vi, 3))).first()
            if lead is None or lead.source != "work" or lead.work_id != ids["site_work"]:
                row["problems"].append(f"work lead {lead and (lead.source, lead.work_id)}")
            page.locator("[data-lead-done]").scroll_into_view_if_needed()
            page.screenshot(path=os.path.join(shots, f"{vp_name}-5-work-sent.png"))
            facts = page.evaluate(SITE_JS)
            if facts["h_overflow"]:
                row["problems"].append(f"sideways scroll ({facts['scroll_width']} px)")
            if rec.console_errors or rec.external:
                row["problems"].append(f"console/external: {rec.console_errors[:2]} {rec.external[:2]}")
        except Exception as error:
            row["problems"].append(f"{type(error).__name__}: {str(error).splitlines()[0][:160]}")
        finally:
            ctx.close()
        rows.append(row)

    # 5. the CRM: badge, list, drawing, "Sinab ko'rish" with the same construction, status change
    row = {"step": "CRM Arizalar", "viewport": "laptop-hd", "problems": []}
    problems = row["problems"]
    set_user_theme("light")
    (_, viewport), = parse_viewports("laptop-hd")
    ctx = browser.new_context(viewport=viewport)
    ctx.add_cookies([{"name": "sessionid", "value": cookie, "domain": HOST, "path": "/"}])
    page = ctx.new_page()
    rec = PageRecorder(page, offline)
    badge_js = "() => { const b = document.querySelector('[data-site-leads-badge]'); return b ? +b.textContent : 0; }"
    try:
        page.goto(crm_base + "/site/leads/", wait_until="networkidle")
        expected = Lead.objects.filter(status="new").count()
        if page.evaluate(badge_js) != expected:  # the server's 30 s cache may predate this run's deletes
            page.wait_for_timeout(31000)
            page.reload(wait_until="networkidle")
        before = page.evaluate(badge_js)
        if before != expected:
            problems.append(f"badge {before}, expected {expected}")
        if "Sinov Mijoz" not in page.inner_text("main"):
            problems.append("the new leads are not in the list")
        page.screenshot(path=os.path.join(shots, "crm-1-list.png"), full_page=True)
        page.goto(f"{crm_base}/site/leads/{calc_lead_id}/", wait_until="networkidle")
        if not page.locator("[data-calc-view] .cz-frame").count():
            problems.append("no drawing on the lead page")
        page.screenshot(path=os.path.join(shots, "crm-2-detail.png"), full_page=True)
        page.click("text=Sinab ko'rish'da ochish")
        page.wait_for_selector("[data-calc-final]", timeout=10000)
        decoded = page.evaluate("() => CalcModel.decode(new URLSearchParams(location.search).get('m'))")
        if decoded != Lead.objects.get(pk=calc_lead_id).construction:
            problems.append("Sinab ko'rish opened another construction")
        page.screenshot(path=os.path.join(shots, "crm-3-test.png"), full_page=True)
        page.goto(f"{crm_base}/site/leads/{calc_lead_id}/", wait_until="networkidle")
        page.click("form[action$='/status/'] button:has-text(\"Bog'lanildi\")")
        page.wait_for_load_state("networkidle")
        if Lead.objects.get(pk=calc_lead_id).status != "contacted":
            problems.append("status was not changed")
        after = page.evaluate(badge_js)
        if after != before - 1:
            problems.append(f"badge {before} -> {after}, expected one less")
        page.screenshot(path=os.path.join(shots, "crm-4-contacted.png"), full_page=True)
        if page.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth"):
            problems.append("sideways scroll")
        if rec.console_errors or rec.external:
            problems.append(f"console/external: {rec.console_errors[:2]} {rec.external[:2]}")
    except Exception as error:
        problems.append(f"{type(error).__name__}: {str(error).splitlines()[0][:160]}")
    finally:
        ctx.close()
    rows.append(row)
    return rows


def render_pairs(browser, out_dir, site_base):
    """--site --render-pairs: the bot's PNG next to the browser's SVG for every active ready model."""
    from django.utils.text import slugify
    from PIL import Image, ImageDraw, ImageFont

    import src.core.models as core_models
    from src.core.models.leads import encode_construction
    from src.services.calculator.render import render_png

    folder = os.path.join(out_dir, "render")
    os.makedirs(folder, exist_ok=True)
    ctx = browser.new_context(viewport={"width": 1366, "height": 2200})
    page = ctx.new_page()
    rows = []
    label_font = ImageFont.load_default(size=22)
    templates = core_models.CalcTemplate.objects.filter(is_active=True).order_by("kind", "position", "id")
    for index, template in enumerate(templates, start=1):
        started = time.perf_counter()
        png = render_png(template.structure, label=template.name)
        png_ms = int((time.perf_counter() - started) * 1000)
        page.goto(f"{site_base}/kalkulyator/?m={encode_construction(template.structure)}", wait_until="networkidle")
        page.wait_for_selector("[data-calc-svg] .cz-frame")
        page.add_style_tag(content="[data-calc-price-bar], body > header { display: none !important; }")
        svg_shot = Image.open(io.BytesIO(page.locator("[data-calc-svg]").screenshot())).convert("RGB")
        bot = Image.open(io.BytesIO(png)).convert("RGB")
        height = max(svg_shot.height, bot.height) + 40
        pair = Image.new("RGB", (svg_shot.width + bot.width + 30, height), (255, 255, 255))
        pen = ImageDraw.Draw(pair)
        pen.text((10, 8), "Brauzer (SVG)", font=label_font, fill=(0, 0, 0))
        pen.text((svg_shot.width + 40, 8), "Bot (PNG)", font=label_font, fill=(0, 0, 0))
        pair.paste(svg_shot, (0, 40))
        pair.paste(bot, (svg_shot.width + 30, 40))
        path = os.path.join(folder, f"{index}-{slugify(template.name.replace(chr(39), ''))}.png")
        pair.save(path)
        rows.append({"name": template.name, "png_bytes": len(png), "png_ms": png_ms, "file": path})
    ctx.close()
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--db-name", default=os.environ.get("DB_NAME", "ekopen_ui"))
    ap.add_argument("--offline", action="store_true", help="abort every request to a host other than 127.0.0.1")
    ap.add_argument("--flows", action="store_true", help="also exercise the key page JS (at every viewport, first theme)")
    ap.add_argument("--no-pages", action="store_true", help="with --flows: run only the flows")
    ap.add_argument("--only", default="", help="comma-separated substrings; visit only matching paths")
    ap.add_argument("--themes", default="light,dark",
                    help="CustomUser.theme of the ui_check user for each pass (restored afterwards) and the same "
                         "system colour scheme for the anonymous login page")
    ap.add_argument("--theme", choices=("light", "dark"), default=None, help="one theme (same as --themes <theme>)")
    ap.add_argument("--contrast", action="store_true", help="WCAG AA contrast of every visible text on every page")
    ap.add_argument("--cold", action="store_true",
                    help="new browser context per page (empty cache) so bytes are comparable page by page")
    ap.add_argument("--viewports", default=",".join(VIEWPORTS),
                    help="comma-separated names (" + ", ".join(VIEWPORTS) + ") or WxH")
    ap.add_argument("--viewport", default=None, help="one viewport (same as --viewports <it>)")
    ap.add_argument("--layout", action="store_true",
                    help="no sideways page scroll, main buttons on the screen; also saves <page>.screen.png")
    ap.add_argument("--site", action="store_true", help="the public site (sayt.localhost) and the CRM \"Sayt\" pages")
    ap.add_argument("--motion", action="store_true",
                    help="with --site: reduced motion and no-JS passes, scroll screenshots, the CPU 4x scroll trace")
    ap.add_argument("--render-pairs", action="store_true",
                    help="with --site: the bot's PNG next to the browser's SVG of every ready model (<out-dir>/render/)")
    args = ap.parse_args()
    if args.site:
        return run_site(args)
    viewports = parse_viewports(args.viewport or args.viewports)
    themes = [args.theme] if args.theme else [t.strip() for t in args.themes.split(",") if t.strip()]
    assert all(t in ("light", "dark") for t in themes), f"unknown theme in {themes}"

    os.makedirs(args.out_dir, exist_ok=True)
    setup_django(args.db_name)
    ids = seed_ids()
    cookie = session_cookie()
    old_theme = set_user_theme(themes[0])
    pages, skipped = page_list(ids)
    if args.only:
        needles = [n for n in args.only.split(",") if n]
        pages = [p for p in pages if any(n in p[1] for n in needles)]
    if args.no_pages:
        pages = []

    from playwright.sync_api import sync_playwright

    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"  # the theme is switched in the DB between passes, inside Playwright's loop
    telegram, old_token = None, None
    if args.flows:
        import src.core.models as core_models

        telegram = FakeTelegram()
        old_token = core_models.TelegramSettings.load().bot_token
        core_models.TelegramSettings.objects.filter(singleton_key=1).update(bot_token="123456789:" + "U" * 35)
    server = start_server(args.db_name, telegram.url if telegram else None)
    base = f"http://{HOST}:{PORT}"
    report = {"offline": args.offline, "themes": themes, "viewports": [v for v, _ in viewports], "cold": args.cold,
              "ids": ids, "skipped": skipped, "runs": []}
    try:
        with sync_playwright() as pw:
            browser = launch_browser(pw)
            for vp_name, viewport in viewports:
                for theme in themes:
                    set_user_theme(theme)
                    run_dir = os.path.join(args.out_dir, vp_name, theme)
                    os.makedirs(run_dir, exist_ok=True)
                    run = {"viewport": vp_name, "size": viewport, "theme": theme, "pages": [], "flows": []}
                    report["runs"].append(run)
                    print(f"-- {vp_name} {viewport['width']}x{viewport['height']} {theme}: {len(pages)} pages", flush=True)
                    scheme = {"color_scheme": theme}
                    if viewport["width"] < 1024:  # phones and tablets: a touch screen (hover: none, pointer: coarse)
                        scheme.update(has_touch=True)
                    ctx = browser.new_context(viewport=viewport, **scheme)
                    ctx.add_cookies([{"name": "sessionid", "value": cookie, "domain": HOST, "path": "/"}])
                    page = ctx.new_page()
                    rec = PageRecorder(page, args.offline)
                    for label, path in pages:
                        if path == "/":
                            # the login page is seen by an anonymous user: fresh context without the session cookie
                            anon = browser.new_context(viewport=viewport, **scheme)
                            apage = anon.new_page()
                            arec = PageRecorder(apage, args.offline)
                            run["pages"].append(visit(apage, arec, base, label + " (anon)", path, run_dir, args.contrast, args.layout))
                            anon.close()
                            continue
                        if args.cold:
                            cold_ctx = browser.new_context(viewport=viewport, **scheme)
                            cold_ctx.add_cookies([{"name": "sessionid", "value": cookie, "domain": HOST, "path": "/"}])
                            cpage = cold_ctx.new_page()
                            run["pages"].append(visit(cpage, PageRecorder(cpage, args.offline), base, label, path, run_dir, args.contrast, args.layout))
                            cold_ctx.close()
                            continue
                        run["pages"].append(visit(page, rec, base, label, path, run_dir, args.contrast, args.layout))
                    if args.flows and theme == themes[0]:
                        run["flows"] = run_flows(page, rec, base, ids, run_dir, telegram)
                    ctx.close()
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
        if telegram is not None:
            telegram.close()
            core_models.TelegramSettings.objects.filter(singleton_key=1).update(bot_token=old_token)
        set_user_theme(old_theme)

    with open(os.path.join(args.out_dir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    bad = 0
    for run in report["runs"]:
        bad += print_summary(dict(report, quiet=len(report["runs"]) > 1, **run))
    print_responsive_summary(report)
    print(f"skipped (POST-only / no id): {report['skipped']}")
    print(f"TOTAL problems (errors / external / layout / failed flows): {bad}")


def print_responsive_summary(report):
    """One line per viewport x theme: pages with sideways overflow, with small tap targets, with small inputs."""
    print("\n== responsive ==")
    print(f"{'viewport':12} {'theme':6} {'pages':>5} {'overflow':>8} {'small-tap':>9} {'(n)':>5} {'small-in':>8} "
          f"{'(n)':>5} {'inline':>6} {'cerr':>4} {'ext':>4}")
    for run in report["runs"]:
        ps = [p for p in run["pages"] if p.get("responsive") and p["label"] not in API_DOCS]
        r = [p["responsive"] for p in ps]
        print(f"{run['viewport']:12} {run['theme']:6} {len(ps):>5} {sum(x['h_overflow'] or bool(x['wide']) for x in r):>8} "
              f"{sum(x['small_targets'] > 0 for x in r):>9} {sum(x['small_targets'] for x in r):>5} "
              f"{sum(x['small_inputs'] > 0 for x in r):>8} {sum(x['small_inputs'] for x in r):>5} "
              f"{sum(x['inline_links'] for x in r):>6} {sum(len(p['console_errors']) for p in ps):>4} "
              f"{sum(len(p['external_requests']) for p in ps):>4}")
        for p in ps:
            x = p["responsive"]
            if x["h_overflow"] or x["wide"]:
                print(f"    overflow {p['path']}: scrollWidth {x['scroll_width']} {x['wide'][:3]}")
            if x["small_targets"]:
                print(f"    small-tap {p['path']}: {x['small_targets']} e.g. {[(s['el'][:40], s['text'], s['size']) for s in x['small_samples'][:3]]}")
            if x["small_inputs"]:
                print(f"    small-in {p['path']}: {x['small_inputs']} e.g. {[s['el'][:50] for s in x['small_input_samples'][:2]]}")


def print_summary(report):
    mode = "OFFLINE" if report["offline"] else "online"
    print(f"\n== ui_check ({mode}, {report.get('viewport')}, {report.get('theme')}) ==")
    print(f"{'path':48} {'st':>4} {'req':>4} {'KB':>7} {'css':>5} {'js':>5} {'font':>5} {'dcl':>5} {'load':>5} "
          f"{'cerr':>4} {'fail':>4} {'ext':>4}")
    bad = 0
    for p in report["pages"]:
        if p["label"] in API_DOCS:
            p = dict(p, path=p["path"] + " (api docs)")
        if p.get("error"):
            print(f"{p['path']:48} ERR  {p['error']}")
            bad += 1
            continue
        b = p["bytes_by_type"]
        clean = not (p["console_errors"] or p["failed_requests"] or p["external_requests"])
        if report.get("quiet") and clean and p["status"] == 200:
            continue
        print(f"{p['path']:48} {p['status']:>4} {p['requests']:>4} {p['bytes_total']/1024:>7.1f} "
              f"{b.get('css',0)/1024:>5.0f} {b.get('js',0)/1024:>5.0f} {b.get('font',0)/1024:>5.0f} "
              f"{str(p['dcl_ms']):>5} {str(p['load_ms']):>5} {len(p['console_errors']):>4} "
              f"{len(p['failed_requests']):>4} {len(p['external_requests']):>4}")
        if (p["console_errors"] or p["failed_requests"] or p["external_requests"]) and p["label"] not in API_DOCS:
            bad += 1
            for e in p["console_errors"][:3]:
                print(f"    console: {e[:160]}")
            for e in p["failed_requests"][:3]:
                print(f"    failed:  {e[:160]}")
            for e in p["external_requests"][:5]:
                print(f"    external: {e[:160]}")
    for fl in report["flows"]:
        state = "ok " if fl["ok"] else "FAIL"
        print(f"flow {state} {fl['flow']} {fl['detail']} cerr={len(fl['console_errors'])} ext={len(fl['external_requests'])}")
        if not fl["ok"] or fl["console_errors"] or fl["external_requests"]:
            bad += 1
    contrast_pages = [p for p in report["pages"] if p.get("contrast") and p["label"] not in API_DOCS]
    if contrast_pages:
        low = [p for p in contrast_pages if p["contrast"]["failed"]]
        texts = sum(p["contrast"]["checked"] for p in contrast_pages)
        print(f"contrast (WCAG AA, theme={report.get('theme') or 'default'}): {texts} texts on {len(contrast_pages)} pages, "
              f"{sum(p['contrast']['failed'] for p in low)} below AA on {len(low)} pages")
        for p in low:
            for f in p["contrast"]["samples"][:4]:
                print(f"    {p['path']}: {f['ratio']} < {f['need']}  {f['tag']} \"{f['text']}\" fg {f['fg']} bg {f['bg']}")
    layout_pages = [p for p in report["pages"] if p.get("layout") and p["label"] not in API_DOCS]
    if layout_pages:
        broken = [p for p in layout_pages if p["layout"]["h_scroll"] or p["layout"]["off_screen"]]
        first = layout_pages[0]["layout"]
        print(f"layout ({report.get('viewport')}, html font {first['font_size']}, rail={first['rail']}): "
              f"{len(layout_pages)} pages, sideways scroll or main button off screen on {len(broken)}")
        for p in broken:
            lay = p["layout"]
            if lay["h_scroll"]:
                print(f"    {p['path']}: page scrolls sideways (scrollWidth {lay['scroll_width']}) {lay['too_wide']}")
            for b in lay["off_screen"]:
                print(f"    {p['path']}: off screen {b['sel']} \"{b['text']}\" {b['rect']}")
        bad += len([p for p in broken if not (p["console_errors"] or p["failed_requests"] or p["external_requests"])])
    print(f"pages with problems: {bad} of {len(report['pages'])}")
    return bad


if __name__ == "__main__":
    main()
