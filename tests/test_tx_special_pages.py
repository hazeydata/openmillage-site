#!/usr/bin/env python3
"""OM-SITE-TX-SPECIAL-001 Batch B (every body rated in at least one year has a page; never-rated bodies are listed unlinked): Texas special-district pages (/tx/<home-county-slug>/<body-slug>/ + index.json), the hub
(/tx/special-districts/), county-page special-district lists, the shared cover line and discovery. Each check names the AC it covers.
Expected values are read from the pinned CSVs independently of the builder; counts are computed, never typed in.
Run from the repo root after build.py, amend3.py and statepages.py:  python3 tests/test_tx_special_pages.py"""
import ast, contextlib, csv, glob, html, html.parser, io, json, os, re, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, ROOT); os.chdir(ROOT)
from decimal import Decimal
import sources
from analytics import GOATCOUNTER_TAG
FAIL = []
def ok(cond, msg): print(("PASS " if cond else "FAIL ") + msg); cond or FAIL.append(msg)
rd = lambda p: open(p, encoding="utf-8").read()
BASE = "https://openmillage.com"
YEARS = [2021, 2022, 2023, 2024, 2025]
YTXT = "2021–2025"
COMP = ("mo", "is", "total")
slug = lambda s: re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
import itertools
def natkey0(name, bid):   # independent of the builder: text and digit runs by itertools.groupby, text casefolded, digit runs as integers, then body_id
    return ([(0, int("".join(g))) if d else (1, "".join(g).casefold()) for d, g in itertools.groupby(name, key=str.isdigit)], bid)
def csvrows(p): return list(csv.DictReader(open(p, newline="", encoding="utf-8")))
def RT(s):
    if len(Decimal(s).as_tuple().digits) <= 15: return s
    return format(Decimal(f"{float(s):.15g}"), "f")
HUB = "docs/tx/special-districts/index.html"
SP = {n.targets[0].id: n.value.value for n in ast.parse(rd("statepages.py")).body
      if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str)}
PRELIM, UNIT = SP["TX_PRELIM_P"], SP["TX_UNIT_P"]
COVER = "Special districts: many have their own pages."
OLD_COVER = "Special districts: in the data, not on these pages yet."
T12 = {"Port of Harlingen Authority", "Van Alstyne MUD #3", "Westwood Management District",
       "Southeast Regional Management District", "Delta Lake Irrigation District", "Far North Fort Worth MUD #1"}   # spec T12 minus Central Comal County MUD #1 (tx-008-203-04 is excluded; only tx-046-207-04 remains)

# ---------------- pinned data, read independently of the builder ----------------
B = {}          # body_id -> {year: {"name", "county", comp: (row, csv row number)}}
ALLROWS = {}    # body_id -> [(year, row, rownum)] in year order, file order
PROV = {}
EXCL = {r["body_id"]: r for r in csvrows("data/ref/tx_special_body_exclusions.csv")}   # read independently of the builder
ISD_IDS = set()
for y in YEARS:
    PROV[y] = {(p["body_id"], p["levy_component"]): p for p in csvrows(f"data/tx/tx-{y}.provenance.csv")}
    for i, r in enumerate(csvrows(f"data/tx/tx-{y}.csv"), start=2):
        if r["body_type"] == "school_district": ISD_IDS.add(r["body_id"])
        if r["body_type"] != "special_district" or r["body_id"] in EXCL: continue
        yr = B.setdefault(r["body_id"], {}).setdefault(y, {"name": r["taxing_body"], "county": r["county"]})
        yr[r["levy_component"]] = (r, i)
        ALLROWS.setdefault(r["body_id"], []).append((y, r, i))
ALL = sorted(B)
TYPE = {}      # body_id -> the latest year's provenance type_label, read from the pinned provenance CSVs (first row of the latest year, file order)
for b in B:
    y, r, _ = next(t for t in ALLROWS[b] if t[0] == max(B[b])); TYPE[b] = PROV[y][(r["body_id"], r["levy_component"])]["type_label"]
LATEST = {b: B[b][max(B[b])] for b in B}
RATED = {b: sum(1 for y in B[b] if B[b][y].get("total") and B[b][y]["total"][0]["rate"]) for b in B}
BUILT = sorted(b for b in B if RATED[b] >= 1)          # Batch B: rated in at least one year
BATCH_A = sorted(b for b in B if RATED[b] == len(YEARS))
NEVER = sorted(b for b in B if RATED[b] == 0)
UNBUILT = sorted(set(B) - set(BUILT))                   # == NEVER in batch B
N, NU = len(BUILT), len(UNBUILT)
PATH = {b: f"tx/{slug(LATEST[b]['county'])}/{slug(LATEST[b]['name'])}/" for b in B}
HOME = {}
for b in BUILT: HOME.setdefault(LATEST[b]["county"], []).append(b)
LEFT = {}
for b in UNBUILT: LEFT[LATEST[b]["county"]] = LEFT.get(LATEST[b]["county"], 0) + 1
ALLHOME = {LATEST[b]["county"] for b in B}
COUNTIES = sorted({r["county"] for r in csvrows("data/tx/tx-2025.csv") if r["body_type"] == "county"})
_isd_latest = {}
for y in YEARS:
    for r in csvrows(f"data/tx/tx-{y}.csv"):
        if r["body_type"] == "school_district": _isd_latest[r["body_id"]] = (r["county"], r["taxing_body"])
ISD_PATHS = {f"tx/{slug(c)}/{slug(n)}/" for c, n in _isd_latest.values()}
PUBLISHED_NAMES = {v["name"] for b in B for v in B[b].values()}
NEVERC = {}   # home county -> never-rated body_ids in natural name order
for b in sorted(NEVER, key=lambda b: natkey0(LATEST[b]["name"], b)): NEVERC.setdefault(LATEST[b]["county"], []).append(b)
print(f"computed: {len(B)} TX special-district bodies, {N} rated in at least one year (built; {len(BATCH_A)} in all {len(YEARS)} years), {len(NEVER)} never rated, {NU} without a page, "
      f"{len(ALLHOME)} home counties of {len(COUNTIES)}, {len(HOME)} with a built page")

class Page(html.parser.HTMLParser):
    """Tables by id (rows of cells: text, href, title), h1, title, meta description, JSON-LD, links in <main> (href, text), h2 texts."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.t, self.row, self.cell, self.tid = {}, None, None, None
        self.h1 = self.title = self.desc = ""; self.ld, self.links, self.h2 = [], [], []
        self._h1 = self._t = self._ld = self._h2 = self.in_main = False; self._a = None
    def handle_starttag(self, tag, a):
        a = dict(a)
        if tag == "main": self.in_main = True
        elif tag == "table": self.tid = a.get("id"); self.t[self.tid] = []
        elif tag == "tr": self.row = []
        elif tag in ("td", "th"): self.cell = {"text": "", "href": None, "title": a.get("title"), "tag": tag}
        elif tag == "a":
            if self.cell is not None: self.cell["href"], self.cell["title"] = a.get("href"), a.get("title") or self.cell["title"]
            if self.in_main: self._a = [a.get("href"), ""]; self.links.append(self._a)
        elif tag == "h1": self._h1 = True
        elif tag == "h2": self._h2 = True; self.h2.append("")
        elif tag == "title": self._t = True
        elif tag == "meta" and a.get("name") == "description": self.desc = a.get("content")
        elif tag == "script" and a.get("type") == "application/ld+json": self._ld = True; self.ld.append("")
    def handle_data(self, d):
        if self.cell is not None: self.cell["text"] += d
        if self._h1: self.h1 += d
        if self._h2: self.h2[-1] += d
        if self._t: self.title += d
        if self._ld: self.ld[-1] += d
        if self._a is not None: self._a[1] += d
    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None: self.cell["text"] = self.cell["text"].strip(); self.row.append(self.cell); self.cell = None
        elif tag == "tr" and self.row is not None: self.t[self.tid].append(self.row); self.row = None
        elif tag == "a": self._a = None
        elif tag == "main": self.in_main = False
        elif tag == "h1": self._h1 = False
        elif tag == "h2": self._h2 = False
        elif tag == "title": self._t = False
        elif tag == "script": self._ld = False
def parse(p):
    x = Page(); x.feed(rd(p)); return x
def main_of(h): return h.split("<main id=main>")[1].split("</main>")[0]
def prose(h): return html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>", " ", h, flags=re.S)))

natkey = natkey0

import statepages as spm  # main() is guarded by __name__, so importing builds nothing
C = spm.TX_SPECIAL_COPY

# ---------------- AC2 / AC22: one page per body rated in at least one year (batch B) ----------------
pages = sorted(p for p in glob.glob("docs/tx/*/*/index.html") if p[len("docs/"):-len("index.html")] not in ISD_PATHS)
want_pages = sorted(f"docs/{PATH[b]}index.html" for b in BUILT)
ok(len(set(PATH[b] for b in BUILT)) == N and N > 0, f"AC2 computed page paths of the built bodies are unique ({N} paths)")
ok(pages == want_pages and len(pages) == N, f"AC22 exactly one page per special body with a total rate in at least one year: {len(pages)} pages, computed {N} (of {len(B)} bodies; {len(BATCH_A)} are rated in all {len(YEARS)} years); "
   f"missing {sorted(set(want_pages) - set(pages))[:3]} extra {sorted(set(pages) - set(want_pages))[:3]}")
ok(spm.TX_SPECIAL_BATCH == os.environ.get("TX_SPECIAL_BATCH", "B") and set(spm.special_page_set(spm.tx_specials())) == set(BUILT)
   and set(spm.special_page_set(spm.tx_specials(), "A")) == set(BATCH_A) and set(BATCH_A) < set(BUILT),
   "AC22 the builder's default batch is B and its page set (special_page_set) equals the computed rated-in-at-least-one-year set; batch A is the rated-in-every-year subset")
ok('os.environ.get("TX_SPECIAL_BATCH", "B")' in rd("statepages.py"), "AC22 TX_SPECIAL_BATCH defaults to B in the source and stays overridable by the environment variable")
LIT = re.compile(r"(?<![\w.,#])(?:756|1,598|1598|2,354|2354|2,597|2597|243|4,021|4021)(?![\w]|[.,]\d)")
ok(not [f for f in ("statepages.py", "build.py", "amend3.py", "sources.py", "site_chrome.py", "redo.py") if LIT.search(rd(f))], "AC2/AC22 no literal 756 / 1598 / 1,598 / 2354 / 2,354 / 2597 / 2,597 / 243 / 4021 / 4,021 in any generator source")
_fake = {"a": {"rated_years": 0}, "b": {"rated_years": 1}, "c": {"rated_years": 4}, "d": {"rated_years": len(YEARS)}}
ok(spm.special_page_set(_fake, "A") == {"d"} and spm.special_page_set(_fake, "B") == {"b", "c", "d"},
   "AC2/AC22 batch A writes a page iff rated_years equals the year count, batch B iff rated_years >= 1; a never-rated body never has one")
res = []
for bad in ("C", "", "AB", "b"):
    try: spm.special_page_set({}, bad); res.append(None)
    except sources.DataError as e: res.append(str(e))
ok(all(r is not None for r in res), "AC2 a batch other than A or B fails the build")

# ---------------- exclusion: tx-008-203-04 (Comptroller 2023 county-code mixup) ----------------
_raw23 = {r["body_id"]: r for r in csvrows("data/tx/tx-2023.csv")}
_ex = EXCL.get("tx-008-203-04")
ok(_ex and _ex["source_urls"].count("https://") == 5 and "tx-046-207-04" in _ex["reason_text"], "EXC exclusion file has tx-008-203-04 with a reason and five source URLs")
ok("tx-008-203-04" in _raw23 and _raw23["tx-008-203-04"]["county"] == "Austin County", "EXC data/tx/tx-2023.csv still contains tx-008-203-04 (locked CSV untouched)")
ok("tx-008-203-04" not in B and "tx-046-207-04" in B and LATEST["tx-046-207-04"]["county"] == "Comal County", "EXC tx-008-203-04 is not a built/never-rated body; tx-046-207-04 stays under Comal")
ok(not NEVERC.get("Austin County"), "EXC Austin County's never-rated list is empty")
_ah, _ch = rd("docs/tx/austin-county/index.html"), rd("docs/tx/comal-county/index.html")
ok("Central Comal County MUD #1" not in _ah and "Central Comal County MUD #1" in _ch, "EXC the name is absent from the Austin County page and listed on the Comal County page")

# ---------------- AC3 / AC22: no page for any never-rated body ----------------
html_all = [p for p in glob.glob("docs/tx/**/*.html", recursive=True)]
ok(not [b for b in UNBUILT if os.path.exists(f"docs/{PATH[b]}index.html") and PATH[b] not in ISD_PATHS] and UNBUILT == NEVER, f"AC3 no page exists for any of the {NU} special bodies without a rated year (batch B: the only bodies without a page)")
ok(NEVER and not [b for b in NEVER if os.path.exists(f"docs/{PATH[b]}index.html") or os.path.exists(f"docs/{PATH[b]}index.json")], f"AC3 no page and no index.json for any of the {len(NEVER)} never-rated bodies")
ids = set()
for p in glob.glob("docs/**/*", recursive=True):
    if os.path.isfile(p) and not p.endswith((".png", ".woff2", ".woff", ".ico")): ids |= set(re.findall(r"tx-\d{3}-\d{3}-\d{2}", open(p, encoding="utf-8", errors="replace").read()))
ok(not (ids & set(UNBUILT)) and set(BUILT) <= ids, "AC3 no body_id of a body without a page appears anywhere in docs/; every built body_id does")

# ---------------- AC4: paths ----------------
ok(all(f"docs/{PATH[b]}index.html" in pages and re.fullmatch(r"tx/[a-z0-9-]+-county/[a-z0-9-]+/", PATH[b]) for b in BUILT) and not (set(PATH[b] for b in B) & ISD_PATHS),
   "AC4 every page path is /tx/<slug(home county)>/<slug(latest taxing_body)>/ and no special path equals an ISD path")
ok(all(os.path.isfile(f"docs/tx/{p.split('/')[2]}/index.html") for p in pages), "AC4 every special page sits under an existing TX county page")
P = {b: parse(f"docs/{PATH[b]}index.html") for b in BUILT}
H = {b: rd(f"docs/{PATH[b]}index.html") for b in BUILT}

# ---------------- AC5: year table, cell by cell vs CSV ----------------
def want_cell(hit, y):
    if hit is None: return ("not listed", None)
    r, i = hit
    if r["rate"] == "": return ("not reported", None)
    return (RT(r["rate"]), r["source_url"])
bad5, badt, badn, nzero = [], [], [], 0
for b in BUILT:
    t = P[b].t.get("t-isd")
    multi = len({v["name"] for v in B[b].values()}) > 1
    if not t or len(t) != 1 + len(YEARS): bad5.append((b, "shape")); continue
    hdr = [c["text"] for c in t[0]]
    if hdr != (["Year", "Name as printed", "M&O", "I&S", "Total"] if multi else ["Year", "M&O", "I&S", "Total"]): bad5.append((b, "header", hdr)); continue
    for y, row in zip(YEARS, t[1:]):
        yr = B[b].get(y, {})
        if row[0]["text"] != str(y): bad5.append((b, y, "year")); continue
        if multi and row[1]["text"] != (yr.get("name") or ""): badn.append((b, y))
        for c, cell in zip(COMP, row[2 if multi else 1:]):
            hit = yr.get(c)
            if (cell["text"], cell["href"]) != want_cell(hit, y): bad5.append((b, y, c, cell["text"]))
            elif hit and hit[0]["rate"] and not (hit[0]["sha256"] in (cell["title"] or "") and f"data/tx/tx-{y}.csv row {hit[1]};" in cell["title"]): badt.append((b, y, c))
            nzero += bool(hit and hit[0]["rate"] == "0" and cell["text"] == "0")
ok(not bad5, f"AC5 every M&O / I&S / total cell on all {N} pages equals the CSV rate string (15-significant-digit rule) linked to that year's source_url: bad {bad5[:3]}")
ok(not badt, f"AC5 every linked rate cell's title carries the row's sha256 and its data/tx file row: bad {badt[:3]}")
ok(nzero > 0, f"AC5 a published rate of '0' prints 0 ({nzero} such cells on built pages)")
rb = lambda **k: {"rate": k["rate"], "sha256": "a" * 64, "source_url": "https://example.test/x", "_row": 7, "_prov": {}}
ok(spm.isd_cell(None, 2023) == "<td class=num>not listed</td>" and "not reported" in spm.isd_cell(rb(rate=""), 2023) and ">0<" in spm.isd_cell(rb(rate="0"), 2023)
   and "not reported" not in spm.isd_cell(rb(rate="0"), 2023) and ("a" * 64) in spm.isd_cell(rb(rate="0.5"), 2023),
   "AC5 isd_cell: absent year 'not listed', empty rate 'not reported' (never 0), published 0 prints 0, sha256 in the title")
ok(spm.TX_NOT_LISTED == "not listed" and spm.TX_NOT_REPORTED == "not reported", "AC5 fixed strings 'not listed' / 'not reported' unchanged")
ok(all(C["legend"] in html.unescape(H[b]) for b in BUILT) and "not listed" in C["legend"] and "not reported" in C["legend"] and "Absent is not zero" in C["legend"], "AC5 every page carries the legend explaining not listed / not reported / absent is not zero")

# ---------------- AC6: goldens ----------------
def by_name(name, county): return next(b for b in B if LATEST[b]["name"] == name and LATEST[b]["county"] == county)
g1, g2, g3 = by_name("Harris County MUD #26", "Harris County"), by_name("Travis County ESD #1", "Travis County"), by_name("Austin Community College District", "Travis County")
ok((g1, g2, g3) == ("tx-101-201-04", "tx-227-201-40", "tx-227-201-15") and PATH[g1] == "tx/harris-county/harris-county-mud-26/" and PATH[g2] == "tx/travis-county/travis-county-esd-1/"
   and PATH[g3] == "tx/travis-county/austin-community-college-district/" and all(g in BUILT for g in (g1, g2, g3)), "AC6 G1 / G2 / G3 body_ids and paths")
t1 = P[g1].t["t-isd"]
ok([r[3]["text"] for r in t1[1:]] == ["0.65", "0.635", "0.635", "0.635", "0.635"] and t1[5][1]["text"] == "0.335" and t1[5][2]["text"] == "0.3" and "e59cadc5" in t1[5][3]["title"] and P[g1].h1 == "Harris County MUD #26",
   "AC6 G1 Harris County MUD #26: totals 0.65, 0.635 x4; 2025 M&O 0.335, I&S 0.3, sha256 e59cadc5…")
t2 = P[g2].t["t-isd"]
ok([r[3]["text"] for r in t2[1:]] == ["0.1"] * 5 and t2[1][1]["text"] == "0.0585" and t2[1][2]["text"] == "0.0415", "AC6 G2 Travis County ESD #1: total 0.1 every year; 2021 M&O 0.0585, I&S 0.0415")
t3 = P[g3].t["t-isd"]
ok([r[3]["text"] for r in t3[1:]] == ["0.1048", "0.0987", "0.0986", "0.1013", "0.1034"], "AC6 G3 Austin Community College District: totals 0.1048, 0.0987, 0.0986, 0.1013, 0.1034")
ok(all(rd(f"docs/{PATH[g]}index.html") == H[g] for g in (g1, g2, g3)), "AC6 goldens are the files on disk")

# ---------------- AC7: flags ----------------
ok(all(PRELIM in H[b] and UNIT in H[b] for b in BUILT) and PRELIM in rd(HUB) and UNIT in rd(HUB), f"AC7 all {N} special pages and the hub carry TX_PRELIM_P and TX_UNIT_P unchanged")
ok(not [b for b in BUILT if re.search(r"(?i)\bfinal\b", H[b].replace("A Working or Final label on the source does not clear this flag.", ""))], "AC7 no special page calls a rate final (only the banner clause)")
ok(all(PROV[2025][(r["body_id"], r["levy_component"])]["preliminary"] == "true" for b in B for y, r, i in ALLROWS[b] if y == 2025), "AC7 every 2025 special-district row is flagged preliminary in the pinned provenance")

# ---------------- AC8: names ----------------
MULTI = [b for b in BUILT if len({v["name"] for v in B[b].values()}) > 1]
ok(all(P[b].h1 == LATEST[b]["name"] and P[b].h1 in PUBLISHED_NAMES for b in BUILT), f"AC8 every H1 is the latest published taxing_body, never coined ({N} pages)")
ok(MULTI and all(len(P[b].t["t-isd"][0]) == 5 and C["names_note"] in html.unescape(H[b]) for b in MULTI)
   and all(len(P[b].t["t-isd"][0]) == 4 and C["names_note"] not in html.unescape(H[b]) for b in BUILT if b not in MULTI),
   f"AC8 the {len(MULTI)} built multi-name bodies show the per-year name column and names_note; no other page does")
ok(not badn, f"AC8 a multi-name body shows each year's published name: bad {badn[:3]}")
ok(all(f"“{TYPE[b]}”" in html.unescape(H[b]) and "special_district" not in H[b] for b in BUILT), "AC8 the intro names the type from the provenance type_label; the raw token special_district is not in the HTML")

# ---------------- AC9: titles ----------------
allp = sorted(glob.glob("docs/**/*.html", recursive=True))
titles = {}
for p in allp: titles.setdefault(re.search(r"<title>(.*?)</title>", rd(p)).group(1), []).append(p)
names_all = [LATEST[b]["name"] for b in B]
dupname = {n for n in names_all if names_all.count(n) > 1}
ok(dupname == T12, f"AC9 the shared special-district names are the six remaining of spec T12: {sorted(dupname ^ T12)}")
bad9 = []
for b in BUILT:
    name, county = LATEST[b]["name"], LATEST[b]["county"]
    want_t = f"{name} ({county}) tax rate {YTXT}" if name in dupname else f"{name} tax rate {YTXT}"
    if html.unescape(P[b].title) != want_t or len(titles[re.search(r"<title>(.*?)</title>", H[b]).group(1)]) != 1: bad9.append(b)
ok(not bad9, f"AC9 every special page has the unique title '<Name> tax rate {YTXT}', with the county added for shared names: {bad9[:3]}")
shared_t = [v for v in titles.values() if len(v) > 1]
ok(shared_t == [["docs/tx/index.html", "docs/tx/property-tax-rates/index.html"]], f"AC9 titles are unique site-wide ({len(allp)} pages; only the /tx/ alias shares its hub's title, canonicalised to it): {shared_t[:3]}")
ok([b for b in BUILT if LATEST[b]["name"] in T12], "AC9 at least one shared-name body has a page (the county-qualified pattern is exercised)")

# ---------------- AC10: index.json ----------------
KEYS = sources.BASE_KEYS + ["preliminary", "unit_basis", "type_label"]
bad10 = []
for b in BUILT:
    j = json.load(open(f"docs/{PATH[b]}index.json", encoding="utf-8"))
    want = [{**{k: r[k] for k in sources.BASE_KEYS}, **{k: PROV[y][(b, r["levy_component"])][k] for k in ("preliminary", "unit_basis", "type_label")}} for y, r, i in ALLROWS[b]]
    shown = sum(1 for r in P[b].t["t-isd"][1:] for c in r[-3:] if c["text"] != "not listed")
    if not (isinstance(j, list) and j == want and all(list(x) == KEYS for x in j) and len(j) == shown): bad10.append(b)
ok(not bad10, f"AC10 each index.json holds exactly the page's rows: 17 base keys (name, order, value vs CSV) then preliminary, unit_basis, type_label from provenance; no derived numbers: {bad10[:3]}")

# ---------------- AC11: Dataset JSON-LD ----------------
bad11 = []
for b in BUILT:
    x = P[b]; lds = [json.loads(s) for s in x.ld]
    table_srcs = {c["href"] for r in x.t["t-isd"][1:] for c in r if c["href"]}
    main_srcs = {u for u, _ in x.links if u and "comptroller.texas.gov" in u}
    want_srcs = {r["source_url"] for y, r, i in ALLROWS[b] if r["rate"]}
    ld = lds[0] if len(lds) == 1 else {}
    if not (ld.get("@type") == "Dataset" and set(ld["isBasedOn"]) == table_srcs == main_srcs == want_srcs and ld["temporalCoverage"] == f"{min(B[b])}/{max(B[b])}"
            and ld["spatialCoverage"] == f"{LATEST[b]['county']}, TX" and ld["url"] == f"{BASE}/{PATH[b]}"): bad11.append(b)
ok(not bad11, f"AC11 Dataset JSON-LD on every special page: isBasedOn == the page's non-empty-rate source URLs, temporalCoverage first/last year in the files, spatialCoverage '<county>, TX': {bad11[:3]}")

# ---------------- chart (ISD chart reused; two-tier ceiling in the AC1 block below) ----------------
SPECIALS = spm.tx_specials()
bad_ch = []
for b in BUILT:
    m = re.search(r"<h3>(.*?)</h3><svg class=\"isd-t\".*?aria-label=\"(.*?)\"", H[b])
    if not (m and m.group(1) == m.group(2) and html.unescape(m.group(1)).startswith(LATEST[b]["name"])): bad_ch.append(b)
ok(not bad_ch, f"chart every special page has the claim <h3> and an svg.isd-t whose aria-label is byte-identical to it: {bad_ch[:3]}")

# ---------------- AC12: hub ----------------
hub, hubh = parse(HUB), rd(HUB)
sp_links = [h for h, _ in hub.links if h and re.fullmatch(r"/tx/[a-z0-9-]+-county/[a-z0-9-]+/", h)]
ok(sorted(sp_links) == sorted(f"/{PATH[b]}" for b in BUILT) and len(sp_links) == N, f"AC12 hub links every built page exactly once ({len(sp_links)} links, computed {N})")
groups = re.findall(r"<details class=cgroup(?: id=c-[A-Z])? data-c='[^']*'><summary>(.*?)</summary>(.*?)</details>", hubh)
gc = [(html.unescape(h2).rsplit("\u00a0(", 1)[0], re.findall(r"href='([^']+)'", ul)) for h2, ul in groups]
SHOWN = {c: len(HOME.get(c, [])) + len(NEVERC.get(c, [])) for c in set(HOME) | set(NEVERC)}   # names listed per home county: built links + unlinked never-rated names
ok([c for c, _ in gc] == sorted(SHOWN) and sorted(SHOWN) == sorted(ALLHOME) and all(sorted(l) == sorted(f"/{PATH[b]}" for b in HOME.get(c, [])) for c, l in gc)
   and all(html.unescape(h2).endswith(f"({SHOWN[html.unescape(h2).rsplit("\u00a0(", 1)[0]]})") for h2, _ in groups),
   f"AC12 hub groups the links by home county ({len(gc)} groups, county order, every county with a special district) with the computed count of names per county")
ok(len(groups) == hubh.count("<details class=cgroup") and not re.search(r"<details[^>]*\bopen\b", hubh), "AC12 hub county groups are <details> in the HTML (crawlable, no JS-only list) and none is open by default")
hm = main_of(hubh).replace(UNIT, "")
hm_li = re.sub(r"<h2>Source files</h2><ul>.*?</ul>", "", hm, flags=re.S)
li = re.findall(r"<li data-q='[^']*'>(<a href='/tx/.*?)</li>", hm_li)
ok(len(li) == N and len(re.findall(r"<li[ >]", hm_li)) == N + len(NEVER) + len(NEVERC),
   f"AC12 {len(li)} hub list items are links to built pages; the only other items are the {len(NEVER)} never-rated names (unlinked) and one never_rated lead per county that has some ({len(NEVERC)})")
more = C["hub_more"].format(n=NU)
ok(more in prose(hm) and prose(hm).count(more) == 1 and "rather than listed" not in prose(hm) and "without a page yet" not in prose(hm)
   and not re.search(r"\bnot on these pages yet\b", prose(hm)) and NU == len(NEVER), f"AC12/AC22 the hub has one computed no-page line, which covers only the never-rated bodies: '{more}'")
n1c = [c for c, n in LEFT.items() if n == 1]
ok(n1c and all(C["county_more"].format(county=c, n=1) in prose(rd(f"docs/tx/{slug(c)}/index.html")) and "rather than listed" not in prose(rd(f"docs/tx/{slug(c)}/index.html")) for c in n1c),
   f"AC12/AC22 county_more with n=1 reads as ': 1.' ({len(n1c)} counties, e.g. {n1c[0] if n1c else 'none'})")
ok("<table" not in hm and "sortable" not in hm and not re.search(r"\d\.\d{3}", prose(hm)) and "type_label" not in hubh, "AC12 hub has no table, no ranking, no rates and no type filter")
ok(f"{N:,} Texas special districts" in prose(hm), "AC12 the hub's district count is the computed built-page count")
ok(all("href='/tx/special-districts/'" in rd(p) for p in ("docs/tx/property-tax-rates/index.html", "docs/tx/index.html")), "AC12 the TX hub (/tx/property-tax-rates/ and /tx/) links /tx/special-districts/")

# ---------------- AC25: never-rated bodies are unlinked names on the hub and the county page ----------------
g6 = next(b for b in B if LATEST[b]["name"] == "Double Eagle Ranch PID (Imp Area #1)")
NEV_SENT = html.escape(C["never_rated"], quote=False)
bad25n = []
for c in sorted(NEVERC):
    nl = NEVERC[c]
    m = re.search(r"<details class=cgroup(?: id=c-[A-Z])? data-c='" + re.escape(html.escape(c.lower(), quote=True)) + r"'><summary>.*?</summary>(.*?)</details>", hubh, re.S)
    hgrp = m.group(1) if m else ""
    never_ul = re.search(r'<ul class="counties never">(.*?)</ul>', hgrp, re.S)
    lis = re.findall(r"<li(?: class=nlead)? data-q='([^']*)'>([^<]*)</li>", never_ul.group(1)) if never_ul else []   # first the nlead item (the never_rated sentence), then the names
    lead, names = lis[:1], lis[1:]
    cp = rd(f"docs/tx/{slug(c)}/index.html").split("<h2 id=special-districts>")[1].split("<p><strong>Special districts: many")[0]
    cm = re.search(r"<p>" + re.escape(NEV_SENT) + r'</p><ul class="isds splist never">(.*?)</ul>', cp, re.S)
    cnames = re.findall(r"<li>([^<]*)</li>", cm.group(1)) if cm else []
    want_names = [LATEST[b]["name"] for b in nl]
    if not (m and never_ul and len(lead) == 1 and html.unescape(lead[0][1]) == C["never_rated"] and [html.unescape(n) for _, n in names] == want_names
            and cnames and [html.unescape(n) for n in cnames] == want_names and "<a" not in never_ul.group(1) and "<a" not in cm.group(1) and "<td" not in hgrp + cp):
        bad25n.append(c)
ok(not bad25n and sum(len(v) for v in NEVERC.values()) == len(NEVER), f"AC25 all {len(NEVER)} never-rated bodies are unlinked names, in natural order, under the never_rated line in their home-county group on the hub and on their county page, with no link and no rate cell: bad {bad25n[:3]}")
ok(g6 == "tx-011-201-09" and g6 in NEVER and not os.path.exists(f"docs/{PATH[g6]}index.html") and not os.path.exists(f"docs/{PATH[g6]}index.json") and f"/{PATH[g6]}" not in hubh
   and f"<li data-q='{html.escape(LATEST[g6]['name'].lower() + ' ' + TYPE[g6], quote=True)}'>{html.escape(LATEST[g6]['name'], quote=False)}</li>" in hubh
   and f"<li>{html.escape(LATEST[g6]['name'], quote=False)}</li>" in rd(f"docs/tx/{slug(LATEST[g6]['county'])}/index.html"),
   f"AC25 G6 Double Eagle Ranch PID (Imp Area #1) ({g6}): no page, no index.json, unlinked on the hub and on the {LATEST[g6]['county']} page")
ok(all(not re.search(r"<a [^>]*>[^<]*" + re.escape(html.escape(LATEST[b]["name"], quote=False)) + r"</a>", hubh) for b in NEVER if LATEST[b]["name"] not in {LATEST[x]["name"] for x in BUILT}),
   "AC25 no never-rated name is the text of any link on the hub")
ok(prose(hm).count(C["never_rated"]) == len(NEVERC) and "body_id" not in hubh, "AC25 the never_rated sentence is on the hub once per county group that has never-rated names; no body_id is printed")

# ---------------- AC13: county pages ----------------
SP_OVER = 40   # AC4: a county with more built pages than this is grouped by type_label
bad13, with_list, with_more, with_none = [], 0, 0, 0
for c in COUNTIES:
    h = rd(f"docs/tx/{slug(c)}/index.html")
    m = re.search(r"<h2 id=special-districts>(.*?)</h2>(.*?)(?=<p><strong>Special districts: many)", h, re.S)
    if not m or h.index("<h2 id=school-districts>") > h.index("<h2 id=special-districts>"): bad13.append((c, "section")); continue
    head, body = html.unescape(m.group(1)), m.group(2)
    nat = sorted(HOME.get(c, []), key=lambda b: natkey(LATEST[b]["name"], b))   # natural name order; a grouped county lists by type_label first (AC4 block)
    want = [f"/{PATH[b]}" for b in (sorted(nat, key=lambda b: TYPE[b]) if len(nat) > SP_OVER else nat)]
    got = re.findall(r"<li><a href='([^']+)'>", body)   # linked names only; the never-rated names are plain <li>name</li>
    more_line = C["county_more"].format(county=c, n=LEFT.get(c, 0))
    none_line = C["county_none"]
    good = head == f"Special districts based in {c}" and got == want and (more_line in html.unescape(body)) == bool(LEFT.get(c)) and (none_line in html.unescape(body)) == (c not in ALLHOME)
    good = good and not re.search(r"\b0\b", re.sub(r"<[^>]+>", " ", body)) and (bool(want) == (c in HOME))
    ub = html.unescape(body); ns = C["never_rated"]   # the never-rated names come after the built list or groups, then the computed line
    good = good and (ns in ub) == (c in NEVERC) and (c not in NEVERC or (ub.index(ns) > max(ub.rfind("</a></li>"), ub.rfind("</details>")) and (not LEFT.get(c) or ub.index(ns) < ub.index(more_line))))
    if not good: bad13.append((c, got[:2], want[:2]))
    with_list += bool(want); with_more += bool(LEFT.get(c)); with_none += c not in ALLHOME
ok(not bad13, f"AC13 every TX county page lists exactly its built home-county special pages (name order, linked) under 'Special districts based in <county>', after the school districts: bad {bad13[:3]}")
ok(with_list == len(HOME) and with_none == len(COUNTIES) - len(ALLHOME) and len(ALLHOME) + with_none == len(COUNTIES),
   f"AC13 {len(ALLHOME)} counties have special districts ({with_list} with a built page, {with_more} with a line for unbuilt ones); {with_none} show the none line, never a 0")
seen = {}
for c in COUNTIES:
    h = rd(f"docs/tx/{slug(c)}/index.html")
    for u in re.findall(r"<li><a href='(/tx/[a-z0-9-]+-county/[a-z0-9-]+/)'>", h.split("<h2 id=special-districts>")[1].split("<p><strong>Special districts: many")[0]): seen[u] = seen.get(u, 0) + 1
ok(len(seen) == N and set(seen.values()) == {1}, "AC13 each built special district appears on exactly one county page (its home county)")

# ---------------- AC14: cover line, hub description, llms ----------------
txall = sorted(glob.glob("docs/tx/**/*.html", recursive=True))
TXH = {p: rd(p) for p in txall}
ok(all(COVER in t and "href='/tx/special-districts/'" in t and OLD_COVER not in t and "not on these pages yet" not in t and "not collected" not in prose(t) for t in TXH.values()),
   f"AC14 all {len(txall)} TX pages carry the new cover line linking the hub; none says special districts are 'not on these pages yet' or 'not collected'")
ok(spm.TX_COVER_P in TXH["docs/tx/anderson-county/index.html"] and spm.TX_COVER_P.startswith("<p><strong>" + COVER), "AC14 TX_COVER_P is built from TX_SPECIAL_COPY['cover_p']")
txh = parse("docs/tx/property-tax-rates/index.html")
llms = rd("docs/llms.txt")
llms_tx = next(l for l in llms.split("\n") if l.startswith("- Texas county and city"))
ok("not listed on these pages yet" not in txh.desc and "not on these pages yet" not in txh.desc and "not collected" not in txh.desc + llms_tx and "not listed on these pages yet" not in llms_tx and "special districts" in txh.desc.lower() and "special districts" in llms_tx.lower(),
   "AC14 the TX hub description and the llms.txt Texas line no longer say special districts are 'not on these pages yet'; never 'not collected'")
ok(not any("special_district" in t for t in TXH.values()) and not any("school_district" in t for t in TXH.values()), "AC14 the raw tokens special_district / school_district appear in no TX page (Batch B: the published name 'Capital Creek' is allowed)")

# ---------------- AC15 (batch A: absent) -> AC24 (batch B): G7 Capital Creek Ranch MUD ----------------
docs_files = [p for p in glob.glob("docs/**/*", recursive=True) if os.path.isfile(p) and not p.endswith((".png", ".woff2", ".woff", ".ico"))]
g7 = "tx-204-202-04"
g7p = f"docs/tx/san-jacinto-county/capital-creek-ranch-mud/index.html"
ok(g7 in B and g7 in BUILT and RATED[g7] == 1 and PATH[g7] == "tx/san-jacinto-county/capital-creek-ranch-mud/" and os.path.isfile(g7p), f"AC24 G7 {g7} is rated in {RATED[g7]} year and built at /{PATH[g7]}")
x7, h7 = parse(g7p), rd(g7p); t7 = x7.t["t-isd"]
ok(x7.h1 == "Capital Creek Ranch MUD" and LATEST[g7]["county"] == "San Jacinto County" and "San Jacinto County" in html.unescape(x7.desc) and "San Jacinto County" in html.unescape(re.sub(r"<[^>]+>", " ", main_of(h7)))
   and [c["text"] for c in t7[0]] == ["Year", "M&O", "I&S", "Total"] and [r[0]["text"] for r in t7[1:]] == [str(y) for y in YEARS]
   and [[c["text"] for c in r[1:]] for r in t7[1:5]] == [["not listed"] * 3] * 4 and [c["text"] for c in t7[5][1:]] == ["0.55", "0", "0.55"] and t7[5][2]["text"] != "not reported",
   "AC24 G7 Capital Creek Ranch MUD: H1, San Jacinto County, 2021-2024 'not listed', 2025 M&O 0.55, I&S 0 (prints 0, not 'not reported'), total 0.55")
ok(not re.search(r"San Patricio|\b205\b|SJC MUD", prose(h7) + h7 + rd(g7p.replace("index.html", "index.json"))) and
   {c for c in COUNTIES if c in prose(h7)} == {"San Jacinto County"}, "AC24 the Capital Creek page names no county but San Jacinto (no San Patricio, no 205, no SJC MUD)")
hit15 = [p for p in docs_files if "SJC MUD 15" in open(p, encoding="utf-8", errors="replace").read()]
ok(not hit15, f"AC24 'SJC MUD 15' appears nowhere in docs/ ({len(docs_files)} files): {hit15[:3]}")
ok(json.load(open(g7p.replace("index.html", "index.json"))) == [{**{k: r[k] for k in sources.BASE_KEYS}, **{k: PROV[y][(g7, r["levy_component"])][k] for k in ("preliminary", "unit_basis", "type_label")}} for y, r, i in ALLROWS[g7]]
   and f"/{PATH[g7]}" in hubh and f"/{PATH[g7]}" in rd("docs/tx/san-jacinto-county/index.html"), "AC24 G7 index.json holds exactly its three rows; the hub and the San Jacinto County page link it")

# ---------------- AC23: G4 Port Freeport, G5 Brazoria County MUD #16 ----------------
g4, g5 = by_name("Port Freeport", "Brazoria County"), by_name("Brazoria County MUD #16", "Brazoria County")
p4, p5 = parse(f"docs/{PATH[g4]}index.html"), parse(f"docs/{PATH[g5]}index.html")
ok((g4, g5) == ("tx-020-201-18", "tx-020-213-04") and PATH[g4] == "tx/brazoria-county/port-freeport/" and g4 in BUILT and g5 in BUILT and g4 not in BATCH_A and g5 not in BATCH_A,
   "AC23 G4 / G5 body_ids and paths; both are batch B only (not rated in every year)")
t4 = p4.t["t-isd"]
ok(p4.h1 == "Port Freeport" and [c["text"] for c in t4[0]] == ["Year", "Name as printed", "M&O", "I&S", "Total"]
   and [r[1]["text"] for r in t4[1:]] == ["Brazos River Harbor Navigation District"] * 3 + ["Port Freeport"] * 2
   and [r[4]["text"] for r in t4[1:4]] == ["0.04", "0.035", "0.016007"] and t4[3][2]["text"] == "0" and t4[3][2]["href"]
   and [[c["text"] for c in r[2:]] for r in t4[4:]] == [["not reported"] * 3] * 2 and C["names_note"] in html.unescape(rd(f"docs/{PATH[g4]}index.html")),
   "AC23 G4 Port Freeport: 2021-2023 under Brazos River Harbor Navigation District, totals 0.04, 0.035, 0.016007, 2023 M&O 0 (a published zero); 2024-2025 'Port Freeport' with 'not reported' rates; names note shown")
t5 = p5.t["t-isd"]
ok([r[3]["text"] for r in t5[1:5]] == ["0.8", "0.75", "0.7", "0.65"] and [c["text"] for c in t5[5][1:]] == ["not listed"] * 3 and p5.h1 == "Brazoria County MUD #16",
   "AC23 G5 Brazoria County MUD #16: totals 2021-2024 0.8, 0.75, 0.7, 0.65; 2025 'not listed'")
ok(all(not re.search(r"(?i)dissolv|closed|merged|annex", re.sub(r"<[^>]+>", " ", main_of(rd(f"docs/{PATH[g]}index.html")))) for g in (g4, g5)),
   "AC23 neither the G4 nor the G5 page says dissolved / closed / merged / annexed")

# ---------------- specials chart: adjacent not-listed / not-reported runs ----------------
# A body whose missing years include two different statuses in consecutive years. The build must not fail; the claim and
# the table name both statuses; the SVG omits the under-chart notes that would collide at the same y (ISD layout unchanged).
def _gap(b, y):
    yr = B[b].get(y)
    if not yr or "total" not in yr: return "not listed"
    return "ok" if yr["total"][0]["rate"] else "not reported"
ADJ = [b for b in BUILT if any(_gap(b, YEARS[i]) != "ok" and _gap(b, YEARS[i + 1]) != "ok" and _gap(b, YEARS[i]) != _gap(b, YEARS[i + 1]) for i in range(len(YEARS) - 1))]
Xyr = {2021: 72, 2022: 126, 2023: 180, 2024: 234, 2025: 288}   # ISD_X; used only to check note midpoints
def _mixed_mids(b):
    rs = []
    for y in YEARS:
        g = _gap(b, y)
        if g == "ok": continue
        if rs and rs[-1][0] == g and rs[-1][2] == y - 1: rs[-1] = (g, rs[-1][1], y)
        else: rs.append((g, y, y))
    mids = []
    i = 0
    while i < len(rs):
        j = i
        while j + 1 < len(rs) and rs[j][2] + 1 == rs[j + 1][1]:
            j += 1
        if j > i:   # a mixed-status cluster: no under-chart note at any of its run midpoints
            mids.extend(((Xyr[a] + Xyr[b_]) // 2, st) for st, a, b_ in rs[i:j + 1])
        i = j + 1
    return mids
bad_adj = []
for b in ADJ:
    svg = re.search(r"<svg class=\"isd-t\".*?</svg>", H[b], re.S)
    claim = re.search(r"<h3>(.*?)</h3>", H[b])
    cells = " ".join(c["text"] for r in P[b].t["t-isd"][1:] for c in r)
    notes = re.findall(r"<text class=\"m\" x=\"(\d+)\"[^>]*y=\"155\"[^>]*>([^<]+)</text>", svg.group(0)) if svg else []
    hit = [(int(x), t) for x, t in notes if (int(x), t) in _mixed_mids(b)]
    if not (svg and claim and "not listed" in html.unescape(claim.group(1)) and "not reported" in html.unescape(claim.group(1))
            and not hit and "not listed" in cells and "not reported" in cells):
        bad_adj.append(b)
ok(ADJ and not bad_adj and not ({g4, g5, g7} & set(ADJ)),
   f"specials chart: {len(ADJ)} built pages have touching not-listed / not-reported runs; each keeps both statuses in the claim and the table and omits under-chart notes for a mixed-status cluster (an isolated later run may still have a note); G4/G5/G7 are not in the set")

# ---------------- AC16: sitemap, no noindex ----------------
sm = rd("docs/sitemap.xml"); locs = re.findall(r"<loc>([^<]+)</loc>", sm)
want_urls = [f"{BASE}/tx/special-districts/"] + [f"{BASE}/{PATH[b]}" for b in BUILT]
ok(all(u in set(locs) for u in want_urls) and len(locs) == len(set(locs)) == len(allp) - 1, f"AC16 all {len(want_urls)} new TX URLs in sitemap.xml; sitemap locs {len(locs)} == HTML pages {len(allp)} minus the /tx/ alias")
_special = set(want_urls); _base = [u for u in locs if u not in _special]
ok(len(locs) == len(_base) + 1 + N and len(_base) + 1 + len(BATCH_A) == 3265 and len(locs) == 3265 + (N - len(BATCH_A)) == 4021 and N - len(BATCH_A) == 756,
   f"AC26 sitemap loc count {len(locs)} = {len(_base)} existing + the hub + {N} special pages (batch A alone: {len(_base) + 1 + len(BATCH_A)}; batch B adds {N - len(BATCH_A)})")
ok(not [p for p in allp if re.search(r"(?i)noindex", rd(p))] and len(rd("docs/robots.txt").strip().splitlines()) == 3, "AC16 no page carries noindex; robots.txt keeps its 3 lines")

# ---------------- AC17: head ----------------
bad17 = []
for b in BUILT:
    head = H[b].split("</head>")[0]; name, county = LATEST[b]["name"], LATEST[b]["county"]
    if not (head.count(GOATCOUNTER_TAG) == 1 and f"<link rel=canonical href='{BASE}/{PATH[b]}'>" in head and P[b].desc == C["desc"].format(name=name, county=county, years=YTXT)): bad17.append(b)
ok(not bad17 and len({P[b].desc for b in BUILT}) == N, f"AC17 every special page: GoatCounter once in <head>, canonical openmillage.com URL, unique meta description from TX_SPECIAL_COPY: {bad17[:3]}")
hld = [json.loads(s) for s in hub.ld]
ok(hubh.split("</head>")[0].count(GOATCOUNTER_TAG) == 1 and f"<link rel=canonical href='{BASE}/tx/special-districts/'>" in hubh and hub.desc == C["hub_desc"].format(years=YTXT)
   and len(hld) == 1 and hld[0]["@type"] == "Dataset" and set(hld[0]["isBasedOn"]) == {u for u, _ in hub.links if u and "comptroller.texas.gov" in u} == {r["source_url"] for b in BUILT for _, r, _ in ALLROWS[b]},
   "AC17 hub: GoatCounter, canonical, description from TX_SPECIAL_COPY, Dataset JSON-LD isBasedOn == its source-file links == the built pages' source_urls")

# ---------------- AC18: llms.txt ----------------
lines = [l for l in llms.splitlines() if f"{BASE}/tx/<county-slug>/<special-district-slug>/" in l]
ok(len(lines) == 1 and "absent is not zero" in lines[0].lower() and "no page" in lines[0] and f"{BASE}/tx/special-districts/" in lines[0] and "index.json" in lines[0] and not re.search(r"\b\d\.\d{3,}\b", lines[0]),
   "AC18 llms.txt has one line for the special-district page family (hub, URL pattern, index.json, absent-is-not-zero rule, no page without a published rate, no rate numbers)")

# ---------------- every rate decimal on a page is that body's CSV string ----------------
bad25 = []
for b in BUILT:
    allowed = {RT(r["rate"]) for _, r, _ in ALLROWS[b] if r["rate"]}
    decs = set(re.findall(r"(?<![\w./-])\d+\.\d+(?![\w./-])", prose(re.sub(r"<p class=muted>Chart scale:.*?</p>", "", main_of(H[b]).replace(UNIT, "")))))   # the chart-scale caption holds the two ceilings, not rates
    if decs - allowed or re.search(r"(?i)\b(estimat\w*|approximately|projected|ranked|rank)\b", prose(main_of(H[b]))): bad25.append((b, sorted(decs - allowed)[:3]))
ok(not bad25, f"AC5/R4 every decimal on a special page is one of that body's CSV rate strings (outside the unchanged TX_UNIT_P callout); no estimate/rank wording: {bad25[:3]}")

# ======================================================================================================================
# Ann's dataviz decisions (narrative/dataviz-decisions.md), acceptance criteria 1-4. Expected values are computed from the pinned CSVs here,
# independently of statepages.py; the measured values (1.50, 3.00, 14 pages, 6 grouped counties) are asserted once against that computation.
# ======================================================================================================================
import math
from fractions import Fraction
Y_BASE, Y_TOP, VB_W, VB_H, LABEL_GAP = spm.ISD_Y_BASE, spm.ISD_Y_TOP, spm.ISD_W, spm.ISD_H, spm.ISD_LABEL_GAP
ok((Y_BASE, Y_TOP, VB_W, VB_H) == (118, 14, 360, 164) and spm.SP_LABEL_FLOOR == 20 and spm.SP_GROUP_OVER == SP_OVER == 40, "ANN constants: viewBox 360x164, zero rule y 118, ceiling y 14, label floor 20, group threshold 40")
c25 = lambda x: (Decimal(x) * 4).to_integral_value(rounding="ROUND_CEILING") / 4
TOT = {b: {y: Decimal(RT(r["rate"])) for y, r, _ in ALLROWS[b] if r["levy_component"] == "total" and r["rate"]} for b in B}
ALLV = sorted(v for b in B for v in TOT[b].values())
T1 = c25(ALLV[math.ceil(Fraction(99, 100) * len(ALLV)) - 1]); T2 = c25(ALLV[-1])   # nearest-rank 99th percentile over every special body, built or not; the largest
TIER2 = {b for b in BUILT if any(v > T1 for v in TOT[b].values())}
TIER2_ALL = {b for b in B if any(v > T1 for v in TOT[b].values())}
fmt = lambda d: format(d.normalize(), "f")
SRC = {f: rd(f) for f in ("statepages.py", "site_chrome.py", "build.py", "amend3.py", "sources.py", "redo.py")}

# ---------------- AC1: two-tier ceiling, nothing clips, scale caption ----------------
ok(spm.special_ceilings(SPECIALS) == (T1, T2) and (T1, T2) == (Decimal("1.50"), Decimal("3.00")), f"ANN1 the computed ceilings are tier 1 = {T1} (99th percentile, rounded up to 0.25) and tier 2 = {T2} (the largest total, rounded up)")
ok(TIER2 and TIER2 == TIER2_ALL and {b for b in BUILT if spm.page_ceiling(SPECIALS[b], T1, T2) == T2} == TIER2,   # batch B: every body with a rate above tier 1 is rated, so has a page
   f"ANN1 the built pages with a year above {T1} are computed: {len(TIER2)} of {N} (all {len(B)} bodies: {len(TIER2_ALL)}); the builder's page_ceiling picks the same set")
CAP1 = (f"Chart scale: 0 to {fmt(T1)} per $100 of taxable value, the same on every special-district page except the {len(TIER2)} with a rate above {fmt(T1)} (0 to {fmt(T2)}).")
CAP2 = (f"Chart scale: 0 to {fmt(T2)} per $100 of taxable value, because this district’s rate went above {fmt(T1)}; most special-district pages use 0 to {fmt(T1)}.")
ok(C["scale_t1"].format(t1="1.5", t2="3", n_t2=14) == "Chart scale: 0 to 1.5 per $100 of taxable value, the same on every special-district page except the 14 with a rate above 1.5 (0 to 3)."
   and C["scale_t2"].format(t1="1.5", t2="3") == "Chart scale: 0 to 3 per $100 of taxable value, because this district’s rate went above 1.5; most special-district pages use 0 to 1.5.",
   "ANN1 the caption templates live in TX_SPECIAL_COPY with Ann's words")
SVG = re.compile(r'<svg class="isd-t" viewBox="0 0 360 164".*?</svg>', re.S)
def parse_svg(h):
    sv = SVG.search(h).group(0)
    circles = [(int(cx), Decimal(cy)) for cx, cy in re.findall(r'<circle class="(?:pt|hp)" cx="(\d+)" cy="([\d.]+)"', sv)]
    texts = [(cl, Decimal(x), Decimal(y), anc, t) for cl, x, y, anc, t in re.findall(r'<text class="(\w)" x="(\d+)" y="([\d.]+)"(?: dy="\.35em")? text-anchor="(\w+)">([^<]*)</text>', sv)]
    return sv, circles, texts
bad_scale, bad_clip, bad_cap, nt2, nt1 = [], [], [], 0, 0
EXP_Y = lambda v, ceil: Decimal(Y_BASE) - v / ceil * (Y_BASE - Y_TOP)
for b in BUILT:
    ceil_b = T2 if b in TIER2 else T1
    sv, circles, texts = parse_svg(H[b])
    yrs = sorted(TOT[b]); want = [(spm.ISD_X[y], EXP_Y(TOT[b][y], ceil_b)) for y in yrs]
    if len(circles) != len(want) or any(cx != wx or abs(cy - wy) > Decimal("0.006") for (cx, cy), (wx, wy) in zip(circles, want)): bad_scale.append(b)
    # nothing leaves the viewBox: points (radius 4) and every label (13-unit font, width estimated at 0.6 em per digit and 0.3 em per point; "0.6350" is about 40 units)
    for cx, cy in circles:
        if not (cy - spm.ISD_R >= 0 and cy + spm.ISD_R <= VB_H and cx - spm.ISD_R >= 0 and cx + spm.ISD_R <= VB_W and Y_TOP - Decimal("0.006") <= cy <= Y_BASE): bad_clip.append((b, "point"))
    for cl, x, y, anc, t in texts:
        w = sum(Decimal("0.3") if ch == "." else Decimal("0.6") for ch in html.unescape(t)) * spm.ISD_FONT
        lo, hi = (x - w, x) if anc == "end" else (x, x + w) if anc == "start" else (x - w / 2, x + w / 2)
        if not (lo >= 0 and hi <= VB_W and y - Decimal(spm.ISD_FONT) / 2 >= 0 and y + Decimal(spm.ISD_FONT) / 2 <= VB_H): bad_clip.append((b, t))
    # a value equal to the page ceiling would sit at y = 14 (the top rule); no value is above it
    if max(TOT[b].values()) > ceil_b: bad_clip.append((b, "above ceiling"))
    want_cap = CAP2 if b in TIER2 else CAP1
    if not H[b].count("</svg><p class=muted>" + html.escape(want_cap) + "</p>") == 1 or html.unescape(H[b]).count("Chart scale:") != 1: bad_cap.append(b)
    nt2 += b in TIER2; nt1 += b not in TIER2
ok(not bad_scale, f"ANN1 every special chart is linear from zero on its page ceiling ({T1} or {T2}): each point's y = {Y_BASE} - rate / ceiling x {Y_BASE - Y_TOP} (lie factor 1): {bad_scale[:3]}")
ok(not bad_clip, f"ANN1 nothing clips: every point and label of every special chart is inside the {VB_W}x{VB_H} viewBox and no total is above its page ceiling: {bad_clip[:3]}")
ok(not bad_cap and nt2 == len(TIER2) and nt1 == N - len(TIER2), f"ANN1 every special page shows the scale caption right under its chart: {nt2} pages on the {fmt(T2)} caption, {nt1} on the {fmt(T1)} caption: {bad_cap[:3]}")
peak = max((v, y) for y, v in TOT[by_name("Fort Bend MUD #218", "Fort Bend County")].items())
ok(by_name("Fort Bend MUD #218", "Fort Bend County") in TIER2 and peak[0] == Decimal("2.48") and
   any(abs(cy - EXP_Y(Decimal("2.48"), T2)) < Decimal("0.006") for _, cy in parse_svg(H[by_name("Fort Bend MUD #218", "Fort Bend County")])[1]),
   "ANN1 G4' Fort Bend MUD #218 (2022: 2.48) is on the tier-2 scale and the peak is drawn inside the frame")
# a value equal to its page ceiling is drawn on the top rule (y = 14): every such built page, and a synthetic one
at_top = [b for b in BUILT if max(TOT[b].values()) == (T2 if b in TIER2 else T1)]
syn = spm.isd_trend_svg("x", {2021: {"rate": "0.1", "preliminary": ""}, 2022: {"rate": fmt(T1), "preliminary": ""}}, T1)
ok(all(any(cy == Y_TOP for _, cy in parse_svg(H[b])[1]) for b in at_top) and 'cy="14"' in syn, f"ANN1 a value equal to its page ceiling sits at y = {Y_TOP} ({len(at_top)} built pages reach their ceiling)")
ok(not [b for b in BUILT if not (H[b].find("<svg") < H[b].find("Chart scale:") < H[b].find("<table"))], "ANN1 the caption follows the SVG and precedes the table on every special page")
ok(not re.search(r"(?<![\d.])(?:1\.50|3\.00)(?!\d)", "\n".join(SRC.values())), "ANN1 neither 1.50 nor 3.00 is typed in generator source")
import inspect
ok(not re.search(rf"(?<![\w.])(?:14|{len(TIER2)})(?![\w.])", "".join(inspect.getsource(f) for f in (spm.special_ceilings, spm.page_ceiling, spm.tx_county_specials))) and
   not re.search(rf"(?<![\w.])(?:14|{len(TIER2)})(?![\w.])", spm.SP_FILTER_JS), f"ANN1 the number of tier-2 pages ({len(TIER2)}; 14 in batch A) is not typed in the new generator code")
ok(not [p for p in glob.glob("docs/tx/school-districts/**/*.html", recursive=True) + [q for q in glob.glob("docs/tx/*/*/index.html") if q[len("docs/"):-len("index.html")] in ISD_PATHS] if "Chart scale" in rd(p)], "ANN1 no ISD page carries a scale caption")
ok("<svg" not in main_of(hubh), "ANN1 no chart on the hub")

# ---------------- AC2: the left end label stays off the zero line ----------------
FLOOR = Y_BASE - 20
def left_label(h):
    sv, circles, texts = parse_svg(h)
    return next(t for t in texts if t[0] == "v" and t[3] == "end"), circles, texts
bad_lab, clamped, lone25 = [], 0, 0
for b in BUILT:
    if list(TOT[b]) == [2025]:   # a lone 2025 point has its one label on the right (the ISD rule), so it has no left label to clamp; the zero label is on the left
        sv, circles, texts = parse_svg(H[b]); vs = [tx for tx in texts if tx[0] == "v"]
        if not (len(vs) == 1 and vs[0][3] == "start" and vs[0][4] == RT(next(r["rate"] for yy, r, _ in ALLROWS[b] if yy == 2025 and r["levy_component"] == "total")) and vs[0][1] > circles[0][0]): bad_lab.append((b, "lone 2025 label"))
        lone25 += 1; continue
    (cl, x, y, anc, t), circles, texts = left_label(H[b])
    py = circles[0][1]
    if not (y <= FLOOR and (y == py if py <= FLOOR else y == FLOOR) and t == RT(next(r["rate"] for yy, r, _ in ALLROWS[b] if yy == min(TOT[b]) and r["levy_component"] == "total"))): bad_lab.append(b)
    clamped += py > FLOOR
    zero = next(tx for tx in texts if tx[0] == "m" and tx[4] == "0")
    if zero[2] - y < 20: bad_lab.append((b, "touches 0"))
ok(not bad_lab and clamped > 0 and lone25 > 0 and g7 in [b for b in BUILT if list(TOT[b]) == [2025]], f"ANN2 ({lone25} lone-2025-point pages, incl. G7, label on the right) every other special page's left end label has y <= {FLOOR} ({Y_BASE} - 20), i.e. at least 20 units off the zero line; the label is clamped on {clamped} pages and the point keeps its true height: {bad_lab[:3]}")
for nm, g in (("G2 Travis County ESD #1", g2), ("G3 Austin Community College District", g3)):
    (cl, x, y, anc, t), circles, texts = left_label(H[g])
    ok(circles[0][1] > FLOOR and y == FLOOR and y <= FLOOR and Y_BASE - y >= 20, f"ANN2 {nm}: the point is at y {circles[0][1]} (below the floor) and its left label {t} is drawn at y {y}, 20+ units above the 0 label at {Y_BASE}")
bad_isd = []
for p in glob.glob("docs/tx/*/*/index.html"):
    if p[len("docs/"):-len("index.html")] not in ISD_PATHS: continue
    h = rd(p)
    if "<svg" not in h: continue
    (cl, x, y, anc, t), circles, texts = left_label(h)
    if y != circles[0][1]: bad_isd.append(p)
ok(not bad_isd, f"ANN2 ISD charts are unclamped: every ISD left label sits at its point height ({len(ISD_PATHS)} ISD pages): {bad_isd[:3]}")
ok(inspect.signature(spm.isd_trend_svg).parameters["label_floor"].default is None and
   spm.isd_trend_svg("x", {2021: {"rate": "0.1", "preliminary": ""}, 2022: {"rate": "0.2", "preliminary": ""}}, Decimal("1.75"))
   == spm.isd_trend_svg("x", {2021: {"rate": "0.1", "preliminary": ""}, 2022: {"rate": "0.2", "preliminary": ""}}, Decimal("1.75"), label_floor=None)
   and 'y="102"' in spm.isd_trend_svg("x", {2021: {"rate": "0.1", "preliminary": ""}, 2022: {"rate": "0.2", "preliminary": ""}}, Decimal("1.75"), label_floor=16)
   and 'y="98"' in spm.isd_trend_svg("x", {2021: {"rate": "0.1", "preliminary": ""}, 2022: {"rate": "0.2", "preliminary": ""}}, Decimal("1.75"), label_floor=20),
   "ANN2 isd_trend_svg's label_floor defaults to None (no clamp); a floor of 16 draws at y=102 and a floor of 20 at y=98")
ok(" label_floor" not in re.search(r"def tx_isd_by_county.*?(?=\ndef )", SRC["statepages.py"], re.S).group(0) and
   "label_floor=SP_LABEL_FLOOR" in SRC["statepages.py"] and SRC["statepages.py"].count("label_floor=") == 2, "ANN2 only the special-district branch passes label_floor")
GOLD = "tests/fixtures/special_trend"
bad_g = []
for slug_, b in (("harris-county-mud-26", g1), ("travis-county-esd-1", g2), ("austin-community-college-district", g3), ("fort-bend-mud-218", by_name("Fort Bend MUD #218", "Fort Bend County"))):
    g = rd(f"{GOLD}/ref-{slug_}.svg").replace(f'xmlns="http://www.w3.org/2000/svg" width="{VB_W}" height="{VB_H}" ', "")
    g = g.split("<style>")[0] + g.split("</style>")[1]
    if g not in H[b]: bad_g.append(slug_)
ok(not bad_g, f"ANN1/2 the built G1, G2, G3 and Fort Bend MUD #218 inline SVGs equal Ann's reference renders in {GOLD} (standalone wrapper removed): {bad_g}")

# ---------------- AC3: hub A-Z row, natural order, per-name filter ----------------
LETTERS = sorted({c[0].upper() for c in ALLHOME})   # a county group exists for every county with a special district, built or never rated
nav = re.search(r'<nav class=az aria-label="Counties by first letter">(.*?)</nav>', hubh)
ok(not {"Q", "X"} & set(LETTERS) and nav and re.findall(r"<a href='#c-([A-Z])'>([A-Z])</a>", nav.group(1)) == [(l, l) for l in LETTERS] and hubh.count("<nav class=az") == 1,
   f"ANN3 the hub has one A-Z nav with a plain link to #c-X for each of the {len(LETTERS)} first letters that have a county group (computed; no Q or X)")
grp = re.findall(r"<details class=cgroup( id=c-[A-Z])? data-c='([^']*)'><summary>([^<]*)</summary>", hubh)
first_of = {}
for i, (gid, dc, summ) in enumerate(grp): first_of.setdefault(html.unescape(summ)[0], i)
ok(all((gid != "") == (first_of[html.unescape(summ)[0]] == i) and (not gid or gid == f" id=c-{html.unescape(summ)[0]}") for i, (gid, dc, summ) in enumerate(grp))
   and hubh.count(" id=c-") == len(LETTERS) and all(f"<details class=cgroup id=c-{l} " in hubh for l in LETTERS), "ANN3 each #c-X id is on the first county <details> for that letter and nowhere else; no JS needed for the jump")
ok(all(dc == html.unescape(summ).rsplit("\u00a0(", 1)[0].lower() for _, dc, summ in grp) and 'data-g=' not in hubh and "data-s=isd-groups" in hubh and spm.SP_FILTER_JS in hubh,
   "ANN3 the specials hub filter input uses data-s (not data-g) with its own script; each group carries the lower-cased county name")
hh = main_of(hubh)
order = [hh.find(PRELIM), hh.find("<p class=lead>"), hh.find(UNIT), hh.find(C["hub_more"].format(n=NU)), hh.find("<div class=filter>"), hh.find("<nav class=az"), hh.find("<div id=isd-groups>"), hh.find("<h2>Source files</h2>"), hh.find(COVER)]
ok(all(o >= 0 for o in order) and order == sorted(order), f"ANN3 hub order: banner, lead, unit callout, 'more' line, filter, A-Z row, county groups, sources, cover line")
ok(not re.search(r"<details[^>]*\bopen\b", hubh) and "<table" not in hh and not re.search(r"\d\.\d{3}", prose(hh.replace(UNIT, ""))), "ANN3 groups stay closed; no rates on the hub (outside the unit callout)")
hub_li = re.findall(r"<li data-q='([^']*)'><a href='(/tx/[^']+)'>([^<]*)</a></li>", hubh)   # the linked names (never-rated names are <li data-q=..>name</li>)
by_path = {f"/{PATH[b]}": b for b in BUILT}
ok(len(hub_li) == N and all(html.unescape(q) == html.unescape(nm).lower() + " " + TYPE[by_path[hr]] and html.unescape(nm).lower() in html.unescape(q) and TYPE[by_path[hr]] in html.unescape(q)
                            and html.unescape(nm) == LATEST[by_path[hr]]["name"] for q, hr, nm in hub_li),
   f"ANN3 every hub <li> ({len(hub_li)}) has data-q = lower-cased name + ' ' + type_label verbatim")
# natural order inside every hub group, and the named examples
hub_groups = {html.unescape(m[0]).rsplit("\u00a0(", 1)[0]: re.findall(r"<li data-q='[^']*'><a href='([^']+)'>", m[1]) for m in re.findall(r"<summary>([^<]*)</summary><ul class=counties>(.*?)</ul>", hubh)}
ok(all(hub_groups[c] == [f"/{PATH[b]}" for b in sorted(HOME[c], key=lambda b: natkey(LATEST[b]["name"], b))] for c in HOME), "ANN3 names inside every hub group are in natural order (text casefolded, digit runs as integers, body_id last)")
hn = lambda c: [LATEST[by_path[u]]["name"] for u in hub_groups[c]]
hh_ = hn("Harris County"); mm_ = hn("Montgomery County")
hmud = [int(n.rsplit("#", 1)[1]) for n in hh_ if re.fullmatch(r"Harris County MUD #\d+", n)]
ok(hh_.index("Camfield MUD") < hh_.index("CNP Utility District") and hh_.index("Harris County MUD #25") + 1 == hh_.index("Harris County MUD #26")
   and len(hmud) > 20 and hmud == sorted(hmud) and hmud != sorted(hmud, key=str), "ANN3 Harris: Camfield MUD before CNP Utility District; MUD #25 then #26; the Harris County MUD numbers run 1, 2, ... 10, not 1, 10, 100")
emm = [int(n.rsplit("#", 1)[1]) for n in mm_ if re.fullmatch(r"East Montgomery County MUD #\d+", n)]
ok({3, 4, 6, 7, 12} <= set(emm) and emm == sorted(emm) and emm == sorted(int(LATEST[b]["name"].rsplit("#", 1)[1]) for b in BUILT if re.fullmatch(r"East Montgomery County MUD #\d+", LATEST[b]["name"])),
   f"ANN3 Montgomery: East Montgomery County MUD numbers run in numeric order ({len(emm)} pages, incl. #3, #4, #6, #7, #12; batch B adds the rest)")
# the filter rule (the hub script implements exactly this; checked against the real script below). Every <li> of a group takes part:
# the linked names, the unlinked never-rated names and the never_rated lead (whose data-q holds every never-rated name's).
GLI = {}   # county -> [(data-q, inner html)] in document order
for _, dc, summ in grp: GLI[html.unescape(summ).rsplit("\u00a0(", 1)[0]] = [(html.unescape(q), inner) for q, inner in re.findall(r"<li(?: class=nlead)? data-q='([^']*)'>(.*?)</li>", hubh.split(f"data-c='{dc}'>")[1].split("</details>")[0])]
def sp_filter(q):
    q = q.lower().strip(); shown = {}
    for gid_, dc, summ in grp:
        c = html.unescape(summ).rsplit("\u00a0(", 1)[0]
        hit = GLI[c] if (not q or html.unescape(dc).find(q) >= 0) else [x for x in GLI[c] if q in x[0].lower()]
        if hit: shown[c] = hit
    return shown
linked = lambda hit: [by_path[re.match(r"<a href='([^']+)'", x[1]).group(1)] for x in hit if x[1].startswith("<a ")]
r = sp_filter("harris county")
ok(len(linked(r["Harris County"])) == len(HOME["Harris County"]) and len(r["Harris County"]) == SHOWN["Harris County"] + (c_nlead := ("Harris County" in NEVERC)) and {c for c in SHOWN if "harris county" in c.lower()} <= set(r)
   and all(all("harris county" in x[0].lower() for x in v) for c, v in r.items() if "harris county" not in c.lower()),   # another county's group appears only through a name whose data-q holds the query
   f"ANN3 filter: a county-name match shows that whole group ({len(r['Harris County'])} names); any other group shows only the names that contain the query")
r = sp_filter("harris county mud #26")
ok(set(r) == {"Harris County"} and linked(r["Harris County"]) and all("harris county mud #26" in LATEST[b]["name"].lower() for b in linked(r["Harris County"])) and
   len(linked(r["Harris County"])) == sum("harris county mud #26" in LATEST[b]["name"].lower() for b in BUILT), f"ANN3 filter: a full name matches per name ({len(linked(r['Harris County']))} links in {len(r)} group, not the whole county)")
r = sp_filter("hospital")
ok(sum(len(linked(v)) for v in r.values()) == sum("hospital" in (LATEST[b]["name"] + " " + TYPE[b]).lower() for b in BUILT) and all(c in r for c in HOME if any("hospital" in TYPE[b].lower() for b in HOME[c]) and "hospital" not in c.lower())
   and any(TYPE[b] and "hospital" in TYPE[b].lower() and "hospital" not in LATEST[b]["name"].lower() for v in r.values() for b in linked(v)), f"ANN3 filter: 'hospital' matches the type label ({sum(len(linked(v)) for v in r.values())} links in {len(r)} groups)")
ok(len(sp_filter("")) == len(SHOWN) and sp_filter("zzzz-no-such") == {}, "ANN3 filter: an empty box shows every group; no match hides every group")
_nv = NEVERC[LATEST[g6]["county"]]
r = sp_filter(LATEST[g6]["name"].lower())
ok(set(r) == {LATEST[g6]["county"]} and any(x[1] == html.escape(LATEST[g6]["name"], quote=False) for x in r[LATEST[g6]["county"]]) and len(r[LATEST[g6]["county"]]) <= 1 + len(_nv)
   and not linked(r[LATEST[g6]["county"]]), "ANN3/AC25 filter: typing a never-rated name shows that unlinked name (with the never_rated lead) and no link")
ok("c-type" not in hubh and "type_label" not in hubh and "<select" not in hubh, "ANN3 no separate type-filter control (typing a type label in the search box is how it works)")
if shutil.which("node"):
    stub = r"""
function mk(o){return Object.assign({hidden:false,open:false,dataset:{},children:[]},o)}
const spec=JSON.parse(require("fs").readFileSync(0,"utf8")), script=process.argv[1];   // the spec comes on stdin: it is too long for one argument
const groups=spec.groups.map(g=>{const d=mk({dataset:{c:g.c}});const lis=g.li.map(q=>mk({dataset:{q:q}}));d.querySelectorAll=s=>s==='li'?lis:[];d._li=lis;return d});
const box=mk({children:groups});const input=mk({value:'',dataset:{s:'isd-groups'}});
global.document={querySelectorAll:s=>s==='.filter input[data-s]'?[input]:[],getElementById:i=>i==='isd-groups'?box:null};
eval(script);
const out={};for(const q of spec.queries){input.value=q;input.oninput();out[q]=groups.map((d,i)=>d.hidden?null:[d.open,d._li.map((l,j)=>l.hidden?-1:j).filter(j=>j>=0).length]);}
console.log(JSON.stringify(out));"""
    spec = {"groups": [{"c": html.unescape(dc), "li": [html.unescape(q) for q in re.findall(r"<li(?: class=nlead)? data-q='([^']*)'>", hubh.split(f"data-c='{dc}'>")[1].split("</details>")[0])]} for _, dc, _ in grp],
            "queries": ["", "harris county", "harris county mud #26", "hospital", "zzzz-no-such", " Harris County MUD #26 ", LATEST[g6]["name"].lower()]}
    script = re.search(r"<script>(document\.querySelectorAll\('\.filter input\[data-s\]'\).*?)</script>", hubh).group(1)
    res = subprocess.run(["node", "-e", stub, script], input=json.dumps(spec), capture_output=True, text=True)
    out = json.loads(res.stdout) if res.returncode == 0 else {}
    def py_expect(q):
        shown = sp_filter(q); counts = []
        for gid_, dc, summ in grp:
            c = html.unescape(summ).rsplit("\u00a0(", 1)[0]
            counts.append([bool(q.strip()), len(shown[c])] if c in shown else None)
        return counts
    ok(out and all(out[q] == py_expect(q) for q in spec["queries"]), f"ANN3 the hub's own script behaves as the filter rule says for {len(spec['queries'])} queries (run in node on a minimal DOM stub): {res.stderr[-200:]}")
else: print("SKIP ANN3 hub script run (node not installed)")
ok('data-g=' in rd("docs/tx/school-districts/index.html") and "data-s=" not in rd("docs/tx/school-districts/index.html") and "nav class=az" not in rd("docs/tx/school-districts/index.html"), "ANN3 the ISD hub keeps its per-group filter (data-g) and has no A-Z row")
ok(all(spm.FILTER_JS in rd(p) for p in (HUB, "docs/tx/school-districts/index.html", "docs/tx/harris-county/index.html")), "ANN3 the shared FILTER_JS is still on every page (unchanged); the specials hub adds its own script")
css = rd("docs/style.css")
ok("\u00a0({n})" in C["hub_group"] and "\u00a0({n})" in C["sp_group"] and " (" not in C["hub_group"]+C["sp_group"],
   "ANN the count in hub and type-group summaries is joined with a non-breaking space")
ok("@media(max-width:25rem){.tx-rates{font-size:.75rem}}" in css and "table.tx-rates{width:100%;table-layout:fixed}" in css
   and "table.tx-rates td.num:not(:has(a)){white-space:normal}" in css and "table.tx-rates td.num{white-space:nowrap}" in css
   and len(css.encode()) < 7100,
   f"ANN the .tx-rates 0.75rem rule covers 304/375/390 (25rem=400px), tables are width 100%/fixed, empty rate phrases may wrap, numeric cells stay nowrap, and style.css stays under the 7,100-byte cap ({len(css.encode())} bytes)")
ok("nav.az{display:flex;flex-wrap:wrap;gap:0 .25rem;margin:0 0 var(--s1)} nav.az a{display:inline-flex;align-items:center;justify-content:center;min-width:44px;min-height:44px}" in css
   and "ul.splist{columns:16rem;column-gap:var(--s2);margin:0 0 var(--s1)} ul.splist li{break-inside:avoid}" in css and "#sp-groups>details.cgroup>summary{" in css and "font:600 var(--fs0)/1.25" in css.split("#sp-groups>details.cgroup>summary{")[1].split("}")[0]
   and css.count("#sp-groups>details.cgroup") >= 6, "ANN3/4 style.css (from site_chrome.py) carries the exact A-Z and ul.splist rules and the #sp-groups rules with the summary at var(--fs0)")

# ---------------- AC4: county lists: grouped by type over 40, one open list otherwise ----------------
GROUPED = {c for c in HOME if len(HOME[c]) > SP_OVER}
OPEN = max((c for c in HOME if len(HOME[c]) <= SP_OVER), key=lambda c: (len(HOME[c]), c))   # the largest county that still uses one open list (batch A: Denton, 34)
ok(GROUPED and "Harris County" in GROUPED and {c for c in HOME if len(HOME[c]) <= SP_OVER} == set(HOME) - GROUPED and OPEN not in GROUPED,
   f"ANN4 computed: {len(GROUPED)} counties have more than {SP_OVER} built special pages ({', '.join(f'{c[:-7]} {len(HOME[c])}' for c in sorted(GROUPED, key=lambda c: -len(HOME[c])))}); {len(HOME) - len(GROUPED)} use one open list; the largest of them, {OPEN[:-7]}, has {len(HOME[OPEN])}")
bad4 = []
for c in COUNTIES:
    h = rd(f"docs/tx/{slug(c)}/index.html")
    sec = h.split("<h2 id=special-districts>")[1].split("<p><strong>Special districts: many")[0]
    sec = re.sub(r"<p>" + re.escape(html.escape(C["never_rated"], quote=False)) + r'</p><ul class="isds splist never">.*?</ul>', "", sec, flags=re.S)   # the unlinked never-rated block is checked under AC25
    n = len(HOME.get(c, []))
    if n == 0:
        if "<ul" in sec or "<details" in sec or "sp-groups" in sec: bad4.append((c, "list on a county with none"))
        continue
    nat = lambda bs: [f"/{PATH[b]}" for b in sorted(bs, key=lambda b: natkey(LATEST[b]["name"], b))]
    if n <= SP_OVER:
        good = sec.count('<ul class="isds splist">') == 1 and "<details" not in sec and "sp-groups" not in sec and re.findall(r"<li><a href='([^']+)'>", sec) == nat(HOME[c])
    else:
        by_t = {}
        for b in HOME[c]: by_t.setdefault(TYPE[b], []).append(b)
        m = re.search(r"<div id=sp-groups>(.*?)</div>", sec, re.S)
        dets = re.findall(r'<details class=cgroup><summary>([^<]*)</summary><ul class="isds splist">(.*?)</ul></details>', m.group(1)) if m else []
        good = (bool(m) and sec.count("<details") == len(dets) == len(by_t) and "open" not in re.sub(r"<li>.*?</li>", "", m.group(1)) and "<ul" not in sec.replace(m.group(0), "")
                and [html.unescape(s) for s, _ in dets] == [f"{t}\u00a0({len(by_t[t])})" for t in sorted(by_t)]
                and all(re.findall(r"<li><a href='([^']+)'>", ul) == nat(by_t[t]) for (s, ul), t in zip(dets, sorted(by_t))))
        if LEFT.get(c): more_txt = html.escape(C["county_more"].format(county=c, n=LEFT[c])); good = good and more_txt in sec and sec.index(more_txt) > sec.index("</details></div>")
    if (c in GROUPED) != ("sp-groups" in sec) or not good: bad4.append((c, n))
ok(not bad4, f"ANN4 every TX county: more than {SP_OVER} built pages -> closed <details> per type_label (alphabetical, 'label (n)', natural order inside, 'without a page' line after); {SP_OVER} or fewer -> one open ul.isds.splist in natural order: {bad4[:3]}")
den = rd(f"docs/tx/{slug(OPEN)}/index.html").split("<h2 id=special-districts>")[1]
har = rd("docs/tx/harris-county/index.html").split("<h2 id=special-districts>")[1].split("<p><strong>Special districts: many")[0]
ok('<ul class="isds splist">' in den and "<details" not in den.split("<p><strong>Special districts: many")[0] and "<div id=sp-groups>" in har and har.count("<details class=cgroup>") >= 10 and "<ul class=isds>" not in har,
   f"ANN4 {OPEN[:-7]} ({len(HOME[OPEN])}) is an open list; Harris ({len(HOME['Harris County'])}) is grouped into {har.count('<details class=cgroup>')} closed type sections")
ok(all(not re.search(r"<ul class=isds>.*?</ul>", rd(f"docs/tx/{slug(c)}/index.html").split("<h2 id=special-districts>")[1].split("<p><strong>Special districts: many")[0]) for c in COUNTIES), "ANN4 the special-district lists are all ul.splist (the school-district list keeps ul.isds)")

# ---------------- AC4/AC9 mutation: injected collisions fail the build before any write ----------------
ISDS = spm.tx_isds()
isd_id = sorted(ISDS)[0]
def run_main(**patch):
    saved = {k: getattr(spm, k) for k in patch}
    out = tempfile.mkdtemp(prefix="om-sp-mut-")
    for k, v in patch.items(): setattr(spm, k, v)
    spm.OUT = out
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()): rc = spm.main()
    finally:
        spm.OUT = "docs"
        for k, v in saved.items(): setattr(spm, k, v)
    left = [p for p in glob.glob(f"{out}/**/*", recursive=True)]
    shutil.rmtree(out, ignore_errors=True)
    return rc, err.getvalue(), left
_specials = spm.tx_specials
def collide():
    sp = _specials(); victim = sorted(BUILT)[0]
    sp[victim]["path"] = ISDS[isd_id]["path"]
    return sp
rc, err, left = run_main(tx_specials=collide)
ok(rc == 1 and "path collision" in err and f"/{ISDS[isd_id]['path'][:-10]}" in err and not left, f"AC4 an injected special/ISD path collision fails the build (exit {rc}, nothing written): {err.strip()[-120:]}")
def same_title():
    sp = _specials(); victim = sorted(BUILT)[0]
    sp[victim]["name"], sp[victim]["county"] = ISDS[isd_id]["name"], ISDS[isd_id]["county"]
    return sp
rc, err, left = run_main(tx_specials=same_title)
ok(rc == 1 and "duplicate page title" in err and not left, f"AC9 an injected duplicate title across ISDs and specials fails the build (exit {rc}, nothing written)")
def boom(*a, **k): raise spm.ChartError("injected")
rc, err, left = run_main(isd_claim=boom)
ok(rc == 1 and "injected" in err and not left, f"chart a ChartError fails the build before any write (exit {rc})")
_rows = spm.rows
def empty_slug(p):
    rs = _rows(p)
    if p == "data/tx/tx-2025.csv":
        for r in rs:
            if r["body_id"] == sorted(BUILT)[0]: r["taxing_body"] = "---"
    return rs
spm.rows = empty_slug
try: spm.tx_specials(); res = None
except sources.DataError as e: res = str(e)
spm.rows = _rows
ok(res is not None and "empty page slug" in res, f"AC4 an empty slug fails the build ({res})")

# ---------------- AC19: no network, deterministic, docs/ current ----------------
BLOCK = "import socket\ndef _no(*a, **k): raise OSError('network disabled in build')\nsocket.socket.connect = _no\nsocket.create_connection = _no\nsocket.getaddrinfo = _no\n"
def build_in(tmp, seed):
    for n in ("build.py", "sources.py", "amend3.py", "statepages.py", "analytics.py", "site_chrome.py", "redo.py", "amend3_config.json"): shutil.copy(n, tmp)
    for n in ("assets", "content", "data"): shutil.copytree(n, os.path.join(tmp, n))
    blocker = os.path.join(tmp, "nonet"); os.makedirs(blocker); open(os.path.join(blocker, "sitecustomize.py"), "w").write(BLOCK)
    env = dict(os.environ, PYTHONPATH=blocker, PYTHONDONTWRITEBYTECODE="1", DATA_GLOB="data/*.csv", PYTHONHASHSEED=seed); env.pop("OUT", None)
    for s in ("build.py", "amend3.py", "statepages.py"):
        r = subprocess.run([sys.executable, s], cwd=tmp, env=env, capture_output=True, text=True)
        if r.returncode: return r
    return r
def snap(d):
    out = {}
    for p in sorted(glob.glob(os.path.join(d, "docs/**/*"), recursive=True)):
        if os.path.isfile(p): out[os.path.relpath(p, d)] = re.sub(rb"<lastmod>[^<]*</lastmod>", b"", open(p, "rb").read())
    return out
with tempfile.TemporaryDirectory(prefix="om-sp-a-") as t1, tempfile.TemporaryDirectory(prefix="om-sp-b-") as t2:
    r1, r2 = build_in(t1, "1"), build_in(t2, "4242")
    ok(r1.returncode == 0 and r2.returncode == 0, "AC19 full build (build.py, amend3.py, statepages.py) succeeds with network disabled (socket blocked)" + ("" if r1.returncode == 0 else f": {r1.stderr[-300:]}"))
    s1, s2 = snap(t1), snap(t2)
    ok(s1 == s2 and s1, f"AC19 two builds under different PYTHONHASHSEED give byte-identical docs/ ({len(s1)} files) apart from sitemap lastmod")
    fresh = {k: v for k, v in s1.items() if k.startswith("docs/tx/") or k in ("docs/llms.txt", "docs/sitemap.xml")}
    cur = {k: re.sub(rb"<lastmod>[^<]*</lastmod>", b"", open(k, "rb").read()) for k in fresh if os.path.isfile(k)}
    ok(fresh and cur == fresh and len(fresh) - 2 == len([p for p in glob.glob("docs/tx/**/*", recursive=True) if os.path.isfile(p)]),
       f"AC19 committed docs/tx/, llms.txt and sitemap.xml equal a fresh build ({len(fresh)} files)")
ok(not re.search(r"\b(urllib|requests|http\.client|socket|subprocess)\b", rd("statepages.py")), "AC19 statepages.py imports no network or subprocess module")

# ---------------- standing: docs match code, CI runs this test ----------------
rm = rd("README.md")
ok(all(s in rm for s in ("/tx/special-districts/", "/tx/<county-slug>/<special-district-slug>/", "TX_SPECIAL_COPY", "TX_SPECIAL_BATCH", "python3 tests/test_tx_special_pages.py", COVER, "Batch B", 'constant `"B"`', "rated_years >= 1", 'TX_SPECIAL_COPY["never_rated"]', "Capital Creek")) and "Batch A)" not in rm.split("## Florida special-district pages")[0],
   "AC28 README describes batch B (default switch, rated_years >= 1, never-rated names listed unlinked, Capital Creek), the special-district pages, hub, URL pattern, copy block, cover line and the test command")
wf = rd(".github/workflows/build.yml")
ok("      - run: python3 tests/test_tx_isd_pages.py\n      - run: python3 tests/test_tx_special_pages.py\n" in wf, "AC20 CI runs this test after the ISD test")
print("FAILURES", len(FAIL)); sys.exit(1 if FAIL else 0)
