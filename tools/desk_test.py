# -*- coding: utf-8 -*-
import io, os, sys
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01")
import weekly_load_report as m
import datetime as dt

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\desk_test.txt"
L = []

# 1) 桌面动态解析
d = m._desktop()
L.append(f"_desktop() = {d}  存在={os.path.isdir(d)}")

# 2) 输出文件建议路径（应落在桌面）
s = dt.datetime(2026, 9, 7); e = dt.datetime(2026, 9, 13, 23, 59, 59)
out = m.suggest_output(r"C:\任意\路径\模板.xlsx", s, e)
L.append(f"suggest_output = {out}")
L.append(f"  在桌面下: {os.path.dirname(out) == d}")

# 3) 快捷方式真实创建
ok, info = m.create_desktop_shortcut()
L.append(f"create_desktop_shortcut: ok={ok}")
L.append(f"  info = {info}")
lnk = os.path.join(d, "FineOps周报填报.lnk")
L.append(f"  lnk 存在: {os.path.exists(lnk)}  大小={os.path.getsize(lnk) if os.path.exists(lnk) else '-'}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
