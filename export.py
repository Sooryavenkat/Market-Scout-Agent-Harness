"""CSV and PDF export from the validated result JSON. Code only: no LLM, no data-source calls."""
import csv, io, re
from datetime import datetime
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
from xml.sax.saxutils import escape
from market_scout.pipeline.pdffonts import register_fonts

COLS = ["name", "kind", "category", "street_address", "rating", "review_count", "price_tier", "business_status", "google_maps_uri", "lat", "lng"]
HEAD = ["Business name", "Direct/Substitute", "Category", "Street address", "Rating", "Review count", "Price tier", "Business status", "Google Maps link", "Latitude", "Longitude"]
MEANING = {"x_saturation_friction": "How crowded the market is (higher = harder to enter)", "y_infrastructure_pull": "Nearby places that bring people (higher = more walk-in traffic)", "z_demographic_fit": "Match with likely customers (higher = better)"}

def safe_cell(v):
    """Spreadsheet-injection guard: business names are untrusted text."""
    if v is None: return "NA"
    s = str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s

def filter_sort(comps, q="", sort="", scope="all"):
    rows = list(comps)
    if scope == "view":
        if q: ql = q.lower(); rows = [c for c in rows if ql in " ".join(str(c.get(k) or "") for k in ("name", "category", "street_address", "kind")).lower()]
        if sort:
            key, _, d = sort.partition(":"); key = key if key in COLS else "name"
            rows.sort(key=lambda c: (c.get(key) is None, c.get(key) if isinstance(c.get(key), (int, float)) else str(c.get(key) or "").lower()), reverse=(d == "desc"))
    return rows

def slug(s): return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()[:40] or "scan"

def filename(result, ext):
    return f"market-scout_{slug(result['query']['business_type'])}_{slug(result['query']['location_input'])}_{result['meta']['generated_at'][:10]}.{ext}"

def to_csv(result, rows):
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(HEAD)
    for c in rows: w.writerow([safe_cell(c.get(k)) for k in COLS])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")

def _na(v, suffix=""): return "NA" if v is None else (f"{v:,.1f}".rstrip("0").rstrip(".") + suffix if isinstance(v, float) else f"{v:,}{suffix}")

def to_pdf(result, rows, path_or_buf):
    base, bold = register_fonts()
    rup = base != "Helvetica"
    S = lambda n, **k: ParagraphStyle(n, fontName=k.pop("fontName", base), **k)
    h1, body, small, cell = S("h1", fontName=bold, fontSize=15, leading=19), S("b", fontSize=9, leading=12), S("s", fontSize=7.5, leading=10, textColor=colors.HexColor("#444444")), S("c", fontSize=7, leading=9)
    q, s, x, nb, dq, meta = result["query"], result["score_inputs"], result["xyz_scores"], result["neighborhood_summary"], result["data_quality"], result["meta"]
    st = []
    st.append(Paragraph(escape(f"Market Scout field sheet: {q['business_type']} in {q['location_input']}"), h1))
    ai = result.get("analysis_area") or {}; scope = (f"{ai['radius_m']} m radius around {ai['label']}" if ai.get("level") == "address" else f"whole {ai.get('parent_label') or 'PIN'} area") if ai else q["resolved"]["display_name"]
    st.append(Paragraph(escape(f"{scope}  |  Data as of {meta['generated_at']}"), small)); st.append(Spacer(1, 4))
    sc = [[Paragraph(f"<b>{lbl}</b><br/>{'NA' if x[k] is None else x[k]} / 100<br/><font size=7>{escape(MEANING[k])}</font>", body) for lbl, k in (("Competition level", "x_saturation_friction"), ("Footfall & convenience", "y_infrastructure_pull"), ("Customer fit", "z_demographic_fit"))]]
    t = Table(sc, colWidths=[85 * mm] * 3); t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .4, colors.grey), ("INNERGRID", (0, 0), (-1, -1), .3, colors.lightgrey), ("VALIGN", (0, 0), (-1, -1), "TOP")])); st.append(t); st.append(Spacer(1, 4))
    anc = ", ".join(f"{k} {_na(v)}" for k, v in nb["anchors"].items())
    st.append(Paragraph(escape(f"Population {_na(s['population'])}  |  Density {_na(s['density'])}/km²  |  Target-age share {_na(s['target_age_share_pct'], '%')}  |  Direct {_na(s['competitors_direct'])}, substitute {_na(s['competitors_substitute'])}  |  Anchors: {anc}"), body))
    for n in dq["notes"]: st.append(Paragraph("• " + escape(n), small))
    st.append(Spacer(1, 6))
    if not rows: st.append(Paragraph("No competitors found.", body))
    else:
        data = [["Name", "Type", "Category", "Address", "Rating", "Price", "Google Maps", "Visited", "Notes"]]
        for c in rows:
            link = f'<link href="{escape(c["google_maps_uri"])}" color="blue">open</link>' if c.get("google_maps_uri") else "NA"
            data.append([Paragraph(escape(c["name"]), cell), c["kind"], Paragraph(escape(c["category"] or "NA"), cell), Paragraph(escape(c["street_address"] or "NA"), cell),
                         f"{c['rating'] if c['rating'] is not None else 'NA'} ({c['review_count'] if c['review_count'] is not None else 'NA'})", (c["price_tier"] if rup else (c["price_tier"] or "NA").replace("₹", "Rs")) if c["price_tier"] else "NA", Paragraph(link, cell), "[   ]", ""])
        tb = Table(data, repeatRows=1, colWidths=[48 * mm, 18 * mm, 30 * mm, 68 * mm, 20 * mm, 14 * mm, 18 * mm, 13 * mm, 36 * mm])
        tb.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), base, 7), ("FONT", (0, 0), (-1, 0), bold, 7.5), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")), ("GRID", (0, 0), (-1, -1), .3, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        st.append(tb)
    def foot(c, d):
        c.saveState(); c.setFont(base, 7); c.drawString(12 * mm, 6 * mm, f"Data: Google Places, OpenStreetMap contributors, WorldPop. Generated {datetime.now().strftime('%Y-%m-%d')}."); c.drawRightString(landscape(A4)[0] - 12 * mm, 6 * mm, f"Page {d.page}"); c.restoreState()
    SimpleDocTemplate(path_or_buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm, title="Market Scout field sheet").build(st, onFirstPage=foot, onLaterPages=foot)
