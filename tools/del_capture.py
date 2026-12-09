# -*- coding: utf-8 -*-
"""抓一次「真实删除记录」的动作：CDP Network 域监听全部 WS 帧（页面 + Worker 自动附加），
同时在页面内注入 JS 钩子作双保险。结果写入 del_capture.txt，状态写入 del_status.txt。

用法：python del_capture.py [监听秒数]
"""
import io
import json
import os
import sys
import time
import urllib.request

BASE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools"
sys.path.insert(0, BASE)
from cdp import WSClient, CDPPage          # noqa: E402

PORT = 9333
DURATION = int(sys.argv[1]) if len(sys.argv) > 1 else 180
LOG = os.path.join(BASE, "del_capture.txt")
STATUS = os.path.join(BASE, "del_status.txt")

KEYWORDS = ("Delete", "delete", "RecordId", "recordId", "recordIds", "delRecord")

HOOK = r"""(function(){
  if (window.__dlHooked) return 'already';
  window.__dlHooked = true;
  window.__wsLog = window.__wsLog || [];
  var Orig = window.WebSocket;
  function W(url, proto){
    var ws = proto ? new Orig(url, proto) : new Orig(url);
    try {
      var s = ws.send.bind(ws);
      ws.send = function(d){
        try { window.__wsLog.push({t: Date.now(), d:'S', u:String(url).slice(0,90),
              b: (typeof d === 'string' ? d : '[binary]')}); } catch(e){}
        return s(d);
      };
      ws.addEventListener('message', function(ev){
        try { window.__wsLog.push({t: Date.now(), d:'R', u:String(url).slice(0,90),
              b: (typeof ev.data === 'string' ? ev.data : '[binary]')}); } catch(e){}
      });
    } catch(e){}
    return ws;
  }
  W.prototype = Orig.prototype;
  W.OPEN = Orig.OPEN; W.CLOSED = Orig.CLOSED; W.CONNECTING = Orig.CONNECTING; W.CLOSING = Orig.CLOSING;
  window.WebSocket = W;
  return 'hooked';
})()"""

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_lines = []


def st(s):
    _lines.append(f"{time.strftime('%H:%M:%S')} {s}")
    try:
        io.open(STATUS, "w", encoding="utf-8").write("\n".join(_lines))
    except Exception:
        pass


def get_json(p):
    with opener.open(f"http://127.0.0.1:{PORT}{p}", timeout=6) as r:
        return json.loads(r.read().decode())


# ---------- 1. 探活 ----------
try:
    ver = get_json("/json/version")
    targets = get_json("/json")
except Exception as e:
    st(f"❌ 调试端口 {PORT} 不可用：{e}")
    sys.exit(1)

st(f"✅ CDP 就绪：{ver.get('Browser')}")
pages = [t for t in targets if t.get("type") == "page"]
for t in pages:
    st(f"   page: {t.get('title', '')[:36]} | {t.get('url', '')[:110]}")

# ---------- 2. 直接给已存在的页面注入钩子 ----------
for t in pages:
    try:
        pg = CDPPage(t["webSocketDebuggerUrl"])
        pg.call("Page.addScriptToEvaluateOnNewDocument", {"source": HOOK}, timeout=10)
        r = pg.eval_js(HOOK)
        st(f"   注入钩子 @{t.get('title', '')[:24]} → {r}")
        pg.close()
    except Exception as e:
        st(f"   注入失败 @{t.get('title', '')[:24]}：{e}")

# ---------- 3. 连浏览器级端点，自动附加所有 target ----------
burl = ver["webSocketDebuggerUrl"]
rest = burl.split("://", 1)[1]
host, _, path = rest.partition("/")
h, _, p = host.partition(":")
ws = WSClient(h, int(p or 80), "/" + path)
_mid = 0


def cmd(method, params=None, sid=None):
    global _mid
    _mid += 1
    m = {"id": _mid, "method": method, "params": params or {}}
    if sid:
        m["sessionId"] = sid
    ws.send_json(m)
    return _mid


cmd("Target.setDiscoverTargets", {"discover": True})
cmd("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True})
st("✅ 已开启 target 自动附加（页面 / Worker 全覆盖），开始监听")

# ---------- 4. 事件泵 ----------
out = io.open(LOG, "w", encoding="utf-8")
t_end = time.time() + DURATION
frames = sent_hits = 0
last_st = 0.0
out.write(f"==== 删除动作抓包开始 {time.strftime('%H:%M:%S')}（{DURATION}s）====\n")
out.flush()

while time.time() < t_end:
    try:
        msg = ws.recv_message(timeout=1)
    except Exception:
        continue
    m = msg.get("method")
    if not m:
        continue
    sid = msg.get("sessionId")
    p = msg.get("params", {}) or {}

    if m == "Target.attachedToTarget":
        it = p.get("targetInfo", {}) or {}
        cmd("Network.enable", {"maxPostDataSize": 65536}, p.get("sessionId"))
        cmd("Runtime.evaluate", {"expression": HOOK, "returnByValue": True}, p.get("sessionId"))
        out.write(f"[ATTACH] {it.get('type')} {str(it.get('url', ''))[:120]}\n")
        out.flush()

    elif m == "Network.webSocketFrameSent":
        pl = (p.get("response") or {}).get("payloadData", "") or ""
        frames += 1
        flag = ""
        if any(k in pl for k in KEYWORDS):
            flag = "   <<<<<< 含删除关键词"
            sent_hits += 1
        out.write(f"\n[{time.strftime('%H:%M:%S')}][WS→ op={p.get('opcode')} len={len(pl)}]{flag}\n{pl[:200000]}\n")
        out.flush()

    elif m == "Network.webSocketFrameReceived":
        pl = (p.get("response") or {}).get("payloadData", "") or ""
        if len(pl) < 6000:
            out.write(f"[{time.strftime('%H:%M:%S')}][WS← len={len(pl)}] {pl[:2000]}\n")
            out.flush()

    if time.time() - last_st > 5:
        last_st = time.time()
        st(f"LISTENING… 已收发送帧={frames} 删除关键词命中={sent_hits} 剩余{int(t_end - time.time())}s")

# ---------- 5. 收尾：把页面内钩子日志也 dump 出来 ----------
out.write(f"\n==== 监听结束 {time.strftime('%H:%M:%S')} ====  发送帧={frames} 删除命中={sent_hits}\n")
out.flush()
for t in pages:
    try:
        pg = CDPPage(t["webSocketDebuggerUrl"])
        v = pg.eval_js("JSON.stringify((window.__wsLog||[]).slice(-300))")
        pg.close()
        if v:
            out.write(f"\n--- 页面钩子日志 @{t.get('title', '')[:30]} ---\n{v}\n")
            out.flush()
    except Exception as e:
        out.write(f"--- 钩子日志读取失败：{e}\n")
out.close()
ws.close()
st(f"✅ 监听结束：发送帧={frames}，删除关键词命中={sent_hits}（结果在 del_capture.txt）")
print("done", frames, sent_hits)
