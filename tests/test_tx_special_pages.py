#!/usr/bin/env python3
"""OM-SITE-TX-SPECIAL-001 Batch A: Texas special-district pages (/tx/<home-county-slug>/<body-slug>/ + index.json), the hub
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
T12 = {"Central Comal County MUD #1", "Port of Harlingen Authority", "Van Alstyne MUD #3", "Westwood Management District",
       "Southeast Regional Management District", "Delta Lake Irrigation District", "Far North Fort Worth MUD #1"}   # spec T12

# ---------------- pinned data, read independently of the builder ----------------
B = {}          # body_id -> {year: {"name", "county", comp: (row, csv row number)}}
ALLROWS = {}    # body_id -> [(year, row, rownum)] in year order, file order
PROV = {}
ISD_IDS = set()
for y in YEARS:
    PROV[y] = {(p["body_id"], p["levy_component"]): p for p in csvrows(f"data/tx/tx-{y}.provenance.csv")}
    for i, r in enumerate(csvrows(f"data/tx/tx-{y}.csv"), start=2):
        if r["body_type"] == "school_district": ISD_IDS.add(r["body_id"])
        if r["body_type"] != "special_district": continue
        yr = B.setdefault(r["body_id"], {}).setdefault(y, {"name": r["taxing_body"], "county": r["county"]})
        yr[r["levy_component"]] = (r, i)
        ALLROWS.setdefault(r["body_id"], []).append((y, r, i))
ALL = sorted(B)
LATEST = {b: B[b][max(B[b])] for b in B}
RATED = {b: sum(1 for y in B[b] if B[b][y].get("total") and B[b][y]["total"][0]["rate"]) for b in B}
BUILT = sorted(b for b in B if RATED[b] == len(YEARS))
NEVER = sorted(b for b in B if RATED[b] == 0)
UNBUILT = sorted(set(B) - set(BUILT))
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
print(f"computed: {len(B)} TX special-district bodies, {N} rated in all {len(YEARS)} years (built), {len(NEVER)} never rated, {NU} without a page, "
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

import statepages as spm  # main() is guarded by __name__, so importing builds nothing
C = spm.TX_SPECIAL_COPY

# ---------------- AC2: one page per body rated in every year ----------------
pages = sorted(p for p in glob.glob("docs/tx/*/*/index.html") if p[len("docs/"):-len("index.html")] not in ISD_PATHS)
want_pages = sorted(f"docs/{PATH[b]}index.html" for b in BUILT)
ok(len(set(PATH[b] for b in BUILT)) == N and N > 0, f"AC2 computed page paths of the built bodies are unique ({N} paths)")
ok(pages == want_pages and len(pages) == N, f"AC2 exactly one page per special body with a total rate in all {len(YEARS)} years: {len(pages)} pages, computed {N}; "
   f"missing {sorted(set(want_pages) - set(pages))[:3]} extra {sorted(set(pages) - set(want_pages))[:3]}")
ok(spm.TX_SPECIAL_BATCH == os.environ.get("TX_SPECIAL_BATCH", "A") and set(spm.special_page_set(spm.tx_specials())) == set(BUILT), "AC2 the builder's page set (special_page_set) equals the computed rated-in-all-years set")
LIT = re.compile(r"(?<![\w.,#])(?:1,598|1598|2,354|2354|2,597|2597)(?![\w]|[.,]\d)")
ok(not [f for f in ("statepages.py", "build.py", "amend3.py", "sources.py", "site_chrome.py", "redo.py") if LIT.search(rd(f))], "AC2 no literal 1598 / 1,598 / 2354 / 2,354 / 2597 / 2,597 in any generator source")
ok(spm.special_page_set({"a": {"rated_years": 0}, "b": {"rated_years": 4}, "c": {"rated_years": 5}}, "A") == {"c"}, "AC2/AC3 batch A writes a page iff rated_years equals the year count; a never-rated body never has one")
try: spm.special_page_set({}, "B"); res = None
except sources.DataError as e: res = str(e)
ok(res is not None, "AC2 a batch other than A fails the build (batch B is not part of this build)")

# ---------------- AC3: no page below five rated years, none for never-rated bodies ----------------
html_all = [p for p in glob.glob("docs/tx/**/*.html", recursive=True)]
ok(not [b for b in UNBUILT if os.path.exists(f"docs/{PATH[b]}index.html") and PATH[b] not in ISD_PATHS], f"AC3 no page exists for any of the {NU} special bodies with fewer than {len(YEARS)} rated years")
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
ok(all(f"“{PROV[2025][(b, 'total')]['type_label']}”" in html.unescape(H[b]) and "special_district" not in H[b] for b in BUILT), "AC8 the intro names the type from the provenance type_label; the raw token special_district is not in the HTML")

# ---------------- AC9: titles ----------------
allp = sorted(glob.glob("docs/**/*.html", recursive=True))
titles = {}
for p in allp: titles.setdefault(re.search(r"<title>(.*?)</title>", rd(p)).group(1), []).append(p)
names_all = [LATEST[b]["name"] for b in B]
dupname = {n for n in names_all if names_all.count(n) > 1}
ok(dupname == T12, f"AC9 the shared special-district names are the seven of spec T12: {sorted(dupname ^ T12)}")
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

# ---------------- chart (staging: ISD chart reused, specials ceiling) ----------------
tot = [r["rate"] for b in B for y, r, i in ALLROWS[b] if r["levy_component"] == "total" and r["rate"]]
ceil = (max(Decimal(t) for t in tot) / Decimal("0.25")).to_integral_value(rounding="ROUND_CEILING") * Decimal("0.25")
SPECIALS = spm.tx_specials()
ok(spm.isd_ceiling(SPECIALS) == ceil, f"chart the specials ceiling (smallest 0.25 multiple at or above the largest special-district total) is computed: {ceil}")
bad_ch = []
for b in BUILT:
    m = re.search(r"<h3>(.*?)</h3><svg class=\"isd-t\".*?aria-label=\"(.*?)\"", H[b])
    if not (m and m.group(1) == m.group(2) and html.unescape(m.group(1)).startswith(LATEST[b]["name"])): bad_ch.append(b)
ok(not bad_ch, f"chart every special page has the claim <h3> and an svg.isd-t whose aria-label is byte-identical to it: {bad_ch[:3]}")

# ---------------- AC12: hub ----------------
hub, hubh = parse(HUB), rd(HUB)
sp_links = [h for h, _ in hub.links if h and re.fullmatch(r"/tx/[a-z0-9-]+-county/[a-z0-9-]+/", h)]
ok(sorted(sp_links) == sorted(f"/{PATH[b]}" for b in BUILT) and len(sp_links) == N, f"AC12 hub links every built page exactly once ({len(sp_links)} links, computed {N})")
groups = re.findall(r"<details class=cgroup data-q='[^']*'><summary>(.*?)</summary><ul class=counties>(.*?)</ul></details>", hubh)
gc = [(html.unescape(h2).rsplit(" (", 1)[0], re.findall(r"href='([^']+)'", ul)) for h2, ul in groups]
ok([c for c, _ in gc] == sorted(HOME) and all(sorted(l) == sorted(f"/{PATH[b]}" for b in HOME[c]) for c, l in gc)
   and all(html.unescape(h2).endswith(f"({len(HOME[html.unescape(h2).rsplit(' (', 1)[0]])})") for h2, _ in groups),
   f"AC12 hub groups the links by home county ({len(gc)} groups, county order) with the computed count per county")
ok(len(groups) == hubh.count("<details class=cgroup") and not re.search(r"<details[^>]*\bopen\b", hubh), "AC12 hub county groups are <details> in the HTML (crawlable, no JS-only list) and none is open by default")
hm = main_of(hubh).replace(UNIT, "")
li = re.findall(r"<li>(.*?)</li>", re.sub(r"<h2>Source files</h2><ul>.*?</ul>", "", hm, flags=re.S))
ok(len(li) == N and all(x.startswith("<a href='/tx/") for x in li), f"AC12 every list item on the hub is a link to a built page ({len(li)}): unbuilt bodies are not listed one by one")
more = C["hub_more"].format(n=NU)
ok(more in prose(hm) and prose(hm).count("without a page") == 1 and not re.search(r"\bnot on these pages yet\b", prose(hm)), f"AC12 the hub has one computed 'without a page' line: '{more}'")
ok("<table" not in hm and "sortable" not in hm and not re.search(r"\d\.\d{3}", prose(hm)) and "type_label" not in hubh, "AC12 hub has no table, no ranking, no rates and no type filter")
ok(f"{N:,} Texas special districts" in prose(hm), "AC12 the hub's district count is the computed built-page count")
ok(all("href='/tx/special-districts/'" in rd(p) for p in ("docs/tx/property-tax-rates/index.html", "docs/tx/index.html")), "AC12 the TX hub (/tx/property-tax-rates/ and /tx/) links /tx/special-districts/")

# ---------------- AC13: county pages ----------------
bad13, with_list, with_more, with_none = [], 0, 0, 0
for c in COUNTIES:
    h = rd(f"docs/tx/{slug(c)}/index.html")
    m = re.search(r"<h2 id=special-districts>(.*?)</h2>(.*?)(?=<p><strong>Special districts: many)", h, re.S)
    if not m or h.index("<h2 id=school-districts>") > h.index("<h2 id=special-districts>"): bad13.append((c, "section")); continue
    head, body = html.unescape(m.group(1)), m.group(2)
    want = [f"/{PATH[b]}" for b in sorted(HOME.get(c, []), key=lambda b: (LATEST[b]["name"], b))]
    got = re.findall(r"<li><a href='([^']+)'>", body)
    more_line = C["county_more"].format(county=c, n=LEFT.get(c, 0))
    none_line = C["county_none"]
    good = head == f"Special districts based in {c}" and got == want and (more_line in html.unescape(body)) == bool(LEFT.get(c)) and (none_line in html.unescape(body)) == (c not in ALLHOME)
    good = good and not re.search(r"\b0\b", re.sub(r"<[^>]+>", " ", body)) and (bool(want) == (c in HOME))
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
ok(not any(re.search(r"special_district|Capital Creek", t) for t in TXH.values()) and not any("school_district" in t for t in TXH.values()), "AC14 the raw tokens special_district / school_district and 'Capital Creek' appear in no TX page")

# ---------------- AC15: Capital Creek ----------------
docs_files = [p for p in glob.glob("docs/**/*", recursive=True) if os.path.isfile(p) and not p.endswith((".png", ".woff2", ".woff", ".ico"))]
hit15 = [p for p in docs_files if re.search(r"tx-204-202-04|Capital Creek|SJC MUD 15", open(p, encoding="utf-8", errors="replace").read())]
ok(not hit15 and "tx-204-202-04" in B and "tx-204-202-04" in UNBUILT, f"AC15 tx-204-202-04, 'Capital Creek' and 'SJC MUD 15' appear nowhere in docs/ ({len(docs_files)} files; the body has {RATED['tx-204-202-04']} rated year): {hit15[:3]}")

# ---------------- AC16: sitemap, no noindex ----------------
sm = rd("docs/sitemap.xml"); locs = re.findall(r"<loc>([^<]+)</loc>", sm)
want_urls = [f"{BASE}/tx/special-districts/"] + [f"{BASE}/{PATH[b]}" for b in BUILT]
ok(all(u in set(locs) for u in want_urls) and len(locs) == len(set(locs)) == len(allp) - 1, f"AC16 all {len(want_urls)} new TX URLs in sitemap.xml; sitemap locs {len(locs)} == HTML pages {len(allp)} minus the /tx/ alias")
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
    decs = set(re.findall(r"(?<![\w./-])\d+\.\d+(?![\w./-])", prose(main_of(H[b]).replace(UNIT, ""))))
    if decs - allowed or re.search(r"(?i)\b(estimat\w*|approximately|projected|ranked|rank)\b", prose(main_of(H[b]))): bad25.append((b, sorted(decs - allowed)[:3]))
ok(not bad25, f"AC5/R4 every decimal on a special page is one of that body's CSV rate strings (outside the unchanged TX_UNIT_P callout); no estimate/rank wording: {bad25[:3]}")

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
ok(all(s in rm for s in ("/tx/special-districts/", "/tx/<county-slug>/<special-district-slug>/", "TX_SPECIAL_COPY", "TX_SPECIAL_BATCH", "python3 tests/test_tx_special_pages.py", COVER)), "AC28 README describes the special-district pages, hub, URL pattern, copy block, batch switch, cover line and the test command")
wf = rd(".github/workflows/build.yml")
ok("      - run: python3 tests/test_tx_isd_pages.py\n      - run: python3 tests/test_tx_special_pages.py\n" in wf, "AC20 CI runs this test after the ISD test")
print("FAILURES", len(FAIL)); sys.exit(1 if FAIL else 0)
