"""Calculator front end: tools/test_calc_model.mjs runs the shared fixtures and the model functions through
static/js/calc-model.js (skipped when node is missing: then the browser flows of tools/ui_check.py --site --flows
cover the same functions), and the script budgets hold."""
import os
import shutil
import subprocess
import unittest

from django.conf import settings
from django.test import SimpleTestCase

BASE_DIR = str(settings.BASE_DIR)
JS = os.path.join(BASE_DIR, "static", "js")


class CalcModelJsTests(SimpleTestCase):
    @unittest.skipUnless(shutil.which("node"), "node topilmadi: calc-model.js testlari o'tkazib yuborildi "
                                               "(tools/ui_check.py --site --flows brauzerda tekshiradi)")
    def test_calc_model_against_the_shared_fixtures(self):
        result = subprocess.run(["node", os.path.join(BASE_DIR, "tools", "test_calc_model.mjs")], cwd=BASE_DIR,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("checks passed", result.stdout)

    def test_script_budgets(self):
        self.assertLessEqual(os.path.getsize(os.path.join(JS, "calc.js")), 30 * 1024, "calc.js: keep it under 30 KB")
        self.assertLessEqual(os.path.getsize(os.path.join(JS, "calc-model.js")), 20 * 1024)
        self.assertLessEqual(os.path.getsize(os.path.join(JS, "calc-test.js")), 4 * 1024)

    def test_lead_script_budget(self):
        """Phase 3 (leads): calc.js plus the new public script grow by at most 8 KB over calc.js of phase 2."""
        grown = os.path.getsize(os.path.join(JS, "calc.js")) - 30_101 + os.path.getsize(os.path.join(JS, "lead.js"))
        self.assertLessEqual(grown, 8 * 1024, f"calc.js growth + lead.js = {grown} bytes")
