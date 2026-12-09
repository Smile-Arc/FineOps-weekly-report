# -*- coding: utf-8 -*-
"""读取 window.__wsLog，找出添加记录的完整指令帧"""
import base64, io, json, re, sys, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\ws_log_dump.txt"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

res = page.call("Runtime.evaluate", {
    "expression": "JSON.stringify({n: (window.__wsLog||[]).length, hooked: !!window.__wsHooked})",
    "returnByValue": True})
info = json.loads(res["result"]["value"])
L = [f"hooked={info['hooked']}  帧数={info['n']}"]

# 取全部帧
res = page.call("Runtime.evaluate", {
    "expression": "JSON.stringify(window.__wsLog || [])",
    "returnByValue": True})
frames = json.loads(res["result"]["value"])

KEY = ("record", "Record", "RECORD", "insert", "Insert", "add", "Add", "create",
       "field", "Field", "cells", "_cells", "新增")

for i, f in enumerate(frames):
    raw = None
    if f.get("b"):
        raw = base64.b64decode(f["b"])
    elif f.get("s"):
        raw = f["s"].encode("utf-8")
    if raw is None:
        continue
    # 找 JSON 片段
    txt = raw.decode("utf-8", errors="ignore")
    m = re.findall(r'\{"type".*?\}\}\}?', txt)
    interesting = any(k in txt for k in KEY)
    L.append(f"\n=== 帧#{i} t={f['t']} {len(raw)}B url={f.get('url','')[:60]} "
             f"{'<<< 含关键词' if interesting else ''}")
    # 打印 json 部分（从第一个 {"type" 开始，截 5000）
    pos = txt.find('{"type"')
    if pos >= 0:
        L.append("  json片段: " + txt[pos:pos+5000])
    else:
        texts = re.findall(rb"[\x20-\x7e]{6,}", raw)
        L.append("  ASCII: " + b" | ".join(texts).decode("latin1")[:800])

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
