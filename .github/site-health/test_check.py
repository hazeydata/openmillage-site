#!/usr/bin/env python3
"""Tests check.py against a local throttling server. Run from anywhere: python3 .github/site-health/test_check.py"""
import csv, os, re, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CHECK = os.path.join(HERE, "check.py")
FAIL = []
def ok(cond, msg): print(("PASS " if cond else "FAIL ") + msg); cond or FAIL.append(msg)

with open(os.path.join(ROOT, "data", "fl-2025.csv"), newline="", encoding="utf-8") as f:
    COUNTIES = sorted({r["county"] for r in csv.DictReader(f)})
SLUGS = sorted({re.sub(r"[^a-z0-9]+", "-", c.lower()).strip("-") for c in COUNTIES})
PAGES = ["/fl/2025/" + c + "/" for c in SLUGS] + ["/", "/about/", "/fl/"]
API = set()
for d, _, fs in os.walk(os.path.join(ROOT, "docs", "api")):
    for n in fs:
        if n.endswith(".json"):
            API.add("/api/" + os.path.relpath(os.path.join(d, n), os.path.join(ROOT, "docs", "api")).replace(os.sep, "/"))
SITEMAP = ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           + "".join("<url><loc>https://openmillage.com%s</loc></url>" % p for p in PAGES) + "</urlset>").encode()

class State:
    def __init__(self, after=None, window=0, retry_after=None, always=None):
        self.after, self.window, self.retry_after, self.always = after, window, retry_after, always
        self.n = 0; self.lock = threading.Lock()
    def throttle(self, path):
        with self.lock:
            self.n += 1
            if self.always and path == self.always: return True
            return self.after is not None and self.after <= self.n < self.after + self.window

def make_handler(st):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def reply(self, code, body=b"", extra=()):
            self.send_response(code)
            for k, v in extra: self.send_header(k, v)
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            path = self.path
            if st.throttle(path):
                return self.reply(429, extra=[("Retry-After", str(st.retry_after))] if st.retry_after is not None else [])
            if path == "/sitemap.xml": self.reply(200, SITEMAP)
            elif path in API: self.reply(200, b"{}")
            elif path in PAGES or path in ("/robots.txt", "/llms.txt"): self.reply(200, b"ok")
            else: self.reply(404)
    return H

def run_case(st, env=None):
    ThreadingHTTPServer.request_queue_size = 128
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(st))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    e = {k: v for k, v in os.environ.items() if k not in ("GITHUB_STEP_SUMMARY", "HEALTH_BUDGET_SECONDS")}
    e["NO_PROXY"] = e["no_proxy"] = "127.0.0.1"
    e["BASE_URL"] = "http://127.0.0.1:%d/" % srv.server_address[1]; e.update(env or {})
    t = time.monotonic()
    try:
        p = subprocess.run([sys.executable, CHECK], cwd=ROOT, env=e, capture_output=True, text=True, timeout=300)
    finally:
        srv.shutdown(); srv.server_close()
    return p.returncode, p.stdout, time.monotonic() - t

def retries(out):
    m = re.search(r"429 retries (\d+)", out); return int(m.group(1)) if m else None

rc, out, _ = run_case(State())
ok(rc == 0 and retries(out) == 0, "case 1 no throttling: exit %s, retries %s" % (rc, retries(out)))

rc, out, _ = run_case(State(after=50, window=20, retry_after=1))
ok(rc == 0 and (retries(out) or 0) > 0, "case 2 429 with Retry-After: exit %s, retries %s" % (rc, retries(out)))

rc, out, _ = run_case(State(after=50, window=20))
ok(rc == 0 and (retries(out) or 0) > 0, "case 3 429 without Retry-After (5s backoff): exit %s, retries %s" % (rc, retries(out)))

bad = "/fl/2025/%s/" % SLUGS[0]
rc, out, secs = run_case(State(always=bad, retry_after=1), {"HEALTH_BUDGET_SECONDS": "8"})
ok(rc == 1 and ("%s: HTTP 429" % bad) in out, "case 4 persistent 429 fails run: exit %s" % rc)
ok(secs < 40, "case 4 runtime bounded: %.1fs" % secs)

print("FAILED: %d" % len(FAIL) if FAIL else "all passed")
sys.exit(1 if FAIL else 0)
