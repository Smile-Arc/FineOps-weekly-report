
# -*- coding: utf-8 -*-
import importlib.util, os, sys
WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
spec = importlib.util.spec_from_file_location("wlr", os.path.join(WS, "weekly_load_report.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
print("CHILD: calling dialog", flush=True)
p = m._win_open_dialog("冒烟测试 - 3秒后自动关闭", os.path.expanduser("~\\Desktop"))
print("CHILD: returned", repr(p), flush=True)
