# -*- coding: utf-8 -*-
"""把任务模型代码块插入 weekly_load_report.py"""
import io
import os
import re
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, os.path.join(WS, "tools"))
from _tasks_block import BLOCK_A, BLOCK_B      # noqa: E402

SRC = os.path.join(WS, "weekly_load_report.py")
t = io.open(SRC, encoding="utf-8").read()
orig_len = len(t)

# ---------- 1. 替换 add_records 方法 ----------
a_start = t.find("    def add_records(self, env: str, day, rows, dry=False):")
a_end = t.find("def _b36(n):", a_start)
assert a_start > 0 and a_end > a_start, (a_start, a_end)
old_a = t[a_start:a_end]
assert "AddRecordsV2" in old_a and len(old_a) < 9000, len(old_a)
t = t[:a_start] + BLOCK_A + "\n\n" + t[a_end:]

# ---------- 2. 替换 push_inspection_web + undo_inspection_web ----------
b_start = t.find("def push_inspection_web(cfg, day, pressures, dry=False):")
b_end = t.find("def ledger_read_day(ledger, key):", b_start)
assert b_start > 0 and b_end > b_start, (b_start, b_end)
old_b = t[b_start:b_end]
assert "def undo_inspection_web" in old_b, "旧块里应有 undo_inspection_web"
t = t[:b_start] + BLOCK_B.strip() + "\n\n\n" + t[b_end:]

io.open(SRC, "w", encoding="utf-8").write(t)
print(f"ok: {orig_len} → {len(t)} 字符")

# 语法检查
import py_compile
try:
    py_compile.compile(SRC, doraise=True)
    print("compile OK")
except Exception as ex:
    print("compile FAIL:", ex)
