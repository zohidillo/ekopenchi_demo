import re
from pathlib import Path

from django.conf import settings
from django.urls import Resolver404, resolve

from src.apps.tests.base import WebFixtureTestCase

SALES_REPORT_TEMPLATE = Path(settings.BASE_DIR) / "templates" / "pages" / "reports" / "sales.html"
API_URL_RE = re.compile(r"""['"`](/api/[^'"`\s?]+)""")


class SalesReportTemplateTests(WebFixtureTestCase):
    def test_sales_report_page_uses_existing_month_endpoint(self):
        source = SALES_REPORT_TEMPLATE.read_text(encoding="utf-8")
        urls = sorted(set(API_URL_RE.findall(source)))

        self.assertIn("/api/report/sales/month/", urls)
        self.assertNotIn("/api/report/sale/month/", urls)
        for url in urls:
            with self.subTest(url=url):
                try:
                    resolve(url)
                except Resolver404:
                    self.fail(f"{url} shablonda bor, lekin bunday route yo'q")

        response = self.client.get("/api/report/sales/month/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get("/reports/sales/").status_code, 200)
