# -*- coding: utf-8 -*-
"""连浏览器级 CDP 端点，枚举全部 target（应能列出所有 worker），并给 worker 注入钩子"""
import io, json, sys, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\browser_targets.txt"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json/version", timeout=5) as r:
    v = json.loads(r.read().decode())
ws_url = v["webSocketDebuggerUrl"]
L = [f"browser ws: {ws_url[:100]}"]

page = CDPPage(ws_url)                      # 浏览器级会话
res = page.call("Target.getTargets")
infos = res.get("targetInfos", [])
L.append(f"targets 总数: {len(infos)}")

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

for ti in infos:
    typ, url, tid = ti.get("type"), ti.get("url", ""), ti.get("targetId")
    L.append(f"  [{typ}] {url[:120]}")
    if typ in ("worker", "shared_worker", "service_worker") and "feishu" in url:
        try:
            sess = page.attach(tid)
            L.append(f"      -> 注入: {sess.eval_js(HOOK)}")
        except Exception as ex:
            L.append(f"      -> 注入失败: {ex}")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
