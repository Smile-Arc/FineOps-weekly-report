# -*- coding: utf-8 -*-
"""完整可复用流程：刷新页面 → 注入双向钩子 → 等订阅帧( ticket/rev ) → 构造 USER_CHANGES
→ 经页面 WS 写入 → 校验 ACCEPT_COMMIT。这就是正式「网页模式」的核心逻辑。"""
import base64, gzip, io, json, random, re, sys, time, urllib.request, uuid
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\write_flow.txt"
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblbt94FOkP4EXAC"      # 帆软BI
VIEW = "vew0iTB998"
L = []

HOOK = r"""
(() => {
  if (!self.__wsHooked) {
    self.__wsLog = []; self.__wsRecv = []; self.__wsSock = null;
    const origSend = WebSocket.prototype.send;
    WebSocket.prototype.send = function(data) {
      try {
        self.__wsSock = this;
        let e = {t: Date.now(), url: String(this.url||'').slice(0,150)};
        if (typeof data === 'string') e.s = data.slice(0,60000);
        else if (data instanceof ArrayBuffer)
          e.b = btoa(String.fromCharCode(...new Uint8Array(data).slice(0,120000)));
        else if (data && data.buffer instanceof ArrayBuffer)
          e.b = btoa(String.fromCharCode(...new Uint8Array(data.buffer,
                         data.byteOffset||0, Math.min(data.byteLength,120000))));
        if (e.s || e.b) { self.__wsLog.push(e); if (self.__wsLog.length>150) self.__wsLog.shift(); }
      } catch (x) {}
      return origSend.call(this, data);
    };
    self.__wsHooked = true;
    self.__attachRecv = (sock) => {
      if (!sock || sock.__recvHooked) return;
      sock.addEventListener('message', ev => {
        try {
          const d = ev.data;
          let e = {t: Date.now()};
          if (typeof d === 'string') e.s = d.slice(0,60000);
          else if (d instanceof ArrayBuffer)
            e.b = btoa(String.fromCharCode(...new Uint8Array(d).slice(0,120000)));
          else if (d && d.buffer instanceof ArrayBuffer)
            e.b = btoa(String.fromCharCode(...new Uint8Array(d.buffer,
                           d.byteOffset||0, Math.min(d.byteLength,120000))));
          self.__wsRecv.push(e);
          if (self.__wsRecv.length > 100) self.__wsRecv.shift();
        } catch (x) {}
      });
      sock.__recvHooked = true;
    };
    setInterval(() => self.__attachRecv(self.__wsSock), 800);
  }
  self.__attachRecv(self.__wsSock);
  return self.__wsHooked ? 'ok' : 'err';
})()
"""

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

# ---------- 1. 刷新页面并等待加载 ----------
page.call("Page.enable")
page.call("Page.reload", {"ignoreCache": False})
for _ in range(40):
    time.sleep(1)
    if page.eval_js("document.readyState") == "complete":
        break
L.append("页面已刷新加载完成")

# ---------- 2. 注入钩子，切表触发订阅帧，等 ticket/rev ----------
page.eval_js(HOOK)
time.sleep(3)
# 切到目标表（SPA 路由，会触发 BITABLE_TABLE 订阅帧，内含 ticket 与 revisions）
page.eval_js(f"location.href = 'https://szlanyou.feishu.cn/base/{APP}?table={TABLE}&view={VIEW}'")
ticket = member_id = local_rev = None
for _ in range(45):
    time.sleep(1.5)
    try:
        page.eval_js(HOOK)          # 切表若引发整页重载，钩子会丢，这里幂等补注
    except Exception:
        pass
    try:
        v = page.eval_js("JSON.stringify((window.__wsLog||[]).map(f=>(f.s||'')+(f.b||'')))")
    except Exception:
        continue
    frames = json.loads(v if isinstance(v, str) else "[]")
    blob = "\n".join(frames)
    m = re.search(r'"user_ticket":"([^"]+)"', blob)
    if m:
        ticket = m.group(1)
    m = re.search(r'"member_id":(\d+)', blob)
    if m:
        member_id = int(m.group(1))
    for fr in frames:
        if TABLE not in fr:
            continue
        for seg in re.finditer(r'\{[^{}]*"token":"' + TABLE + r'"[^{}]*\}', fr):
            rm = re.search(r'"engine_channel":(\d+)', seg.group(0))
            if rm:
                local_rev = int(rm.group(1))
    if ticket and member_id and local_rev:
        break
L.append(f"ticket={len(ticket) if ticket else 0}字符 member_id={member_id} localRev={local_rev}")
if not (ticket and member_id and local_rev):
    raise SystemExit(io.open(OUT, "w", encoding="utf-8").write("\n".join(L)) or 1)

# ---------- 3. 构造 ops ----------
def b36(n):
    a = "0123456789abcdefghijklmnopqrstuvwxyz"
    s = ""
    while n:
        s = a[n % 36] + s
        n //= 36
    return s or "0"

last_rank = "i002hwcg0"
new_rank = "i" + b36(int(last_rank[1:], 36) + 1048576).rjust(8, "0")[:8]
day_ms = int(time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) * 1000)
record_id = "rec" + "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789")
                            for _ in range(11))
OPT = "opt9cUNhA0"
ops = [
    {"command": "AddRecordsV2", "type": 2, "actions": [{
        "action": "data.addRecordV2", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": record_id,
        "data": {"cellData": {"fldsgYILsw": {"type": 5, "value": day_ms}},
                 "tableRank": new_rank,
                 "createdExtraInfo": {"name": "高邦", "enName": "高邦",
                                      "avatarUrl": "https://s3-imfile.feishucdn.com/static-resource/v1/v3_0012d_1dc5e106-efd0-4905-a263-20bdaff30cdg~?image_size=72x72&cut_type=default-face&quality=&format=jpeg&sticker_format=.webp"}}}],
     "syncFlag": 0},
    {"command": "SetRecord", "type": 2, "actions": [{
        "action": "data.setRecord", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": record_id, "viewType": 1,
        "data": {"fld2nIYjzF": {"value": OPT, "type": 3}}}], "syncFlag": 0},
    {"command": "SetRecord", "type": 2, "actions": [{
        "action": "data.setRecord", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": record_id, "viewType": 1,
        "data": {"fldIEqbIkB": {"type": 1, "value": [{"type": "text", "text": "888"}]}}}],
     "syncFlag": 0},
]
ops_b64 = base64.b64encode(gzip.compress(
    json.dumps(ops, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))).decode()
L.append(f"ops 就绪: {record_id} rank {last_rank}->{new_rank}")

# ---------- 4. 组帧 ----------
body = {"type": "BITABLE_TABLE",
        "data": {"member_id": member_id, "user_ticket": ticket, "type": "USER_CHANGES",
                 "token": TABLE, "lang": "zh", "suiteLang": "zh", "localRev": local_rev,
                 "operations": ops_b64, "signature": str(uuid.uuid4()),
                 "content_type": "gzip/base64", "route_key": APP},
        "version": 2, "req_id": random.randint(100, 9999),
        "context": {"os": "windows", "app_version": "1.0.20.1451", "os_version": "10",
                    "platform": "web",
                    "request_id": "".join(random.choice(
                        "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
                        for _ in range(11))
                    + "-2c859b7ae1753bfe5d3893d099110ab4a8bf7443"}}
body_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))

tpl = None
for ln in io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_capture.txt",
                  encoding="utf-8", errors="replace"):
    m = re.match(r"\[WS→\] #\S* (.+)", ln.rstrip("\n"))
    if m and m.group(1) != "2":
        try:
            raw = base64.b64decode(m.group(1))
        except Exception:
            continue
        if b"USER_CHANGES" in raw and TABLE.encode() in raw:
            tpl = raw
if tpl is None:
    raise SystemExit(io.open(OUT, "w", encoding="utf-8").write("\n".join(L)) or 1)

def parse_tlv(buf):
    out, i = [], 0
    while i < len(buf):
        key = buf[i]; i += 1
        fno, wt = key >> 3, key & 7
        if wt == 0:
            v, sh = 0, 0
            while True:
                b = buf[i]; i += 1
                v |= (b & 0x7F) << sh; sh += 7
                if not (b & 0x80):
                    break
            out.append((fno, wt, v))
        else:
            ln = buf[i]; i += 1
            out.append((fno, wt, buf[i:i+ln])); i += ln
    return out

def build_tlv(fls):
    out = b""
    for fno, wt, v in fls:
        out += bytes([(fno << 3) | wt])
        if wt == 0:
            vv = v; b = b""
            while True:
                b += bytes([(vv & 0x7F) | (0x80 if vv > 0x7F else 0)]); vv >>= 7
                if not vv:
                    break
            out += b
        else:
            out += bytes([len(v)]) + v
    return out

frame = build_tlv([(fno, wt, body_s.encode("utf-8") if fno == 8 else v)
                   for fno, wt, v in parse_tlv(tpl)])
L.append(f"帧构造完成 {len(frame)}B")

# ---------- 5. 发送 ----------
arr = ",".join(str(b) for b in frame)
r = page.eval_js(f"(window.__wsSock ? (window.__wsSock.send(new Uint8Array([{arr}]).buffer), 'sent') : 'no-sock')")
L.append(f"发送: {r}")

# ---------- 6. 验证 ----------
ok = False
for _ in range(15):
    time.sleep(1)
    v = page.eval_js("JSON.stringify((window.__wsRecv||[]).map(f=>(f.s||'')+(f.b||'')))")
    recv = json.loads(v if isinstance(v, str) else "[]")
    blob = "\n".join(recv[-20:])
    if "ACCEPT_COMMIT" in blob and TABLE in blob:
        L.append("✅ ACCEPT_COMMIT")
        ok = True
    if "APPLY_FINISH" in blob and TABLE in blob:
        L.append("✅ APPLY_FINISH")
        break
L.append("结论: " + ("写入成功 ✅（表里应出现一条 巡检结果=888 的新记录）" if ok else "未确认 ⚠️"))

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
