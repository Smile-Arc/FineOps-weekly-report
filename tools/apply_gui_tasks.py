# -*- coding: utf-8 -*-
"""把 GUI 改造（④/⑥ 区块、处理函数、任务编辑器类）应用到 weekly_load_report.py"""
import io
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, os.path.join(WS, "tools"))
from _gui_block import NEW_UI, NEW_HANDLERS, TASK_EDITOR     # noqa: E402

SRC = os.path.join(WS, "weekly_load_report.py")
t = io.open(SRC, encoding="utf-8").read()
orig = len(t)

# ---------- 1. 替换 ④⑤⑥ 区块 ----------
a0 = t.find('            lf4 = ttk.LabelFrame(root, text="④ 网络异常自动拉起 aTrust")')
a1 = t.find('            lf5 = ttk.LabelFrame(root, text="日志")')
assert a0 > 0 and a1 > a0, (a0, a1)
assert "e_fs_bi" in t[a0:a1]
t = t[:a0] + NEW_UI + t[a1:]

# ---------- 2. 替换处理函数 ----------
b0 = t.find("        def test_feishu(self):")
b1 = t.find("        def make_shortcut(self):")
assert b0 > 0 and b1 > b0, (b0, b1)
t = t[:b0] + NEW_HANDLERS + t[b1:]

# ---------- 3. 插入任务编辑器类（App 之前） ----------
c0 = t.find("    App().mainloop()")
assert c0 > 0
t = t[:c0] + TASK_EDITOR + t[c0:]

io.open(SRC, "w", encoding="utf-8").write(t)
print(f"ok: {orig} → {len(t)}")
import py_compile
try:
    py_compile.compile(SRC, doraise=True)
    print("compile OK")
except Exception as ex:
    print("compile FAIL:", ex)
