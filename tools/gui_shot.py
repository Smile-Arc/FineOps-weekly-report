# -*- coding: utf-8 -*-
"""构造主界面（含 4 个任务）并截图，确认任务表右侧列完整可见"""
import ctypes
import importlib.util
import io
import os
import struct
import sys
import traceback
import zlib

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
OUT = os.path.join(WS, "tools", "gui_shot.txt")
PNG = os.path.join(WS, "tools", "gui_shot.png")
CFG = os.path.join(WS, "config.json")

TASKS = [
    {"id": "legacy-bi", "name": "帆软BI 每日巡检", "enabled": True,
     "base_url": "https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
                 "?table=tblbt94FOkP4EXAC&view=vew0iTB998",
     "records": [{"name": "a", "values": {}}, {"name": "b", "values": {}},
                 {"name": "c", "values": {}}]},
    {"id": "legacy-fr", "name": "帆软Report 每日巡检", "enabled": True,
     "base_url": "https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
                 "?table=tblNNgmytPgk2OFD&view=vew0iTB998",
     "records": [{"name": "a", "values": {}}, {"name": "b", "values": {}}]},
    {"id": "t1", "name": "新任务", "enabled": True,
     "base_url": "https://szlanyou.feishu.cn/base/KE3NbpOK6aTP29sj6zuc8yPpnh"
                 "?table=tbl3px2pUly8cxXU&view=vew71rdSfj",
     "records": [{"name": "a", "values": {}}]},
    {"id": "t2", "name": "新任务", "enabled": True,
     "base_url": "https://dongfengyipai.feishu.cn/base/OHNibmyCha2SuPspBFHcU54mnWg"
                 "?table=tblyFqy2NWQJJKKv&view=vewKfUFqwm",
     "records": [{"name": "a", "values": {}}]},
]

BAK = io.open(CFG, encoding="utf-8").read() if os.path.exists(CFG) else None
try:
    base = {"host": "http://10.0.0.10", "username": "admin", "password": "x",
            "feishu_tasks": TASKS}
    io.open(CFG, "w", encoding="utf-8").write(__import__("json").dumps(base, ensure_ascii=False))

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    class BMIH(ctypes.Structure):
        _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_long),
                    ("biHeight", ctypes.c_long), ("biPlanes", ctypes.c_uint16),
                    ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32)]

    def write_png(path, W, H, rgb):
        raw = b"".join(b"\x00" + rgb[i * W * 3:(i + 1) * W * 3] for i in range(H))

        def chunk(t, d):
            c = t + d
            return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c) & 0xffffffff)
        with io.open(path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")
            f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)))
            f.write(chunk(b"IDAT", zlib.compress(raw, 6)))
            f.write(chunk(b"IEND", b""))

    def grab(hwnd, path):
        r = RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        W, H = r.right - r.left, r.bottom - r.top
        hdc = user32.GetWindowDC(hwnd)
        mem = gdi32.CreateCompatibleDC(hdc)
        bmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
        gdi32.SelectObject(mem, bmp)
        user32.PrintWindow(hwnd, mem, 2)
        bmi = BMIH()
        bmi.biSize = ctypes.sizeof(BMIH)
        bmi.biWidth, bmi.biHeight = W, -H
        bmi.biPlanes, bmi.biBitCount = 1, 24
        row = (W * 3 + 3) // 4 * 4
        buf = ctypes.create_string_buffer(row * H)
        gdi32.GetDIBits(mem, bmp, 0, H, buf, ctypes.byref(bmi), 0)
        out = bytearray()
        raw = buf.raw
        for y in range(H):
            line = bytearray(raw[y * row: y * row + W * 3])
            b = line[0::3]
            rr = line[2::3]
            line[0::3] = rr
            line[2::3] = b
            out += line
        write_png(path, W, H, bytes(out))
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(hwnd, hdc)
        return W, H

    spec = importlib.util.spec_from_file_location("wlr", os.path.join(WS, "weekly_load_report.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    import tkinter as tk

    L = []

    def fake(self, *a, **k):
        try:
            self.update_idletasks()
            self.update()
            # 滚到底：让任务列表整块进入可视区
            try:
                self.canvas.yview_moveto(1.0)
                self.update()
                self.update_idletasks()
            except Exception as ex:
                L.append("滚动失败: %s" % ex)
            L.append("窗口 %dx%d  内容 scrollregion=%s" % (
                self.winfo_width(), self.winfo_height(),
                self.canvas.cget("scrollregion") if hasattr(self, "canvas") else "n/a"))
            hwnd = user32.GetParent(self.winfo_id()) or self.winfo_id()
            L.append("截图尺寸: %s" % (grab(hwnd, PNG),))
            L.append("截图: %s" % PNG)
        except Exception:
            L.append("❌ " + traceback.format_exc())
        finally:
            self.destroy()

    tk.Tk.mainloop = fake
    m.gui_main()
except Exception:
    L = [traceback.format_exc()]
finally:
    try:
        if BAK is None:
            if os.path.exists(CFG):
                os.remove(CFG)
        else:
            io.open(CFG, "w", encoding="utf-8").write(BAK)
    except Exception:
        pass
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
