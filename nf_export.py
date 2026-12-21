"""Black & white Excel export of an NF ranking.

One sheet per gender (one row per ranking entry, counted results as cells: points / team / event) plus a
"Details" sheet that lists every result with the reason it was or was not counted. The totals on the
ranking sheets are SUMIFS formulas over the Details sheet, so editing a result there updates the ranking.
"""
from datetime import date
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter as L
from country_codes import excel_code
from nf_ranking import flat_results, type_of

F = "Arial"
T = Side(style="thin", color="000000")
BOX = Border(left=T, right=T, top=T, bottom=T)
C = Alignment(horizontal="center", vertical="center", wrap_text=True)
LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
GREY = "D9D9D9"


def _fill(c, color):
    from openpyxl.styles import PatternFill
    c.fill = PatternFill("solid", fgColor=color)


def _cell_text(pts, team, event):
    return f"{pts}\n{team}\n{event}"


def build_nf_workbook(path: str, title: str, rule_text: str, ref: date, start: date, res: dict, cfg: dict):
    wb = Workbook(); wb.remove(wb.active)
    wch = cfg.get("mode") == "wch"
    flat = flat_results(res, cfg)
    # ---- Details sheet first (the ranking sheets point at it), moved to the end afterwards
    dws = wb.create_sheet("Details")
    heads = ["Key", "Gender", "NF", "Entry", "Event", "Date", "Type", "Rank", "Team", "Points", "Counted", "Reason"]
    dws.append(heads)
    for c in dws[1]:
        c.font = Font(name=F, bold=True, size=10); c.border = BOX; c.alignment = C
    for x in flat:
        key = f"{x['g']}|{excel_code(x['nf'])}|{x['entry']}"
        dws.append([key, x["g"], excel_code(x["nf"]), x["entry"], x["ev"], x["date"], x["type"], x["rank"], x["team"],
                    x["pts"], "Yes" if x["sel"] else "No", x["why"]])
    for row in dws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name=F, size=10, color="000000" if row[10].value == "Yes" else "808080")
            c.border = BOX
        row[5].number_format = "dd-mmm-yy"
    for w, col in zip((26, 8, 6, 8, 40, 11, 8, 6, 34, 8, 9, 60), "ABCDEFGHIJKL"):
        dws.column_dimensions[col].width = w
    dws.freeze_panes = "A2"
    dws.auto_filter.ref = f"A1:L{max(dws.max_row, 2)}"
    last_d = max(dws.max_row, 2)
    KEY, PTS, CNT = f"Details!$A$2:$A${last_d}", f"Details!$J$2:$J${last_d}", f"Details!$K$2:$K${last_d}"

    for g in ("Men", "Women"):
        rows = res.get(g, [])
        ws = wb.create_sheet(g)
        ws["A1"] = f"{title} - {g}"; ws["A1"].font = Font(name=F, bold=True, size=14)
        ws["A2"] = rule_text; ws["A2"].font = Font(name=F, size=10)
        ws["A3"] = f"Period: {start:%d %b %Y} - {ref:%d %b %Y}"; ws["A3"].font = Font(name=F, size=10)
        hr = 5
        if wch:
            _write_wch(ws, rows, g, hr, KEY, PTS, CNT)
        else:
            _write_sum(ws, rows, g, hr, cfg, KEY, PTS, CNT)
        ws.freeze_panes = ws.cell(hr + 2, 5 if wch else 4)
        ws.sheet_view.zoomScale = 90
    wb.move_sheet("Details", offset=2)
    wb.save(path)


def _counted(r, i=0):
    out = []
    for e in r["events"]:
        for k, ln in enumerate(e["lines"]):
            if ln and ln["sel"] and (r.get("entry") or k == i):
                out.append((ln["pts"], ln["team"], e["name"], type_of(e)))
    return sorted(out, key=lambda x: -x[0])


def _write_wch(ws, rows, g, hr, KEY, PTS, CNT):
    groups = {"AVC": 0, "FIVB": 3, "Zonal": 1}
    for r in rows:
        c = _counted(r)
        for t in groups:
            groups[t] = max(groups[t], sum(1 for x in c if x[3] == t))
    groups["FIVB"] = max(groups["FIVB"], 3) if groups["FIVB"] else 3
    groups["AVC"] = max(groups["AVC"], 3)
    groups["Zonal"] = max(groups["Zonal"], 1)
    heads = ["Rank", "NF", "Entry", "Total"]
    col = 5
    spans = {}
    for t, lab in (("AVC", "AVC"), ("FIVB", "FIVB (max 3)"), ("Zonal", "Multi-sport / Zonal")):
        spans[t] = (col, col + groups[t] - 1)
        ws.cell(hr, col, lab)
        if groups[t] > 1:
            ws.merge_cells(start_row=hr, start_column=col, end_row=hr, end_column=col + groups[t] - 1)
        for k in range(groups[t]):
            ws.cell(hr + 1, col + k, k + 1)
        col += groups[t]
    last = col + 2
    for j, h in enumerate(heads, 1):
        ws.cell(hr, j, h); ws.merge_cells(start_row=hr, start_column=j, end_row=hr + 1, end_column=j)
    for j, h in ((col, "All points"), (col + 1, "Continental\nrank"), (col + 2, "Result")):
        ws.cell(hr, j, h); ws.merge_cells(start_row=hr, start_column=j, end_row=hr + 1, end_column=j)
    for rr in (hr, hr + 1):
        for cc in range(1, last + 1):
            x = ws.cell(rr, cc); x.font = Font(name=F, bold=True, size=10); x.alignment = C; x.border = BOX
            if cc >= 5 and cc < col:
                _fill(x, GREY)
    row = hr + 2
    for r in rows:
        key = f'"{g}|{r["nf"] if False else ""}'  # placeholder, replaced below
        from country_codes import excel_code
        key = f"{g}|{excel_code(r['nf'])}|{r['entry']}"
        ws.cell(row, 1, r["rank"]); ws.cell(row, 2, excel_code(r["nf"])); ws.cell(row, 3, r["entry"])
        ws.cell(row, 4, f'=SUMIFS({PTS},{KEY},"{key}",{CNT},"Yes")')
        by = {"AVC": [], "FIVB": [], "Zonal": []}
        for x in _counted(r):
            by[x[3]].append(x)
        for t, (c0, c1) in spans.items():
            for k, x in enumerate(by[t][: c1 - c0 + 1]):
                ws.cell(row, c0 + k, _cell_text(*x[:3]))
        ws.cell(row, col, f'=SUMIFS({PTS},{KEY},"{key}")')
        ws.cell(row, col + 1, r["cont_rank"] if r["cont_rank"] < 9999 else "")
        ws.cell(row, col + 2, ("Qualified" if r.get("q") else "") + (" (drawing of lots)" if r.get("lots") and r.get("q") else ""))
        for cc in range(1, last + 1):
            x = ws.cell(row, cc); x.border = BOX; x.alignment = C
            x.font = Font(name=F, size=9 if 5 <= cc < col else 10, bold=cc in (1, 2, 3, 4))
        ws.row_dimensions[row].height = 50
        row += 1
    for cc, w in ((1, 6), (2, 6), (3, 7), (4, 9)):
        ws.column_dimensions[L(cc)].width = w
    for cc in range(5, col):
        ws.column_dimensions[L(cc)].width = 19
    ws.column_dimensions[L(col)].width = 10; ws.column_dimensions[L(col + 1)].width = 11; ws.column_dimensions[L(col + 2)].width = 20
    ws.cell(row + 1, 1, "Cells: points / team / event. Totals are formulas over the Details sheet.").font = Font(name=F, italic=True, size=9)


def _write_sum(ws, rows, g, hr, cfg, KEY, PTS, CNT):
    from country_codes import excel_code
    n = cfg["max_events"]
    heads = ["Rank", "NF", "Line"] + [f"Event {k}" for k in range(1, n + 1)] + ["Line total", "NF points"]
    for j, h in enumerate(heads, 1):
        x = ws.cell(hr, j, h); x.font = Font(name=F, bold=True, size=10); x.alignment = C; x.border = BOX
    row = hr + 1
    lt, npc = 4 + n, 5 + n
    for r in rows:
        top = row
        for i in range(2):
            key = f"{g}|{excel_code(r['nf'])}|NF {i+1}"
            ws.cell(row, 3, f"NF {i+1}")
            for k, x in enumerate(_counted(r, i)[:n]):
                ws.cell(row, 4 + k, _cell_text(*x[:3]))
            ws.cell(row, lt, f'=SUMIFS({PTS},{KEY},"{key}",{CNT},"Yes")')
            for cc in range(1, npc + 1):
                x = ws.cell(row, cc); x.border = BOX; x.alignment = C
                x.font = Font(name=F, size=9 if 4 <= cc < lt else 10, bold=cc in (1, 2, lt, npc))
            ws.row_dimensions[row].height = 50
            row += 1
        ws.cell(top, 1, r["rank"]); ws.cell(top, 2, excel_code(r["nf"]))
        ws.cell(top, npc, f"=SUM({L(lt)}{top}:{L(lt)}{top+1})")
        for cc in (1, 2, npc):
            ws.merge_cells(start_row=top, start_column=cc, end_row=top + 1, end_column=cc)
    for cc, w in ((1, 6), (2, 6), (3, 7)):
        ws.column_dimensions[L(cc)].width = w
    for cc in range(4, lt):
        ws.column_dimensions[L(cc)].width = 21
    ws.column_dimensions[L(lt)].width = 10; ws.column_dimensions[L(npc)].width = 11
    ws.cell(row + 1, 1, "Cells: points / team / event. Totals are formulas over the Details sheet.").font = Font(name=F, italic=True, size=9)
