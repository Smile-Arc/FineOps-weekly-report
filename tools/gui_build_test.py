# -*- coding: utf-8 -*-
"""用 build314（带 tkinter）构造 GUI：验证滚动容器、自适应尺寸、控件齐全"""
import io, os, subprocess

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
PY = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\build314\Scripts\python.exe"
OUT = os.path.join(WS, "tools", "gui_build_test.txt")

CHILD = os.path.join(WS, "tools", "_gui_child.py")
io.open(CHILD, "w", encoding="utf-8").write('''
# -*- coding: utf-8 -*-
import os, sys, importlib.util, traceback
WS = r"__WS__"
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
spec = importlib.util.spec_from_file_location("wlr", os.path.join(WS, "weekly_load_report.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.load_config()
import tkinter as tk
orig_mainloop = tk.Tk.mainloop

def walk(w, depth=0):
    out = []
    try:
        for c in w.winfo_children():
            out.append((depth, c.winfo_class(), getattr(c, "cget", lambda k: "")("text")
                        if c.winfo_class() in ("TLabelframe", "TButton", "TCheckbutton") else ""))
            out += walk(c, depth + 1)
    except Exception:
        pass
    return out

def fake_mainloop(self, *a, **k):
    try:
        self.update_idletasks()
        info = []
        info.append(f"几何: {self.winfo_width()}x{self.winfo_height()}  屏幕: {self.winfo_screenwidth()}x{self.winfo_screenheight()}")
        info.append(f"屏幕适配: 窗口高度<=屏幕高度-100 = {self.winfo_height() <= self.winfo_screenheight()-100}")
        info.append(f"有滚动画布 canvas: {hasattr(self, 'canvas')}")
        if hasattr(self, "canvas"):
            sr = self.canvas.cget("scrollregion")
            info.append(f"scrollregion: {sr!r}  可滚动={bool(sr)}")
            info.append(f"纵向滚动条: {hasattr(self.canvas, 'yview')}")
        rows = walk(self)
        lfs = [t for _d, c, t in rows if c == "TLabelframe"]
        btns = [t for _d, c, t in rows if c == "TButton"]
        info.append(f"LabelFrame {len(lfs)} 个: {lfs}")
        info.append(f"按钮 {len(btns)} 个: {btns}")
        info.append("有日志框: " + str(any(c == "Text" for _d, c, _t in rows)))
        print("GUI_OK")
        for line in info:
            print("  " + line)
    except Exception:
        print("GUI_INSPECT_FAIL"); traceback.print_exc()
    finally:
        self.destroy()

tk.Tk.mainloop = fake_mainloop
try:
    m.gui_main()
except Exception:
    print("GUI_FAIL:")
    traceback.print_exc()
    sys.exit(1)
'''.replace("__WS__", WS))

L = []
env = dict(os.environ); env["PYTHONIOENCODING"] = "utf-8"; env["PYTHONUTF8"] = "1"
try:
    r = subprocess.run([PY, CHILD], capture_output=True, timeout=90, env=env)
    txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", errors="replace")
    L.append(txt.strip())
    L.append(f"rc={r.returncode}")
except Exception as e:
    L.append(f"异常 {type(e).__name__}: {e}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
