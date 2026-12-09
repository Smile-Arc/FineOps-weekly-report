# -*- coding: utf-8 -*-
"""把 aTrust 定位 + 环境检查代码块插入 weekly_load_report.py"""
import io
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, os.path.join(WS, "tools"))
from _env_block import BLOCK_C      # noqa: E402

SRC = os.path.join(WS, "weekly_load_report.py")
t = io.open(SRC, encoding="utf-8").read()
orig = len(t)

marker = "# ============================== 指标口径 =============================="
assert t.count(marker) == 1, t.count(marker)
assert "def find_atrust(" not in t, "已插入过"
t = t.replace(marker, BLOCK_C.strip() + "\n\n\n" + marker)

io.open(SRC, "w", encoding="utf-8").write(t)
print(f"ok: {orig} → {len(t)}")

import py_compile
try:
    py_compile.compile(SRC, doraise=True)
    print("compile OK")
except Exception as ex:
    print("compile FAIL:", ex)
