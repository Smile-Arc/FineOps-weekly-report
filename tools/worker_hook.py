# -*- coding: utf-8 -*-
"""枚举页面相关的所有 target（含 Web Worker），逐个注入 WebSocket 钩子"""
import io, json, sys, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\worker_hook_out.txt"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

HOOK = r"""
(() => {
  if (typeof WebSocket === 'undefined') return 'no-websocket';
  if (self.__wsHooked) return 'already';
  self.__wsLog = [];
  self.__wsSock = null;
  const origSend = WebSocket.prototype.send;
  WebSocket.prototype.send = function(data) {
    try {
      self.__wsSock = this;
      let entry = {t: Date.now(), url: String(this.url || '').slice(0, 150)};
      if (typeof data === 'string') entry.s = data.slice(0, 60000);
      else if (data instanceof ArrayBuffer)
        entry.b = btoa(String.fromCharCode(...new Uint8Array(data).slice(0, 120000)));
      else if (data && data.buffer instanceof ArrayBuffer)
        entry.b = btoa(String.fromCharCode(...new Uint8Array(data.buffer,
                       data.byteOffset || 0, Math.min(data.byteLength, 120000))));
      if (entry.s || entry.b) {
        self.__wsLog.push(entry);
        if (self.__wsLog.length > 120) self.__wsLog.shift();
      }
    } catch (e) {}
    return origSend.call(this, data);
  };
  self.__wsHooked = true;
  return 'hooked';
})()
"""

res = page.call("Target.getTargets")
infos = res.get("targetInfos", [])
L = [f"targets 总数: {len(infos)}"]
hooked = 0
for ti in infos:
    typ, url, tid = ti.get("type"), ti.get("url", ""), ti.get("targetId")
    L.append(f"  [{typ}] {url[:110]}")
    if typ in ("worker", "shared_worker", "service_worker") and (
            "feishu" in url or "lark" in url or "faceless" in url or url):
        try:
            sess = page.attach(tid)
            v = sess.eval_js(HOOK)
            L.append(f"      -> 注入: {v}")
            hooked += 1
        except Exception as ex:
            L.append(f"      -> 注入失败: {ex}")
L.append(f"注入成功 target 数: {hooked}")
page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
