# -*- coding: utf-8 -*-
"""标注每个 WS 帧属于哪个 target（页面/Worker）与哪个 WebSocket URL，
判断多维表格引擎连接到底在哪。结果写 wsmap.txt"""
import io
import json
import os
import sys
import time
import urllib.request

BASE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools"
sys.path.insert(0, BASE)
from cdp import WSClient            # noqa: E402

PORT = 9333
DUR = int(sys.argv[1]) if len(sys.argv) > 1 else 60
OUT = os.path.join(BASE, "wsmap.txt")
L = []
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def gj(p):
    with op.open(f"http://127.0.0.1:{PORT}{p}", timeout=6) as r:
        return json.loads(r.read().decode())


ver = gj("/json/version")
burl = ver["webSocketDebuggerUrl"]
rest = burl.split("://", 1)[1]
host, _, path = rest.partition("/")
h, _, p = host.partition(":")
ws = WSClient(h, int(p or 80), "/" + path)
_mid = 0


def cmd(method, params=None, sid=None):
    global _mid
    _mid += 1
    m = {"id": _mid, "method": method, "params": params or {}}
    if sid:
        m["sessionId"] = sid
    ws.send_json(m)
    return _mid


cmd("Target.setDiscoverTargets", {"discover": True})
cmd("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": False,
                             "flatten": True})

sess = {}            # sessionId -> 描述
sock_of = {}         # (sessionId, requestId) -> url
urls = {}            # url -> 计数
sent = {}
t_end = time.time() + DUR
while time.time() < t_end:
    try:
        msg = ws.recv_message(timeout=1)
    except Exception:
        continue
    m = msg.get("method")
    if not m:
        continue
    sid = msg.get("sessionId")
    pr = msg.get("params", {}) or {}

    if m == "Target.attachedToTarget":
        it = pr.get("targetInfo", {}) or {}
        sid2 = pr.get("sessionId")
        sess[sid2] = f"{it.get('type')} | {str(it.get('url'))[:100]}"
        cmd("Network.enable", {"maxPostDataSize": 65536}, sid2)
        continue

    if m == "Network.webSocketCreated":
        u = pr.get("url", "")
        sock_of[(sid, pr.get("requestId"))] = u
        urls[u] = urls.get(u, 0) + 1
        continue

    if m in ("Network.webSocketFrameSent", "Network.webSocketFrameReceived"):
        rid = pr.get("requestId")
        u = sock_of.get((sid, rid), "?")
        key = (sess.get(sid, sid or "?"), u, "→" if m.endswith("Sent") else "←")
        sent[key] = sent.get(key, 0) + 1
        pl = (pr.get("response") or {}).get("payloadData", "") or ""
        if "heartbeat" in pl or "USER_CHANGES" in pl or len(pl) > 4000:
            L.append(f"[{time.strftime('%H:%M:%S')}] {key[0][:40]} | {u[:80]} | "
                     f"{'S' if m.endswith('Sent') else 'R'} len={len(pl)}")

L.append("\n=== WebSocket 创建记录 ===")
for u, n in sorted(urls.items(), key=lambda x: -x[1]):
    L.append(f"  {n} 次  {u[:200]}")

L.append("\n=== 帧计数（按 target + socket + 方向） ===")
for (tg, u, d), n in sorted(sent.items(), key=lambda x: -x[1]):
    L.append(f"  {n:>4} 帧  {d}  [{tg[:46]}]  {u[:110]}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
