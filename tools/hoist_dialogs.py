# -*- coding: utf-8 -*-
"""把 TaskEditor / RuleEditor / SimplePrompt 从 gui_main 内部提到模块级（放在 if _TK_OK: 下）"""
import io
import os

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
SRC = os.path.join(WS, "weekly_load_report.py")
t = io.open(SRC, encoding="utf-8").read()
orig = len(t)

start_marker = "    class TaskEditor(tk.Toplevel):"
end_marker = "    App().mainloop()"
s = t.find(start_marker)
e = t.find(end_marker)
assert s > 0 and e > s, (s, e)
block = t[s:e]
assert "class RuleEditor" in block and "class SimplePrompt" in block, len(block)

# 从 gui_main 里摘掉
t = t[:s] + t[e:]

# 放到图形界面小节之前（顶部加 if _TK_OK:，原缩进不变）
anchor = "# ============================== 图形界面 =============================="
assert t.count(anchor) == 1
t = t.replace(anchor, "if _TK_OK:\n" + block.rstrip() + "\n\n\n" + anchor)

io.open(SRC, "w", encoding="utf-8").write(t)
print(f"ok: {orig} → {len(t)}")
import py_compile
try:
    py_compile.compile(SRC, doraise=True)
    print("compile OK")
except Exception as ex:
    print("compile FAIL:", ex)
