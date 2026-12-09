# -*- coding: utf-8 -*-
import io
import openpyxl

p = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写_191059.xlsx"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\verify.txt"
wb = openpyxl.load_workbook(p)
L = ["SHEETS: " + str(wb.sheetnames), ""]
ws = wb["负载情况"]
for r in range(1, 25):
    vals = [f"{c.coordinate}={c.value!r}" for c in ws[r] if c.value is not None]
    if vals:
        L.append(" | ".join(vals))
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
