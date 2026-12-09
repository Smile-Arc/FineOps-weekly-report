# -*- coding: utf-8 -*-
"""追踪页面里所有 WebSocket 实例：URL、收发计数、消息特征。
钩子通过 addScriptToEvaluateOnNewDocument 在页面脚本之前安装，再重载页面，
所以每个 socket 都从构造器穿过 → 能按 URL 归类。结果写 sockmap.txt"""
import io
import json
import os
import sys
import time
import urllib.request

BASE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools"
sys.path.insert(0, BASE)
from cdp import CDPPage             # noqa: E402

PORT = 9333
OUT = os.path.join(BASE, "sockmap.txt")
L = []

HOOK = r"""
(() => {
  if (window.__socks) return 'already';
  window.__socks = [];
  const Orig = window.WebSocket;
  const desc = (d) => {
    try {
      if (typeof d === 'string') return 'T:' + d.slice(0, 120);
      const b = new Uint8Array(d instanceof ArrayBuffer ? d : d.buffer);
      let s = '';
      for (let i = 0; i < Math.min(b.length, 4000); i++) s += String.fromCharCode(b[i]);
      return 'B' + b.length + ':' + s;
    } catch (e) { return '?'; }
  };
  function W(url, proto) {
    const sock = proto ? new Orig(url, proto) : new Orig(url);
    const rec = {url: String(url), sent: 0, recv: 0, sSample: '', rSample: ''};
    window.__socks.push(rec);
    try {
      const os = sock.send;
      sock.send = function (d) {
        try {
          rec.sent++;
          const t = desc(d);
          if (rec.sSample.length < 200 && (t.indexOf('heartbeat') >= 0 || t.indexOf('USER_CHANGES') >= 0
              || t.indexOf('BITABLE') >= 0 || t.indexOf('rce') >= 0)) rec.sSample = t;
        } catch (e) {}
        return os.call(this, d);
      };
    } catch (e) {}
    sock.addEventListener('message', ev => {
      try {
        rec.recv++;
        const t = desc(ev.data);
        if (rec.rSample.length < 200 && (t.indexOf('heartbeat') >= 0 || t.indexOf('APPLY_FINISH') >= 0
            || t.indexOf('ACCEPT_COMMIT') >= 0 || t.indexOf('BITABLE') >= 0)) rec.rSample = t;
      } catch (e) {}
    });
    return sock;
  }
  W.prototype = Orig.prototype;
  W.OPEN = Orig.OPEN; W.CLOSED = Orig.CLOSED; W.CONNECTING = Orig.CONNECTING; W.CLOSING = Orig.CLOSING;
  window.WebSocket = W;
  return 'installed';
})()
"""

op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with op.open(f"http://127.0.0.1:{PORT}/json", timeout=6) as r:
    tabs = json.loads(r.read().decode())
tgt = next(t for t in tabs if t.get("type") == "page" and "feishu" in str(t.get("url", "")))
pg = CDPPage(tgt["webSocketDebuggerUrl"])
pg.call("Page.enable")
pg.call("Page.addScriptToEvaluateOnNewDocument", {"source": HOOK})
pg.call("Page.reload", {"ignoreCache": False})
time.sleep(12)
L.append("已重载并等待 12s，再观察 45s …")
time.sleep(45)

raw = pg.eval_js("JSON.stringify((window.__socks||[]).map(s=>({u:s.url,c:s.readyState||0,"
                 "s:s.sent,r:s.recv,ss:s.sSample,rs:s.rSample})))")
try:
    socks = json.loads(raw or "[]")
except Exception as e:
    socks = []
    L.append(f"解析失败 {e}: {str(raw)[:400]}")

L.append(f"页面 WebSocket 实例数: {len(socks)}")
for s in socks:
    L.append(f"\n--- {s['u'][:140]}")
    L.append(f"    发送 {s['s']} 条 / 接收 {s['r']} 条")
    if s["ss"]:
        L.append(f"    发送样本: {s['ss'][:200]}")
    if s["rs"]:
        L.append(f"    接收样本: {s['rs'][:200]}")

st = pg.eval_js("JSON.stringify({hook: !!window.__socks, wsSock: window.__wsSock ? "
                "String(window.__wsSock.url).slice(0,120) : null})")
L.append(f"\n__wsSock（旧钩子）: {st}")
pg.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(socks))
