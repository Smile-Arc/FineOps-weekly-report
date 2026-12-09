# -*- coding: utf-8 -*-
"""精读 __wsLog：定位含「测试」或记录操作 JSON 的帧，完整落盘"""
import base64, io, json, sys, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\ws_frames.json"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])
res = page.call("Runtime.evaluate", {"expression": "JSON.stringify(window.__wsLog||[])",
                                     "returnByValue": True})
frames = json.loads(res["result"]["value"])
page.close()

out = []
for i, f in enumerate(frames):
    raw = base64.b64decode(f["b"]) if f.get("b") else f.get("s", "").encode()
    # 提取 protobuf 里所有 JSON 子串
    txt = raw.decode("utf-8", errors="ignore")
    marks = []
    for kw in ("测试", "record", "Record", "RECORD", "field", "cells", "records",
               "insert", "add_", "create", "type"):
        if kw in txt:
            marks.append(kw)
    out.append({"i": i, "t": f["t"], "size": len(raw), "marks": marks,
                "raw_b64": f.get("b", ""), "s": f.get("s", "")})

io.open(OUT, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1))
# 摘要
L = []
for o in out:
    L.append(f"帧#{o['i']} {o['size']}B marks={o['marks']}")
io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\ws_frames_sum.txt",
        "w", encoding="utf-8").write("\n".join(L))
print("ok")
