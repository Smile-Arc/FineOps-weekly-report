# -*- coding: utf-8 -*-
"""把指定文件移入 Windows 回收站（SHFileOperationW + FOF_ALLOWUNDO）"""
import ctypes
import io
import os
import sys
from ctypes import wintypes


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


FO_DELETE = 3
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400


def recycle(paths):
    op = SHFILEOPSTRUCTW()
    op.wFunc = FO_DELETE
    op.pFrom = "\0".join(os.path.abspath(p) for p in paths) + "\0\0"
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return res, bool(op.fAnyOperationsAborted)


if __name__ == "__main__":
    OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\recycle.txt"
    targets = sys.argv[1:]
    L = []
    for t in targets:
        L.append(f"{'存在' if os.path.exists(t) else '不存在'}  {t}")
    existing = [t for t in targets if os.path.exists(t)]
    if existing:
        res, aborted = recycle(existing)
        L.append("")
        L.append(f"SHFileOperationW 返回码 = {res}（0=成功）, 被中止={aborted}")
        for t in existing:
            L.append(f"  删除后是否还存在: {os.path.exists(t)}  <- {os.path.basename(t)}")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("ok")
