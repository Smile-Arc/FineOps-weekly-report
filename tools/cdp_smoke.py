# -*- coding: utf-8 -*-
"""冒烟：用自写 WS 客户端连 CDP，取飞书页面标题与登录态特征"""
import io, json, urllib.request, sys
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\cdp_smoke.txt"
L = []
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 绕过系统代理
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
L.append(f"target url: {t['url'][:100]}")
page = CDPPage(t["webSocketDebuggerUrl"])
title = page.call("Runtime.evaluate",
                  {"expression": "document.title", "returnByValue": True})
L.append(f"页面标题: {title['result'].get('value')!r}")
# 登录态探测：看页面里是否有「登录」相关元素 / 用户名
v = page.call("Runtime.evaluate", {
    "expression": "(() => { const b=document.body.innerText||''; "
                  "return {hasLogin: /登录|log in/i.test(b.slice(0,3000)), "
                  "head: b.slice(0,120).replace(/\\s+/g,' ')} })()",
    "returnByValue": True})
L.append(f"登录特征: {json.dumps(v['result'].get('value'), ensure_ascii=False)}")
page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
