# -*- coding: utf-8 -*-
"""探：当前专属浏览器有哪些页面 target、页面 innerText 长什么样（找记录数样式）"""
import io
import json
import os
import sys
import time
import urllib.request

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS_DIR)
sys.path.insert(0, os.path.join(WS_DIR, "tools"))
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m          # noqa: E402
from cdp import CDPPage                 # noqa: E402

OUT = os.path.join(WS_DIR, "tools", "page_probe.txt")
L = []
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=6) as r:
    tabs = json.loads(r.read().decode())
L.append(f"targets={len(tabs)}")
for t in tabs:
    L.append(f"  [{t.get('type')}] {str(t.get('title'))[:30]} | {str(t.get('url'))[:110]}")

for t in tabs:
    if t.get("type") != "page" or "feishu" not in str(t.get("url", "")):
        continue
    L.append(f"\n=== 页面 {str(t.get('url'))[:90]} ===")
    try:
        pg = CDPPage(t["webSocketDebuggerUrl"])
        txt = str(pg.eval_js("(document.body.innerText||'').slice(0,3000)") or "")
        L.append("innerText 前 1200 字：\n" + txt[:1200])
        cnt = str(pg.eval_js(
            "(()=>{const e=[...document.querySelectorAll('*')].map(x=>x.innerText)"
            ".filter(s=>s&&s.length<40&&/条/.test(s));return JSON.stringify(e.slice(0,10))})()"))
        L.append("含「条」的短文本: " + cnt)
        pg.close()
    except Exception as ex:
        L.append(f"  读取失败: {type(ex).__name__}: {ex}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
