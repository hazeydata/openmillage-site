"""Shared page chrome for build.py and amend3.py: stylesheet, head tags, header, footer, readable labels, display names."""
import html, re
from decimal import Decimal
import redo
import sources

def rate_text(s):
    if not s or len(Decimal(s).as_tuple().digits) <= 15: return s
    return format(Decimal(f"{float(s):.15g}"), "f")

CSS = """:root{--fg:#1a1a1a;--bg:#fff;--muted:#595959;--link:#0b57d0;--accent:#0b57d0;--border:#c8c8c8;--badge-fg:#6b4500;--badge-bg:#fff4d6;--row-agg:#fff8e6}
@media (prefers-color-scheme:dark){:root{--fg:#e8e8e8;--bg:#121212;--muted:#b3b3b3;--link:#8ab4f8;--accent:#8ab4f8;--border:#3d3d3d;--badge-fg:#ffd98a;--badge-bg:#3d2e00;--row-agg:#2a2410}}
html,body{background:var(--bg);color:var(--fg)}
body{font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;max-width:72rem;margin:0 auto;padding:1rem}
p,dd,li{max-width:52ch}
ul.counties li{max-width:none}
h1,h2,h3{line-height:1.25;overflow-wrap:anywhere}
h1{font-size:1.9rem;margin:1.5rem 0 1rem}
h2{font-size:1.5rem;margin:2rem 0 .75rem}
h3{font-size:1.2rem;margin:1.5rem 0 .5rem}
a{color:var(--link);overflow-wrap:anywhere;text-decoration:underline}
:focus-visible{outline:3px solid var(--link);outline-offset:2px}
.skip{position:absolute;left:-9999px;top:0}
.skip:focus{left:.5rem;top:.5rem;z-index:10;background:var(--bg);padding:.5rem 1rem}
header{display:flex;flex-wrap:wrap;align-items:center;gap:0 var(--s1,16px);border-bottom:1px solid var(--border)}
header a,footer a.top{display:inline-block;padding:.65rem 0}
header nav{display:flex;flex-wrap:wrap;gap:0 var(--s1,16px)}
.brand{font-weight:700;text-decoration:none;color:var(--fg)}
footer{border-top:1px solid var(--border);margin-top:3rem;padding:.5rem 0 2rem;color:var(--muted);font-size:.9rem}
.tablewrap{overflow-x:auto;max-width:100%}
table{border-collapse:collapse;width:100%}
th,td{padding:.5rem .75rem;border-bottom:1px solid var(--border);text-align:left;vertical-align:top}
caption{text-align:left;font-weight:600;padding:.5rem 0}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
tr.agg{background:var(--row-agg)}
tr.agg td:first-child{font-style:italic}
.badge{display:inline-block;color:var(--badge-fg);background:var(--badge-bg);border:1px solid currentColor;border-radius:.25rem;padding:0 .35rem;font-size:.875rem;font-style:normal}
.muted{color:var(--muted);font-size:.9rem}
ul.counties{columns:16rem;list-style:none;padding:0}
ul.counties a{display:block;padding:.5rem 0;min-height:44px}
.jump ul{display:flex;flex-wrap:wrap;gap:0 .75rem;list-style:none;padding:0}
.jump a{display:inline-block;padding:.65rem .25rem;min-height:44px}
blockquote.official{margin:1rem 0;padding:.25rem 1rem;border-left:4px solid var(--accent);background:var(--row-agg)}
.label{font-size:.9rem;font-weight:600}
.footnote{font-size:.9rem;color:var(--muted);border-left:3px solid var(--border);padding-left:.75rem}
.lead{font-size:1.25rem}
.crumbs{font-size:.9rem;margin-top:.75rem}
.crumbs a{display:inline-block;padding:.5rem 0}
.filter label{font-weight:600;margin-right:.5rem}
.filter input{font:inherit;padding:.5rem;min-height:44px;max-width:100%;box-sizing:border-box;border:1px solid var(--muted);border-radius:.25rem;background:var(--bg);color:var(--fg)}
[hidden]{display:none!important}
.keynums{font-size:1rem}
details.cgroup{border-bottom:1px solid var(--border);padding:.25rem 0}
details.cgroup summary,.reason-more summary{cursor:pointer;padding:.6rem 0;min-height:44px}
.chart img{width:100%;height:auto}
.chart>div{overflow-x:auto}
@media (max-width:40rem){.chart img{width:auto;max-width:none;min-width:60rem;height:auto}}
table.sd-rates td.num,table.sd-rates td.src{white-space:nowrap}
table.sd-rates tbody th,table.sd-rates tbody td{border-bottom:0}
table.sd-rates tbody+tbody{border-top:1px solid var(--border)}
@media (max-width:40rem){table.sd-rates thead{position:absolute;left:-9999px}
table.sd-rates,table.sd-rates tbody{display:block}
table.sd-rates tbody{padding:.5rem 0;border-top:1px solid var(--border)}
table.sd-rates tr{display:grid;grid-template-columns:1fr auto;column-gap:.75rem;border:0}
table.sd-rates th[scope=rowgroup]{grid-column:1/-1;display:block;padding:.25rem 0}
table.sd-rates td{border:0;padding:.15rem 0}
table.sd-rates td.src{grid-column:1/-1;font-size:.8rem;color:var(--muted)}
table.sd-rates caption{display:block}}
.sortbtn{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer;text-decoration:underline}
.callout{border:1px solid var(--accent);border-left-width:6px;border-radius:.25rem;padding:.75rem 1rem}
.banner{border:1px solid var(--border);border-left:6px solid var(--muted);border-radius:.25rem;padding:.75rem 1rem}
"""
# OM-SITE-SPECIAL-ISD-001 TX ISD total-rate chart (CHART-SPEC sections 2-4, 9): the inline svg.isd-t takes the page's colour variables.
ISD_STYLE = (".isd-t text{font-family:var(--font-body,system-ui,-apple-system,\"Segoe UI\",Roboto,sans-serif);font-size:13px;"
             "font-variant-numeric:tabular-nums}"
             ".isd-t .v{fill:var(--fg,#1a1a1a)}.isd-t .m{fill:var(--muted,#595959)}"
             ".isd-t .base{stroke:var(--border,#c8c8c8);stroke-width:1}"
             ".isd-t .ln{stroke:var(--accent,#0b57d0);stroke-width:2;fill:none}.isd-t .pre{stroke-dasharray:4 3}"
             ".isd-t .pt{fill:var(--accent,#0b57d0)}.isd-t .hp{fill:var(--bg,#fff);stroke:var(--accent,#0b57d0);stroke-width:2}")
ISD_DISPLAY = ".isd-t{display:block;width:100%;max-width:360px;height:auto}"
# TX hub (LAYOUT (c), Lucille 2 L3): county groups as collapsed <details>, ISD lists in the ul.counties columns.
TX_HUB_CSS = "\n".join([
    '#isd-groups>details.cgroup{border-bottom:1px solid var(--border);padding:0}',
    '#isd-groups>details.cgroup>summary{display:flex;align-items:center;gap:.6rem;box-sizing:border-box;min-height:44px;padding:.5rem 0;cursor:pointer;list-style:none;font:600 var(--fs1)/1.25 var(--font-head,inherit)}',
    '#isd-groups>details.cgroup>summary::-webkit-details-marker{display:none}',
    '#isd-groups>details.cgroup>summary::before{content:"";flex:none;width:.45em;height:.45em;border-right:2px solid currentColor;border-bottom:2px solid currentColor;transform:rotate(-45deg)}',
    '#isd-groups>details.cgroup[open]>summary::before{transform:rotate(45deg)}',
    '#isd-groups>details.cgroup>summary:focus-visible{outline:3px solid var(--link);outline-offset:2px}',
    '#isd-groups>details.cgroup>ul.counties{margin:0 0 var(--s1)}'
])
# TX rate tables (ISD year table, county/city tables; Lucille 2): a rate never wraps mid-number; tighter cells at <= 40rem so the
# 5-column ISD table fits a 375 px viewport.
# OM-FL-COVERAGE-001 by-eye r2 R1 (Ann): the FL county-page special-district body cells share those tighter cells, so the Source link and
# its sha fit at 375 px (the columns' min-content plus 12 px padding came to 342 px in a 335 px wrapper). Selector added to the TX rule
# to stay under the style.css size cap.
FL_SD_TIGHT = ".sd-body,.sd-body~td"
# TX special districts (OM-SITE-TX-SPECIAL-001 Batch A, Ann decisions 2 and 3): the hub's A-Z jump row, the county-page open list (ul.splist) and the
# closed type groups (#sp-groups, the same rules as #isd-groups with the summary at var(--fs0)).
TX_SPECIAL_CSS = "\n".join([
    'nav.az{display:flex;flex-wrap:wrap;gap:0 .25rem;margin:0 0 var(--s1)} nav.az a{display:inline-flex;align-items:center;justify-content:center;min-width:44px;min-height:44px}',
    'ul.splist{columns:16rem;column-gap:var(--s2);margin:0 0 var(--s1)} ul.splist li{break-inside:avoid}',
    '#sp-groups>details.cgroup{border-bottom:1px solid var(--border);padding:0}',
    '#sp-groups>details.cgroup>summary{display:flex;align-items:center;gap:.6rem;box-sizing:border-box;min-height:44px;padding:.5rem 0;cursor:pointer;list-style:none;font:600 var(--fs0)/1.25 var(--font-head,inherit)}',
    '#sp-groups>details.cgroup>summary::-webkit-details-marker{display:none}',
    '#sp-groups>details.cgroup>summary::before{content:"";flex:none;width:.45em;height:.45em;border-right:2px solid currentColor;border-bottom:2px solid currentColor;transform:rotate(-45deg)}',
    '#sp-groups>details.cgroup[open]>summary::before{transform:rotate(45deg)}',
    '#sp-groups>details.cgroup>summary:focus-visible{outline:3px solid var(--link);outline-offset:2px}',
    '#sp-groups>details.cgroup>ul.splist{margin:0 0 var(--s1)}'
])
TX_RATES_NOWRAP = "table.tx-rates td.num{white-space:nowrap}"
# width/fixed: the table stays the wrapper's width so a 5-column min-content row cannot push Total out of view.
# Phrases in rate cells ("not reported", "not listed") have no <a>; they may wrap. Linked rate figures stay nowrap.
# 25rem (400px) so the 0.75rem shrink covers 375 and 390 as well as 304; 22.5rem (360px) left 5-column tables overflowing the wrapper at 390.
TX_RATES_CSS = "table.tx-rates{width:100%;table-layout:fixed}" + TX_RATES_NOWRAP + "table.tx-rates td.num:not(:has(a)){white-space:normal}" + "@media (max-width:40rem){table.tx-rates th,table.tx-rates td," + FL_SD_TIGHT + "{padding:.5rem .35rem}}" + "@media(max-width:25rem){.tx-rates{font-size:.75rem}}"
CSS += ISD_STYLE + ISD_DISPLAY + "\n" + TX_HUB_CSS + "\n" + TX_SPECIAL_CSS + "\n" + TX_RATES_CSS + "\n"
# FL hub county cells and FL county-page special-district tables (OM-FL-COVERAGE-001 by-eye r1 fixes 1 and 4): county names (not the
# two-county city rows) never wrap; county and body names never break mid-word (overrides the global a{overflow-wrap:anywhere}).
# By-eye r2 R1: county-page rate cells now hold the bare number (unit in the "Rate (mills)" header), which has no break opportunity
# (plain text, not a link), so their nowrap rule is dropped; the hub links rule is shortened to "td a" (the other hub cells' links are
# short "Note N" links). Both changes keep style.css under its size cap for the r2 rules; tests/browser_fl_layout.py checks one line per rate.
FL_NOWRAP = "#fl-coverage .hub-county,.nw{white-space:nowrap}"  # .nw: a status-file county's TACD source link and its sha stay on one line (by-eye r5)
FL_WRAP_NORMAL = "#fl-coverage td a,.sd-body a{overflow-wrap:normal}"
CSS += FL_NOWRAP + FL_WRAP_NORMAL + "\n"

LABELS = {
    "county": "County", "school_district": "School district", "municipality": "Municipality", "special_district": "Special district",
    "operating": "Operating", "operating_total": "Operating (total)", "debt_service": "Debt service",
    "mstu": "MSTU (municipal service taxing unit)", "dependent_special_district": "Dependent special district",
    "countywide": "countywide", "less_than_countywide": "less than countywide", "municipal": "municipal",
    "adopted": "Adopted",
    "okeechobee_basin": "Okeechobee Basin", "everglades_construction": "Everglades Construction",
}
LABELS.update(sources.FL_HUB_COPY["levy_labels"])  # big_cypress_basin: placeholder label (OM-FL-COVERAGE-001); the data value is never renamed
# ONE place for every human-facing display of rate_kind (data, CSV, JSON and llms.txt keep the raw enum).
# Copy slot: Lindsay's final strings go here (Weatherman HOLD on #14 @28ef0a99).
RATE_KIND_COPY = {  # Lindsay final, om-aggregate-label.md writing draft (2026-10-23)
    "aggregate_effective": {
        "label": "Effective rate",                                 # row marker, everywhere humans see it
        "badge": "Effective rate",                                 # table badge (same marker)
        "stack_badge": "Effective rate, not one the county adopted",  # rate-stack badge (Duval)
        "note": "Rows marked Effective rate aren't rates any taxing body adopted.",  # county-page note
    },
}
def rate_kind_copy(kind, form, **kw):
    c = RATE_KIND_COPY[kind]
    return c[form]
def label(v): return RATE_KIND_COPY[v]["label"] if v in RATE_KIND_COPY else LABELS.get(v, str(v).replace("_", " "))
def display_name(s): return re.sub(r"\bCounty County\b", "County", s)

def name_list(xs):
    """'A', 'A and B', 'A, B and C'."""
    xs = list(xs)
    return "" if not xs else xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]

def api_page(slug): return f"api/v1/fl/2025/{slug.split('/')[-1]}-baseline.json"  # no API docs page exists: API links to the statewide adopted-rows JSON written by amend3.py
METHOD_PAGE = "llms.txt"  # no method page exists: llms.txt carries the fields, rate kinds and rules

SKIP = "<a class=skip href='#main'>Skip to content</a>"
OG_ALT = "OpenMillage: Your Florida property tax bill is a stack of rates. Here's who sets each one."
def head_extra(PATH, base, url, title, desc=""):
    """Shared head tags. url is the page's own absolute URL (og:url), independent of its canonical link; one og-card.png serves every page."""
    q = lambda v: html.escape(v, quote=True)
    img = f"{base}/og-card.png"
    og = [("property", "og:title", title), ("property", "og:description", desc or title), ("property", "og:url", url), ("property", "og:type", "website"),
          ("property", "og:image", img), ("property", "og:image:width", "1200"), ("property", "og:image:height", "630"), ("property", "og:image:alt", OG_ALT),
          ("name", "twitter:card", "summary_large_image"), ("name", "twitter:image", img)]
    return (f"<meta name=viewport content='width=device-width, initial-scale=1'><link rel=stylesheet href='{PATH}/style.css'><link rel=stylesheet href='{PATH}/redo.css'>"
            + "".join(f'<meta {k}="{n}" content="{q(v)}">' for k, n, v in og))
def header(PATH, current=None, slug="fl/amendment-3"):
    cur = lambda k: " aria-current=page" if current == k else ""
    return (f"<header><a class=brand href='{PATH}/'>OpenMillage</a><nav aria-label=Site><a href='{PATH}/#counties'{cur('counties')}>Counties</a> "
            f"<a href='{PATH}/{slug}/'{cur('amend')}>Amendment 3</a> <a href='{PATH}/{METHOD_PAGE}'>Method</a> <a href='{PATH}/{api_page(slug)}'>API</a></nav></header>")
def crumbs(PATH, trail):
    """trail: [(label, href or None)]; the last item is the current page."""
    parts = [f"<a href='{PATH}/'>OpenMillage</a>"] + [(f"<a href='{h}'>{html.escape(t)}</a>" if h else f"<span aria-current=page>{html.escape(t)}</span>") for t, h in trail]
    return "<nav aria-label=Breadcrumb class=crumbs>" + " &rsaquo; ".join(parts) + "</nav>"
def footer(PATH, lead="", updated=None):
    d, u, *lab = updated
    up = f"<p>Site data updated <time datetime={d.isoformat()}>{d.strftime('%B')} {d.day}, {d.year}</time> ({lab[0] if lab else 'latest source retrieval across all pages'}, <a href='{html.escape(u)}'>source</a>).</p>"
    return (f"<footer>{up}<p>{lead}<a href='{PATH}/llms.txt'>llms.txt</a> · <a href='{PATH}/'>All counties</a> · {redo.contact()}</p>"
            "<p>Data: CC BY 4.0 (<a href='https://creativecommons.org/licenses/by/4.0/'>licence</a>). Published by Hazey Data.</p>"
            "<p>Also from Hazey Data: <a href='https://k12comp.com/'>K12Comp</a>, New Jersey superintendent and teacher pay, each figure linked to its source.</p>" + redo.credit() + "</footer>")
def tablewrap(aria, table): return f"<div class=tablewrap tabindex=0 role=region aria-label=\"{html.escape(aria)}\">{table}</div>"
def body(PATH, title_html, inner, current=None, slug="fl/amendment-3", lead="", updated=None, trail=None, kicker=""):
    bc = crumbs(PATH, trail) if trail else ""
    return f"<body>{SKIP}{header(PATH, current, slug)}{bc}<main id=main>{kicker}<h1>{title_html}</h1>{inner}</main>{footer(PATH, lead, updated)}</body>"
