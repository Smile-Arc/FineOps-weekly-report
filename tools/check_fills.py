# -*- coding: utf-8 -*-
import io
import openpyxl

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fills.txt"
L = []
for tag, p in (("原模板", r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）.xlsx"),):
    wb = openpyxl.load_workbook(p)
    ws = wb["负载情况"]
    L.append(f"=== {tag} 判定单元格填充 ===")
    for r in list(range(4, 11)) + list(range(14, 25)):
        for c in [3, 4, 7, 8, 9, 10, 11, 12, 13, 14] + ([2, 6] if r >= 14 else []):
            cell = ws.cell(row=r, column=c)
            f = cell.fill
            if f is not None and f.fill_type is not None:
                L.append(f"  {cell.coordinate}: type={f.fill_type} fg={f.fgColor.rgb if f.fgColor else None} theme={getattr(f.fgColor,'theme',None)}")
    L.append("  (以上为有填充的单元格；未列出=无填充)")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
