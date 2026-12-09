# -*- coding: utf-8 -*-
"""补删除格式：试 V2 组合 + 从页面内存里搜出测试行的 recordId"""
import base64, gzip, io, json, os, random, re, subprocess, sys, time, urllib.request, uuid
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "del2.txt")
PROFILE = os.path.join(WS_DIR, "feishu_profile")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblbt94FOkP4EXAC"
VIEW = "vew0iTB998"
URL = f"https://szlanyou.feishu.cn/base/{APP}?table={TABLE}&view={VIEW}"
L = []
HOOK = io.open(os.path.join(WS_DIR, "tools", "_hook_src.js"), encoding="utf-8").read()
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def balanced(buf, start):
    depth, i, in_str, esc = 0, start, False, False
    while i < len(buf):
        c = buf[i:i+1]
        if in_str:
            if esc:
                esc = False
            elif c == b'\\':
                esc = True
            elif c == b'"':
                in_str = False
        else:
            if c == b'"':
                in_str = True
            elif c == b'{':
                depth += 1
            elif c == b'}':
                depth -= 1
                if depth == 0:
                    return buf[start:i+1]
        i += 1
    return None


def read_varint(buf, i):
    v, sh = 0, 0
    while True:
        b = buf[i]; i += 1
        v |= (b & 0x7F) << sh
        if not (b & 0x80):
            return v, i
        sh += 7


def write_varint(n):
    out = b""
    while True:
        b = n & 0x7F
        n >>= 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def parse_tlv(buf):
    out, i = [], 0
    while i < len(buf):
        key, i = read_varint(buf, i)
        fno, wt = key >> 3, key & 7
        if wt == 0:
            v, i = read_varint(buf, i)
            out.append((fno, wt, v))
        elif wt == 2:
            ln, i = read_varint(buf, i)
            out.append((fno, wt, buf[i:i+ln])); i += ln
        elif wt == 5:
            out.append((fno, wt, buf[i:i+4])); i += 4
        elif wt == 1:
            out.append((fno, wt, buf[i:i+8])); i += 8
    return out


def build_tlv(fls):
    out = b""
    for fno, wt, v in fls:
        out += write_varint((fno << 3) | wt)
        if wt == 0:
            out += write_varint(v)
        else:
            out += write_varint(len(v)) + v
    return out


subprocess.run(["powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
                "Where-Object { $_.CommandLine -like '*feishu_profile*' } | "
                "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
               capture_output=True, timeout=60)
time.sleep(1.5)
subprocess.Popen([EDGE, f"--user-data-dir={PROFILE}", f"--remote-debugging-port={PORT}",
                  "--no-first-run", "--no-default-browser-check", URL])
tgt = None
for _ in range(40):
    time.sleep(1)
    try:
        with opener.open(f"http://127.0.0.1:{PORT}/json", timeout=5) as r:
            tabs = json.loads(r.read().decode())
    except Exception:
        continue
    for t in tabs:
        if t.get("type") == "page" and "feishu.cn" in t.get("url", ""):
            tgt = t
            break
    if tgt:
        break
if not tgt:
    io.open(OUT, "w", encoding="utf-8").write("no target")
    print("no-target"); raise SystemExit

page = CDPPage(tgt["webSocketDebuggerUrl"])
page.call("Page.enable")
page.call("Page.addScriptToEvaluateOnNewDocument", {"source": HOOK})
page.call("Page.reload", {"ignoreCache": False})

# 等渲染 + 取参数
ticket = member_id = rev = None
for _ in range(40):
    time.sleep(2)
    try:
        items = json.loads(page.eval_js(
            "JSON.stringify((window.__wsLog||[]).map(f=>f.s?'S'+f.s:'B'+f.b))") or "[]")
    except Exception:
        continue
    for it in items:
        try:
            raw = it[1:].encode() if it.startswith("S") else base64.b64decode(it[1:])
        except Exception:
            continue
        pos = raw.find(b'{"channels"')
        if pos < 0:
            continue
        js = balanced(raw, pos)
        if not js:
            continue
        try:
            obj = json.loads(js.decode("utf-8"))
        except Exception:
            continue
        for ch in obj.get("channels") or []:
            if ch.get("type") == "BITABLE_TABLE" and ch.get("token") == TABLE:
                rv = (ch.get("revisions") or {}).get("engine_channel")
                if rv:
                    rev = int(rv)
        d = obj.get("data") or {}
        ticket = d.get("user_ticket") or ticket
        member_id = int(d["member_id"]) if d.get("member_id") else member_id
    if ticket and member_id and rev:
        break
L.append(f"参数: ticket={'有' if ticket else '无'} member_id={member_id} localRev={rev}")

# ---------- 从页面内存搜测试行 recordId ----------
SEARCH = r"""
(() => {
  const TARGET = "M0自动化测试";
  const ids = new Set();
  const seen = new WeakSet();
  const recRe = /^rec[a-z0-9]{10,14}$/;
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 5) return;
    if (seen.has(o)) return;
    seen.add(o);
    let keys;
    try { keys = Object.keys(o); } catch (e) { return; }
    let hit = false;
    for (const k of keys) {
      let v; try { v = o[k]; } catch (e) { continue; }
      if (typeof v === 'string' && v === TARGET) hit = true;
    }
    if (hit) {
      for (const k of keys) {
        let v; try { v = o[k]; } catch (e) { continue; }
        if (typeof v === 'string' && recRe.test(v)) ids.add(v);
      }
    }
    for (const k of keys) {
      let v; try { v = o[k]; } catch (e) { continue; }
      if (v && typeof v === 'object') walk(v, depth + 1);
    }
  };
  let roots = [];
  try { roots = Object.keys(window); } catch (e) {}
  for (const k of roots) {
    let v; try { v = window[k]; } catch (e) { continue; }
    if (v && typeof v === 'object' && !(v instanceof Node) && !(v instanceof Window)) {
      try { walk(v, 0); } catch (e) {}
    }
  }
  return JSON.stringify(Array.from(ids).slice(0, 10));
})()
"""
try:
    ids = json.loads(page.eval_js(SEARCH) or "[]")
except Exception as ex:
    ids = []
    L.append(f"内存搜索异常: {ex}")
L.append(f"内存里找到的测试行 recordId: {ids}")

# ---------- 候选删除写法（含未试过的 V2 组合） ----------
KNOWN = "recnrumeva4lnm"
targets = list(dict.fromkeys((ids or []) + [KNOWN]))
L.append(f"待删除 recordId: {targets}")

cands = [
    ("DeleteRecordsV2/data.deleteRecordV2", "DeleteRecordsV2", "data.deleteRecordV2",
     {"recordIds": targets}),
    ("DeleteRecordV2/data.deleteRecordV2", "DeleteRecordV2", "data.deleteRecordV2",
     {"recordIds": targets}),
    ("DeleteRecords/data.deleteRecord(records数组)", "DeleteRecords", "data.deleteRecord",
     {"records": [{"recordId": r} for r in targets]}),
    ("DeleteRecords/data.deleteRecordV2", "DeleteRecords", "data.deleteRecordV2",
     {"recordIds": targets}),
]

tpl = None
for ln in io.open(os.path.join(WS_DIR, "tools", "fs_capture.txt"), encoding="utf-8",
                  errors="replace"):
    m = re.match(r"\[WS→\] #\S* (.+)", ln.rstrip("\n"))
    if m and m.group(1) != "2":
        try:
            raw = base64.b64decode(m.group(1))
        except Exception:
            continue
        if b"USER_CHANGES" in raw and TABLE.encode() in raw:
            tpl = raw
if tpl is None or not (ticket and member_id and rev):
    L.append("缺模板或缺参数，终止")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("blocked"); raise SystemExit


def send_ops(ops, rev_now):
    ops_b64 = base64.b64encode(gzip.compress(
        json.dumps([ops], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))).decode()
    body = {"type": "BITABLE_TABLE",
            "data": {"member_id": member_id, "user_ticket": ticket, "type": "USER_CHANGES",
                     "token": TABLE, "lang": "zh", "suiteLang": "zh", "localRev": rev_now,
                     "operations": ops_b64, "signature": str(uuid.uuid4()),
                     "content_type": "gzip/base64", "route_key": APP},
            "version": 2, "req_id": random.randint(100, 9999),
            "context": {"os": "windows", "app_version": "1.0.20.1451", "os_version": "10",
                        "platform": "web",
                        "request_id": "".join(random.choice(
                            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
                            for _ in range(11)) + "-2c859b7ae1753bfe5d3893d099110ab4a8bf7443"}}
    body_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    frame = build_tlv([(fno, wt, body_s.encode("utf-8") if fno == 8 else v)
                       for fno, wt, v in parse_tlv(tpl)])
    arr = ",".join(str(b) for b in frame)
    page.eval_js(f"window.__wsSock.send(new Uint8Array([{arr}]).buffer); 'sent'")


for label, cmd, act, payload in cands:
    ops = {"command": cmd, "type": 2,
           "actions": [dict({"action": act, "type": 2, "tableId": TABLE, "viewId": VIEW},
                            **payload)], "syncFlag": 0}
    send_ops(ops, rev)
    L.append(f"\n尝试 [{label}] ...")
    got = False
    for _ in range(8):
        time.sleep(1)
        try:
            items = json.loads(page.eval_js(
                "JSON.stringify((window.__wsRecv||[]).map(f=>f.s?'S'+f.s:'B'+f.b))") or "[]")
        except Exception:
            continue
        tail = []
        for it in items[-12:]:
            try:
                tail.append(it[1:] if it.startswith("S")
                            else base64.b64decode(it[1:]).decode("utf-8", errors="ignore"))
            except Exception:
                pass
        t = "\n".join(tail)
        if f'"token":"{TABLE}"' in t and "ACCEPT_COMMIT" in t:
            L.append("   → ✅ ACCEPT_COMMIT，写法被接受")
            m2 = re.findall(r'"version":(\d+)', t)
            if m2:
                rev = int(m2[-1])
            got = True
            break
    if got:
        break
    L.append("   → 无 ACCEPT_COMMIT")

time.sleep(3)
try:
    for _ in range(50):
        page.call("Input.dispatchMouseEvent",
                  {"type": "mouseWheel", "x": 700, "y": 500, "deltaX": 0, "deltaY": 600})
        time.sleep(0.08)
    time.sleep(2)
    shot = page.call("Page.captureScreenshot", {"format": "png"})
    io.open(os.path.join(WS_DIR, "tools", "del2_after.png"), "wb").write(
        base64.b64decode(shot.get("data", "")))
    L.append("已保存删除后截图 del2_after.png")
except Exception as ex:
    L.append(f"截图失败: {ex}")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("done")
