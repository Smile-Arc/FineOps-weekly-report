# -*- coding: utf-8 -*-
"""切到帆软BI表，滚到底截图（核对 9-14 的 3 行）"""
import base64
import io
import json
import os
import sys
import time
import urllib.request

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
sys.path.insert(0, os.path.join(WS, "tools"))
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m          # noqa: E402
from cdp import CDPPage                 # noqa: E402

BI_URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
          "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
OUT = os.path.join(WS, "tools", "bi_check.txt")
L = []
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with op.open("http://127.0.0.1:9333/json", timeout=6) as r:
    tabs = json.loads(r.read().decode())
tgt = next((t for t in tabs if t.get("type") == "page" and "feishu" in str(t.get("url", ""))), None)
L.append("target: " + (str(tgt.get("url"))[:90] if tgt else "无"))
if tgt:
    pg = CDPPage(tgt["webSocketDebuggerUrl"])
    pg.call("Page.enable")
    pg.eval_js(f"location.href='{BI_URL}'")
    time.sleep(14)
    L.append("切换后 URL: " + str(pg.eval_js("location.href"))[:120])
    for _ in range(120):
        try:
            pg.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 760, "y": 520,
                                                 "deltaX": 0, "deltaY": 900, "modifiers": 0},
                    timeout=20)
        except Exception:
            pass
        time.sleep(0.1)
    time.sleep(3)
    s = pg.call("Page.captureScreenshot", {"format": "png"}, timeout=90)
    p = os.path.join(WS, "tools", "bi_bottom.png")
    io.open(p, "wb").write(base64.b64decode(s.get("data", "")))
    L.append("BI 底部截图: " + p)
    pg.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
