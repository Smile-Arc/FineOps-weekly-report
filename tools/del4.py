# -*- coding: utf-8 -*-
"""删除格式 v2：payload 嵌套到 data 下 + 三种变体，用 APPLY_FINISH 版本递增判定"""
import base64, gzip, io, json, os, random, re, subprocess, sys, time, urllib.request, uuid
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "del4.txt")
PROFILE = os.path.join(WS_DIR, "feishu_profile")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblbt94FOkP4EXAC"
VIEW = "vew0iTB998"
KNOWN = ["recnrumeva4lnm"]
URL = f"https://szlanyou.feishu.cn/base/{APP}?table={TABLE}&view={VIEW}"
L = []
HOOK = io.open(os.path.join(WS_DIR, "tools", "_hook_src.js"), encoding="utf-8").read()
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def balanced(buf, start):
    depth, i, s, esc = 0, start, False, False
    while i < len(buf):
        c = buf[i:i+1]
        if s:
            if esc:
                esc = False
            elif c == b'\\':
                esc = True
            elif c == b'"':
                s = False
        else:
            if c == b'"':
                s = True
            elif c == b'{':
                depth += 1
            elif c == b'}':
                depth -= 1
                if depth == 0:
                    return buf[start:i+1]
        i += 1
    return None


def rvi(b, i):
    v, sh = 0, 0
    while True:
        x = b[i]; i += 1
        v |= (x & 0x7F) << sh
        if not (x & 0x80):
            return v, i
        sh += 7


def wvi(n):
    o = b""
    while True:
        x = n & 0x7F
        n >>= 7
        o += bytes([x | (0x80 if n else 0)])
        if not n:
            return o


def ptlv(b):
    out, i = [], 0
    while i < len(b):
        k, i = rvi(b, i)
        f, wt = k >> 3, k & 7
        if wt == 0:
            v, i = rvi(b, i); out.append((f, wt, v))
        elif wt == 2:
            ln, i = rvi(b, i); out.append((f, wt, b[i:i+ln])); i += ln
        elif wt == 5:
            out.append((f, wt, b[i:i+4])); i += 4
        elif wt == 1:
            out.append((f, wt, b[i:i+8])); i += 8
    return out


def btlv(fls):
    o = b""
    for f, wt, v in fls:
        o += wvi((f << 3) | wt)
        o += wvi(v) if wt == 0 else wvi(len(v)) + v
    return o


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
            o = json.loads(js.decode("utf-8"))
        except Exception:
            continue
        for ch in o.get("channels") or []:
            if ch.get("type") == "BITABLE_TABLE" and ch.get("token") == TABLE:
                if (ch.get("revisions") or {}).get("engine_channel"):
                    rev = int(ch["revisions"]["engine_channel"])
        d = o.get("data") or {}
        ticket = d.get("user_ticket") or ticket
        member_id = int(d["member_id"]) if d.get("member_id") else member_id
    if ticket and member_id and rev:
        break
L.append(f"参数: ticket={'有' if ticket else '无'} member_id={member_id} localRev={rev}")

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
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L) + "\nblocked")
    print("blocked"); raise SystemExit

variants = [
    ("V2+data嵌套", {"command": "DeleteRecordsV2", "type": 2, "actions": [{
        "action": "data.deleteRecordV2", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "data": {"recordIds": KNOWN}}], "syncFlag": 0}),
    ("V2 双写", {"command": "DeleteRecordsV2", "type": 2, "actions": [{
        "action": "data.deleteRecordV2", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordIds": KNOWN, "data": {"recordIds": KNOWN}}], "syncFlag": 0}),
    ("V1+data嵌套", {"command": "DeleteRecords", "type": 2, "actions": [{
        "action": "data.deleteRecord", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "data": {"recordIds": KNOWN}}], "syncFlag": 0}),
]

for label, ops in variants:
    rev_now = rev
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
    frame = btlv([(f, wt, json.dumps(body, ensure_ascii=False,
                                      separators=(",", ":")).encode("utf-8") if f == 8 else v)
                  for f, wt, v in ptlv(tpl)])
    arr = ",".join(str(b) for b in frame)
    page.eval_js(f"window.__wsSock.send(new Uint8Array([{arr}]).buffer); 'sent'")
    L.append(f"\n[{label}] 已发送（localRev={rev_now}）")
    applied = False
    for _ in range(10):
        time.sleep(1)
        try:
            items = json.loads(page.eval_js(
                "JSON.stringify((window.__wsRecv||[]).map(f=>f.s?'S'+f.s:'B'+f.b))") or "[]")
        except Exception:
            continue
        tail = []
        for it in items[-14:]:
            try:
                tail.append(it[1:] if it.startswith("S")
                            else base64.b64decode(it[1:]).decode("utf-8", errors="ignore"))
            except Exception:
                pass
        t = "\n".join(tail)
        if "APPLY_FINISH" in t and TABLE in t:
            vs = re.findall(r'"version":(\d+)', t)
            L.append(f"   → ✅ APPLY_FINISH version={vs[-1] if vs else '?'}（生效！）")
            if vs:
                rev = int(vs[-1])
            applied = True
            break
    if applied:
        break
    L.append("   → 无 APPLY_FINISH（未生效）")

time.sleep(2)
try:
    for _ in range(50):
        page.call("Input.dispatchMouseEvent",
                  {"type": "mouseWheel", "x": 700, "y": 500, "deltaX": 0, "deltaY": 600})
        time.sleep(0.08)
    time.sleep(2)
    shot = page.call("Page.captureScreenshot", {"format": "png"})
    io.open(os.path.join(WS_DIR, "tools", "del4_after.png"), "wb").write(
        base64.b64decode(shot.get("data", "")))
    L.append("截图: del4_after.png")
except Exception as ex:
    L.append(f"截图失败: {ex}")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("done")
