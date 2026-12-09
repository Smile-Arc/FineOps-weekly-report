# -*- coding: utf-8 -*-
"""M0 收尾：尝试用 DeleteRecords 操作删除测试行（同时验证删除协议，为回滚能力打基础）"""
import base64, gzip, io, json, os, random, re, subprocess, sys, time, urllib.request, uuid
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "m0_delete.txt")
PROFILE = os.path.join(WS_DIR, "feishu_profile")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblbt94FOkP4EXAC"
VIEW = "vew0iTB998"
KNOWN_REC = "recnrumeva4lnm"          # 上一次成功写入的 recordId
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


def get_params(page):
    ticket = member_id = rev = None
    for _ in range(40):
        time.sleep(2)
        try:
            blob = page.eval_js("JSON.stringify((window.__wsLog||[]).map(f=>f.s?'S'+f.s:'B'+f.b))")
            items = json.loads(blob) if isinstance(blob, str) else []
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
            return ticket, member_id, rev
    return ticket, member_id, rev


subprocess.run(["powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
                "Where-Object { $_.CommandLine -like '*feishu_profile*' } | "
                "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
               capture_output=True, timeout=60)
time.sleep(1.5)
subprocess.Popen([EDGE, f"--user-data-dir={PROFILE}", f"--remote-debugging-port={PORT}",
                  "--no-first-run", "--no-default-browser-check", "--window-size=1500,950", URL])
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
ticket, member_id, rev = get_params(page)
L.append(f"ticket={'有' if ticket else '无'} member_id={member_id} localRev={rev}")
if not (ticket and member_id and rev):
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("blocked"); raise SystemExit

# 删除操作的几种候选写法，逐个尝试（只针对我们自己创建的 recordId）
candidates = [
    {"command": "DeleteRecords", "type": 2, "actions": [{
        "action": "data.deleteRecord", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordIds": [KNOWN_REC]}], "syncFlag": 0},
    {"command": "DeleteRecords", "type": 2, "actions": [{
        "action": "data.deleteRecords", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordIds": [KNOWN_REC]}], "syncFlag": 0},
    {"command": "DeleteRecord", "type": 2, "actions": [{
        "action": "data.deleteRecord", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": KNOWN_REC}], "syncFlag": 0},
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
if tpl is None:
    L.append("模板缺失")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("no-template"); raise SystemExit

for idx, ops in enumerate(candidates):
    ops_b64 = base64.b64encode(gzip.compress(
        json.dumps([ops], ensure_ascii=False, separators=(",", ":")).encode("utf-8"))).decode()
    body = {"type": "BITABLE_TABLE",
            "data": {"member_id": member_id, "user_ticket": ticket, "type": "USER_CHANGES",
                     "token": TABLE, "lang": "zh", "suiteLang": "zh", "localRev": rev,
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
    L.append(f"候选#{idx} ({ops['actions'][0]['action']}) 已发送")
    time.sleep(4)
    try:
        blob = page.eval_js("JSON.stringify((window.__wsRecv||[]).map(f=>f.s?'S'+f.s:'B'+f.b))")
        recv = json.loads(blob) if isinstance(blob, str) else []
        tail = []
        for it in recv[-15:]:
            try:
                tail.append(it[1:] if it.startswith("S")
                            else base64.b64decode(it[1:]).decode("utf-8", errors="ignore"))
            except Exception:
                pass
        t = "\n".join(tail)
        if "ACCEPT_COMMIT" in t and TABLE in t:
            L.append("   → ✅ ACCEPT_COMMIT（该写法被接受）")
            m2 = re.findall(r'"version":(\d+)', t)
            if m2:
                rev = int(m2[-1])
            break
        if "error" in t.lower() or "REJECT" in t:
            m3 = re.search(r'\{[^{}]*"(error|code|msg)"[^{}]*\}', t)
            L.append(f"   → ❌ 被拒: {m3.group(0)[:200] if m3 else t[-300:]}")
        else:
            L.append("   → 无明确回执")
    except Exception as ex:
        L.append(f"   → 读取回执异常: {ex}")

time.sleep(3)
try:
    for i in range(45):
        page.call("Input.dispatchMouseEvent",
                  {"type": "mouseWheel", "x": 700, "y": 500, "deltaX": 0, "deltaY": 600})
        time.sleep(0.1)
    time.sleep(2)
    shot = page.call("Page.captureScreenshot", {"format": "png"})
    png = base64.b64decode(shot.get("data", ""))
    sp = os.path.join(WS_DIR, "tools", "m0_after_delete.png")
    io.open(sp, "wb").write(png)
    L.append(f"删除后截图: {sp} ({len(png)} 字节)")
except Exception as ex:
    L.append(f"截图失败: {ex}")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("done")
