# -*- coding: utf-8 -*-
"""端到端真写：构造 USER_CHANGES(AddRecordsV2+SetRecord) 帧经页面 WS 发送
在「帆软Report」表写入一条测试记录，并验证 ACCEPT_COMMIT / 记录可见"""
import base64, gzip, io, json, re, sys, time, urllib.request, uuid
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\write_e2e.txt"
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblNNgmytPgk2OFD"      # 帆软Report
VIEW = "vew0iTB998"
L = []

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

# ---------- 1. 钩子（幂等） ----------
page.eval_js(r"""
(() => {
  if (self.__wsHooked) return 'already';
  self.__wsLog = []; self.__wsSock = null;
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
  self.__wsHooked = true; return 'hooked';
})()
""")

# ---------- 2. clientvars → base 元数据 ----------
page.eval_js(f"""
fetch('/space/api/v1/bitable/{APP}/clientvars?tableID={TABLE}&viewID=&recordLimit=200'
      +'&ondemandLimit=200&needBase=true&viewLazyLoad=true&ondemandVer=2'
      +'&noMissCS=true&optimizationFlag=1&removeFmlExtra=true',
      {{credentials:'include'}})
  .then(r=>r.json()).then(j=>window.__cv=j).catch(e=>window.__cv={{err:String(e)}})
""")
for _ in range(20):
    time.sleep(0.5)
    if page.eval_js("window.__cv ? 'ready' : 'wait'") == "ready":
        break
b64 = page.eval_js("window.__cv.data.base")
base = json.loads(gzip.decompress(base64.b64decode(b64)).decode("utf-8"))
L.append(f"base 解压成功，顶层键: {list(base.keys())[:15]}")

# 表定义（字段/选项/revision）
tbl = None
for tb in base.get("tables", base.get("tableList", [])) or []:
    if tb.get("id") == TABLE or tb.get("tableId") == TABLE or tb.get("token") == TABLE:
        tbl = tb
        break
if tbl is None:
    # 兜底：找含 name 的结构
    L.append("base 顶层未直接找到表，键结构: " +
             json.dumps({k: (type(v).__name__) for k, v in base.items()}, ensure_ascii=False)[:800])
    raise SystemExit(io.open(OUT, "w", encoding="utf-8").write("\n".join(L)) or 1)

L.append(f"表: name={tbl.get('name')} keys={list(tbl.keys())[:20]}")
rev = tbl.get("revision") or tbl.get("rev")
L.append(f"表 revision: {rev}")

fields = tbl.get("fields", [])
for f in fields:
    L.append(f"  字段 {f.get('id')} {f.get('name')} type={f.get('type')} "
             + (f"options={[(o.get('id'), o.get('name')) for o in f.get('property', {}).get('options', [])][:6]}"
                if f.get("property", {}).get("options") else ""))

opt_id = None
for f in fields:
    if f.get("id") == "fld2nIYjzF":
        for o in (f.get("property", {}) or {}).get("options", []):
            if "调度压力峰值" in (o.get("name") or ""):
                opt_id = o.get("id")
L.append(f"「调度压力峰值(%)」选项 id: {opt_id}")

# 最后一条记录的 rank
recs = tbl.get("records", []) or []
last_rank = None
for r_ in recs:
    rk = (r_.get("data", {}) or {}).get("tableRank") if isinstance(r_.get("data"), dict) else None
    if rk:
        last_rank = rk
if last_rank is None and recs:
    last_rank = recs[-1].get("tableRank")
L.append(f"记录数: {len(recs)}  末行 rank: {last_rank}")

# ---------- 3. user_ticket（从钩子日志取最新的） ----------
v = page.eval_js("JSON.stringify(window.__wsLog || [])")
log_frames = json.loads(v if isinstance(v, str) else "[]")
ticket, member_id = None, None
for f in log_frames:
    blob = f.get("s") or ""
    if f.get("b"):
        try:
            blob += base64.b64decode(f["b"]).decode("utf-8", errors="ignore")
        except Exception:
            pass
    m1 = re.search(r'"user_ticket":"([^"]+)"', blob)
    m2 = re.search(r'"member_id":(\d+)', blob)
    if m1:
        ticket = m1.group(1)
    if m2:
        member_id = int(m2.group(1))
L.append(f"user_ticket: {'取到(' + str(len(ticket)) + '字符)' if ticket else '未取到'}  member_id: {member_id}")

# ---------- 4. 构造 operations ----------
import datetime
day_ms = int(time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) * 1000)
record_id = "rec" + "".join(__import__("random").choice(
    "abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(11))
ops = [
    {"command": "AddRecordsV2", "type": 2, "actions": [{
        "action": "data.addRecordV2", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": record_id,
        "data": {"cellData": {"fldsgYILsw": {"type": 5, "value": day_ms}},
                 "tableRank": (last_rank or "i0000000") + "zz",
                 "createdExtraInfo": {"name": "高邦", "enName": "高邦",
                                      "avatarUrl": "https://s3-imfile.feishucdn.com/static-resource/v1/v3_0012d_1dc5e106-efd0-4905-a263-20bdaff30cdg~?image_size=72x72&cut_type=default-face&quality=&format=jpeg&sticker_format=.webp"}}}],
     "syncFlag": 0},
    {"command": "SetRecord", "type": 2, "actions": [{
        "action": "data.setRecord", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": record_id, "viewType": 1,
        "data": {"fld2nIYjzF": {"value": opt_id, "type": 3}}}], "syncFlag": 0},
    {"command": "SetRecord", "type": 2, "actions": [{
        "action": "data.setRecord", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": record_id, "viewType": 1,
        "data": {"fldIEqbIkB": {"type": 1, "value": [{"type": "text", "text": "888"}]}}}],
     "syncFlag": 0},
]
ops_b64 = base64.b64encode(gzip.compress(json.dumps(ops, ensure_ascii=False).encode("utf-8"))).decode()
L.append(f"operations 已构造: recordId={record_id} 压缩后 {len(ops_b64)}B")

# ---------- 5. 组 USER_CHANGES JSON ----------
body = {
    "type": "BITABLE_TABLE",
    "data": {"member_id": member_id, "user_ticket": ticket, "type": "USER_CHANGES",
             "token": TABLE, "lang": "zh", "suiteLang": "zh", "localRev": rev,
             "operations": ops_b64, "signature": str(uuid.uuid4()),
             "content_type": "gzip/base64", "route_key": APP},
    "version": 2, "req_id": 900,
    "context": {"os": "windows", "app_version": "1.0.20.1451", "os_version": "10",
                "platform": "web", "request_id": "PyWrtTest000-2c859b7ae1753bfe5d3893d099110ab4a8bf7443"},
}
body_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))

# ---------- 6. protobuf 模板替换（字段8 = json） ----------
tpl_line = None
for ln in io.open(r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_capture.txt",
                  encoding="utf-8", errors="replace"):
    m = re.match(r"\[WS→\] #\S* (.+)", ln.rstrip("\n"))
    if m and m.group(1) != "2":
        try:
            raw = base64.b64decode(m.group(1))
        except Exception:
            continue
        if "USER_CHANGES" in raw.decode("utf-8", errors="ignore") and TABLE.encode() in raw:
            tpl_line = raw
            break
if tpl_line is None:
    L.append("模板帧未找到（需要 tblNN 的 USER_CHANGES）")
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
                v |= (b & 0x7F) << sh
                sh += 7
                if not (b & 0x80):
                    break
            out.append((fno, wt, v))
        else:
            ln = buf[i]; i += 1       # 本帧所有 LEN 字段 < 128
            out.append((fno, wt, buf[i:i+ln]))
            i += ln
    return out

def build_tlv(fields):
    out = b""
    for fno, wt, v in fields:
        key = bytes([(fno << 3) | wt])
        if wt == 0:
            vv = v
            b = b""
            while True:
                b += bytes([(vv & 0x7F) | (0x80 if vv > 0x7F else 0)])
                vv >>= 7
                if not vv:
                    break
            out += key + b
        else:
            out += key + bytes([len(v)]) + v
    return out

tpl_fields = parse_tlv(tpl_line)
new_fields = [(fno, wt, body_s.encode("utf-8") if fno == 8 else v)
              for fno, wt, v in tpl_fields]
frame = build_tlv(new_fields)
L.append(f"帧构造完成: 模板 {len(tpl_line)}B -> 新帧 {len(frame)}B")
L.append(f"新帧自检(含本地JSON): {body_s[:60] in frame.decode('utf-8', errors='ignore')}")

# ---------- 7. 发送 ----------
arr = ",".join(str(b) for b in frame)
page.eval_js(f"window.__wsSock.send(new Uint8Array([{arr}]).buffer); 'sent'")
L.append("帧已通过页面连接发送")

# ---------- 8. 验证 ----------
time.sleep(3)
v = page.eval_js("JSON.stringify((window.__wsLog||[]).slice(-6).map(f=>({t:f.t,b:(f.b||'').slice(0,80),s:(f.s||'').slice(0,150)})))")
L.append("发送后最后几帧:")
L.append(v[:1500])

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
