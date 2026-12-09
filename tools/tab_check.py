# -*- coding: utf-8 -*-
"""切到指定表（BI / FR）并滚到底截图（端口不通时自动用 WMI 拉起专属 Edge）
用法: python tab_check.py BI|FR
"""
import base64
import io
import json
import os
import subprocess
import sys
import time
import urllib.request

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
sys.path.insert(0, os.path.join(WS, "tools"))
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m          # noqa: E402
from cdp import CDPPage                 # noqa: E402

ENV = (sys.argv[1] if len(sys.argv) > 1 else "BI").upper()
PORT = m.FEISHU_WEB_PORT
PROFILE = m.FEISHU_WEB_PROFILE
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
cfg = m.load_config()
t = ((cfg.get("feishu_web") or {}).get("tables") or {}).get(ENV) or {}
URL = t.get("base_url")
OUT = os.path.join(WS, "tools", f"tab_{ENV.lower()}.txt")
PNG = os.path.join(WS, "tools", f"tab_{ENV.lower()}_bottom.png")
L = [f"{ENV} 表链接: {URL}"]
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def port_ok():
    try:
        with op.open(f"http://127.0.0.1:{PORT}/json/version", timeout=4) as r:
            return bool(json.loads(r.read().decode()))
    except Exception:
        return False


if not port_ok():
    L.append("端口不通 → 用 WMI 拉起专属 Edge")
    cmdline = (f'"{EDGE}" --user-data-dir="{PROFILE}" --remote-debugging-port={PORT} '
               f'--no-first-run --no-default-browser-check "{URL}"')
    ps = ("Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
          "@{CommandLine='" + cmdline.replace("'", "''") + "'} | "
          "Select-Object -ExpandProperty ProcessId")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, timeout=60)
    L.append("WMI PID: " + r.stdout.decode("gbk", errors="replace").strip())
    for i in range(30):
        time.sleep(1)
        if port_ok():
            L.append(f"CDP 就绪({i + 1}s)")
            break
    else:
        L.append("CDP 30 秒未就绪 ❌")
        io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
        print("no-port")
        raise SystemExit(1)

with op.open(f"http://127.0.0.1:{PORT}/json", timeout=6) as r:
    tabs = json.loads(r.read().decode())
tgt = next((x for x in tabs if x.get("type") == "page" and "feishu" in str(x.get("url", ""))), None)
if not tgt:
    L.append("没有飞书页面 target")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("no-page")
    raise SystemExit(1)

pg = CDPPage(tgt["webSocketDebuggerUrl"])
pg.call("Page.enable")
pg.eval_js(f"location.href='{URL}'")
time.sleep(14)
L.append("当前 URL: " + str(pg.eval_js("location.href"))[:110])
for _ in range(130):
    try:
        pg.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 760, "y": 520,
                                            "deltaX": 0, "deltaY": 900, "modifiers": 0},
                timeout=20)
    except Exception:
        pass
    time.sleep(0.1)
time.sleep(3)
s = pg.call("Page.captureScreenshot", {"format": "png"}, timeout=90)
io.open(PNG, "wb").write(base64.b64decode(s.get("data", "")))
L.append("截图: " + PNG)
pg.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
