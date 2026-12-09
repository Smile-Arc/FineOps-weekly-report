# -*- coding: utf-8 -*-
import io, os, glob, datetime, traceback
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\final2.txt"
L = []
try:
    L.append("=== 桌面文件 ===")
    for f in sorted(glob.glob(r"C:\Users\Smile_Arc\Desktop\*")):
        n = os.path.basename(f)
        if "周报" in n or "FineOps" in n:
            L.append(f"  {n:<52} {os.path.getsize(f):>9}  {datetime.datetime.fromtimestamp(os.path.getmtime(f)):%H:%M:%S}")

    import openpyxl
    p = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）.xlsx"
    L.append(f"\n目标文件存在: {os.path.exists(p)}")
    if os.path.exists(p):
        wb = openpyxl.load_workbook(p)
        ws = wb["负载情况"]
        L.append(f"  sheets: {wb.sheetnames}")
        L.append("  A2 = " + repr(ws.cell(row=2, column=1).value))
        L.append("  A12 = " + repr(ws.cell(row=12, column=1).value))
        for r in (4, 7, 14, 21, 22, 24):
            L.append(f"  行{r}: " + " | ".join(str(ws.cell(row=r, column=c).value) for c in range(1, 9)))
        yellow = [c.coordinate for row in ws.iter_rows(min_row=4, max_row=24) for c in row
                  if c.fill and c.fill.fill_type == "solid" and c.fgColor and c.fgColor.rgb == "FFFFFF00"]
        L.append(f"  标黄单元格: {yellow or '无'}")
except Exception:
    L.append("FATAL:\n" + traceback.format_exc())
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
