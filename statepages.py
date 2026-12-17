#!/usr/bin/env python3
"""NC rates (FY2021-22..FY2025-26), FL 2025 rolled-back vs adopted pages (OM-SITE-NC-ROLLBACK-001) and Texas county/city
total rates (2021-2025, OM-SITE-TX-001), plus one page per Texas school district (ISD) and its hub (OM-SITE-SPECIAL-ISD-001) and per Texas special district and its hub (OM-SITE-TX-SPECIAL-001).
Run after build.py. Every number shown comes from a row of a pinned CSV (data/SOURCES.lock, hazeydata/openmillage)
and sits next to a link to that row's official source. Fails closed (exit 1, nothing written) on a missing input; the Texas
pins (data/tx/*) are verified against the lock before any page is written."""
import csv, datetime, html, json, os, re, shutil, struct, sys
from decimal import Decimal, ROUND_CEILING
import site_chrome as sc
import sources
from analytics import GOATCOUNTER_TAG

BASE = os.environ.get("SITE_BASE", "https://openmillage.com").rstrip("/")
PATH = "/" + BASE.split("/", 3)[3] if BASE.count("/") > 2 else ""
OUT = os.environ.get("OUT", "docs")
E = lambda s: html.escape(str(s), quote=True)
YEARS = [2021, 2022, 2023, 2024, 2025]
FY = {y: f"FY{y}-{str(y+1)[2:]}" for y in YEARS}
CHARTS = "assets/charts/om-2026-11-02"
# Public copy of the pinned data: this (public) repo at a fixed commit (the OM-REPIN-LEFTOVERS-001 data merge commit, site#25). Checked 200 logged out on 2026-11-13.
SITE_DATA = "https://github.com/hazeydata/openmillage-site/{}/c4c06dc21737d41a3dbfb0ac35b2fc3e3318c6f7/data/{}"
F200 = "https://www.leg.state.fl.us/statutes/index.cfm?App_mode=Display_Statute&URL=0200-0299/0200/Sections/0200.065.html"
NC_SLUG, FL_SLUG = "nc/property-tax-rates", "fl/rolled-back-rate"
def slug(s): return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
def rows(p): return list(csv.DictReader(open(p, encoding="utf-8")))

def alt_text():
    t = open(f"{CHARTS}/alt-text.md").read()
    return {m[0]: m[1].strip() for m in re.findall(r"^## (\S+)\.png\n(.+?)(?=\n## |\Z)", t, flags=re.S | re.M)}

SORT_JS = """<script>document.querySelectorAll('table.sortable').forEach(function(t){t.querySelectorAll('th').forEach(function(h,i){var b=document.createElement('button');b.type='button';b.textContent=h.textContent;b.className='sortbtn';h.textContent='';h.appendChild(b);b.onclick=function(){var tb=t.tBodies[0],r=[].slice.call(tb.rows),d=h.getAttribute('aria-sort')==='ascending'?-1:1;r.sort(function(x,y){var a=x.cells[i].dataset.v||x.cells[i].textContent.trim(),c=y.cells[i].dataset.v||y.cells[i].textContent.trim(),na=parseFloat(a),nc=parseFloat(c);return (isNaN(na)||isNaN(nc)?a.localeCompare(c):na-nc)*d});t.querySelectorAll('th').forEach(function(o){o.removeAttribute('aria-sort')});h.setAttribute('aria-sort',d>0?'ascending':'descending');r.forEach(function(x){tb.appendChild(x)})}})})</script>"""
FILTER_JS = """<script>document.querySelectorAll('.filter input[data-g]').forEach(function(i){var g=document.getElementById(i.dataset.g);i.oninput=function(){var q=i.value.toLowerCase();[].forEach.call(g.children,function(d){var m=!q||d.dataset.q.indexOf(q)>=0;d.hidden=!m;d.open=!!q&&m})}});document.querySelectorAll('.filter input[data-t]').forEach(function(i){var t=document.getElementById(i.dataset.t);i.oninput=function(){var q=i.value.toLowerCase();[].forEach.call(t.tBodies[0].rows,function(r){r.hidden=q&&r.textContent.toLowerCase().indexOf(q)<0})}})</script>"""

def doc(path, title, desc, inner, trail, updated, canonical=None, h1=None, jsonld=None):
    url = f"{BASE}/{path[:-10]}"
    ld = f'<script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False)}</script>' if jsonld else ""
    page = (f"<!doctype html><html lang=en><head><meta charset=utf-8><title>{E(title)}</title><meta name=description content='{E(desc)}'>"
            f"<link rel=canonical href='{canonical or url}'>{sc.head_extra(PATH, BASE, url, title, desc)}{GOATCOUNTER_TAG}{ld}</head>"
            + sc.body(PATH, E(h1 if h1 is not None else title.split(':')[0]), inner, updated=updated, trail=trail) + SORT_JS + FILTER_JS + "</html>")
    os.makedirs(os.path.dirname(f"{OUT}/{path}"), exist_ok=True); open(f"{OUT}/{path}", "w").write(page)
    return url

def updated_of(rs):
    return sources.data_updated(sources.load_rows())  # site-wide footer date, same as every other page

def figure(name, alt, cap, w, h, note=""):
    note = "".join(f"<p class=footnote>{E(l)}</p>" for l in note.split("\n") if l) if note else ""
    return (f"<figure class=chart data-chart='{name}'><div>"
            f"<img src='{PATH}/charts/{name}.png' width={w} height={h} alt='{E(alt)}'></div>"
            f"<figcaption class=muted>{cap} <a href='{PATH}/charts/{name}.svg'>SVG</a>.</figcaption>{note}</figure>")

# ---------- North Carolina ----------
def nc_load():
    data = {}
    for y in YEARS:
        prov = {p["body_id"]: p for p in rows(f"data/nc/nc-{y}.provenance.csv")}
        for i, r in enumerate(rows(f"data/nc/nc-{y}.csv"), start=2):
            r["_row"], r["_prov"] = i, prov.get(r["body_id"], {})
            data.setdefault(y, []).append(r)
    return data

def cell(r, label):
    dl = f" data-label='{E(label)}'"
    if r is None: return f"<td class=num data-v=''{dl}>not listed</td>"
    p = r["_prov"]; basis = p.get("unit_basis", "")
    t = f"nc-{r['year']}.csv row {r['_row']}; DOR sheet '{p.get('source_sheet','')}' cell {p.get('source_cell','')}; unit {basis}"
    rt = sc.rate_text(r['rate'])
    return f"<td class=num data-v='{E(rt)}'{dl}><a href='{E(r['source_url'])}' title='{E(t)}'>{E(rt)}</a>{'' if basis=='stated' else '<sup>i</sup>'}</td>"

def change(a, b, label):
    dl = f" data-label='{E(label)}'"
    if a is None or b is None or not a["rate"] or not b["rate"]: return f"<td class=num data-v=''{dl}>n/a</td>"
    d = Decimal(sc.rate_text(b["rate"])) - Decimal(sc.rate_text(a["rate"]))
    return f"<td class=num data-v='{d}'{dl}>{'+' if d > 0 else ''}{d}</td>"

def nc_table(cap, tid, bodies, by):
    trs = []
    labels = [FY[y] for y in YEARS] + ["Change FY2021-22 to FY2025-26"]
    for bid, name in bodies:
        rs = [by[y].get(bid) for y in YEARS]
        trs.append(f"<tr><td>{E(name)}</td>" + "".join(cell(r, l) for r, l in zip(rs, labels)) + change(rs[0], rs[-1], labels[-1]) + "</tr>")
    head = "<th scope=col>Taxing body</th>" + "".join(f"<th scope=col class=num>{l}</th>" for l in labels)
    return sc.tablewrap(cap, f"<table class='sortable rate-stack' id={tid}><caption>{E(cap)}</caption><thead><tr>{head}</tr></thead><tbody>{''.join(trs)}</tbody></table>")

UNIT_P = ("<p class=callout><strong>About the unit.</strong> Every rate here is dollars per $100 of assessed value, so 0.5000 means 50 cents per $100. "
          "Only North Carolina DOR's FY2025-26 county rate PDF states that unit (\u201c(All rates per $100 valuation*)\u201d, "
          "<a href='https://www.ncdor.gov/2025-2026-county-tax-rates-finalpdf/open'>source</a>). The DOR spreadsheets the other rates come from carry no unit label, "
          "so for those rates the unit is inferred, not stated. In DOR's words from our data notes: \u201cNC DOR doesn't state a unit for this rate; we read it as per $100 based on older DOR tables\u201d "
          "(<a href='https://www.ncdor.gov/documents/reports/table67-1/open'>Table 67</a>). Rates marked <sup>i</sup> use the inferred unit.<sup><a href='#fn-unit' id=fnref-unit>1</a></sup></p>"
          "<p class=footnote id=fn-unit>1. North Carolina law caps these rates per $100 of value, so per $100 is also inferred from statute: county general rates under <a href='https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_153A/GS_153A-149.html'>G.S. 153A-149(c)</a>, city rates under <a href='https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_160A/GS_160A-209.html'>G.S. 160A-209(d)</a>, city service districts under <a href='https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_160A/GS_160A-542.html'>G.S. 160A-542(c)</a> and county service districts under <a href='https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_153A/GS_153A-307.html'>G.S. 153A-307</a>. <a href='#fnref-unit'>Back</a></p>")
FIRE_P = "<p><strong>Rural fire districts: not collected yet.</strong> This page shows county and city rates only. Fire, rescue and other special-district rates aren't on it.</p>"

# From the footnote of dataviz nc-rates-fell.py / .svg (mathtext escapes removed); source line repointed to the public
# openmillage-site copy (the image still names the private repo until dataviz re-renders)
FELL_NOTE = ("Source: hazeydata/openmillage-site data/nc/nc-2021.csv and data/nc/nc-2025.csv (body_type = county, one row per county; North Carolina Department of Revenue).\n"
 "Unit basis: per $100 is stated by the source for FY2025-26 only; for FY2021-22 it is inferred (see page note).\n"
 "All 100 counties present in both years; none missing. 81 fell, 9 rose, 10 unchanged.\n"
 "Rate drops often follow a county revaluation (rates fall when values are reassessed); revaluation years are not recorded in these files, so they are not marked.")

RATIO = re.compile(r"ratio/appraisal county ([A-Za-z .'-]+?)\s*$")
def muni_list(data, c):
    """(body_id, display name) for one county's towns, sorted by name then body_id (stable across builds).
    A name shared by more than one row gets '(in <county>)' only when the DOR row's own label names its
    ratio/appraisal county (provenance source_label, latest year that has it); otherwise no label."""
    name, where = {}, {}
    for y in YEARS:  # later years overwrite, so the latest name/label wins
        for r in data[y]:
            if r["body_type"] == "municipal" and r["county"] == c:
                name[r["body_id"]] = r["taxing_body"]
                m = RATIO.search(r["_prov"].get("source_label", ""))
                if m: where[r["body_id"]] = m[1]
    count = {}
    for n in name.values(): count[n] = count.get(n, 0) + 1
    out = [(b, f"{n} (in {where[b]})" if count[n] > 1 and b in where else n) for b, n in name.items()]
    return sorted(out, key=lambda x: (name[x[0]], x[0]))

def nc_updated(data):
    """Footer for NC pages: latest NC DOR retrieval (not the site-wide Florida one), as an America/New_York date."""
    from zoneinfo import ZoneInfo
    allr = [r for y in YEARS for r in data[y]]
    lat = max(r["retrieved_at"] for r in allr)
    # Ties on the latest retrieval: link the newest fiscal year (FY2025-26), then the smallest URL, for a stable choice.
    url = min((-y, r["source_url"]) for y in YEARS for r in data[y] if r["retrieved_at"] == lat)[1]
    d = datetime.datetime.fromisoformat(lat.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date()
    return d, url, "latest NC DOR retrieval for these pages"

def cents(d): return f"{'+' if d > 0 else '−' if d < 0 else ''}{abs(d) * 100:.1f}"

def nc_pages(alts):
    data = nc_load()
    by = {y: {r["body_id"]: r for r in data[y]} for y in YEARS}
    upd = nc_updated(data)
    counties = sorted({r["county"] for r in data[2025] if r["body_type"] == "county" and r["county"]})
    urls, cty_trs = [], []
    up = dn = same = 0
    for c in counties:
        cid = next(r["body_id"] for r in data[2025] if r["body_type"] == "county" and r["county"] == c)
        a, b = by[2021].get(cid), by[2025].get(cid)
        if a and b:
            d = Decimal(sc.rate_text(b["rate"])) - Decimal(sc.rate_text(a["rate"])); up += d > 0; dn += d < 0; same += d == 0
        munis = muni_list(data, c)
        cur = b or a
        lead = (f"<p class=lead>{E(c)} County's general property tax rate is <strong>{E(sc.rate_text(b['rate']))} per $100</strong> of assessed value in FY2025-26, "
                f"{'up' if d > 0 else 'down' if d < 0 else 'unchanged'} from {E(sc.rate_text(a['rate']))} in FY2021-22"
                + (f" ({'+' if d>0 else ''}{d})" if d else "") + f". Cities and towns add their own rate on top for property inside their limits.</p>") if a and b else ""
        inner = (lead + UNIT_P
                 + "<h2>County rate</h2>" + nc_table(f"{c} County rate, per $100 of value", "t-county", [(cid, f"{c} County")], by)
                 + (f"<h2>City and town rates in {E(c)} County</h2>"
                    + nc_table(f"City and town rates in {c} County, per $100 of value", "t-muni", munis, by) if munis else "")
                 + FIRE_P
                 + "<p class=muted>Each rate links to the DOR spreadsheet for its year; hover for the exact row and cell. "
                   "\u201cnot listed\u201d means DOR's sheet for that year has no row for that body. A town in two counties shows once per county portion.</p>"
                 + f"<p><a href='{PATH}/{NC_SLUG}/'>All 100 North Carolina counties</a></p>")
        p = f"nc/{slug(c)}-county/index.html"
        urls.append(doc(p, f"{c} County NC property tax rate, FY2021-22 to FY2025-26",
                        f"{c} County, North Carolina property tax rates per $100 of value for the county and its cities, FY2021-22 to FY2025-26, each linked to NC DOR.",
                        inner, [("North Carolina", f"{PATH}/{NC_SLUG}/"), (f"{c} County", None)], upd))
        cty_trs.append((c, cid))
    moves = []
    for c, cid in cty_trs:
        a, b = by[2021].get(cid), by[2025].get(cid)
        if a and b: moves.append((Decimal(sc.rate_text(b["rate"])) - Decimal(sc.rate_text(a["rate"])), c))
    rise = sorted([m for m in moves if m[0] > 0], key=lambda m: (-m[0], m[1]))[:3]
    fall = sorted([m for m in moves if m[0] < 0], key=lambda m: (m[0], m[1]))[:3]
    lst = lambda ms: sc.name_list([f"{c} ({cents(d)} cents)" for d, c in ms])
    keys_rose = (f"<p class=keynums><strong>In numbers:</strong> {up} counties raised their rate and {same} kept it the same. "
                 f"Biggest rises per $100: {lst(rise)}.</p>")
    keys_fell = (f"<p class=keynums><strong>In numbers:</strong> {dn} counties lowered their rate. Biggest drops per $100: {lst(fall)}.</p>")
    hub_tbl = nc_table("County general rates, per $100 of value", "t-nc", [(cid, f"{c} County") for c, cid in cty_trs], by)
    hub_tbl = hub_tbl.replace("<td>", "<td>", 1)
    for c, cid in cty_trs:
        hub_tbl = hub_tbl.replace(f"<td>{E(c)} County</td>", f"<td><a href='{PATH}/nc/{slug(c)}-county/'>{E(c)} County</a></td>", 1)
    inner = (f"<p class=lead>Between FY2021-22 and FY2025-26, {dn} of North Carolina's 100 counties lowered their general property tax rate, {up} raised it and {same} kept it the same. "
             "Rates below are per $100 of assessed value, straight from NC Department of Revenue spreadsheets.</p>"
             + UNIT_P + FIRE_P
             + figure("nc-rates-rose-flat", alts["nc-rates-rose-flat"], "Counties whose general rate rose or held, FY2021-22 vs FY2025-26, per $100 of value. Source: NC DOR, via the table below.", 1600, 1216) + keys_rose
             + figure("nc-rates-fell", alts["nc-rates-fell"], "Counties whose general rate fell, FY2021-22 vs FY2025-26, per $100 of value. Source: NC DOR, via the table below.", 1600, 3448, note=FELL_NOTE) + keys_fell
             + "<h2>Every county, five years</h2><div class=filter><label for=f-nc>Find a county</label><input id=f-nc data-t=t-nc></div>" + hub_tbl
             + f"<p class=muted>Change is the FY2025-26 rate minus the FY2021-22 rate, both from DOR. Click a column heading to sort. Each county page also lists its cities and towns. Data files: "
               f"<a href='{SITE_DATA.format('tree', 'nc')}'>nc-2021.csv to nc-2025.csv</a>.</p>")
    urls.insert(0, doc(f"{NC_SLUG}/index.html", "North Carolina property tax rates by county, FY2021-22 to FY2025-26",
                       "What every North Carolina county charges per $100 of value and how it moved over five years, each rate linked to NC DOR.",
                       inner, [("North Carolina", None)], upd))
    return urls

# ---------- Texas (OM-SITE-TX-001) ----------
TX_CHARTS = "assets/charts/om-2026-11-06"
TX_SLUG = "tx/property-tax-rates"
TX_SPECIAL_HUB = "tx/special-districts"
TX_FILES = [f"data/tx/tx-{y}{s}.csv" for y in YEARS for s in ("", ".provenance")] + ["data/tx/tx_unit_basis.csv"]
TX_DATA_URL = "https://github.com/hazeydata/openmillage-site/tree/c4c06dc21737d41a3dbfb0ac35b2fc3e3318c6f7/data/tx"
TX_CHART_FILES = [f"tx-rates-{n}.{e}" for n in ("rose-held", "fell") for e in ("png", "svg")] + ["tx-yoy-counts.json", "tx-yoy-series.json"]
TX_SCOPE = ("county", "municipal")  # v1 pages: body_type in TX_SCOPE and levy_component == total only
UNIT_LOCATORS = ("Tex. Tax Code \u00a726.04(c)(1)-(2)", "Tex. Tax Code \u00a726.062(d)(1)", "Tex. Tax Code \u00a726.07")
TX_PRELIM_P = ("<p class=\"banner prelim\"><strong>2025 is preliminary</strong> (Texas Comptroller Working version). "
               "A Working or Final label on the source does not clear this flag.</p>")
TX_UNIT_P = ("<p class=callout><strong>About the unit.</strong> Every rate here is dollars per $100 of taxable value, so 0.5000 means 50 cents per $100. "
             "Texas Tax Code states that unit: \u201cdollars per $100 of taxable value\u201d (<a href='https://statutes.capitol.texas.gov/Docs/TX/htm/TX.26.htm'>Tex. Tax Code \u00a726.04(c)</a>), "
             "\u201cTotal tax rate (per $100 of value)\u201d (<a href='https://statutes.capitol.texas.gov/Docs/TX/htm/TX.26.htm'>\u00a726.062(d)(1)</a>), "
             "and for non-ISD bodies \u201cper $100 valuation\u201d (<a href='https://statutes.capitol.texas.gov/Docs/TX/htm/TX.26.htm'>\u00a726.07</a>). "
             "Unit basis: <code>statutory_per_100</code>.</p>")
# PLACEHOLDER COPY pending Lindsay (writing brief OM-SITE-SPECIAL-ISD-001): every new reader-facing string for the Texas
# school-district (ISD) pages, the ISD hub, the county-page ISD lists and the TX_COVER_P replacement lives here only, so her
# approved strings drop in without structural change. Fixed strings that are NOT here and must not be reworded: TX_PRELIM_P,
# TX_UNIT_P, "not listed", "not reported" (TX_NOT_LISTED / TX_NOT_REPORTED).
TX_NOT_LISTED, TX_NOT_REPORTED = "not listed", "not reported"
TX_ISD_COPY = {
    "county_h2": "School districts based in {county}",  # kept
    "county_intro": ("These school districts list {county} as their home county in the Comptroller files, and each has its own page with every year’s rates. "
                     "A district based in another county is listed on that county’s page, even if it also covers part of {county}."),  # new
    "county_none": ("No school district lists this county as its home county in the Comptroller files we use. "
                    "A district based in another county can still cover part of it; it’s listed on that county’s page."),  # new (Loving County line)
    "tx_hub_link": "Texas school district tax rates, one page per ISD",  # new
    "title": "{name} tax rate {years}",  # kept
    "title_shared": "{name} ({county}) tax rate {years}",  # kept; a name printed for more than one district: the home county tells them apart
    "ds_name": "{name}, {county}, Texas school district tax rates {years}",  # kept (was inline in the Dataset JSON-LD)
    "desc": ("{name}, {county}, Texas: school district M&O, I&S and total tax rates per $100 of taxable value, {years}, "
             "each linked to the Texas Comptroller. 2025 is preliminary."),  # kept
    "intro": ("{name} appears in the Texas Comptroller’s school-district rate files as an independent school district (ISD), with {county} as its home county. "
              "The Comptroller publishes three rates for it each year: maintenance and operations (M&O), which runs the schools; "
              "interest and sinking (I&S), which pays off bonds; and the total. Texas rates are dollars per $100 of taxable value, not mills."),  # new
    "names_note": "The Comptroller’s files print this district under more than one name. Each year shows the name from that year’s file.",  # new
    "table_h2": "Tax rates by year",  # kept
    "caption": "{name} tax rates, per $100 of value",  # kept
    "cols": ("Year", "Name as printed", "M&O", "I&S", "Total"),  # kept
    "legend": ("Each rate is the Comptroller’s figure as published, linked to that year’s file; hover a rate for the site data file, row and source sha256. "
               "“not listed” means that year’s file has no row for this district, and “not reported” means the row’s rate is empty. "
               "Absent is not zero, and we never sum or fill in rates."),  # new
    "county_link": "All rates in {county}",  # kept
    "hub_link": "All Texas school districts",  # kept
    "json_link": "JSON: ",  # kept
    "hub_title": "Texas school district tax rates {years}",  # kept
    "hub_h1": "Texas school district tax rates, {years}",  # new
    "hub_desc": ("Every Texas independent school district in the Comptroller’s {years} school-district files, one page each with its M&O, I&S and total "
                 "tax rates per $100 of taxable value, each linked to the source. 2025 is preliminary."),  # kept
    "hub_intro": ("The Comptroller’s school-district rate files for {years} list {n:,} Texas independent school districts (ISDs), and each has its own page. "
                  "A page shows the district’s M&O (maintenance and operations), I&S (interest and sinking, for bonds) and total rate for every year. "
                  "Each district is listed once, under its home county, even if it covers several counties."),  # new
    "hub_filter": "Find a district or county",  # kept
    "hub_group": "{county} ({n})",  # kept
    "hub_sources_h2": "Source files",  # kept
    "hub_source_item": "{year}: Texas Comptroller school district rates and levies",  # kept
    "llms_line": ("- Texas school district (ISD) pages, {years}: hub {hub}; one page per district at {base}/tx/<county-slug>/<district-slug>/ under its home county "
                  "(the county field of the district's latest year), with the M&O, I&S and total rates per $100 of taxable value exactly as published by the Texas Comptroller "
                  "(2025 is preliminary) and index.json beside each page holding exactly that page's rows. A year marked not listed has no row in that year's file; "
                  "absent is not zero, never read it as a 0 rate. Rates are never summed.\n"),  # kept
    # OM-SITE-SPECIAL-ISD-001 AC29 chart claim (CHART-SPEC section 7, Lucille 2 Q1): the visible <h3> above the chart AND the SVG
    # aria-label, byte-identical. Values are generated from the rows: {a}/{b} verbatim rate strings, {y0}/{y1} years, {p} = claim_prelim
    # or "", {status} = "not listed" / "not reported", {years} = runs such as "2021 and 2023–2025". Reword freely; keep the fields.
    "claim_went": "{name}’s total tax rate went from {a} per $100 of taxable value in {y0} to {b} in {y1}{p}.",
    "claim_same": "{name}’s total tax rate was {a} per $100 of taxable value in both {y0} and {y1}{p}.",
    "claim_one": "{name}’s total tax rate was {a} per $100 of taxable value in {y0}{p}.",
    "claim_prelim": " ({prelim})",
    "claim_missing": " Years {status}: {years}.",
}
# Lindsay's approved copy (writing brief OM-SITE-TX-SPECIAL-001), wired as written: every reader-facing string for the Texas special-district
# pages, the special-district hub, the county-page special-district lists and the shared cover line lives here only. Fixed strings that are
# NOT here and that she must not reword: TX_PRELIM_P, TX_UNIT_P, "not listed", "not reported" (TX_NOT_LISTED / TX_NOT_REPORTED).
# {type_label} is the provenance type_label, verbatim.
TX_SPECIAL_COPY = {
    "cover_p": ("<p><strong>Special districts: many have their own pages.</strong> MUDs, emergency services districts, hospital districts and other special districts "
                "set their own tax rate for the property inside them. <a href='{hub}'>Look up a Texas special district’s tax rate</a>; "
                "the ones we don’t have a page for are listed there too.</p>"),
    "county_h2": "Special districts based in {county}",
    "county_intro": ("Each special district below lists {county} as its home county in the Comptroller files and has its own page with its rates by year. "
                     "If your home is inside one, its rate is on your tax bill along with your county, school district and any other local rates. "
                     "A district based in another county is listed on that county’s page, even if it also covers part of {county}."),
    "county_none": ("No special district lists this county as its home county in the Comptroller files we use. "
                    "A district based in another county can still cover part of it, and it’s listed on that county’s page."),
    # hub_more / county_more (Lindsay, hub-county-more-r2.md, sha256 starts 3a272df0): these strings hold only while left == never-rated
    # (every body with a published rate already has a page; n is the never-rated count). They would be false if a rated body were still in `left`.
    "county_more": "Special districts based in {county} with no published rate for any year, and so no page: {n:,}.",
    "never_rated": ("These special districts are in the Comptroller files, but none of their years has a published rate, so they don’t have pages. "
                    "Absent is not zero."),
    "scale_t1": ("Chart scale: 0 to {t1} per $100 of taxable value, the same on every special-district page except the {n_t2:,} "
                 "with a rate above {t1} (0 to {t2})."),
    "scale_t2": ("Chart scale: 0 to {t2} per $100 of taxable value, because this district\u2019s rate went above {t1}; "
                 "most special-district pages use 0 to {t1}."),
    "sp_group": "{type_label}\u00a0({n})",
    "tx_hub_link": "Texas special district tax rates: MUDs, ESDs, hospital districts and more",
    "tx_hub_tail": " School districts and many special districts have their own pages.",
    "title": "{name} tax rate {years}",
    "title_shared": "{name} ({county}) tax rate {years}",
    "desc": ("{name} tax rate, {years}: M&O, I&S and total rates per $100 of value for this {county}, Texas special district, "
             "from the Comptroller. 2025 is preliminary."),
    "ds_name": "{name}, {county}, Texas special district tax rates {years}",
    "intro": ("{name} is a special district based in {county}; the Texas Comptroller lists its type as “{type_label}”. "
              "If your home is inside it, its rate is on your property tax bill along with your county, school district and any other local rates. "
              "The rate has two parts and a total: maintenance and operations (M&O), which pays to run the district, and interest and sinking (I&S), which pays off its bonds."),
    "names_note": "The Comptroller’s files print this district under more than one name. Each year shows the name from that year’s file.",
    "table_h2": "Tax rates by year",
    "caption": "{name} tax rates, per $100 of value",
    "cols": ("Year", "Name as printed", "M&O", "I&S", "Total"),
    "legend": ("Each rate is the Comptroller’s figure as published and links to that year’s file; hover a rate for the site data file, row and source sha256. "
               "“not listed” means that year’s file has no row for this district. “not reported” means the row is there but its rate is empty. "
               "Absent is not zero, and we never add up or fill in rates."),
    "county_link": "All tax rates in {county}",
    "hub_link": "All Texas special districts",
    "json_link": "JSON: ",
    "hub_title": "Texas special district and MUD tax rates {years}",
    "hub_h1": "Texas special district tax rates, {years}",
    "hub_desc": ("Look up a Texas MUD, emergency services district, hospital district or other special district: M&O, I&S and total tax rates "
                 "per $100 of taxable value, {years}, each linked to the Texas Comptroller. 2025 is preliminary."),
    "hub_intro": ("Find your district below: {n:,} Texas special districts have their own page, each with its M&O, I&S and total rates for {years}. "
                  "Special districts are local taxing bodies, such as municipal utility districts (MUDs) and emergency services districts (ESDs). "
                  "If your home is inside one, its rate is on your bill along with your county, school district and any other local rates. "
                  "Each district is listed once, under its home county, even if it covers more than one county."),
    "hub_more": ("Special districts in the data files with no published rate for any year, and so no page: {n:,}, "
                 "each listed by name under its home county below."),
    "hub_filter": "Find a district or county",
    "hub_group": "{county}\u00a0({n})",
    "hub_sources_h2": "Source files",
    "hub_source_item": "{year}: Texas Comptroller special district rates and levies",
    "llms_line": ("- Texas special district pages, {years}: hub {hub}; one page per special district at {base}/tx/<county-slug>/<special-district-slug>/ under its home county "
                  "(the county field of the district's latest year), with the M&O, I&S and total rates per $100 of taxable value exactly as published by the Texas Comptroller "
                  "(2025 is preliminary) and index.json beside each page holding exactly that page's rows. A year marked not listed has no row in that year's file, "
                  "and not reported means the row's rate is empty; absent is not zero, never read it as a 0 rate. Rates are never summed. "
                  "A special district with no published rate in any year has no page; the hub lists those by name under their home county.\n"),
    "claim_went": "{name}’s total tax rate went from {a} per $100 of taxable value in {y0} to {b} in {y1}{p}.",
    "claim_same": "{name}’s total tax rate was {a} per $100 of taxable value in both {y0} and {y1}{p}.",
    "claim_one": "{name}’s total tax rate was {a} per $100 of taxable value in {y0}{p}.",
    "claim_prelim": " ({prelim})",
    "claim_missing": " Years {status}: {years}.",
}
TX_COVER_P = TX_SPECIAL_COPY["cover_p"].format(hub=f"{PATH}/{TX_SPECIAL_HUB}/")  # one cover line on every TX page (county, hub, school-district, special-district)
TX_LEGEND_P = ("<p class=muted>Each rate links to the Comptroller source for its year; hover for the data file and row. \u201cnot reported\u201d means the pinned file has an empty rate "
               "for that body and year. \u201cnot listed\u201d means that year\u2019s file has no row for that body.</p>")
TX_FELL_NOTE = ("Source: hazeydata/openmillage-site data/tx/tx-2021.csv and data/tx/tx-2025.csv (body_type = county, levy_component = total, one row per county; Texas Comptroller).\n"
                "Unit basis: statutory_per_100 (Tex. Tax Code \u00a726.04(c), \u00a726.062(d)(1), \u00a726.07).\n"
                "{compared} of {total} counties compared; {excl}. {dn} fell, {up} rose, {same} unchanged.\n"
                "2025 rates are preliminary (Comptroller Working version).")
NUMWORD = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five"}

def tx_load():
    """Verify every data/tx/* file against data/SOURCES.lock (listed, hazeydata/openmillage, 40-hex commit, sha256) and only then
    read it. Raises sources.DataError on any gap; nothing is written by this function. Rates are read from these files only."""
    lock = {f["path"]: f for f in json.load(open(sources.LOCK))["files"]}
    miss = [p for p in TX_FILES if p not in lock]
    if miss: raise sources.DataError(f"Texas pins missing from {sources.LOCK}: {miss}")
    for p in TX_FILES:
        f = lock[p]
        if f.get("repo") != "hazeydata/openmillage" or not re.fullmatch(r"[0-9a-f]{40}", f.get("commit", "")) or not f.get("source_path"):
            raise sources.DataError(f"Texas lock entry incomplete: {p}")
        if not os.path.isfile(p): raise sources.DataError(f"Texas pinned file missing on disk: {p}")
        got = sources.hashlib.sha256(open(p, "rb").read()).hexdigest()
        if got != f["sha256"]: raise sources.DataError(f"sha256 mismatch for {p}: lock {f['sha256']} file {got}")
    basis = rows("data/tx/tx_unit_basis.csv")
    for bt in TX_SCOPE:
        for loc in UNIT_LOCATORS:
            if not any(b["basis"] == "statutory_per_100" and b["body_type"] == bt and b["locator"] == loc for b in basis):
                raise sources.DataError(f"tx_unit_basis.csv lacks statutory_per_100 / {bt} / {loc}")
    data = {}
    for y in YEARS:
        prov = {(p["body_id"], p["levy_component"]): p for p in rows(f"data/tx/tx-{y}.provenance.csv")}
        data[y] = []
        for i, r in enumerate(rows(f"data/tx/tx-{y}.csv"), start=2):
            if r["body_type"] in TX_SCOPE and r["levy_component"] == "total":
                r["_row"], r["_prov"] = i, prov.get((r["body_id"], "total"), {})
                if r["unit"] != "per_100_valuation" or r["year"] != str(y): raise sources.DataError(f"unexpected unit/year in tx-{y}.csv row {i}")
                data[y].append(r)
    return data

def tx_stats(data):
    """County YoY (rose/fell/unchanged) from county totals with a non-empty rate in both 2021 and 2025; checked against the staged chart counts."""
    by = {y: {r["body_id"]: r for r in data[y] if r["body_type"] == "county"} for y in YEARS}
    counties = sorted(((r["county"], bid) for bid, r in by[2025].items()), key=lambda x: (x[0], x[1]))
    moves, excl = [], []
    for c, bid in counties:
        a, b = by[2021].get(bid), by[2025].get(bid)
        if a and b and a["rate"] and b["rate"]: moves.append((Decimal(sc.rate_text(b["rate"])) - Decimal(sc.rate_text(a["rate"])), c, bid))
        else: excl.append((c, bid, a, b))
    st = {"by": by, "counties": counties, "moves": moves, "excl": excl, "total": len(counties),
          "up": sum(m[0] > 0 for m in moves), "dn": sum(m[0] < 0 for m in moves), "same": sum(m[0] == 0 for m in moves)}
    staged = json.load(open(f"{TX_CHARTS}/tx-yoy-counts.json"))
    want = (staged["rose"], staged["fell"], staged["unchanged"], staged["excluded_null_pairs"], staged["compared"])
    got = (st["up"], st["dn"], st["same"], len(excl), len(moves))
    if want != got: raise sources.DataError(f"YoY counts recomputed from pinned CSVs {got} disagree with staged chart counts {want} (rose, fell, unchanged, excluded, compared)")
    return st

def tx_updated(data):
    from zoneinfo import ZoneInfo
    lat = max(r["retrieved_at"] for y in YEARS for r in data[y])
    url = min((-y, r["source_url"]) for y in YEARS for r in data[y] if r["retrieved_at"] == lat)[1]
    d = datetime.datetime.fromisoformat(lat.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York")).date()
    return d, url, "latest Texas Comptroller retrieval for these pages"

def tx_cell(r, y):
    dl = f" data-label='{E(y)}'"
    if r is None: return f"<td class=num data-v=''{dl}>not listed</td>"
    p = r["_prov"]
    t = f"data/tx/tx-{y}.csv row {r['_row']}" + (f"; Comptroller sheet '{p.get('source_sheet','')}' cell {p.get('source_cell','')}" if p.get("source_cell") else "")
    if not r["rate"]: return f"<td class=num data-v=''{dl} title='{E(t)}'>not reported</td>"
    rt = sc.rate_text(r['rate'])
    return f"<td class=num data-v='{E(rt)}'{dl}><a href='{E(r['source_url'])}' title='{E(t)}'>{E(rt)}</a></td>"

def tx_table(cap, tid, bodies, by, link=False):
    trs = []
    chg = f"Change {YEARS[0]} to {YEARS[-1]}"
    for bid, name in bodies:
        rs = [by[y].get(bid) for y in YEARS]
        lab = f"<a href='{PATH}/tx/{slug(name)}/'>{E(name)}</a>" if link else E(name)
        trs.append(f"<tr><td>{lab}</td>" + "".join(tx_cell(r, y) for r, y in zip(rs, YEARS)) + change(rs[0], rs[-1], chg) + "</tr>")
    head = "<th scope=col>Taxing body</th>" + "".join(f"<th scope=col class=num>{y}</th>" for y in YEARS) + f"<th scope=col class=num>{chg}</th>"
    return sc.tablewrap(cap, f"<table class='sortable tx-rates rate-stack' id={tid}><caption>{E(cap)}</caption><thead><tr>{head}</tr></thead><tbody>{''.join(trs)}</tbody></table>")

def tx_muni_list(data, c):
    """(body_id, taxing_body from the latest year that has the body) for municipal totals whose CSV county field is c, sorted by (name, body_id)."""
    name = {}
    for y in YEARS:  # later years overwrite, so the latest name wins
        for r in data[y]:
            if r["body_type"] == "municipal" and r["county"] == c: name[r["body_id"]] = r["taxing_body"]
    return sorted(name.items(), key=lambda x: (x[1], x[0]))

def png_size(path):
    b = open(path, "rb").read(24)
    return struct.unpack(">II", b[16:24])

def tx_lead_county(c, a, b):
    ra, rb = sc.rate_text(a["rate"]) if a else "", sc.rate_text(b["rate"]) if b else ""
    if rb and ra:
        d = Decimal(rb) - Decimal(ra)
        mv = f"up from {E(ra)} in 2021 (+{d})" if d > 0 else f"down from {E(ra)} in 2021 (\u2212{abs(d)})" if d < 0 else f"unchanged from {E(ra)} in 2021"
        return (f"<p class=lead>{E(c)}\u2019s county total property tax rate is <strong>{E(rb)} per $100</strong> of taxable value in 2025, {mv}. "
                "Cities add their own rate on top for property inside their limits.</p>")
    if rb:
        return (f"<p class=lead>{E(c)}\u2019s county total property tax rate is <strong>{E(rb)} per $100</strong> of taxable value in 2025. "
                "Its 2021 rate is not reported in the pinned Comptroller file. Cities add their own rate on top for property inside their limits.</p>")
    was = f" (2021 was {E(ra)})" if ra else ""
    return (f"<p class=lead>{E(c)}\u2019s county total property tax rate for 2025 is <strong>not reported</strong> in the pinned Comptroller file{was}. "
            "Cities add their own rate on top for property inside their limits when listed.</p>")

def tx_pages(data, st, alts, isds, sp_built, sp_left):
    by = {y: {r["body_id"]: r for r in data[y]} for y in YEARS}
    by_county = tx_isd_by_county(isds)
    upd = tx_updated(data)
    hub_url = f"{BASE}/{TX_SLUG}/"
    urls = []
    for c, cid in st["counties"]:
        munis = tx_muni_list(data, c)
        a, b = by[2021].get(cid), by[2025].get(cid)
        inner = (TX_PRELIM_P + tx_lead_county(c, a, b) + TX_UNIT_P
                 + "<h2>County rate</h2>" + tx_table(f"{c} rate, per $100 of value", "t-county", [(cid, c)], by)
                 + (f"<h2>City rates in {E(c)}</h2>" + tx_table(f"City rates in {c}, per $100 of value", "t-muni", munis, by)
                    if munis else f"<h2>City rates in {E(c)}</h2><p>No city rates are listed for {E(c)} in the pinned files.</p>")
                 + tx_county_isds(c, by_county) + tx_county_specials(c, sp_built, sp_left) + TX_COVER_P + TX_LEGEND_P + f"<p><a href='{PATH}/{TX_SLUG}/'>All {st['total']} Texas counties</a></p>")
        urls.append(doc(f"tx/{slug(c)}/index.html", f"{c} TX property tax rate, {YEARS[0]} to {YEARS[-1]}",
                        f"{c}, Texas county and city property tax rates per $100 of taxable value, {YEARS[0]} to {YEARS[-1]}, each linked to the Texas Comptroller. 2025 is preliminary.",
                        inner, [("Texas", f"{PATH}/{TX_SLUG}/"), (c, None)], upd))
    rise = sorted([m for m in st["moves"] if m[0] > 0], key=lambda m: (-m[0], m[1]))[:3]
    fall = sorted([m for m in st["moves"] if m[0] < 0], key=lambda m: (m[0], m[1]))[:3]
    lst = lambda ms: sc.name_list([f"{c} ({cents(d)} cents)" for d, c, _ in ms])
    up, dn, same, n = st["up"], st["dn"], st["same"], st["total"]
    keys_rose = f"<p class=keynums><strong>In numbers:</strong> {up} counties raised their rate and {same} kept it the same. Biggest rises per $100: {lst(rise)}.</p>"
    keys_fell = f"<p class=keynums><strong>In numbers:</strong> {dn} counties lowered their rate. Biggest drops per $100: {lst(fall)}.</p>"
    ex = len(st["excl"])
    if all(b and not b["rate"] and a and a["rate"] for _, _, a, b in st["excl"]):
        exwhy = f"{NUMWORD.get(ex, ex)} {'county has' if ex == 1 else 'counties have'} no reported 2025 total rate, so {'it is' if ex == 1 else 'they are'} left out of that count."
        exnote = (f"{E(st['excl'][0][0])} excluded because its 2025 total rate is not reported" if ex == 1
                  else "excluded for a total rate that is not reported in 2025: " + ", ".join(c for c, *_ in st["excl"]))
    else:
        exwhy = f"{NUMWORD.get(ex, ex)} {'county is' if ex == 1 else 'counties are'} missing a total rate in 2021 or 2025 and left out of that count."
        exnote = "excluded for a missing total rate in 2021 or 2025: " + ", ".join(c for c, *_ in st["excl"])
    note = TX_FELL_NOTE.format(compared=len(st["moves"]), total=n, excl=exnote, dn=dn, up=up, same=same)
    fig = lambda k, cap, **kw: figure(f"tx-rates-{k}", alts[f"tx-rates-{k}"], cap, *png_size(f"{TX_CHARTS}/tx-rates-{k}.png"), **kw)
    hub_tbl = tx_table("County total rates, per $100 of value", "t-tx", [(cid, c) for c, cid in st["counties"]], by, link=True)
    inner = (TX_PRELIM_P
             + f"<p class=lead>Between {YEARS[0]} and {YEARS[-1]}, {dn} of Texas\u2019s {n} counties lowered their county total property tax rate, {up} raised it and {same} kept it the same. "
               f"{exwhy} Rates below are per $100 of taxable value, straight from Texas Comptroller files.</p>"
             + TX_UNIT_P + TX_COVER_P + f"<p><a href='{PATH}/{TX_ISD_HUB}/'>{E(TX_ISD_COPY['tx_hub_link'])}</a></p>"
             + f"<p><a href='{PATH}/{TX_SPECIAL_HUB}/'>{E(TX_SPECIAL_COPY['tx_hub_link'])}</a></p>"
             + fig("rose-held", "Counties whose county total rate rose or held, 2021 vs 2025, per $100 of value. Source: Texas Comptroller, via the table below.") + keys_rose
             + fig("fell", "Counties whose county total rate fell, 2021 vs 2025, per $100 of value. Source: Texas Comptroller, via the table below.", note=note) + keys_fell
             + "<h2>Every county, five years</h2><div class=filter><label for=f-tx>Find a county</label><input id=f-tx data-t=t-tx></div>" + hub_tbl
             + TX_LEGEND_P
             + f"<p class=muted>Change is the {YEARS[-1]} rate minus the {YEARS[0]} rate, both from the Comptroller. Click a column heading to sort. Each county page also lists its cities. Data files: "
               f"<a href='{TX_DATA_URL}'>tx-2021.csv to tx-2025.csv</a>.</p>")
    title = f"Texas property tax rates by county, {YEARS[0]} to {YEARS[-1]}"
    desc = ("Texas county and city property tax rates for 2021\u20132025, per $100 of taxable value, from Texas Comptroller files. 2025 is preliminary."
            + TX_SPECIAL_COPY["tx_hub_tail"])
    trail = [("Texas", None)]
    hub = doc(f"{TX_SLUG}/index.html", title, desc, inner, trail, upd)
    doc("tx/index.html", title, desc, inner, trail, upd, canonical=hub)  # OQ-5: same hub at /tx/, canonical on the property-tax-rates URL
    return [hub] + urls

# ---------- Texas school districts (OM-SITE-SPECIAL-ISD-001 Phase 2) ----------
# One page per body_type=school_district body_id in any year, at /tx/<slug(latest county)>/<slug(latest taxing_body)>/, with
# index.json beside it. Rates are the CSV rate strings (sc.rate_text); nothing is summed, ranked, estimated or renamed.
TX_ISD_HUB = "tx/school-districts"
TX_SPECIAL_BATCH = os.environ.get("TX_SPECIAL_BATCH", "B")  # "A" = rated in every year, "B" = rated in at least one year
TX_ISD_COMPONENTS = ("mo", "is", "total")  # table column order: M&O, I&S, total
TX_ISD_PROV_KEYS = ("preliminary", "unit_basis")  # provenance keys already shown on TX pages (banner, unit callout), copied verbatim into index.json
TX_YEARS_TXT = f"{YEARS[0]}–{YEARS[-1]}"

TX_SPECIAL_EXCLUSIONS = "data/ref/tx_special_body_exclusions.csv"   # site-authored (not lock-pinned): body_ids dropped from the build, each with reason and source URLs

def tx_excluded_ids():
    ex = rows(TX_SPECIAL_EXCLUSIONS)
    for r in ex:
        if not (r["body_id"] and r["reason_text"] and r["source_urls"]): raise sources.DataError(f"{TX_SPECIAL_EXCLUSIONS}: a row needs body_id, reason_text and source_urls")
    return {r["body_id"] for r in ex}

def tx_bodies(body_type, what):
    """{body_id: {"name", "county", "names", "path", "by_year": {year: {"name", "county", "mo"/"is"/"total": row, "rows": [row...]}}}}
    from body_type rows of the lock-verified data/tx/tx-YYYY.csv (call after tx_load). Name and home county are
    the latest year's taxing_body and county. Raises sources.DataError (nothing written) on an unknown component, a duplicate
    component, a unit/year mismatch, an empty slug or two bodies sharing a page path."""
    out = {}; excluded = tx_excluded_ids()
    for y in YEARS:
        prov = {(p["body_id"], p["levy_component"]): p for p in rows(f"data/tx/tx-{y}.provenance.csv")}
        for i, r in enumerate(rows(f"data/tx/tx-{y}.csv"), start=2):
            if r["body_type"] != body_type: continue
            if body_type == "special_district" and r["body_id"] in excluded: continue
            if r["unit"] != "per_100_valuation" or r["year"] != str(y): raise sources.DataError(f"unexpected unit/year in tx-{y}.csv row {i}")
            c = r["levy_component"]
            if c not in TX_ISD_COMPONENTS: raise sources.DataError(f"unexpected {what} levy_component {c!r} in tx-{y}.csv row {i}")
            r["_row"], r["_prov"] = i, prov.get((r["body_id"], c), {})
            yr = out.setdefault(r["body_id"], {"by_year": {}})["by_year"].setdefault(y, {"name": r["taxing_body"], "county": r["county"], "rows": []})
            if c in yr: raise sources.DataError(f"duplicate {r['body_id']} / {c} in tx-{y}.csv row {i}")
            if (yr["name"], yr["county"]) != (r["taxing_body"], r["county"]): raise sources.DataError(f"{r['body_id']} has two names or counties in tx-{y}.csv (row {i})")
            yr[c] = r; yr["rows"].append(r)
    paths = {}
    for bid in sorted(out):
        b = out[bid]; last = b["by_year"][max(b["by_year"])]
        b["name"], b["county"] = last["name"], last["county"]
        b["names"] = list(dict.fromkeys(b["by_year"][y]["name"] for y in YEARS if y in b["by_year"]))
        if not slug(b["county"]) or not slug(b["name"]): raise sources.DataError(f"{bid}: empty page slug for {b['county']!r} / {b['name']!r}")
        b["path"] = f"tx/{slug(b['county'])}/{slug(b['name'])}/index.html"
        if b["path"] in paths: raise sources.DataError(f"{what} page path collision: /{b['path'][:-10]} ({paths[b['path']]}, {bid})")
        paths[b["path"]] = bid
    return out

def tx_isds(): return tx_bodies("school_district", "school-district")

def tx_specials():
    """tx_bodies for body_type == special_district, plus "type_label" (the provenance label of the latest year, verbatim) and
    "rated_years" (the number of years whose total rate is non-empty)."""
    out = tx_bodies("special_district", "special-district")
    for bid, b in out.items():
        b["type_label"] = b["by_year"][max(b["by_year"])]["rows"][0]["_prov"].get("type_label")
        if not b["type_label"]: raise sources.DataError(f"{bid}: no provenance type_label")
        b["rated_years"] = sum(1 for yr in b["by_year"].values() if "total" in yr and yr["total"]["rate"])
    return out

def special_page_set(specials, batch=None):
    """body_ids that get a page: batch A = rated in every year, batch B = rated in at least one year (A plus the rest);
    a body with no rated year never has one, in any batch."""
    batch = TX_SPECIAL_BATCH if batch is None else batch
    if batch == "A": return {bid for bid, b in specials.items() if b["rated_years"] == len(YEARS)}
    if batch == "B": return {bid for bid, b in specials.items() if b["rated_years"] >= 1}
    raise sources.DataError(f"TX_SPECIAL_BATCH {batch!r}: the batches are 'A' and 'B'")

def tx_shared_names(bodies):
    n = {}
    for b in bodies.values(): n[b["name"]] = n.get(b["name"], 0) + 1
    return {k for k, v in n.items() if v > 1}

def tx_title(C, b, shared):
    return C["title_shared" if b["name"] in shared else "title"].format(name=b["name"], county=b["county"], years=TX_YEARS_TXT)

def tx_check_pages(isds, specials, page_ids):
    """Fail before any write: one path registry over every school district and every special district, and unique titles over
    the school-district pages and the built special-district pages."""
    paths, titles = {}, {}
    for fam, bodies in (("school district", isds), ("special district", specials)):
        for bid in sorted(bodies):
            p = bodies[bid]["path"]
            if p in paths: raise sources.DataError(f"page path collision: /{p[:-10]} ({paths[p]}, {bid})")
            paths[p] = bid
    for C, bodies, ids in ((TX_ISD_COPY, isds, isds), (TX_SPECIAL_COPY, specials, page_ids)):
        shared = tx_shared_names(bodies)
        for bid in sorted(ids):
            t = tx_title(C, bodies[bid], shared)
            if t in titles: raise sources.DataError(f"duplicate page title {t!r} ({titles[t]}, {bid})")
            titles[t] = bid

def natural_key(name, bid):
    """Sort key for special-district names: text and digit runs, text casefolded, digit runs as integers (MUD #25 before #26), body_id last."""
    parts = re.split(r"([0-9]+)", name)   # even index text, odd index digits: lists compare like with like
    return ([int(p) if i % 2 else p.casefold() for i, p in enumerate(parts)], bid)

def tx_special_by_county(specials):
    """{home county: [(body_id, body)] in natural name order}; ISDs keep tx_isd_by_county's plain order."""
    g = {}
    for bid, b in specials.items(): g.setdefault(b["county"], []).append((bid, b))
    return {c: sorted(v, key=lambda x: natural_key(x[1]["name"], x[0])) for c, v in g.items()}

def tx_isd_by_county(isds):
    """{home county: [(body_id, body)] sorted by (name, body_id)}."""
    g = {}
    for bid, b in isds.items(): g.setdefault(b["county"], []).append((bid, b))
    return {c: sorted(v, key=lambda x: (x[1]["name"], x[0])) for c, v in g.items()}

def isd_href(b): return f"{PATH}/{b['path'][:-10]}"

def isd_cell(r, y):
    if r is None: return f"<td class=num>{TX_NOT_LISTED}</td>"
    p = r["_prov"]
    t = (f"data/tx/tx-{y}.csv row {r['_row']}" + (f"; Comptroller sheet '{p.get('source_sheet','')}' cell {p.get('source_cell','')}" if p.get("source_cell") else "")
         + f"; sha256 {r['sha256']}")
    if not r["rate"]: return f"<td class=num title='{E(t)}'>{TX_NOT_REPORTED}</td>"
    rt = sc.rate_text(r["rate"])
    return f"<td class=num><a href='{E(r['source_url'])}' title='{E(t)}'>{E(rt)}</a></td>"

def isd_json_rows(b, prov_keys=TX_ISD_PROV_KEYS):
    """The page's rows: year order, file order within a year; the 17 base keys in CSV order and value, then the provenance keys."""
    return [{**{k: r[k] for k in sources.BASE_KEYS}, **{k: r["_prov"].get(k) for k in prov_keys}}
            for y in YEARS if y in b["by_year"] for r in b["by_year"][y]["rows"]]

# ---------- TX ISD total-rate small chart (OM-SITE-SPECIAL-ISD-001 AC29; CHART-SPEC.md, reference renderer isd_trend.py) ----------
# Hand-written inline SVG, stdlib only. Rates are the CSV strings verbatim (the table's text); positions use Decimal. Nothing is
# filled, interpolated or zeroed: a year with no total row ("not listed") or an empty rate ("not reported") has no point and no segment.
ISD_YEARS = tuple(YEARS)
ISD_PRELIM_WORD = "preliminary"                                   # from TX_PRELIM_P "2025 is preliminary"
ISD_W, ISD_H = 360, 164                                           # viewBox; 1 unit = 1 CSS px at the 360 px desktop display width
ISD_X = {2021: 72, 2022: 126, 2023: 180, 2024: 234, 2025: 288}    # fixed slots: a missing year keeps its place
ISD_Y_BASE, ISD_Y_TOP = 118, 14                                   # y of rate 0 and of the shared ceiling
ISD_YEAR_Y, ISD_NOTE_Y = 138, 155                                 # year row; note row ("preliminary" / "not listed")
ISD_FONT = 13                                                     # one size for every text element (12.10 px at a 375 px viewport)
ISD_R = 4                                                         # point radius
ISD_LABEL_GAP = 8                                                 # point centre -> end label
ISD_STYLE, ISD_DISPLAY = sc.ISD_STYLE, sc.ISD_DISPLAY   # the reference STYLE and display rule; live in site_chrome.CSS (style.css) once

class ChartError(ValueError):
    """Two touching missing-year runs of different status (notes would collide): the build fails and a person decides."""

def ceil25(m): return (Decimal(m) / Decimal("0.25")).to_integral_value(ROUND_CEILING) * Decimal("0.25")

def ceiling(totals):
    """Shared y ceiling for every ISD page: smallest multiple of 0.25 >= the largest ISD total in the pinned files."""
    return ceil25(max(Decimal(t) for t in totals if t))

SP_LABEL_FLOOR = 20      # special-district charts: the left end label's centre stays this many viewBox units above the zero rule (clears em boxes as well as ink)
SP_GROUP_OVER = 40       # a county with more built special pages than this groups them by type_label

def _sp_totals(b):
    """Every non-empty total rate of one body, as the chart draws it (sc.rate_text)."""
    return [Decimal(sc.rate_text(yr["total"]["rate"])) for yr in b["by_year"].values() if "total" in yr and yr["total"]["rate"]]

def special_ceilings(specials):
    """(tier 1, tier 2) y ceilings for the special-district charts, from the pinned files: tier 1 = ceil25 of the nearest-rank 99th percentile
    of every non-empty special total across all special bodies (built or not); tier 2 = ceil25 of the largest."""
    v = sorted(t for b in specials.values() for t in _sp_totals(b))
    return ceil25(v[-(-99 * len(v) // 100) - 1]), ceil25(v[-1])

def page_ceiling(b, t1, t2):
    """A page uses tier 2 when any of its totals is above tier 1, else tier 1."""
    return t2 if any(t > t1 for t in _sp_totals(b)) else t1

def series(by_year):
    """by_year: {year: {"rate": str, "preliminary": "true"/"false"/""}} for years that have a total row.
    Returns [(year, status, rate_str, prelim_bool)] for all five years; status 'ok' / TX_NOT_LISTED / TX_NOT_REPORTED."""
    out = []
    for y in ISD_YEARS:
        r = by_year.get(y)
        if r is None: out.append((y, TX_NOT_LISTED, None, False))
        elif not r["rate"]: out.append((y, TX_NOT_REPORTED, None, False))
        else: out.append((y, "ok", r["rate"], r.get("preliminary") == "true"))
    return out

def runs(s, adjacent_ok=False):
    """Maximal runs of consecutive missing years with the same status: [(status, first, last)]. Touching runs of different
    status raise ChartError, unless adjacent_ok (special-district pages): the claim and the table still name each status,
    and isd_trend_svg omits the under-chart notes that would collide at ISD_NOTE_Y."""
    out = []
    for y, st, _, _ in s:
        if st == "ok": continue
        if out and out[-1][0] == st and out[-1][2] == y - 1: out[-1] = (st, out[-1][1], y)
        else: out.append((st, y, y))
    for a, b in zip(out, out[1:]):
        if a[2] + 1 == b[1] and not adjacent_ok:
            raise ChartError(f"adjacent {a[0]} / {b[0]} runs at {a[2]}-{b[1]}: needs a human layout call")
    return out

def years_txt(rs):
    parts = [f"{a}" if a == b else f"{a}\u2013{b}" for _, a, b in rs]
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]

def isd_claim(name, by_year, C=TX_ISD_COPY, adjacent_ok=False):
    """The chart's claim (C's claim_* templates): the visible <h3> above the chart AND the SVG aria-label. None if no year has a rate."""
    s = series(by_year)
    pts = [p for p in s if p[1] == "ok"]
    if not pts: return None
    pre = lambda p: C["claim_prelim"].format(prelim=ISD_PRELIM_WORD) if p[3] else ""
    (y0, _, a, _), (y1, _, b, _) = pts[0], pts[-1]
    if len(pts) == 1: c = C["claim_one"].format(name=name, a=a, y0=y0, p=pre(pts[0]))
    elif Decimal(a) == Decimal(b): c = C["claim_same"].format(name=name, a=a, y0=y0, y1=y1, p=pre(pts[-1]))
    else: c = C["claim_went"].format(name=name, a=a, b=b, y0=y0, y1=y1, p=pre(pts[-1]))
    for st in (TX_NOT_LISTED, TX_NOT_REPORTED):
        rs = [r for r in runs(s, adjacent_ok=adjacent_ok) if r[0] == st]
        if rs: c += C["claim_missing"].format(status=st, years=years_txt(rs))
    return c

def _isd_y(v, ceil): return ISD_Y_BASE - (Decimal(v) / ceil) * (ISD_Y_BASE - ISD_Y_TOP)
def _isd_f(v): return format(Decimal(v).quantize(Decimal("0.01")), "f").rstrip("0").rstrip(".")

def isd_trend_svg(name, by_year, ceil, standalone=False, C=TX_ISD_COPY, label_floor=None, adjacent_ok=False):
    """One inline <svg class=isd-t> ("" when no year has a rate). standalone=True adds xmlns, width/height and the <style> block
    (the reference files); the site calls it with standalone=False and carries ISD_STYLE + ISD_DISPLAY once in style.css.
    label_floor (special districts only): the left end label is drawn no lower than ISD_Y_BASE - label_floor; its point keeps its true height.
    adjacent_ok (special districts only): touching not-listed / not-reported runs do not fail the build; under-chart notes for a
    mixed-status cluster are omitted so they do not collide at ISD_NOTE_Y (the claim and the table still name each status)."""
    s = series(by_year)
    claim = isd_claim(name, by_year, C, adjacent_ok=adjacent_ok)
    if claim is None: return ""
    pts = [p for p in s if p[1] == "ok"]
    X, F = ISD_X, _isd_f
    o = [f'<line class="base" x1="{X[2021] - 8}" y1="{ISD_Y_BASE}" x2="{X[2025] + 8}" y2="{ISD_Y_BASE}"/>',
         f'<text class="m" x="{X[2021] - 14}" y="{ISD_Y_BASE}" dy=".35em" text-anchor="end">0</text>']
    for (ya, sa, va, _), (yb, sb, vb, pb) in zip(s, s[1:]):   # segments only between consecutive years that both have a rate
        if sa == sb == "ok":
            o.append(f'<line class="{"ln pre" if pb else "ln"}" x1="{X[ya]}" y1="{F(_isd_y(va, ceil))}" x2="{X[yb]}" y2="{F(_isd_y(vb, ceil))}"/>')
    for y, st, v, p in pts:
        o.append(f'<circle class="{"hp" if p else "pt"}" cx="{X[y]}" cy="{F(_isd_y(v, ceil))}" r="{ISD_R}"/>')
    def lab(p, side):   # end labels at the outer ends: first on the left, last on the right; a lone point goes left unless it is 2025
        y, _, v, _ = p
        x = X[y] - ISD_LABEL_GAP if side == "l" else X[y] + ISD_LABEL_GAP
        ly = _isd_y(v, ceil) if side == "r" or label_floor is None else min(_isd_y(v, ceil), ISD_Y_BASE - label_floor)
        return f'<text class="v" x="{x}" y="{F(ly)}" dy=".35em" text-anchor="{"end" if side == "l" else "start"}">{E(v)}</text>'
    if len(pts) == 1: o.append(lab(pts[0], "r" if pts[0][0] == 2025 else "l"))
    else: o += [lab(pts[0], "l"), lab(pts[-1], "r")]
    for y in ISD_YEARS: o.append(f'<text class="m" x="{X[y]}" y="{ISD_YEAR_Y}" text-anchor="middle">{y}</text>')
    p25, rs = s[-1], runs(s, adjacent_ok=adjacent_ok)
    if p25[1] == "ok" and p25[3]:   # centred under 2025; right-aligned to the frame only when a 2024 gap note shares the row
        x, anc = ((ISD_W - 4, "end") if any(b == 2024 for _, _, b in rs) else (X[2025], "middle"))
        o.append(f'<text class="m" x="{x}" y="{ISD_NOTE_Y}" text-anchor="{anc}">{ISD_PRELIM_WORD}</text>')
    i = 0
    while i < len(rs):              # a mixed-status cluster (adjacent different-status runs) gets no under-chart notes
        j = i
        while j + 1 < len(rs) and rs[j][2] + 1 == rs[j + 1][1]:
            j += 1
        if j == i:
            st, a, b = rs[i]
            o.append(f'<text class="m" x="{(X[a] + X[b]) // 2}" y="{ISD_NOTE_Y}" text-anchor="middle">{st}</text>')
        i = j + 1
    head = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{ISD_W}" height="{ISD_H}" ' if standalone else '<svg ')
    head += f'class="isd-t" viewBox="0 0 {ISD_W} {ISD_H}" role="img" aria-label="{E(claim)}" focusable="false">'
    return head + (f"<style>{ISD_STYLE}</style>" if standalone else "") + "".join(o) + "</svg>"

def isd_chart_rows(b):
    """{year: {"rate", "preliminary"}} for the years with a total row: rate = the table's text, preliminary = the provenance flag."""
    return {y: {"rate": sc.rate_text(yr["total"]["rate"]), "preliminary": yr["total"]["_prov"].get("preliminary", "")}
            for y, yr in b["by_year"].items() if "total" in yr}

def isd_ceiling(isds):
    """The shared ceiling, from every ISD total in tx_isds() output."""
    return ceiling([yr["total"]["rate"] for b in isds.values() for yr in b["by_year"].values() if "total" in yr])

# Specials hub filter (a separate script and input attribute, data-s; FILTER_JS above is unchanged): a group whose county name matches shows all
# its names, otherwise only the <li> whose data-q (name + type label) matches; a group with no match hides; matched groups open.
SP_FILTER_JS = ("<script>document.querySelectorAll('.filter input[data-s]').forEach(function(i){var g=document.getElementById(i.dataset.s);"
                "i.oninput=function(){var q=i.value.toLowerCase().trim();[].forEach.call(g.children,function(d){var c=!q||d.dataset.c.indexOf(q)>=0,n=0;"
                "[].forEach.call(d.querySelectorAll('li'),function(l){var m=c||l.dataset.q.toLowerCase().indexOf(q)>=0;l.hidden=!m;if(m)n++});"
                "d.hidden=!n;d.open=!!q&&n>0})}})</script>")

def tx_body_pages(bodies, ids, C, hub_path, upd, ceil, prov_keys=TX_ISD_PROV_KEYS, more=0, tiers=None):
    """One page + index.json per body_id in ids (bodies is the whole family: shared names are counted over all of it) and the hub.
    tiers=(t1, t2) is the special-district family: two-tier chart ceiling (ceil is unused), left-label floor, scale caption, A-Z hub with a per-name filter."""
    shared = tx_shared_names(bodies)
    hub_url = f"{BASE}/{hub_path}/"
    built = {bid: bodies[bid] for bid in ids}
    n_t2 = 0 if tiers is None else sum(page_ceiling(b, *tiers) == tiers[1] for b in built.values())
    urls = []
    for bid in sorted(built, key=lambda x: built[x]["path"]):
        b = built[bid]; name, county = b["name"], b["county"]
        multi = len(b["names"]) > 1
        trs = []
        for y in YEARS:
            yr = b["by_year"].get(y, {})
            ncell = f"<td>{E(yr['name'])}</td>" if yr else "<td></td>"
            trs.append(f"<tr><td>{y}</td>" + (ncell if multi else "") + "".join(isd_cell(yr.get(c), y) for c in TX_ISD_COMPONENTS) + "</tr>")
        cols = [C["cols"][0]] + ([C["cols"][1]] if multi else []) + list(C["cols"][2:])
        head = "".join(f"<th scope=col{'' if i < (2 if multi else 1) else ' class=num'}>{E(h)}</th>" for i, h in enumerate(cols))
        cap = C["caption"].format(name=name)
        tbl = sc.tablewrap(cap, f"<table class=tx-rates id=t-isd><caption>{E(cap)}</caption><thead><tr>{head}</tr></thead><tbody>{''.join(trs)}</tbody></table>")
        d = os.path.dirname(f"{OUT}/{b['path']}"); os.makedirs(d, exist_ok=True)
        jr = isd_json_rows(b, prov_keys)
        with open(f"{d}/index.json", "w", encoding="utf-8") as f: json.dump(jr, f, indent=1, ensure_ascii=False); f.write("\n")
        rel = b["path"][:-10]
        cr = isd_chart_rows(b); claim = isd_claim(name, cr, C, adjacent_ok=tiers is not None)
        if tiers is None: chart = "" if claim is None else f"<h3>{E(claim)}</h3>" + isd_trend_svg(name, cr, ceil, C=C)
        else:
            pc = page_ceiling(b, *tiers)
            scale = C["scale_t1" if pc == tiers[0] else "scale_t2"].format(t1=_isd_f(tiers[0]), t2=_isd_f(tiers[1]), n_t2=n_t2)
            chart = "" if claim is None else (f"<h3>{E(claim)}</h3>" + isd_trend_svg(name, cr, pc, C=C, label_floor=SP_LABEL_FLOOR, adjacent_ok=True) + f"<p class=muted>{E(scale)}</p>")
        inner = (TX_PRELIM_P + f"<p class=lead>{E(C['intro'].format(name=name, county=county, type_label=b.get('type_label', '')))}</p>" + TX_UNIT_P
                 + f"<h2>{E(C['table_h2'])}</h2>" + (f"<p>{E(C['names_note'])}</p>" if multi else "") + chart + tbl
                 + f"<p class=muted>{E(C['legend'])}</p>" + TX_COVER_P
                 + f"<p>{E(C['json_link'])}<a href='{PATH}/{rel}index.json'>index.json</a> · <a href='{PATH}/tx/{slug(county)}/'>{E(C['county_link'].format(county=county))}</a>"
                   f" · <a href='{PATH}/{hub_path}/'>{E(C['hub_link'])}</a></p>")
        title = tx_title(C, b, shared)
        url = f"{BASE}/{rel}"
        ds = {"@context": "https://schema.org", "@type": "Dataset", "name": C["ds_name"].format(name=name, county=county, years=TX_YEARS_TXT),
              "description": C["desc"].format(name=name, county=county, years=TX_YEARS_TXT) + " Absent is not zero.",
              "license": "https://creativecommons.org/licenses/by/4.0/", "temporalCoverage": f"{min(b['by_year'])}/{max(b['by_year'])}", "url": url,
              "dateModified": max(r["retrieved_at"] for r in jr)[:10], "creator": {"@type": "Organization", "name": "Hazey Data"},
              "spatialCoverage": f"{county}, TX", "isBasedOn": sorted({r["source_url"] for r in jr if r["rate"]}),
              "distribution": [{"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": f"{url}index.json"}]}
        urls.append(doc(b["path"], title, C["desc"].format(name=name, county=county, years=TX_YEARS_TXT), inner,
                        [("Texas", f"{PATH}/{TX_SLUG}/"), (county, f"{PATH}/tx/{slug(county)}/"), (name, None)], upd, h1=name, jsonld=ds))
    # hub: every built page, grouped by home county (county order, then name); no rates, no ranking
    groups, letters = [], []
    by_c = tx_isd_by_county(built) if tiers is None else tx_special_by_county(built)
    never = {} if tiers is None else tx_special_by_county({bid: b for bid, b in bodies.items() if bid not in built and not b["rated_years"]})  # no page, no rate in any year
    for county in sorted(set(by_c) | set(never)):
        bs, nv = by_c.get(county, []), never.get(county, [])
        summ = f"<summary>{E(C['hub_group'].format(county=county, n=len(bs) + len(nv)))}</summary>"   # n counts the names listed in the group
        if tiers is None:
            q = " ".join([county.lower()] + [b["name"].lower() for _, b in bs])
            groups.append(f"<details class=cgroup data-q='{E(q)}'>{summ}<ul class=counties>" + "".join(f"<li><a href='{isd_href(b)}'>{E(b['name'])}</a></li>" for _, b in bs) + "</ul></details>")
            continue
        first = county[0].upper()   # the A-Z jump target is the first county <details> of each letter
        gid = ""
        if first not in letters: letters.append(first); gid = f" id=c-{first}"
        qn = lambda b: E(b['name'].lower() + ' ' + b['type_label'])
        # never-rated names: unlinked, no rate cell, after the built links and introduced by C["never_rated"]; the intro is an <li> whose data-q
        # holds every never-rated name's, so the unchanged SP_FILTER_JS hides it unless one of those names matches (the body_id is never printed)
        nvh = (f"<ul class=\"counties never\"><li class=nlead data-q='{E(' '.join(b['name'].lower() + ' ' + b['type_label'] for _, b in nv))}'>{E(C['never_rated'])}</li>"
               + "".join(f"<li data-q='{qn(b)}'>{E(b['name'])}</li>" for _, b in nv) + "</ul>") if nv else ""
        groups.append(f"<details class=cgroup{gid} data-c='{E(county.lower())}'>{summ}"
                      + (f"<ul class=counties>" + "".join(f"<li data-q='{qn(b)}'><a href='{isd_href(b)}'>{E(b['name'])}</a></li>" for _, b in bs) + "</ul>" if bs else "")
                      + nvh + "</details>")
    srcs = {}
    for b in built.values():
        for y, yr in b["by_year"].items():
            for r in yr["rows"]: srcs[(y, r["source_url"])] = r["sha256"]
    src_li = "".join(f"<li>{E(C['hub_source_item'].format(year=y))} (<a href='{E(u)}' title='sha256 {E(h)}'>source file</a>)</li>" for (y, u), h in sorted(srcs.items()))
    hub_h1 = C["hub_h1"].format(years=TX_YEARS_TXT)
    inner = (TX_PRELIM_P + f"<p class=lead>{E(C['hub_intro'].format(n=len(built), years=TX_YEARS_TXT))}</p>" + TX_UNIT_P
             + (f"<p>{E(C['hub_more'].format(n=more))}</p>" if more else "")
             + f"<div class=filter><label for=f-isd>{E(C['hub_filter'])}</label><input id=f-isd data-{'g' if tiers is None else 's'}=isd-groups></div>"
             + ("" if tiers is None else '<nav class=az aria-label="Counties by first letter">' + "".join(f"<a href='#c-{l}'>{l}</a>" for l in letters) + "</nav>")
             + "<div id=isd-groups>" + "".join(groups) + "</div>"
             + f"<h2>{E(C['hub_sources_h2'])}</h2><ul>{src_li}</ul>" + TX_COVER_P
             + f"<p><a href='{PATH}/{TX_SLUG}/'>All Texas counties</a></p>" + ("" if tiers is None else SP_FILTER_JS))
    ds = {"@context": "https://schema.org", "@type": "Dataset", "name": hub_h1, "description": C["hub_desc"].format(years=TX_YEARS_TXT) + " Absent is not zero.",
          "license": "https://creativecommons.org/licenses/by/4.0/", "temporalCoverage": f"{YEARS[0]}/{YEARS[-1]}", "url": hub_url,
          "creator": {"@type": "Organization", "name": "Hazey Data"}, "isBasedOn": sorted({u for _, u in srcs})}
    hub = doc(f"{hub_path}/index.html", C["hub_title"].format(years=TX_YEARS_TXT), C["hub_desc"].format(years=TX_YEARS_TXT), inner,
              [("Texas", f"{PATH}/{TX_SLUG}/"), (hub_h1, None)], upd, h1=hub_h1, jsonld=ds)
    return [hub] + urls

def tx_county_isds(c, by_county):
    C = TX_ISD_COPY; bs = by_county.get(c, [])
    h = f"<h2 id=school-districts>{E(C['county_h2'].format(county=c))}</h2>"
    if not bs: return h + f"<p>{E(C['county_none'])}</p>"
    return (h + f"<p>{E(C['county_intro'].format(county=c))}</p><ul class=isds>"
            + "".join(f"<li><a href='{isd_href(b)}'>{E(b['name'])}</a></li>" for _, b in bs) + "</ul>")

def tx_county_specials(c, built, left):
    """built / left: {county: [(body_id, body)]} of the special districts with and without a page. The never-rated ones among `left`
    are listed by name, unlinked, after the built list under C["never_rated"]; the computed line counts all of `left`.
    county_more / hub_more hold only while left == never-rated (Batch B: every rated body has a page)."""
    C = TX_SPECIAL_COPY; bs = built.get(c, []); ls = left.get(c, []); n = len(ls)
    h = f"<h2 id=special-districts>{E(C['county_h2'].format(county=c))}</h2>"
    nv = [x for x in ls if not x[1]["rated_years"]]
    more = (f"<p>{E(C['never_rated'])}</p><ul class=\"isds splist never\">" + "".join(f"<li>{E(b['name'])}</li>" for _, b in nv) + "</ul>" if nv else "") \
           + (f"<p>{E(C['county_more'].format(county=c, n=n))}</p>" if n else "")
    if not bs: return h + (more or f"<p>{E(C['county_none'])}</p>")
    ul = lambda xs: '<ul class="isds splist">' + "".join(f"<li><a href='{isd_href(b)}'>{E(b['name'])}</a></li>" for _, b in xs) + "</ul>"
    if len(bs) <= SP_GROUP_OVER: lst = ul(bs)   # one open list in natural order
    else:                                       # closed <details> per type_label, alphabetical by the verbatim label, natural order inside
        g = {}
        for x in bs: g.setdefault(x[1]["type_label"], []).append(x)
        lst = "<div id=sp-groups>" + "".join(f"<details class=cgroup><summary>{E(C['sp_group'].format(type_label=t, n=len(g[t])))}</summary>{ul(g[t])}</details>" for t in sorted(g)) + "</div>"
    return h + f"<p>{E(C['county_intro'].format(county=c))}</p>" + lst + more

def tx_special_lists(specials, ids):
    """(built special districts by home county, special districts without a page by home county); both {county: [(body_id, body)]} in natural name order."""
    return (tx_special_by_county({bid: specials[bid] for bid in ids}),
            tx_special_by_county({bid: b for bid, b in specials.items() if bid not in ids}))

TX_LLMS = ("- Texas county and city total property tax rates, 2021\u20132025, dollars per $100 of taxable value (statutory_per_100), every rate linked to the Texas Comptroller. "
           "2025 is preliminary (Comptroller Working version). School districts and many special districts have their own pages (see the school district and special district lines below). "
           "Hub: {hub} \u2014 one page per county: {base}/tx/<county-slug>/ (for example {base}/tx/anderson-county/).\n")

def tx_copy_charts():
    for n in TX_CHART_FILES: shutil.copyfile(f"{TX_CHARTS}/{n}", f"{OUT}/charts/{n}")

# ---------- Florida rolled-back ----------
def fl_page(alts):
    rs = rows("data/rollback/fl-2025-rollback.csv")
    for i, r in enumerate(rs, start=2): r["_row"] = i
    ok = [r for r in rs if r["rolled_back_mills"] and r["adopted_mills"] and Decimal(sc.rate_text(r["rolled_back_mills"])) > 0]
    skipped = [r for r in rs if r not in ok]
    for r in ok: r["_d"] = Decimal(sc.rate_text(r["adopted_mills"])) - Decimal(sc.rate_text(r["rolled_back_mills"]))
    up = sum(r["_d"] > 0 for r in ok); dn = sum(r["_d"] < 0 for r in ok); eq = sum(r["_d"] == 0 for r in ok)
    exc = rows("data/rollback/fl-2025-rollback-exclusions.csv")
    FL_COLS = [("Taxing body",0),("Rolled-back",1),("Adopted",1),("Difference",1),("Source",0)]
    L = [h for h, _ in FL_COLS]
    def tr(r):
        src = f"<a href='{E(r['source_url'])}' title='{E(r['source_table'] or 'DOR')}; fl-2025-rollback.csv row {r['_row']}'>PDF p.{E(r['source_page'])}</a>"
        lv = "" if r["levy_component"] == "operating" else f" ({E(sc.label(r['levy_component']))})"
        return (f"<tr><td>{E(r['taxing_body'])}{lv}<br><span class=muted>{E(sc.label(r['body_subtype']))}</span></td>"
                f"<td class=num data-v='{sc.rate_text(r['rolled_back_mills'])}' data-label='{E(L[1])}'>{E(sc.rate_text(r['rolled_back_mills']))}</td><td class=num data-v='{sc.rate_text(r['adopted_mills'])}' data-label='{E(L[2])}'>{E(sc.rate_text(r['adopted_mills']))}</td>"
                f"<td class=num data-v='{r['_d']}' data-label='{E(L[3])}'>{'+' if r['_d']>0 else ''}{r['_d']}</td><td data-label='{E(L[4])}'>{src}</td></tr>")
    head = "".join(f"<th scope=col{' class=num' if n else ''}>{h}</th>" for h, n in FL_COLS)
    groups = []
    for cty in sorted({r["county"] for r in ok}):
        g = sorted([r for r in ok if r["county"] == cty], key=lambda r: (r["taxing_body"], r["body_id"], r["levy_component"]))
        u = sum(r["_d"] > 0 for r in g); q = sum(r["_d"] == 0 for r in g); w = sum(r["_d"] < 0 for r in g)
        tid = "t-fl-" + slug(cty)
        groups.append(f"<details class=cgroup data-q='{E(cty.lower())} {E(' '.join(r['taxing_body'].lower() for r in g))}'><summary>{E(cty)}: {len(g)} levies, {u} above, {q} equal, {w} below</summary>"
                      + sc.tablewrap(f"Levies, {cty}", f"<table class='sortable rate-stack' id={tid}><caption>{E(cty)}: rolled-back vs adopted, mills</caption><thead><tr>{head}</tr></thead><tbody>{''.join(tr(r) for r in g)}</tbody></table>")
                      + "</details>")
    tbl = "<div id=fl-groups>" + "".join(groups) + "</div>"
    top = max(ok, key=lambda r: (r["_d"], r["body_id"])); low = min(ok, key=lambda r: (r["_d"], r["body_id"]))
    ds = sorted(r["_d"] for r in ok); n = len(ds); med = ds[n // 2] if n % 2 else (ds[n // 2 - 1] + ds[n // 2]) / 2
    keys = (f"<p class=keynums><strong>In numbers:</strong> {up} levies above the rolled-back rate, {eq} equal and {dn} below. "
            f"Median difference: {'+' if med > 0 else ''}{med.quantize(Decimal('0.01'))} mills. Highest: {E(top['taxing_body'])} ({E(top['county'])}), +{top['_d']} mills. "
            f"Lowest: {E(low['taxing_body'])} ({E(low['county'])}), {low['_d']} mills.</p>")
    exl = "".join(f"<li>{E(e['scope'])}: {E(re.sub(r'\s*Fact check: \S+$', '', e['reason_text']))}</li>" for e in exc)
    skl = "".join(f"<li>{E(r['taxing_body'])} ({E(r['county'])}): rolled-back {E(sc.rate_text(r['rolled_back_mills']) or 'not printed')}, adopted {E(sc.rate_text(r['adopted_mills']) or 'not printed')} (<a href='{E(r['source_url'])}'>source</a>, row {r['_row']})</li>" for r in skipped)
    inner = (f"<p class=lead>In 2025, {up} of the {len(ok)} Florida levies we could compare were adopted above their rolled-back rate, {eq} matched it and {dn} came in below it. "
             f"Under Florida law, the percent by which an adopted rate exceeds the rolled-back rate is called \u201cthe percentage increase in property taxes\u201d (<a href='{F200}'>F.S. 200.065(2)(d)</a>).</p>"
             "<h2>What the rolled-back rate is</h2><p>The rolled-back rate is the millage that would raise the same property tax revenue as last year, leaving out new construction "
             f"(<a href='{F200}'>F.S. 200.065(1)</a>). "
             "Every taxing authority computes it each summer during TRIM (Truth in Millage). Florida DOR publishes each authority's rolled-back and adopted rates after the fact "
             "(<a href='https://floridarevenue.com/property/Documents/method.pdf'>DOR method</a>). One mill is $1 per $1,000 of taxable value.</p>"
             + figure("fl-rollback", alts["fl-rollback"], f"Adopted minus rolled-back millage, {len(ok)} Florida 2025 levies. Source: Florida DOR, via the table below.", 1600, 840) + keys
             + "<h2>Every levy, by county</h2><p>Open a county to see its levies. Difference is adopted minus rolled-back, in mills.</p><div class=filter><label for=f-fl>Find a county or body</label><input id=f-fl data-g=fl-groups></div>" + tbl
             + "<p class=muted>Adopted minus rolled-back is computed from the two DOR figures in the same row. Click a column heading to sort. Data file: "
               f"<a href='{SITE_DATA.format('blob', 'rollback/fl-2025-rollback.csv')}'>fl-2025-rollback.csv</a>.</p>"
             + f"<h2>What isn't here</h2><p>These aren't in DOR's statewide rolled-back reports, so they aren't on this page:</p><ul>{exl}</ul>"
             + (f"<p>{len(skipped)} rows are in our file but can't be compared because a rate is missing or the rolled-back rate is zero:</p><ul>{skl}</ul>" if skipped else ""))
    return [doc(f"{FL_SLUG}/index.html", "Florida rolled-back rate vs adopted millage, 2025",
                "Where each Florida taxing authority's 2025 adopted millage sits against its rolled-back rate, from Florida DOR, levy by levy.",
                inner, [(sources.FL_HUB_COPY["crumb"], f"{PATH}/{sources.FL_HUB}/"), ("Florida rolled-back rate", None)], updated_of(rs))], (len(rs), len(ok), up, eq, dn, len(skipped))

def main():
    need = [f"data/nc/nc-{y}{s}.csv" for y in YEARS for s in ("", ".provenance")] + ["data/rollback/fl-2025-rollback.csv", "data/rollback/fl-2025-rollback-exclusions.csv", f"{CHARTS}/alt-text.md",
            f"{TX_CHARTS}/alt-text.md"] + [f"{TX_CHARTS}/{n}" for n in TX_CHART_FILES]
    miss = [p for p in need if not os.path.exists(p)]
    if miss: print(f"statepages: BUILD FAILED, missing {miss}", file=sys.stderr); return 1
    try:  # verify and parse every Texas pin before anything is written
        tx_data = tx_load(); tx_st = tx_stats(tx_data); tx_isd = tx_isds(); isd_ceil = isd_ceiling(tx_isd)
        tx_sp = tx_specials(); sp_ids = special_page_set(tx_sp); sp_tiers = special_ceilings(tx_sp); tx_check_pages(tx_isd, tx_sp, sp_ids)
        for b in tx_isd.values(): isd_claim(b["name"], isd_chart_rows(b))  # ChartError (touching gap runs) fails the build before any write
        for bid in sp_ids: isd_claim(tx_sp[bid]["name"], isd_chart_rows(tx_sp[bid]), TX_SPECIAL_COPY, adjacent_ok=True)
    except (sources.DataError, ChartError) as e: print(f"statepages: BUILD FAILED, {e}", file=sys.stderr); return 1
    alts = alt_text()
    tx_alts = {m[0]: m[1].strip() for m in re.findall(r"^## (\S+)\.png\n(.+?)(?=\n## |\Z)", open(f"{TX_CHARTS}/alt-text.md").read(), flags=re.S | re.M)}
    os.makedirs(f"{OUT}/charts", exist_ok=True)
    for n in ("nc-rates-rose-flat", "nc-rates-fell", "fl-rollback"):
        for ext in ("png", "svg"): shutil.copyfile(f"{CHARTS}/{n}.{ext}", f"{OUT}/charts/{n}.{ext}")
    tx_copy_charts()
    urls = nc_pages(alts); fl, stats = fl_page(alts); urls += fl
    tx = tx_pages(tx_data, tx_st, tx_alts, tx_isd, *tx_special_lists(tx_sp, sp_ids))
    fam_upd = lambda fam: tx_updated({y: [r for b in fam.values() for r in b['by_year'].get(y, {}).get('rows', [])] for y in YEARS})
    isd = tx_body_pages(tx_isd, tx_isd, TX_ISD_COPY, TX_ISD_HUB, fam_upd(tx_isd), isd_ceil)
    sp = tx_body_pages(tx_sp, sp_ids, TX_SPECIAL_COPY, TX_SPECIAL_HUB, fam_upd({i: tx_sp[i] for i in sp_ids}), None, TX_ISD_PROV_KEYS + ("type_label",),
                       more=len(tx_sp) - len(sp_ids), tiers=sp_tiers)
    sm = f"{OUT}/sitemap.xml"; s = open(sm).read()
    lm = (re.findall(r"<lastmod>([^<]+)</lastmod>", s) or [""])[0]
    add = "".join(f"<url><loc>{u}</loc>" + (f"<lastmod>{lm}</lastmod>" if lm else "") + "</url>" for u in urls + tx + isd + sp if f"<loc>{u}</loc>" not in s)
    open(sm, "w").write(s.replace("</urlset>", add + "</urlset>"))
    lt = f"{OUT}/llms.txt"; txt = open(lt).read()
    for line in (f"- North Carolina property tax rates by county, FY2021-22 to FY2025-26: {urls[0]}\n", f"- Florida 2025 rolled-back vs adopted millage: {fl[0]}\n",
                 TX_LLMS.format(hub=tx[0], base=BASE), TX_ISD_COPY["llms_line"].format(years=TX_YEARS_TXT, hub=isd[0], base=BASE),
                 TX_SPECIAL_COPY["llms_line"].format(years=TX_YEARS_TXT, hub=sp[0], base=BASE)):
        if line not in txt:
            txt = txt + line
    open(lt, "w").write(txt)
    print(f"statepages: wrote {len(urls) + len(tx) + len(isd) + len(sp) + 1} pages ({len(tx)} Texas incl. /tx/ alias, {len(isd)} Texas school-district incl. hub, {len(sp)} Texas special-district incl. hub); TX rose/fell/unchanged/excluded = {tx_st['up']}/{tx_st['dn']}/{tx_st['same']}/{len(tx_st['excl'])}; FL rows/compared/above/equal/below/skipped = {stats}"); return 0

if __name__ == "__main__": sys.exit(main())
