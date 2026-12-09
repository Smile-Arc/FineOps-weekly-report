# -*- coding: utf-8 -*-
"""用构造的超阈值数据验证「是」单元格标黄"""
import io, os, shutil, sys, importlib.util
import openpyxl

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS, "tools", "yellow_test.txt")
SRC = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写.xlsx"
TMP_SRC = os.path.join(WS, "tools", "_t_src.xlsx")
TMP_OUT = os.path.join(WS, "tools", "_t_out.xlsx")
shutil.copyfile(SRC, TMP_SRC)

spec = importlib.util.spec_from_file_location("wlr", os.path.join(WS, "weekly_load_report.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

# 构造：.138 全超阈值；BI 应用指标全超阈值
data = {"servers": {}, "apps": {"BI": {}, "FR": {}}}
for ip, env in m.SERVER_ENV.items():
    hi = ip == "10.136.13.138"
    data["servers"][ip] = {
        "cpu":  {"peak": 95.0 if hi else 10.0, "avg": 90.0 if hi else 5.0},
        "mem":  {"peak": 95.0 if hi else 50.0, "avg": 90.0 if hi else 50.0},
        "disk": {"peak": 90.0 if hi else 10.0, "avg": 90.0 if hi else 10.0},
        "inode": {"peak": 90.0 if hi else 1.0, "avg": 90.0 if hi else 1.0},
    }
for _l, _k, kind, _t in m.APP_METRICS:
    data["apps"]["BI"][_l] = {"kind": kind, "peak": (0.9 if kind != "gc" else 20.0)}
    data["apps"]["FR"][_l] = {"kind": kind, "peak": (0.1 if kind != "gc" else 1.0)}

saved = m.fill(TMP_SRC, TMP_OUT, data, dry=False)

wb = openpyxl.load_workbook(saved)
ws = wb["负载情况"]
L = [f"saved={saved}"]
L.append("")
L.append("=== 构造数据后，带黄色填充的单元格 ===")
for r in range(1, 25):
    for c in range(1, 15):
        cell = ws.cell(row=r, column=c)
        f = cell.fill
        if f is not None and f.fill_type == "solid" and f.fgColor is not None and f.fgColor.rgb:
            L.append(f"  {cell.coordinate} = {cell.value!r}  fill={f.fgColor.rgb}")
L.append("")
L.append("=== 行5(.138) 与 行14-24 的全部判定值 ===")
L.append("  " + " | ".join(f"{ws.cell(row=5,column=c).coordinate}={ws.cell(row=5,column=c).value!r}" for c in range(7, 15)))
for r in range(14, 25):
    L.append(f"  {str(ws.cell(row=r,column=1).value):<24} " +
             " | ".join(f"{ws.cell(row=r,column=c).coordinate}={ws.cell(row=r,column=c).value!r}" for c in (2, 3, 4, 6, 7, 8)))
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
