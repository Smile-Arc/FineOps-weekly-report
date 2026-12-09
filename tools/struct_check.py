# -*- coding: utf-8 -*-
import io, os, ctypes, importlib.util, traceback

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS, "tools", "struct_check.txt")
buf = []
def w(*a):
    buf.append(" ".join(str(x) for x in a))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf))

try:
    spec = importlib.util.spec_from_file_location("wlr", os.path.join(WS, "weekly_load_report.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    w("模块导入成功")

    # 结构体大小校验：64 位下 OPENFILENAMEW 应为 152 字节
    from ctypes import wintypes
    import ctypes as C

    class OFN(C.Structure):
        _fields_ = [
            ("lStructSize", wintypes.DWORD), ("hwndOwner", wintypes.HWND),
            ("hInstance", wintypes.HINSTANCE), ("lpstrFilter", wintypes.LPCWSTR),
            ("lpstrCustomFilter", wintypes.LPWSTR), ("nMaxCustFilter", wintypes.DWORD),
            ("nFilterIndex", wintypes.DWORD), ("lpstrFile", wintypes.LPWSTR),
            ("nMaxFile", wintypes.DWORD), ("lpstrFileTitle", wintypes.LPWSTR),
            ("nMaxFileTitle", wintypes.DWORD), ("lpstrInitialDir", wintypes.LPCWSTR),
            ("lpstrTitle", wintypes.LPCWSTR), ("Flags", wintypes.DWORD),
            ("nFileOffset", wintypes.WORD), ("nFileExtension", wintypes.WORD),
            ("lpstrDefExt", wintypes.LPCWSTR), ("lCustData", C.c_ssize_t),
            ("lpfnHook", C.c_void_p), ("lpTemplateName", wintypes.LPCWSTR),
            ("pvReserved", C.c_void_p), ("dwReserved", wintypes.DWORD),
            ("FlagsEx", wintypes.DWORD),
        ]
    size = C.sizeof(OFN)
    w(f"OPENFILENAMEW sizeof = {size}  (64位应为 152)  -> {'正确' if size == 152 else '异常!'}")
    w(f"指针宽度 = {C.sizeof(C.c_void_p)*8} 位")
    w(f"comdlg32 可加载 = {bool(C.windll.comdlg32)}")

    # 阈值快照读写
    from openpyxl import load_workbook
    src = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写.xlsx"
    t = m.read_thresholds(load_workbook(src)[m.SHEET])
    w("")
    w("read_thresholds 结果:")
    w("  header: " + str({k: str(v)[:38] for k, v in t["header"].items()}))
    w("  notes keys: " + str(list(t["notes"].keys())))
    w("  _brief: " + m._brief(t))
except Exception:
    w("FATAL:\n" + traceback.format_exc())
