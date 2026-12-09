# -*- coding: utf-8 -*-
"""诊断：msedge 进程在吗？CDP 活着吗？有没有可见窗口？"""
import ctypes
import io
import json
import socket
import subprocess
import urllib.request

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\win_diag.txt"
L = []

# 1) msedge 进程
r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq msedge.exe", "/FO", "CSV"],
                   capture_output=True, timeout=30)
lines = r.stdout.decode("gbk", errors="replace").strip().splitlines()
pids = []
for ln in lines[1:]:
    parts = [x.strip('"') for x in ln.split('","')]
    if len(parts) >= 2 and parts[1].isdigit():
        pids.append(int(parts[1]))
L.append(f"msedge.exe 进程数: {len(pids)}  PID: {pids[:10]}")

# 2) CDP 端口
def cdp_ok(port):
    s = socket.socket()
    s.settimeout(2)
    try:
        s.connect(("127.0.0.1", port))
        s.close()
        return True
    except Exception:
        return False
L.append(f"CDP 9333 端口存活: {cdp_ok(9333)}")

# 3) 可见窗口枚举（按 PID）
user32 = ctypes.windll.user32
EnumWindows = user32.EnumWindows
WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
found = []
@WNDENUMPROC
def cb(hwnd, _):
    pid = ctypes.c_uint()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value in pids and user32.IsWindowVisible(hwnd):
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        if buf.value.strip():
            found.append((pid.value, buf.value[:60]))
    return True
EnumWindows(cb, None)
L.append(f"msedge 的可见窗口: {len(found)}")
for pid, t in found:
    L.append(f"  pid={pid}  {t}")

# 4) 当前桌面会话信息
L.append(f"当前控制台会话进程示例: explorer 可见性略")

# 5) CDP 页面列表
if cdp_ok(9333):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:9333/json", timeout=5) as rr:
            tabs = json.loads(rr.read().decode())
        for t in tabs:
            if t.get("type") == "page":
                L.append(f"  页面: {t.get('title','')[:40]}  {t.get('url','')[:80]}")
    except Exception as ex:
        L.append(f"  CDP 列页面失败: {ex}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
