"""Server-side cost of every web page (dev only): GETs each page 3 times with the Django test client on
DB_NAME (default ekopen_ui) and records the SQL query count and the median wall time.

    python tools/perf_pages.py --out /tmp/perf_before.json
"""
import argparse
import json
import os
import statistics
import sys
import time

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from tools.ui_check import page_list, seed_ids, setup_django  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--db-name", default=os.environ.get("DB_NAME", "ekopen_ui"))
    ap.add_argument("--rounds", type=int, default=3)
    args = ap.parse_args()

    setup_django(args.db_name)
    from django.contrib.auth import get_user_model
    from django.db import connection
    from django.test import Client
    from django.test.utils import CaptureQueriesContext

    ids = seed_ids()
    pages, _ = page_list(ids)
    client = Client()
    client.force_login(get_user_model().objects.get(username="ui_check"))
    client.get("/home")  # warm up (template loading, connections)

    rows = []
    for label, path in pages:
        queries, times, status = [], [], None
        for _ in range(args.rounds):
            with CaptureQueriesContext(connection) as ctx:
                t0 = time.perf_counter()
                response = client.get(path)
                times.append((time.perf_counter() - t0) * 1000)
            queries.append(len(ctx.captured_queries))
            status = response.status_code
        rows.append({"label": label, "path": path, "status": status, "queries": max(queries),
                     "median_ms": round(statistics.median(times), 1)})
        print(f"{path:48} {status:>4} q={max(queries):>4} {statistics.median(times):>8.1f} ms")

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)


if __name__ == "__main__":
    main()
