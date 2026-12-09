# -*- coding: utf-8 -*-
"""检查 _gui_block.py 里三个代码块本身是否是合法 Python（外层三引号转义是否正确）"""
import io
import os
import sys
import textwrap

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, os.path.join(WS, "tools"))
import _gui_block as G      # noqa: E402

for name in ("NEW_UI", "NEW_HANDLERS", "TASK_EDITOR"):
    src = textwrap.dedent(getattr(G, name))
    try:
        compile(src, name, "exec")
        print(f"{name}: OK")
    except SyntaxError as e:
        print(f"{name}: ERR line {e.lineno}: {e.msg}")
        lines = src.splitlines()
        for i in range(max(0, e.lineno - 2), min(len(lines), e.lineno + 1)):
            print(f"   {i + 1}: {lines[i][:140]!r}")
