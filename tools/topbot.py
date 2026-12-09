# -*- coding: utf-8 -*-
"""滚到顶部/底部各截一张图，核实新写入行到底在哪 + 服务端真实状态"""
import base64
import io
import json
import os
import sys
import time
import urllib.request

BASE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools"
sys.path.insert(0, BASE)
from cdp import CDPPage            # noqa: E402

OUT = os.path.join(BASE, "topbot.txt")
L = []
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with op.open("http://127.0.0.1:9333/json", timeout=6) as r:
    tabs = json.loads(r.read().decode())
tgt = next(t for t in tabs if t.get("type") == "page" and "feishu" in str(t.get("url", "")))
pg = CDPPage(tgt["webSocketDebuggerUrl"])
pg.call("Page.enable")
pg.call("Page.reload", {"ignoreCache": False})
time.sleep(12)


def shot(name, wheel, n=55):
    for _ in range(n):
        try:
            pg.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 760, "y": 520,
                                                 "deltaX": 0, "deltaY": wheel,
                                                 "modifiers": 0}, timeout=20)
        except Exception:
            pass
        time.sleep(0.12)
    time.sleep(3)
    s = pg.call("Page.captureScreenshot", {"format": "png"}, timeout=90)
    p = os.path.join(BASE, name)
    io.open(p, "wb").write(base64.b64decode(s.get("data", "")))
    return p


L.append("顶部截图: " + shot("top_now.png", -900))
try:
    txt = str(pg.eval_js("(document.body.innerText||'').replace(/\\n+/g,'|').slice(0,900)") or "")
except Exception as ex:
    txt = f"读取失败 {ex}"
L.append("页面文本片段: " + txt[:700])
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
