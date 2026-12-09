# -*- coding: utf-8 -*-
"""在飞书页面注入 WebSocket.send 钩子：记录所有出站帧到 window.__wsLog"""
import io, json, sys, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\hook_out.txt"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

HOOK = r"""
(() => {
  if (window.__wsHooked) return 'already-hooked';
  window.__wsLog = [];
  window.__wsSock = null;
  const origSend = WebSocket.prototype.send;
  WebSocket.prototype.send = function(data) {
    try {
      window.__wsSock = this;
      let entry = {t: Date.now(), url: String(this.url || '').slice(0, 150)};
      if (typeof data === 'string') {
        entry.s = data.slice(0, 60000);
      } else if (data instanceof ArrayBuffer) {
        entry.b = btoa(String.fromCharCode(...new Uint8Array(data).slice(0, 80000)));
      } else if (typeof Blob !== 'undefined' && data instanceof Blob) {
        if (data.arrayBuffer) {
          data.arrayBuffer().then(ab => {
            window.__wsLog.push({t: entry.t, url: entry.url,
                                 b: btoa(String.fromCharCode(...new Uint8Array(ab).slice(0, 80000)))});
            if (window.__wsLog.length > 120) window.__wsLog.shift();
          }).catch(()=>{});
          return origSend.call(this, data);
        }
      } else if (data && data.buffer instanceof ArrayBuffer) {
        entry.b = btoa(String.fromCharCode(...new Uint8Array(data.buffer,
                       data.byteOffset || 0, Math.min(data.byteLength, 80000))));
      }
      if (entry.s || entry.b) {
        window.__wsLog.push(entry);
        if (window.__wsLog.length > 120) window.__wsLog.shift();
      }
    } catch (e) {}
    return origSend.call(this, data);
  };
  window.__wsHooked = true;
  return 'hooked';
})()
"""

res = page.call("Runtime.evaluate", {"expression": HOOK, "returnByValue": True})
val = res.get("result", {}).get("value")
L = [f"hook 注入结果: {val}"]

# 顺手确认登录态与当前表格
v = page.call("Runtime.evaluate", {"expression": "document.title", "returnByValue": True})
L.append(f"页面标题: {v['result'].get('value')!r}")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
