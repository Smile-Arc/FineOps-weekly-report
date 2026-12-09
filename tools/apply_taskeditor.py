# -*- coding: utf-8 -*-
"""把 weekly_load_report.py 里的 TaskEditor 类替换为新版（就地逐字段编辑）"""
import io
import os
import py_compile

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
SRC = os.path.join(WS, "weekly_load_report.py")
CLS = os.path.join(WS, "tools", "_taskeditor_cls.py")

new = io.open(CLS, encoding="utf-8").read().rstrip("\n") + "\n"
t = io.open(SRC, encoding="utf-8").read()

start = t.find("    class TaskEditor(tk.Toplevel):")
end = t.find("    class SimplePrompt(tk.Toplevel):", start)
assert start > 0 and end > start, (start, end)

t = t[:start] + new + t[end:]
io.open(SRC, "w", encoding="utf-8").write(t)

try:
    py_compile.compile(SRC, doraise=True)
    print("replace OK + compile OK")
except Exception as ex:
    print("compile FAIL:", ex)
