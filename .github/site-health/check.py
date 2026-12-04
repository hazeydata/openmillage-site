#!/usr/bin/env python3
"""Live-site health check (stdlib only). Exit 1 on any failure.

Env: BASE_URL (default https://openmillage.com/), GITHUB_STEP_SUMMARY (optional),
HEALTH_BUDGET_SECONDS (default 900: total time budget from process start).
Run from the repo root (reads docs/api/**/*.json and data/fl-2025.csv).

The crawl uses WORKERS (8) threads. get() makes up to 6 attempts per URL. On 429 it
waits the numeric Retry-After (if >0, capped at 60s), else 5s, 10s, 20s, 40s, 60s
plus up to 25% jitter; network errors and 5xx use the same backoff. A 429 also sets
a shared cooldown deadline, and every worker waits for it before its next request.
When the remaining budget is smaller than the next wait, get() stops retrying and
returns the last status, so a persistent 429 still fails the run. The summary line
reports `429 retries N`, the number of 429 responses that were retried.
"""
import csv
import json
import os
import re
import random
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CANON = "https://openmillage.com"
UA = "openmillage-site-health (+https://github.com/hazeydata/openmillage-site)"
BASE = (os.environ.get("BASE_URL") or CANON + "/").strip()
if not BASE.endswith("/"):
    BASE += "/"
_p = urllib.parse.urlsplit(BASE)
ORIGIN = f"{_p.scheme}://{_p.netloc}"
ROOT = Path(__file__).resolve().parents[2]


START = time.monotonic()
BUDGET = float(os.environ.get("HEALTH_BUDGET_SECONDS") or 900)
WORKERS = 8
BACKOFF = [5, 10, 20, 40, 60]
_lock = threading.Lock()
_cooldown = [0.0]
_retries429 = [0]


def remaining():
    return BUDGET - (time.monotonic() - START)


def get(url, attempts=6, timeout=30):
    """Return (status, body_bytes, error). Retries network errors, 5xx and 429."""
    status, err = None, "time budget exhausted"
    for i in range(attempts):
        with _lock:
            pause = _cooldown[0] - time.monotonic()
        if pause > remaining():
            break
        if pause > 0:
            time.sleep(pause)
        wait = BACKOFF[min(i, len(BACKOFF) - 1)] * random.uniform(1, 1.25)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read(), None
        except urllib.error.HTTPError as e:
            status, err = e.code, f"HTTP {e.code}"
            if e.code != 429 and e.code < 500:
                return status, b"", err
            if e.code == 429:
                try:
                    ra = min(float(e.headers.get("Retry-After")), 60)
                except (TypeError, ValueError):
                    ra = 0
                if ra > 0:
                    wait = ra
        except Exception as e:  # network error, timeout, TLS, ...
            status, err = None, f"{type(e).__name__}: {e}"
        if i == attempts - 1 or wait > remaining():
            break
        if status == 429:
            with _lock:
                _cooldown[0] = max(_cooldown[0], time.monotonic() + wait)
                _retries429[0] += 1
        else:
            time.sleep(wait)
    return status, b"", err


failures = []


def fail(msg):
    failures.append(msg)


# 1. sitemap
urls = []
st, body, err = get(BASE + "sitemap.xml")
if st != 200:
    fail(f"sitemap.xml: {err or st}")
else:
    try:
        root = ET.fromstring(body)
        locs = [(e.text or "").strip() for e in root.iter() if e.tag.endswith("}loc") or e.tag == "loc"]
        urls = sorted({u for u in locs if u})
        if not urls:
            fail("sitemap.xml: no <loc> URLs")
    except ET.ParseError as e:
        fail(f"sitemap.xml: does not parse: {e}")


def rewrite(u):
    return ORIGIN + u[len(CANON):] if u.startswith(CANON) else u


sitemap_live = [rewrite(u) for u in urls]
extra = [BASE + "robots.txt", BASE + "llms.txt"]
api_files = sorted((ROOT / "docs" / "api").rglob("*.json"))
api_urls = [BASE + "api/" + f.relative_to(ROOT / "docs" / "api").as_posix() for f in api_files]
if not api_urls:
    fail("no docs/api/**/*.json files found in checkout")

jobs = [(u, False) for u in sitemap_live + extra] + [(u, True) for u in api_urls]


def run(job):
    url, is_json = job
    st, body, err = get(url)
    if st != 200:
        return url, f"{err or st}"
    if is_json:
        try:
            json.loads(body)
        except ValueError as e:
            return url, f"200 but invalid JSON: {e}"
    return url, None


with ThreadPoolExecutor(max_workers=WORKERS) as ex:
    results = list(ex.map(run, jobs))
ok = sum(1 for _, e in results if e is None)
for u, e in results:
    if e:
        fail(f"{u}: {e}")

# 2. county-page count
pat = re.compile(r"^/fl/2025/[^/]+/$")
county_pages = {urllib.parse.urlsplit(u).path for u in urls if pat.match(urllib.parse.urlsplit(u).path)}
with open(ROOT / "data" / "fl-2025.csv", newline="", encoding="utf-8") as f:
    counties = {r["county"] for r in csv.DictReader(f)}
if len(county_pages) != len(counties):
    fail(f"county pages in sitemap ({len(county_pages)}) != distinct counties in data/fl-2025.csv ({len(counties)})")

total = len(results)
line = f"health: {ok}/{total} 200, 429 retries {_retries429[0]} (base {BASE}; sitemap {len(urls)}, api {len(api_urls)}, county pages {len(county_pages)}/{len(counties)})"
print(line)
shown = failures[:50]
for m in shown:
    print("FAIL " + m)
if len(failures) > len(shown):
    print(f"... and {len(failures) - len(shown)} more")

summ = os.environ.get("GITHUB_STEP_SUMMARY")
if summ:
    with open(summ, "a", encoding="utf-8") as f:
        f.write(f"### Live pages, API JSON, county count\n\n`{line}`\n\n")
        if failures:
            f.write(f"**{len(failures)} failure(s)**\n\n")
            for m in shown:
                f.write(f"- {m}\n")
            f.write("\n")
        else:
            f.write("All checks passed.\n\n")
sys.exit(1 if failures else 0)
