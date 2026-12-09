# -*- coding: utf-8 -*-
"""弹出新版 TaskEditor 并用 PrintWindow 截图（不依赖 PIL），验证界面显示完整"""
import ctypes
import io
import os
import struct
import sys
import traceback
import zlib

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
OUT = os.path.join(WS, "tools", "dlg_shot.txt")
PNG = os.path.join(WS, "tools", "dlg_shot.png")

try:                                   # DPI 感知（与主程序一致）
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def w(s=""):
    with io.open(OUT, "a", encoding="utf-8") as f:
        f.write(str(s) + "\n")


io.open(OUT, "w", encoding="utf-8").write("")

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
    """rgb: 每行 W*3 字节的 RGB 像素"""
    raw = b"".join(b"\x00" + rgb[i * W * 3:(i + 1) * W * 3] for i in range(H))

    def chunk(t, d):
        c = t + d
        return struct.pack(">I", len(d)) + c + struct.pack(">I", zlib.crc32(c) & 0xffffffff)
    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    with io.open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", ihdr))
        f.write(chunk(b"IDAT", zlib.compress(raw, 6)))
        f.write(chunk(b"IEND", b""))


def grab_hwnd(hwnd, path):
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    W, H = rect.right - rect.left, rect.bottom - rect.top
    if W <= 0 or H <= 0:
        return False, (W, H)
    hdc = user32.GetWindowDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, W, H)
    gdi32.SelectObject(mem, bmp)
    user32.PrintWindow(hwnd, mem, 2)          # PW_RENDERFULLCONTENT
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
        b_ch = line[0::3]
        r_ch = line[2::3]
        line[0::3] = r_ch                     # BGR -> RGB
        line[2::3] = b_ch
        out += line
    write_png(path, W, H, bytes(out))
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)
    return True, (W, H)


def _walk_all(w):
    out = [w]
    try:
        for c in w.winfo_children():
            out += _walk_all(c)
    except Exception:
        pass
    return out


def main():
    import weekly_load_report as m
    import tkinter as tk
    from tkinter import ttk
    root = tk.Tk()
    root.geometry("200x60+10+10")          # 不 withdraw：transient 窗口才能正常映射

    SCHEMA = {"fields": {
        "巡检日期": {"id": "fldD", "type": 5, "options": []},
        "巡检内容": {"id": "fldC", "type": 3,
                     "options": [{"name": "调度压力峰值(%)", "id": "optA"},
                                 {"name": "定时调度任务", "id": "optB"}]},
        "巡检结果": {"id": "fldR", "type": 1, "options": []},
        "异常详情": {"id": "fldX", "type": 1, "options": []},
        "处理措施": {"id": "fldP", "type": 1, "options": []},
        "耗时(秒)": {"id": "fldN", "type": 2, "options": []},
        "附件": {"id": "fldF", "type": 17, "options": []},
    }, "options": {"调度压力峰值(%)": "optA", "定时调度任务": "optB"}}
    URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
           "?table=tblTEST123&view=vewTEST")

    dlg = m.TaskEditor(root, None)
    dlg.on_parsed(SCHEMA, URL, "tblTEST123")
    force = os.environ.get("DLG_GEOM")
    if force:
        dlg.geometry(force)

    def shot():
        try:
            dlg.update_idletasks()
            w("geometry(): " + dlg.geometry())
            w("屏幕(逻辑): %dx%d  DPI 缩放感知已开" % (
                dlg.winfo_screenwidth(), dlg.winfo_screenheight()))
            w("位置: %d,%d  尺寸: %dx%d" % (
                dlg.winfo_rootx(), dlg.winfo_rooty(),
                dlg.winfo_width(), dlg.winfo_height()))
            w("字段区需要高度: %d  canvas 高: %d" % (
                dlg.f_inner.winfo_reqheight(), dlg.f_canvas.winfo_height()))
            # 布局诊断
            lf = dlg.lb.master
            rf = dlg.row_lbl.master
            w("诊断: body=%dx%d lf_req=%d lb_req=%dx%d rf=%dx%d inner_req=%dx%d" % (
                lf.master.winfo_width(), lf.master.winfo_height(),
                lf.winfo_reqwidth(), dlg.lb.winfo_reqwidth(), dlg.lb.winfo_reqheight(),
                rf.winfo_width(), rf.winfo_height(),
                dlg.f_inner.winfo_reqwidth(), dlg.f_inner.winfo_reqheight()))
            btns = [(c.cget("text"), c.winfo_reqwidth()) for c in lf.winfo_children()
                    if isinstance(c, ttk.Frame)
                    for c in c.winfo_children() if isinstance(c, ttk.Button)]
            w("按钮宽度: %s" % btns)
            # 滚轮自测：字段区 + 悬停在输入框上
            try:
                b4 = str(dlg.f_canvas.yview())
                dlg.f_canvas.event_generate("<MouseWheel>", delta=-120)
                dlg.update()
                af = str(dlg.f_canvas.yview())
                w("滚轮(画布上): %s → %s" % (b4, af))
                ent = None
                for _n, e in dlg._rows.items():
                    if e["vars"].get("val") is not None:
                        ent = e
                        break
                w("滚轮树绑定: 字段区控件数 %d，已绑 <MouseWheel> 的 = %d" % (
                    len(_walk_all(dlg.f_inner)),
                    sum(1 for x in _walk_all(dlg.f_inner) if x.bind("<MouseWheel>"))))
            except Exception as ex:
                w("滚轮自测异常: %r" % ex)
            hwnd = user32.GetParent(dlg.winfo_id()) or dlg.winfo_id()
            ok, wh = grab_hwnd(hwnd, PNG)
            w("PrintWindow: ok=%s 尺寸=%s" % (ok, wh))
        except Exception:
            w("❌ 截图异常：")
            w(traceback.format_exc())
        finally:
            root.destroy()

    root.after(900, shot)
    root.mainloop()
    w("DONE")


try:
    main()
except Exception:
    w("❌ 异常：")
    w(traceback.format_exc())
import os as _os
_os._exit(0)
