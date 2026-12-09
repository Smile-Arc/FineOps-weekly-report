# -*- coding: utf-8 -*-
"""测量主界面内容宽度：找出 reqwidth 最大的控件（定位横向溢出来源）"""
import io
import importlib.util
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
OUT = os.path.join(WS, "tools", "width_diag.txt")

import tkinter as tk  # noqa: E402
from tkinter import ttk  # noqa: E402

spec = importlib.util.spec_from_file_location("wlr", os.path.join(WS, "weekly_load_report.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.load_config()

L = []


def walk(w, depth=0, path=""):
    out = []
    try:
        for i, c in enumerate(w.winfo_children()):
            p = path + "/" + c.winfo_class()
            txt = ""
            try:
                if c.winfo_class() in ("TLabel", "TButton", "TCheckbutton", "TLabelframe"):
                    txt = str(c.cget("text"))[:28]
            except Exception:
                pass
            wd = 0
            try:
                wd = c.winfo_reqwidth()
            except Exception:
                pass
            out.append((wd, p, txt, depth))
            out += walk(c, depth + 1, p)
    except Exception:
        pass
    return out


orig = tk.Tk.mainloop


def fake(self, *a, **k):
    try:
        self.update_idletasks()
        items = walk(self)
        items.sort(key=lambda x: -x[0])
        L.append("窗口: %dx%d  内容 reqwidth=%d" % (
            self.winfo_width(), self.winfo_height(), self.winfo_reqwidth()))
        L.append("最宽的前 18 个控件：")
        for wd, p, txt, d in items[:18]:
            L.append("  %5d  %s%s  %s" % (wd, "  " * min(d, 4), p, txt))
        # 各顶层区块宽度
        L.append("\n顶层区块：")
        for c in self.winfo_children():
            if c.winfo_class() == "Canvas":
                continue
            L.append("  %5d  %s" % (c.winfo_reqwidth(), c.winfo_class()))
    except Exception:
        import traceback
        L.append(traceback.format_exc())
    finally:
        self.destroy()


tk.Tk.mainloop = fake
try:
    m.gui_main()
except Exception:
    import traceback
    L.append("GUI_FAIL:\n" + traceback.format_exc())

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
