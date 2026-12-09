# -*- coding: utf-8 -*-
import base64, io, json, re, sys, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\diag2.txt"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])
v = page.eval_js(r"""JSON.stringify((window.__wsLog||[]).map(f=>({s:(f.s||'').slice(0,200),
                                                                b:(f.b||'').slice(0,200)})))""")
frames = json.loads(v if isinstance(v, str) else "[]")
L = [f"共 {len(frames)} 帧"]
for i, f in enumerate(frames):
    blob = f["s"] or base64.b64decode(f["b"]).decode("utf-8", errors="ignore") if f["b"] else f["s"]
    L.append(f"#{i}: {blob[:160]}")
kw = {}
allblob = json.dumps(frames)
for k in ("user_ticket", "revisions", "USER_CHANGES", "heartbeat", "watch", "BITABLE_TABLE"):
    kw[k] = sum(1 for f in frames if (f["s"] and k in f["s"]) or (f["b"] and k in str(base64.b64decode(f["b"]), errors="ignore")))
L.append("关键词计数: " + json.dumps(kw))
page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
