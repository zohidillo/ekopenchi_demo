"""Open the running demo in Chromium, block external assets and capture the portfolio screens."""

import argparse
import json
import re
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from pypdf import PdfReader


VIEWPORTS = [(1920, 1080), (1440, 900), (1366, 768), (768, 1024), (390, 844)]
PAGES = {
    "dashboard": "/home",
    "warehouse": "/document/warehouse/list",
    "products": "/product/list",
    "product-create": "/product/create",
    "categories": "/product/category/list",
    "category-create": "/product/category/create",
    "units": "/product/measurement/list",
    "unit-create": "/product/measurement/create",
    "sales-create": "/document/sales/create",
    "sales-history": "/document/sales/list?status=completed",
    "sales-returns": "/document/sales-return/list",
    "sales-return-create": "/document/sales-return/create",
    "purchases": "/document/purchase/list",
    "purchase-create": "/document/purchase/create",
    "purchase-returns": "/document/purchase-return/list",
    "purchase-return-create": "/document/purchase-return/create",
    "customers": "/customers/list",
    "customer-create": "/customers/create",
    "overdue": "/document/sales/list?status=completed&payment_status=overdue",
    "manual-debt": "/payments/manual-debt/list",
    "manual-debt-create": "/payments/manual-debt/create",
    "customer-payments": "/payments/customer/list",
    "customer-payment-create": "/payments/customer/create",
    "organization-payments": "/payments/organization/list",
    "organization-payment-create": "/payments/organization/create",
    "reports": "/reports/sales/",
    "debt": "/reports/customer/",
    "telegram": "/customers/telegram-requests/",
    "telegram-rejected": "/customers/telegram-requests/?status=rejected",
    "profile": "/profil/",
    "api": "/swagger/",
}
DETAILS = {
    "products": {"product-edit": r"^/product/update/\d+$"},
    "categories": {"category-edit": r"^/product/category/update/\d+$"},
    "units": {"unit-edit": r"^/product/measurement/update/\d+$"},
    "sales-history": {"sale-detail": r"^/document/sales/update/\d+$"},
    "purchases": {"purchase-detail": r"^/document/purchase/update/\d+$"},
    "sales-returns": {"sales-return-detail": r"^/document/sales-return/update/\d+$"},
    "purchase-returns": {"purchase-return-detail": r"^/document/purchase-return/update/\d+$"},
    "customers": {"customer-detail": r"^/customers/\d+$", "customer-edit": r"^/customers/update/\d+$"},
    "customer-payments": {"customer-payment-edit": r"^/payments/customer/update/\d+$"},
    "organization-payments": {"organization-payment-edit": r"^/payments/organization/update/\d+$"},
}
SYSTEM_TEXT_SELECTOR = (
    ".sidebar .menu-title, .sidebar .rail-hide, .page-title, .panel-title, .section-label, "
    ".page-actions .btn, .table-data th, .erp-metric-label, .erp-lang, .erp-login-frame h1, "
    "label.label, label.field, input[placeholder], [aria-label], [title]"
)
UZBEK_SYSTEM_WORDS = re.compile(
    r"\b(?:"
    r"mahsulot(?:lar|ni)?|haridor(?:lar|ni)?|sotuv(?:lar|ni)?|so['‘’ʻ]m|"
    r"tanlang|to['‘’ʻ]lov(?:lar|ni)?|qaytarish|qoldiq|hisoboti|kirit(?:ing|ilgan)|"
    r"barchasi|bo['‘’ʻ]yicha|saqlang|tozalash|izoh|saralash|tafsilotlari|"
    r"yaratildi|majburiy|tahrirlash|qidirish|qo['‘’ʻ]shish|kategoriyalar|o['‘’ʻ]lchov"
    r")\b",
    re.IGNORECASE,
)


def check_browser(base, output, viewports, write_flow):
    host = urlsplit(base).netloc
    screens = output / "screens"
    screens.mkdir(parents=True, exist_ok=True)
    problems, runs, flows = [], [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        for width, height in viewports:
            for theme in ("light", "dark"):
                for language in ("ru", "uz"):
                    context = browser.new_context(
                        viewport={"width": width, "height": height}, color_scheme=theme, has_touch=width < 1024,
                        locale="uz-UZ",
                    )
                    events = []

                    def local_only(route):
                        if urlsplit(route.request.url).netloc in {host, ""}:
                            route.continue_()
                        else:
                            events.append(f"External resource: {route.request.url}")
                            route.abort()

                    context.route("**/*", local_only)
                    page = context.new_page()
                    page.on("pageerror", lambda error: events.append(f"JavaScript: {error.message}"))
                    page.on("console", lambda message: events.append(message.text) if message.type == "error" else None)
                    page.on("response", lambda response: events.append(f"HTTP {response.status} {response.url}")
                            if response.status >= 400 else None)
                    (screens / f"{width}-{theme}-{language}").mkdir(exist_ok=True)
                    case = f"{width}×{height} {theme} {language}"

                    def inspect(name, path, *, navigate=True):
                        if navigate:
                            events.clear()
                            response = page.goto(base + path, wait_until="load")
                            if response.status != 200:
                                events.append(f"Page status: {response.status}")
                        if name == "api":
                            page.locator(".swagger-ui .opblock").first.wait_for(timeout=15000)
                        else:
                            if page.locator("html").get_attribute("lang") != language:
                                events.append(f"Expected language {language}")
                            if page.locator("html").get_attribute("data-theme") != ("ekopen-dark" if theme == "dark" else "ekopen"):
                                events.append(f"Expected theme {theme}")
                            if language == "ru":
                                strings = page.locator(SYSTEM_TEXT_SELECTOR).evaluate_all("""elements =>
                                    elements.filter(el => el.getClientRects().length && !el.closest("[lang=uz]"))
                                    .flatMap(el => [el.getAttribute("title"), el.getAttribute("aria-label"),
                                        el.getAttribute("placeholder"),
                                        el.hasAttribute("title") || el.hasAttribute("aria-label") ? "" : el.innerText])
                                    .filter(Boolean)""")
                                leaks = sorted({s.strip() for s in strings if UZBEK_SYSTEM_WORDS.search(s)})
                                if leaks:
                                    events.append(f"Untranslated UI text: {leaks}")
                        if name == "dashboard":
                            page.wait_for_selector("#chartSkeleton", state="hidden")
                        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                        if overflow > 1:
                            events.append(f"Page overflow: {overflow}px")
                        if events:
                            problems.append({"case": case, "page": name, "events": list(events)})
                        capture = name in {"dashboard", "login"} or width == 768 and name == "sales-create" or width == 1440
                        if capture and language == "ru":
                            page.screenshot(path=str(screens / f"{width}-{theme}-{language}" / f"{name}.png"),
                                            animations="disabled")
                        return page.url

                    first = page.goto(base + "/", wait_until="load")
                    assert first.headers["content-language"] == "ru"
                    assert first.headers["x-ekopen-edition"] == "portfolio"
                    assert "no-store" in first.headers["cache-control"]
                    assert page.locator("html").get_attribute("lang") == "ru"
                    if language == "uz":
                        page.locator('button[name="language"][value="uz"]').click()
                        page.wait_for_function("document.documentElement.lang === 'uz'")
                    inspect("login", "/", navigate=False)
                    page.locator('button[value="demo-operator"]').click()
                    page.wait_for_url("**/home")
                    details = {}
                    for name, path in PAGES.items():
                        inspect(name, path)
                        if name in DETAILS:
                            links = page.locator("main a[href]").evaluate_all(
                                "elements => elements.map(el => el.getAttribute('href'))"
                            )
                            for detail, pattern in DETAILS[name].items():
                                match = next((link for link in links if re.match(pattern, link)), None)
                                if match:
                                    details[detail] = match
                    if "customer-detail" in details:
                        details["customer-notifications"] = details["customer-detail"] + "/telegram-xabarlar/"
                    for name, path in details.items():
                        inspect(name, path)
                    page_count = len(PAGES) + len(details) + 1
                    runs.append({"case": case, "pages": page_count})
                    print(f"{case}: {page_count} pages", flush=True)
                    if (width, theme, language) == (1440, "light", "ru"):
                        flows.extend(check_flows(page, base, output, write_flow))
                    if width == 390 and theme == "light" and language == "ru":
                        page.goto(base + "/home")
                        drawer = page.locator("[data-drawer-toggle]")
                        drawer.focus()
                        drawer.press("Enter")
                        assert drawer.get_attribute("aria-expanded") == "true"
                        page.keyboard.press("Escape")
                        assert drawer.get_attribute("aria-expanded") == "false"
                        flows.append("Mobile drawer opens and closes by keyboard")
                    context.close()
        browser.close()
    return {"runs": runs, "flows": flows, "problems": problems}


def check_flows(page, base, output, write_flow):
    page.goto(base + "/home", wait_until="networkidle")
    for button, canvas, period in [
        ("showMonthlyChart", "monthlySalesPaymentChart", "days"),
        ("showYearlyChart", "yearlySalesChart", "months"),
    ]:
        with page.expect_response(lambda response: f"/api/analytics/trend/{period}/" in response.url) as chart:
            page.locator("#" + button).click()
        assert chart.value.ok
        page.wait_for_function("id => Chart.getChart(id)?.data.datasets.length === 2", arg=canvas)
        labels = page.evaluate("id => Chart.getChart(id).data.datasets.map(dataset => dataset.label)", canvas)
        assert labels == ["Продажи", "Поступления"], labels
    page.goto(base + "/reports/sales/")
    page.wait_for_function("window.Chart?.getChart('TimeSalesChart')?.data.datasets.length === 2")
    month_labels = page.evaluate("Chart.getChart('TimeSalesChart').data.labels")
    assert month_labels and all(re.search("[а-яё]", label, re.IGNORECASE) for label in month_labels), month_labels
    page.goto(base + "/payments/customer/create")
    page.locator("#submit-button").click()
    assert "Выберите клиента" in page.locator("#toast-root [role=alert]").last.inner_text()

    page.goto(base + "/home", wait_until="networkidle")
    page.keyboard.press("Control+k")
    assert page.locator("dialog[open]").count() == 1
    page.keyboard.press("Escape")
    page.keyboard.press("F2")
    page.wait_for_url("**/document/sales/create")
    page.locator('button[name="language"][value="uz"]').click()
    page.wait_for_function("document.documentElement.lang === 'uz'")
    page.locator('button[name="language"][value="ru"]').click()
    page.wait_for_function("document.documentElement.lang === 'ru'")
    page.locator("[data-theme-toggle]").first.click()
    page.wait_for_function("document.documentElement.dataset.theme === 'ekopen-dark'")
    page.locator("[data-theme-toggle]").first.click()
    page.wait_for_function("document.documentElement.dataset.theme === 'ekopen'")

    def pick(selector, text):
        page.locator(selector).first.fill(text)
        page.wait_for_selector(".combo-list:not(.hidden) .combo-option")
        page.locator(selector).first.press("Enter")

    pick("#customer-search", "Oq rom")
    pick("input.line-search", "Rom 58")
    assert page.locator("#customer-select").input_value()
    assert page.locator('input[name="form-0-product"]').input_value()
    page.fill('input[name="form-0-quantity"]', "2")
    assert page.locator("aside [data-lines-total]").first.evaluate("el => Ekopen.parse(el.textContent)") > 0
    results = ["Russian chart labels with both periods and Russian report months", "Localized payment validation toast",
               "Command palette, F2, language and theme",
               "Customer and product picker, live totals"]
    if write_flow:
        page.click("#fill_full_amount")
        page.click("#complete-sale")
        page.wait_for_selector("#confirm-dialog[open]")
        page.click("[data-confirm-ok]")
        page.wait_for_url("**/document/sales/update/*", timeout=20000)
        results.append("Completed a synthetic sale through the UI")

    page.goto(base + "/document/sales/list?status=completed", wait_until="networkidle")
    send = page.locator(".js-send-telegram").filter(visible=True).first
    order_id = send.get_attribute("data-order-id")
    with page.expect_response(lambda response: "send-waybill-telegram" in response.url) as response:
        send.click()
    assert response.value.json()["simulated"] is True
    for language, column, title in (("ru", "Количество", "Накладная"), ("uz", "Miqdor", "Yuk xati")):
        if language == "uz":
            page.locator('button[name="language"][value="uz"]').click()
            page.wait_for_function("document.documentElement.lang === 'uz'")
        pdf_link = page.request.get(f"{base}/api/sales/get-waybill/{order_id}").json()["waybill_path"]
        assert pdf_link.endswith(f"-{language}.pdf")
        pdf = page.request.get(base + pdf_link)
        assert pdf.ok and pdf.body().startswith(b"%PDF-")
        text = " ".join(sheet.extract_text() for sheet in PdfReader(BytesIO(pdf.body())).pages)
        assert column in text and title in text, text
        (output / f"waybill-{language}.pdf").write_bytes(pdf.body())
    results.append("Simulated Telegram send and extracted Russian and Uzbek PDF text")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:18088")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--width", type=int, help="Check one of the supported viewport widths")
    parser.add_argument("--write-flow", action="store_true", help="Complete one sale on a local writable demo")
    args = parser.parse_args()
    viewports = [vp for vp in VIEWPORTS if args.width in (None, vp[0])]
    report = check_browser(args.url.rstrip("/"), args.output, viewports, args.write_flow)
    args.output.joinpath("report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"{sum(run['pages'] for run in report['runs'])} page visits, {len(report['problems'])} findings")
    return bool(report["problems"])


if __name__ == "__main__":
    raise SystemExit(main())
