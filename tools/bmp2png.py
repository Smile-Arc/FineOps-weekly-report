# -*- coding: utf-8 -*-
"""BMP -> PNG（用 tkinter 自带的 PhotoImage 读 BMP，再写 PNG——tk 8.6 支持 PNG 写出）"""
import io
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
SRC = os.path.join(WS, "tools", "dlg_shot.bmp")
DST = os.path.join(WS, "tools", "dlg_shot.png")

try:
    import tkinter as tk
    root = tk.Tk()
    root.withdraw()
    img = tk.PhotoImage(file=SRC)          # tk 8.6 可直接读 BMP/ PNG / GIF
    img.write(DST, format="png")
    root.destroy()
    io.open(os.path.join(WS, "tools", "bmp2png.txt"), "w", encoding="utf-8").write(
        "OK %dx%d -> %s" % (img.width(), img.height(), DST))
except Exception as ex:
    import traceback
    io.open(os.path.join(WS, "tools", "bmp2png.txt"), "w", encoding="utf-8").write(
        "FAIL " + traceback.format_exc())
print("done")
