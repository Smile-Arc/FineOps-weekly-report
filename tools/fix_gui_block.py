# -*- coding: utf-8 -*-
"""修掉上一次转义错误导致的坏 UI 区块，并补 v_fs_dry 的配置回填"""
import io
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, os.path.join(WS, "tools"))
from _gui_block import NEW_UI      # noqa: E402

SRC = os.path.join(WS, "weekly_load_report.py")
t = io.open(SRC, encoding="utf-8").read()

a0 = t.find('            lf4 = ttk.LabelFrame(root, text="④ aTrust 与环境检查")')
a1 = t.find('            lf5 = ttk.LabelFrame(root, text="日志")')
assert a0 > 0 and a1 > a0, (a0, a1)
t = t[:a0] + NEW_UI + t[a1:]

old = '''            self.v_fs.set(bool(cfg.get("feishu_enable")))
            self.tasks = load_tasks(cfg)'''
new = '''            self.v_fs.set(bool(cfg.get("feishu_enable")))
            self.v_fs_dry.set(bool(cfg.get("feishu_dry_run")))
            self.tasks = load_tasks(cfg)'''
assert t.count(old) == 1
t = t.replace(old, new)

io.open(SRC, "w", encoding="utf-8").write(t)
print("ok", len(t))
import py_compile
try:
    py_compile.compile(SRC, doraise=True)
    print("compile OK")
except Exception as ex:
    print("compile FAIL:", ex)
