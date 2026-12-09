# -*- coding: utf-8 -*-
import io, json, sys, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\diag_ws.txt"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
L = [f"targets: {[(t.get('type'), t.get('url', '')[:70]) for t in tabs if t.get('type') == 'page']}"]
t = next((t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", "")), None)
if not t:
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("no-target")
    sys.exit(0)
page = CDPPage(t["webSocketDebuggerUrl"])
v = page.eval_js(r"""JSON.stringify({
  hooked: !!self.__wsHooked,
  logN: (self.__wsLog||[]).length,
  recvN: (self.__wsRecv||[]).length,
  sock: !!self.__wsSock,
  sockUrl: self.__wsSock ? String(self.__wsSock.url).slice(0,80) : null,
  ready: document.readyState,
  sockets: (performance.getEntriesByType('resource').filter(r=>r.name.includes('ws')).length)
})""")
L.append(v if isinstance(v, str) else json.dumps(v))
page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
