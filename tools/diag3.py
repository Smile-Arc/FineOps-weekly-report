# -*- coding: utf-8 -*-
import io, json, sys, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\diag3.txt"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
L = [f"page targets: {[(t.get('url', '')[:90]) for t in tabs if t.get('type') == 'page']}"]
t = next((t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", "")), None)
if t:
    page = CDPPage(t["webSocketDebuggerUrl"])
    v = page.eval_js(r"""JSON.stringify({
      url: location.href.slice(0,100),
      title: document.title.slice(0,40),
      hooked: !!self.__wsHooked,
      logN: (self.__wsLog||[]).length,
      sock: !!self.__wsSock,
      text: (document.body.innerText||'').slice(0,100).replace(/\s+/g,' ')
    })""")
    L.append(v if isinstance(v, str) else json.dumps(v))
    page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
