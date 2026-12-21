"""Black & white Excel export of an NF ranking, modelled on the 'Federation Points' sheet."""
from datetime import date
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter as L
from country_codes import excel_code

F = "Arial"
T = Side(style="thin", color="000000")
BOX = Border(left=T, right=T, top=T, bottom=T)
C = Alignment(horizontal="center", vertical="center", wrap_text=True)


def build_nf_workbook(path: str, title: str, rule_text: str, ref: date, start: date, res: dict, cfg: dict):
    wb = Workbook(); wb.remove(wb.active)
    n_lines = cfg.get("lines", 2)
    sep = cfg.get("mode") == "wch"           # NF 1 / NF 2 are separate entries of the ranking
    if sep:
        n_lines = 1
    for g in ("Men", "Women"):
        rows = res.get(g, [])
        ws = wb.create_sheet(g)
        evs = {}
        for r in rows:
            for e in r["events"]:
                evs[e["ev"]] = e
        evl = sorted(evs.values(), key=lambda e: (e["date"], e["name"]))
        ws["A1"] = f"{title} - {g}"; ws["A1"].font = Font(name=F, bold=True, size=14)
        ws["A2"] = rule_text; ws["A2"].font = Font(name=F, size=10)
        ws["A3"] = f"Period: {start:%d %b %Y} - {ref:%d %b %Y}"; ws["A3"].font = Font(name=F, size=10)
        hr = 5
        heads = ["Rank", "NF", "Line"]
        for j, h in enumerate(heads, 1):
            ws.cell(hr + 1, j, h)
        c0 = 4
        for k, e in enumerate(evl):
            col = c0 + 2 * k
            ws.cell(hr - 1, col, e["date"].strftime("%d-%b-%y"))
            ws.cell(hr, col, e["name"]); ws.merge_cells(start_row=hr, start_column=col, end_row=hr, end_column=col + 1)
            ws.cell(hr + 1, col, "Rk"); ws.cell(hr + 1, col + 1, "Pts")
        tcol = c0 + 2 * len(evl)
        ws.cell(hr + 1, tcol, "Total"); ws.cell(hr + 1, tcol + 1, "NF Points")
        if sep:
            ws.cell(hr + 1, tcol + 2, "All pts"); ws.cell(hr + 1, tcol + 3, "Result")
        last = tcol + (3 if sep else 1)
        for rr in range(hr - 1, hr + 2):
            for cc in range(1, last + 1):
                x = ws.cell(rr, cc); x.font = Font(name=F, bold=True, size=9); x.alignment = C; x.border = BOX
        row = hr + 2
        idx = {e["ev"]: k for k, e in enumerate(evl)}
        for r in rows:
            top = row
            ws.cell(row, 1, r["rank"]); ws.cell(row, 2, excel_code(r["nf"]))
            if n_lines > 1:
                ws.merge_cells(start_row=row, start_column=1, end_row=row + n_lines - 1, end_column=1)
                ws.merge_cells(start_row=row, start_column=2, end_row=row + n_lines - 1, end_column=2)
            sel_cols = [[] for _ in range(n_lines)]
            for i in range(n_lines):
                ws.cell(row + i, 3, r.get("entry") or f"NF {i+1}")
            for e in r["events"]:
                col = c0 + 2 * idx[e["ev"]]
                for i, ln in enumerate(e["lines"]):
                    if not ln:
                        continue
                    ws.cell(row + i, col, ln["rank"])
                    p = ws.cell(row + i, col + 1, ln["pts"])
                    if ln["sel"]:
                        p.font = Font(name=F, bold=True, size=10); sel_cols[i].append(L(col + 1))
                    else:
                        p.font = Font(name=F, size=10, color="808080")
            for i in range(n_lines):
                f = "=" + "+".join(f"{c}{row+i}" for c in sel_cols[i]) if sel_cols[i] else 0
                ws.cell(row + i, tcol, f)
            ws.cell(row, tcol + 1, f"=SUM({L(tcol)}{row}:{L(tcol)}{row+n_lines-1})")
            if n_lines > 1:
                ws.merge_cells(start_row=row, start_column=tcol + 1, end_row=row + n_lines - 1, end_column=tcol + 1)
            if sep:
                ws.cell(row, tcol + 2, r["all_total"])
                ws.cell(row, tcol + 3, ("Qualified" if r.get("q") else "") + (" (drawing of lots)" if r.get("lots") and r.get("q") else ""))
            for i in range(n_lines):
                for cc in range(1, last + 1):
                    x = ws.cell(row + i, cc); x.border = BOX; x.alignment = C
                    if not x.font or x.font.name != F:
                        x.font = Font(name=F, size=10, bold=cc in (1, 2, tcol + 1))
            row += n_lines
        ws.column_dimensions["A"].width = 6; ws.column_dimensions["B"].width = 7; ws.column_dimensions["C"].width = 7
        for cc in range(c0, last + 1):
            ws.column_dimensions[L(cc)].width = 9
        if sep:
            ws.column_dimensions[L(last)].width = 22
        ws.cell(row + 1, 1, "Bold = counted, grey = not counted (outside best events / cap).").font = Font(name=F, italic=True, size=9)
        ws.freeze_panes = ws.cell(hr + 2, c0)
    # Teams sheet: which team stood behind each line
    ws = wb.create_sheet("Teams used")
    ws.append(["Gender", "NF", "Entry", "Event", "Date", "Rank", "Team", "Points", "Counted"])
    for g in ("Men", "Women"):
        for r in res.get(g, []):
            for e in r["events"]:
                for i, ln in enumerate(e["lines"]):
                    if ln:
                        ws.append([g, excel_code(r["nf"]), r.get("entry") or f"NF {i+1}", e["name"], e["date"], ln["rank"], ln["team"], ln["pts"], "Yes" if ln["sel"] else ""])
    for c in ws[1]:
        c.font = Font(name=F, bold=True, size=10)
    for w, col in zip((8, 6, 7, 40, 12, 6, 36, 8, 8), "ABCDEFGHI"):
        ws.column_dimensions[col].width = w
    wb.save(path)
