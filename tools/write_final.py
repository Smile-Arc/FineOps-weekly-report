# -*- coding: utf-8 -*-
"""最终真写验证：经页面 WS 发送 AddRecordsV2+SetRecord，
用接收侧监听确认 ACCEPT_COMMIT/APPLY_FINISH"""
import base64, gzip, io, json, random, re, sys, time, urllib.request, uuid
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\write_final.txt"
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblNNgmytPgk2OFD"      # 帆软Report
VIEW = "vew0iTB998"
L = []

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

# ---------- 1. 双向钩子（发送 + 接收） ----------
page.eval_js(r"""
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
        if (e.s || e.b) { self.__wsLog.push(e); if (self.__wsLog.length>120) self.__wsLog.shift(); }
      } catch (x) {}
      return origSend.call(this, data);
    };
    self.__wsHooked = true;
  }
  // 接收侧：给现有 socket 挂监听
  const attachRecv = (sock) => {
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
        if (self.__wsRecv.length > 80) self.__wsRecv.shift();
      } catch (x) {}
    });
    sock.__recvHooked = true;
  };
  attachRecv(self.__wsSock);
  const origDesc = Object.getOwnPropertyDescriptor(self, '__wsSock');
  setInterval(() => attachRecv(self.__wsSock), 1000);
  return 'ok';
})()
""")
L.append("双向钩子就绪")

# ---------- 2. 等/取：ticket、member_id、目标表 revision ----------
ticket = member_id = local_rev = None
for round_ in range(40):                      # 最多等 ~40s（心跳 30s 一轮）
    v = page.eval_js("JSON.stringify((window.__wsLog||[]).map(f=>(f.s||'')+(f.b||'')))")
    frames = json.loads(v if isinstance(v, str) else "[]")
    blob = "\n".join(frames)
    m = re.search(r'"user_ticket":"([^"]+)"', blob)
    if m:
        ticket = m.group(1)
    m = re.search(r'"member_id":(\d+)', blob)
    if m:
        member_id = int(m.group(1))
    # 从任意含 revisions 的帧里找目标表的 engine_channel 版本
    for fr in frames:
        if TABLE not in fr or '"revisions"' not in fr:
            continue
        for ch_m in re.finditer(r'\{[^{}]*"token":"' + TABLE + r'"[^{}]*\}', fr):
            seg = ch_m.group(0)
            rm = re.search(r'"engine_channel":(\d+)', seg)
            if rm:
                local_rev = int(rm.group(1))
    if ticket and member_id and local_rev:
        break
    time.sleep(1.5)
L.append(f"ticket={'有' if ticket else '无'} member_id={member_id} localRev={local_rev}")
if not (ticket and member_id and local_rev):
    raise SystemExit(io.open(OUT, "w", encoding="utf-8").write("\n".join(L)) or 1)

# ---------- 3. 构造 ops ----------
def b36(n):
    alpha = "0123456789abcdefghijklmnopqrstuvwxyz"
    if n == 0:
        return "0"
    s = ""
    while n:
        s = alpha[n % 36] + s
        n //= 36
    return s

last_rank = "i002hwcg0"                        # 已知最后一行的 rank
new_rank = "i" + b36(int(last_rank[1:], 36) + 1048576).rjust(8, "0")[:8]
day_ms = int(time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) * 1000)
record_id = "rec" + "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789")
                            for _ in range(11))
OPT = "opt9cUNhA0"                              # 调度压力峰值(%)（BI 表实证过）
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
L.append(f"rank: {last_rank} -> {new_rank}  recordId={record_id}")

# ---------- 4. 组帧（模板 + 替换字段8） ----------
body = {"type": "BITABLE_TABLE",
        "data": {"member_id": member_id, "user_ticket": ticket, "type": "USER_CHANGES",
                 "token": TABLE, "lang": "zh", "suiteLang": "zh", "localRev": local_rev,
                 "operations": ops_b64, "signature": str(uuid.uuid4()),
                 "content_type": "gzip/base64", "route_key": APP},
        "version": 2, "req_id": random.randint(100, 9999),
        "context": {"os": "windows", "app_version": "1.0.20.1451", "os_version": "10",
                    "platform": "web",
                    "request_id": "".join(random.choice("abcdefghijklmnopqrstuvwxyz"
                                                         "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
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
L.append(f"帧: 模板 {len(tpl)}B -> {len(frame)}B")

# ---------- 5. 发送 ----------
arr = ",".join(str(b) for b in frame)
page.eval_js(f"window.__wsSock.send(new Uint8Array([{arr}]).buffer); 'sent'")
L.append("已发送，等待服务器确认 ...")

# ---------- 6. 验证：接收侧应出现 ACCEPT_COMMIT / APPLY_FINISH ----------
expect_rev = local_rev + 1
ok = False
for _ in range(12):
    time.sleep(1)
    v = page.eval_js("JSON.stringify((window.__wsRecv||[]).map(f=>(f.s||'')+(f.b||'')))")
    recv = json.loads(v if isinstance(v, str) else "[]")
    blob = "\n".join(recv[-15:])
    if "ACCEPT_COMMIT" in blob and f'"token":"{TABLE}"' in blob:
        L.append(f"✅ 收到 ACCEPT_COMMIT（表 {TABLE}）")
        ok = True
    if "APPLY_FINISH" in blob and TABLE in blob:
        L.append(f"✅ 收到 APPLY_FINISH")
        break
L.append("写入" + ("成功 ✅" if ok else "状态未知 ⚠️（请到表格里看一眼是否有「888」记录）"))
L.append(f"测试记录: recordId={record_id} 巡检结果=888 日期=今天")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
