# -*- coding: utf-8 -*-
"""浏览器级 setAutoAttach：捕获所有 target（含既有 worker），逐个注入钩子"""
import io, json, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\autoattach_out.txt"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json/version", timeout=5) as r:
    v = json.loads(r.read().decode())
page = CDPPage(v["webSocketDebuggerUrl"])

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

page.call("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": False,
                                   "flatten": True})
L = ["setAutoAttach 开启，收集 12 秒 ..."]
sessions = {}
end = time.time() + 12
page.ws.sock.settimeout(1)
while time.time() < end:
    try:
        m = page.ws.recv_message(timeout=1)
    except Exception:
        continue
    if isinstance(m, dict) and m.get("method") == "Target.attachedToTarget":
        p = m["params"]
        ti = p.get("targetInfo", {})
        sid = p.get("sessionId")
        typ, url = ti.get("type"), ti.get("url", "")
        L.append(f"  attach: [{typ}] {url[:110]}")
        if typ in ("worker", "shared_worker", "service_worker", "iframe", "page"):
            sessions[sid] = (typ, url)
            try:
                sub = CDPPage(None, sid=sid, sock=page.ws)
                r = sub.eval_js(HOOK)
                L.append(f"      -> 注入: {r}")
            except Exception as ex:
                L.append(f"      -> 注入失败: {ex}")
L.append(f"共附着 {len(sessions)} 个 target")
page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
