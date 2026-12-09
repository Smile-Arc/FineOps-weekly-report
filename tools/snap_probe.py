# -*- coding: utf-8 -*-
"""决定性检查：重载页面，抓客户端收到的帧，在服务端下发数据里搜：
  - 我们刚写入的行（「删除验证临时行」/ recfzjyaenh9qw）
  - 残留的 M0 测试行（M0自动化测试）
同时统计收到的帧大小，看快照有多大"""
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

OUT = os.path.join(WS, "tools", "snap_probe.txt")
MARKS = ["删除验证临时行", "recfzjyaenh9qw", "M0自动化测试", "recnrumeva4lnm"]
L = []
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with op.open("http://127.0.0.1:9333/json", timeout=6) as r:
    tabs = json.loads(r.read().decode())
tgt = next(t for t in tabs if t.get("type") == "page" and "feishu" in str(t.get("url", "")))
pg = CDPPage(tgt["webSocketDebuggerUrl"])
pg.call("Page.enable")
pg.call("Page.addScriptToEvaluateOnNewDocument", {"source": m._WS_HOOK_JS})
pg.call("Page.reload", {"ignoreCache": False})
time.sleep(25)

blob = pg.eval_js("JSON.stringify((window.__wsRecv||[]).map(f=>f.s||('B'+f.b)))", timeout=90)
items = json.loads(blob) if isinstance(blob, str) else []
L.append(f"收到帧数: {len(items)}")
total = 0
sizes = []
hits = {k: 0 for k in MARKS}
for it in items:
    try:
        raw = it.encode() if not it.startswith("B") else base64.b64decode(it[1:])
        txt = raw.decode("utf-8", errors="ignore")
    except Exception:
        continue
    total += len(raw)
    sizes.append(len(raw))
    for k in MARKS:
        if k in txt:
            hits[k] += 1
L.append(f"帧总字节: {total}；最大 8 个帧: {sorted(sizes, reverse=True)[:8]}")
L.append("命中统计: " + json.dumps(hits, ensure_ascii=False))

# 在有命中的帧里打印上下文
for it in items:
    try:
        raw = it.encode() if not it.startswith("B") else base64.b64decode(it[1:])
        txt = raw.decode("utf-8", errors="ignore")
    except Exception:
        continue
    for k in MARKS:
        if k in txt:
            p = txt.find(k)
            L.append(f"\n[{k}] 帧长 {len(raw)}，上下文:\n"
                     f"  …{txt[max(0, p - 300):p + 300]}…")
            break

# 发送侧日志（我们的帧 + 客户端自己的帧）
sent = pg.eval_js("JSON.stringify((window.__wsLog||[]).map(f=>f.s||('B'+f.b)))", timeout=90)
si = json.loads(sent) if isinstance(sent, str) else []
L.append(f"\n发送帧数: {len(si)}")
for it in si[-6:]:
    try:
        raw = it.encode() if not it.startswith("B") else base64.b64decode(it[1:])
        txt = raw.decode("utf-8", errors="ignore")
    except Exception:
        continue
    kind = ("USER_CHANGES" if "USER_CHANGES" in txt else
            ("heartbeat" if "heartbeat" in txt else "?"))
    L.append(f"  len={len(raw)} kind={kind} head={txt[:80]!r}")

dump = pg.eval_js("window.__fsDump?window.__fsDump():'n/a'", timeout=30)
L.append("\nsocket 清单: " + str(dump))
pg.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
