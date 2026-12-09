# -*- coding: utf-8 -*-
import io, os, glob, datetime
import openpyxl

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\final.txt"
L = []
L.append("=== 桌面上的周报文件 ===")
for f in sorted(glob.glob(r"C:\Users\Smile_Arc\Desktop\2026-W37-周报*")):
    st = os.stat(f)
    L.append(f"  {os.path.basename(f):<56} {st.st_size:>8}  {datetime.datetime.fromtimestamp(st.st_mtime):%H:%M:%S}")

p = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写.xlsx"
wb = openpyxl.load_workbook(p)
ws = wb["负载情况"]
L.append("")
L.append("=== 最终文件检查 ===")
L.append(f"  sheets = {wb.sheetnames}")
L.append(f"  A2  = {ws.cell(row=2,column=1).value!r}")
L.append(f"  A12 = {ws.cell(row=12,column=1).value!r}")
L.append("  值: " + " | ".join(f"{ws.cell(row=5,column=c).coordinate}={ws.cell(row=5,column=c).value!r}" for c in range(2, 15)))
L.append("  阈值(G3:N3):")
for c in range(7, 15):
    L.append(f"     {ws.cell(row=3,column=c).coordinate} = {ws.cell(row=3,column=c).value!r}")
L.append("  应用行名: " + " / ".join(str(ws.cell(row=r, column=1).value) for r in range(14, 25)))
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
