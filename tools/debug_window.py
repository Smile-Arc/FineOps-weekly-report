# -*- coding: utf-8 -*-
"""调试：为什么 Browser.getWindowForTarget 拿不到 windowId"""
import io
import json
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "debug_window.txt")
L = []
cfg = m.load_config()
fe = m.FeishuWeb(cfg.get("feishu_web") or {})
port = fe.port

URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
L.append("ensure_browser: %s" % fe.ensure_browser(URL))
fe._wait_port(25)

with m._no_proxy_opener().open(f"http://127.0.0.1:{port}/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
L.append("targets:")
for t in tabs:
    if t.get("type") == "page":
        L.append("  id=%s  url=%s" % (t.get("id"), (t.get("url") or "")[:90]))

burl = None
with m._no_proxy_opener().open(f"http://127.0.0.1:{port}/json/version", timeout=5) as r:
    burl = json.loads(r.read().decode())["webSocketDebuggerUrl"]
rest = burl.split("://", 1)[1]
host, _, path = rest.partition("/")
h, _, p = host.partition(":")
ws = m._WSClient(h, int(p or 80), "/" + path)

tid = next((t["id"] for t in tabs if t.get("type") == "page"), None)
    i = 0
    for method, params in (
            ("Browser.getWindowForTarget", {}),
            ("Browser.getWindowForTarget", {"targetId": tid}),
            ("Target.activateTarget", {"targetId": tid})):
        i += 1
        ws.send_json({"id": i, "method": method, "params": params})
        deadline = __import__("time").time() + 8
        resp = None
        while __import__("time").time() < deadline:
            try:
                mm = ws.recv_msg(timeout=3)
            except Exception as ex:
                L.append("%s: recv 异常 %s" % (method, ex))
                break
            if mm.get("id") == i:
                resp = mm
                break
    L.append("%s(%s) → %s" % (method, json.dumps(params, ensure_ascii=False)[:60],
                              json.dumps(resp, ensure_ascii=False)[:400]))
    L.append("（注意：上面只有最后一个命令的响应被记录；此脚本用于确认 recv_msg 可用）")
ws.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
