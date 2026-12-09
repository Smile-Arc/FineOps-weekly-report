# -*- coding: utf-8 -*-
import io
import openpyxl

p = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写.xlsx"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\verify2.txt"
wb = openpyxl.load_workbook(p)
ws = wb["负载情况"]
L = [f"SHEETS: {wb.sheetnames}", ""]
L.append("=== 服务器表 判定单元格（值 / 填充色）===")
for r in range(4, 11):
    a = ws.cell(row=r, column=1).value
    items = []
    for c in range(2, 15):
        cell = ws.cell(row=r, column=c)
        f = cell.fill
        rgb = None
        if f is not None and f.fill_type == "solid" and f.fgColor is not None:
            rgb = f.fgColor.rgb
        items.append(f"{cell.coordinate}={cell.value!r}{'[黄:' + str(rgb) + ']' if rgb else ''}")
    L.append(f"  {a}")
    L.append("    " + " | ".join(items))
L.append("")
L.append("=== 应用表 判定单元格（值 / 填充色）===")
for r in range(14, 25):
    a = ws.cell(row=r, column=1).value
    items = []
    for c in [2, 3, 4, 6, 7, 8]:
        cell = ws.cell(row=r, column=c)
        f = cell.fill
        rgb = None
        if f is not None and f.fill_type == "solid" and f.fgColor is not None:
            rgb = f.fgColor.rgb
        items.append(f"{cell.coordinate}={cell.value!r}{'[黄:' + str(rgb) + ']' if rgb else ''}")
    L.append(f"  {str(a):<26} " + " | ".join(items))
L.append("")
L.append("A2 = " + repr(ws.cell(row=2, column=1).value))
L.append("A12 = " + repr(ws.cell(row=12, column=1).value))
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
