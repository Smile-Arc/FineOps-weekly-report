# -*- coding: utf-8 -*-
"""看应用指标各行「备注」列的阈值文本 + 解析结果 + 当前值，核对预警判定口径"""
import io
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
import weekly_load_report as m          # noqa: E402
from openpyxl import load_workbook      # noqa: E402

OUT = os.path.join(WS, "tools", "note_check.txt")
L = []
desk = m._desktop()
cands = sorted(f for f in os.listdir(desk) if f.lower().endswith(".xlsx") and "周报" in f
               and not f.startswith("~$"))
src = os.path.join(desk, cands[-1])
wb = load_workbook(src)
ws = wb[m.SHEET]
L.append(f"文件: {src}")
L.append("行名 | BI备注(E列) | 解析 | BI值 | 现值>阈值? | FR备注(I列) | 解析 | FR值")
for row in range(14, 26):
    label = ws.cell(row=row, column=1).value
    if not label:
        continue
    e = ws.cell(row=row, column=5).value
    i = ws.cell(row=row, column=9).value
    biv = ws.cell(row=row, column=2).value
    frv = ws.cell(row=row, column=6).value
    pw, ps = m.parse_note(e)
    qw, qs = m.parse_note(i)
    def cmp(v, th):
        try:
            return f"{v}>{th}={'是' if float(v) > float(th) else '否'}" if th is not None else "无阈值"
        except Exception as ex:
            return f"比较失败({ex})"
    L.append(f"{str(label)[:16]:<18} | {str(e)[:22]!r:<24} 解析={(pw, ps)} | {biv!r} | "
             f"{cmp(biv, pw)} | {str(i)[:22]!r:<24} 解析={(qw, qs)} | {frv!r}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
