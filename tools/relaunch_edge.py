# -*- coding: utf-8 -*-
"""1) 解析真实桌面路径（含重定向）2) 重建「启动飞书登记浏览器」快捷方式
3) 用 WMI 脱离会话启动专属 Edge（争取窗口留在用户桌面）4) 轮询 CDP 是否就绪"""
import ctypes
import ctypes.wintypes as wt
import io
import json
import os
import subprocess
import time
import urllib.request

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\relaunch_out.txt"
L = []

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PROFILE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\feishu_profile"
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")


# ---------- 1) 真实桌面 ----------
def desktop_path():
    try:
        buf = ctypes.create_unicode_buffer(260)
        CSIDL_DESKTOP = 0
        if ctypes.windll.shell32.SHGetFolderPathW(None, CSIDL_DESKTOP, None, 0, buf) == 0:
            p = buf.value
            if p and os.path.isdir(p):
                return p, "SHGetFolderPathW"
    except Exception as e:
        L.append(f"SHGetFolderPathW 失败: {e}")
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            v, _ = winreg.QueryValueEx(k, "Desktop")
        v = os.path.expandvars(v)
        if os.path.isdir(v):
            return v, "注册表"
    except Exception as e:
        L.append(f"注册表失败: {e}")
    p = os.path.join(os.path.expanduser("~"), "Desktop")
    return p, "家目录兜底"


desk, how = desktop_path()
L.append(f"桌面路径({how}): {desk}")
try:
    lnks = [f for f in os.listdir(desk) if f.lower().endswith(".lnk")]
    L.append(f"桌面现有快捷方式 {len(lnks)} 个: " + ("、".join(lnks[:12]) if lnks else "无"))
except Exception as e:
    L.append(f"列目录失败: {e}")


# ---------- 2) 重建快捷方式 ----------
def ps_single(s):
    return "'" + s.replace("'", "''") + "'"


args = (f'--user-data-dir="{PROFILE}" --remote-debugging-port=9333 '
        f'--no-first-run --no-default-browser-check "{URL}"')
ps2 = ("$ws = New-Object -ComObject WScript.Shell; "
       "$s = $ws.CreateShortcut(" + ps_single(os.path.join(desk, "启动飞书登记浏览器.lnk")) + "); "
       "$s.TargetPath = " + ps_single(EDGE) + "; "
       "$s.Arguments = " + ps_single(args) + "; "
       "$s.WorkingDirectory = " + ps_single(PROFILE) + "; "
       "$s.IconLocation = " + ps_single(EDGE + ",0") + "; "
       "$s.Save(); "
       "'saved'")
r2 = subprocess.run(["powershell", "-NoProfile", "-Command", ps2], capture_output=True, timeout=60)
L.append("快捷方式: " + r2.stdout.decode("gbk", errors="replace").strip()
         + " 存在=" + str(os.path.exists(os.path.join(desk, "启动飞书登记浏览器.lnk"))))
if r2.stderr:
    L.append("  stderr: " + r2.stderr.decode("gbk", errors="replace")[:300])


# ---------- 3) WMI 脱离会话启动 ----------
cmdline = f'"{EDGE}" --user-data-dir="{PROFILE}" --remote-debugging-port=9333 --no-first-run --no-default-browser-check "{URL}"'
ps3 = ("Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine="
       + ps_single(cmdline) + "} | Select-Object -ExpandProperty ProcessId")
r3 = subprocess.run(["powershell", "-NoProfile", "-Command", ps3], capture_output=True, timeout=60)
L.append("WMI 启动返回 PID: " + r3.stdout.decode("gbk", errors="replace").strip())
if r3.stderr:
    L.append("  stderr: " + r3.stderr.decode("gbk", errors="replace")[:300])


# ---------- 4) 等 CDP ----------
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
ok = False
for i in range(25):
    time.sleep(1)
    try:
        with op.open("http://127.0.0.1:9333/json/version", timeout=3) as r:
            v = json.loads(r.read().decode())
        L.append(f"CDP 就绪({i + 1}s): {v.get('Browser')}")
        ok = True
        break
    except Exception:
        pass
if not ok:
    L.append("CDP 25 秒内未就绪 ❌（窗口可能没起来/被回收）")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", ok)
