# -*- coding: utf-8 -*-
"""CDP 抓包：监听专属 Edge 里飞书页面的全部网络活动（HTTP + WebSocket 帧），
追加写入 fs_capture.txt，跑 CAPTURE_SECONDS 秒后自动退出。"""
import io
import json
import sys
import time
import urllib.request

sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

PORT = 9333
DURATION = int(sys.argv[1]) if len(sys.argv) > 1 else 180
LOG = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_capture.txt"

with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
        f"http://127.0.0.1:{PORT}/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
target = None
for t in tabs:
    if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""):
        target = t
        break
if not target:
    print("no-target")
    sys.exit(1)

page = CDPPage(target["webSocketDebuggerUrl"])
page.call("Network.enable", {"maxPostDataSize": 65536})

out = io.open(LOG, "a", encoding="utf-8")


def on(method, p):
    try:
        if method == "Network.requestWillBeSent":
            req = p["request"]
            out.write(f"\n[HTTP] {req['method']} {req['url']}\n")
            if req.get("postData"):
                out.write("  BD: " + req["postData"][:2000] + "\n")
        elif method == "Network.responseReceived":
            resp = p["response"]
            out.write(f"  <- {resp['status']} {resp['mimeType']} {resp['url'][:120]}\n")
        elif method == "Network.webSocketCreated":
            out.write(f"\n[WS ] 创建 {p.get('url')}\n")
        elif method == "Network.webSocketFrameSent":
            pl = p["response"]["payloadData"]
            out.write(f"[WS→] #{p.get('opcode')} {pl[:3000]}\n")
        elif method == "Network.webSocketFrameReceived":
            pl = p["response"]["payloadData"]
            out.write(f"[WS←] #{p.get('opcode')} {pl[:3000]}\n")
        out.flush()
    except Exception as ex:
        out.write(f"[ERR] {method}: {ex}\n")
        out.flush()


print(f"capturing {DURATION}s on {target['url'][:80]}")
out.write(f"\n======== capture start {time.strftime('%H:%M:%S')} ({DURATION}s) ========\n")
page.drain(DURATION, on_event=on)
out.write(f"======== capture end {time.strftime('%H:%M:%S')} ========\n")
out.close()
page.close()
print("done")
