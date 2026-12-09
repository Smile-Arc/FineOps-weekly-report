# -*- coding: utf-8 -*-
"""把 WS 钩子注入主页面 + 所有同源 iframe + shared_worker，并报告发现的 iframe"""
import io, json, sys, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\hook2_out.txt"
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

L = []
# 1) 主页面
v = page.eval_js(HOOK)
L.append(f"主页面: {v}")

# 2) iframe 枚举 + 注入
info = page.eval_js(r"""
(() => {
  const out = [];
  for (const f of document.querySelectorAll('iframe')) {
    let ok = null;
    try { ok = f.contentWindow ? 'same-origin' : 'no-cw'; } catch (e) { ok = 'cross: ' + e.name; }
    out.push({src: (f.src || '').slice(0, 120), w: f.width, h: f.height, access: ok});
  }
  return JSON.stringify(out);
})()
""")
L.append(f"iframe 列表: {info}")

v = page.eval_js(
    "(() => { const r=[]; for (const f of document.querySelectorAll('iframe')) {"
    " try { r.push(f.contentWindow.eval(" + json.dumps(HOOK) + ")); }"
    " catch(e) { r.push('err:'+e.name); } } return JSON.stringify(r); })()")
L.append(f"iframe 注入: {v}")

# 3) canvas 探测（判断网格是否 canvas 渲染）
probe = page.eval_js(r"""
JSON.stringify({
  canvas: document.querySelectorAll('canvas').length,
  addBtn: !!Array.from(document.querySelectorAll('[class*=add],[data-testid*=add]')).length,
  bodyLen: (document.body.innerText||'').length
})
""")
L.append(f"DOM 探测: {probe}")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
