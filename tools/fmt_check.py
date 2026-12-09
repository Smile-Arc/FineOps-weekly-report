# -*- coding: utf-8 -*-
"""看用户周报里「调度压力」等应用指标行的当前值与单元格数字格式"""
import io
import os
import re
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
import weekly_load_report as m          # noqa: E402

from openpyxl import load_workbook      # noqa: E402

desk = m._desktop()
OUT = os.path.join(WS, "tools", "fmt_check.txt")
L = [f"桌面: {desk}"]
cands = [f for f in os.listdir(desk) if f.lower().endswith(".xlsx") and "周报" in f
         and not f.startswith("~$")]
L.append("周报文件: " + "、".join(cands[:6]))
if not cands:
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("no-file")
    raise SystemExit(1)
src = os.path.join(desk, sorted(cands)[-1])
L.append(f"检查: {src}")
wb = load_workbook(src)
ws = wb[m.SHEET]
L.append(f"sheet={m.SHEET}")
L.append("\n=== 应用指标区：行名 / 值 / 数字格式（BI 值列=2, FR 值列=6）===")
for row in range(12, 26):
    label = ws.cell(row=row, column=1).value
    if not label:
        continue
    cv = ws.cell(row=row, column=2)
    cw = ws.cell(row=row, column=6)
    L.append(f"  r{row} {str(label)[:18]:<20} BI值={cv.value!r} fmt={cv.number_format!r} | "
             f"FR值={cw.value!r} fmt={cw.number_format!r}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
