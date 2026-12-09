# -*- coding: utf-8 -*-
import io
import openpyxl

p = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写.xlsx"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\dump_thresholds.txt"
wb = openpyxl.load_workbook(p)
ws = wb["负载情况"]
L = [f"SHEETS: {wb.sheetnames}", ""]
L.append("=== 行3 表头（服务器阈值在这里）===")
for c in range(1, 15):
    v = ws.cell(row=3, column=c).value
    if v is not None:
        L.append(f"  {ws.cell(row=3,column=c).coordinate} = {v!r}")
L.append("")
L.append("=== 行13 表头 ===")
for c in range(1, 10):
    v = ws.cell(row=13, column=c).value
    if v is not None:
        L.append(f"  {ws.cell(row=13,column=c).coordinate} = {v!r}")
L.append("")
L.append("=== 服务器数据行 4-10（列 A-F + G-N 判定）===")
for r in range(4, 11):
    vals = [f"{ws.cell(row=r,column=c).coordinate}={ws.cell(row=r,column=c).value!r}" for c in range(1, 15)]
    L.append("  " + " | ".join(vals))
L.append("")
L.append("=== 应用行 14-24 的 备注列 E/I ===")
for r in range(14, 25):
    L.append(f"  A={ws.cell(row=r,column=1).value!r:<32} E={ws.cell(row=r,column=5).value!r:<28} I={ws.cell(row=r,column=9).value!r}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
