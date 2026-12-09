# -*- coding: utf-8 -*-
"""M0 v2：正规解析心跳帧取 localRev/ticket/member_id → 写入一条测试记录 → 校验 + 截图"""
import base64, gzip, io, json, os, random, re, subprocess, sys, time, urllib.request, uuid
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "m0v2.txt")
PROFILE = os.path.join(WS_DIR, "feishu_profile")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblbt94FOkP4EXAC"          # 帆软BI（内部租户）
VIEW = "vew0iTB998"
URL = f"https://szlanyou.feishu.cn/base/{APP}?table={TABLE}&view={VIEW}"
TEST_TEXT = "M0自动化测试"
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
    """完整 protobuf TLV 解析（变长 key / 变长 length）"""
    out, i = [], 0
    while i < len(buf):
        key, i = read_varint(buf, i)
        fno, wt = key >> 3, key & 7
        if wt == 0:
            v, i = read_varint(buf, i)
            out.append((fno, wt, v))
        elif wt == 2:
            ln, i = read_varint(buf, i)
            out.append((fno, wt, buf[i:i+ln]))
            i += ln
        elif wt == 5:
            out.append((fno, wt, buf[i:i+4])); i += 4
        elif wt == 1:
            out.append((fno, wt, buf[i:i+8])); i += 8
        else:
            raise RuntimeError(f"未知 wire type {wt}")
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


# ---------- 启动 + 注入 + 重启 ----------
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
    io.open(OUT, "w", encoding="utf-8").write("CDP 未就绪")
    print("no-target"); raise SystemExit

page = CDPPage(tgt["webSocketDebuggerUrl"])
page.call("Page.enable")
page.call("Page.addScriptToEvaluateOnNewDocument", {"source": HOOK})
page.call("Page.reload", {"ignoreCache": False})
L.append("已启动并注入钩子，等待心跳帧 ...")

# ---------- 从心跳帧解析参数 ----------
ticket = member_id = local_rev = None
for i in range(50):
    time.sleep(2)
    try:
        blob = page.eval_js(
            "JSON.stringify((window.__wsLog||[]).map(f=>f.s?'S'+f.s:'B'+f.b))")
        raw_list = json.loads(blob) if isinstance(blob, str) else []
    except Exception:
        continue
    for item in raw_list:
        try:
            raw = item[1:].encode() if item.startswith("S") else base64.b64decode(item[1:])
        except Exception:
            continue
        pos = raw.find(b'{"channels"')
        if pos < 0:
            continue
        js = balanced(raw, pos)
        if js is None:
            continue
        try:
            obj = json.loads(js.decode("utf-8"))
        except Exception:
            continue
        chans = obj.get("channels") or []
        for ch in chans:
            if ch.get("type") == "BITABLE_TABLE" and ch.get("token") == TABLE:
                rv = (ch.get("revisions") or {}).get("engine_channel")
                if rv:
                    local_rev = int(rv)
        d = obj.get("data") or {}
        if d.get("user_ticket"):
            ticket = d["user_ticket"]
        if d.get("member_id"):
            member_id = int(d["member_id"])
    if ticket and member_id and local_rev:
        L.append(f"✅ 第 {i * 2}s 从心跳帧取到全部参数")
        break
L.append(f"ticket={'有(' + str(len(ticket)) + ')' if ticket else '无'} "
         f"member_id={member_id} localRev={local_rev}")
if not (ticket and member_id and local_rev):
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("blocked")
    raise SystemExit

# ---------- 组写入操作 ----------
def b36(n):
    a = "0123456789abcdefghijklmnopqrstuvwxyz"
    s = ""
    while n:
        s = a[n % 36] + s
        n //= 36
    return s or "0"

record_id = "rec" + "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(11))
day_ms = int(time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) * 1000)
rank = "i" + b36(int("003nq58g", 36) + 1048576 * 30).rjust(8, "0")[:8]
ops = [
    {"command": "AddRecordsV2", "type": 2, "actions": [{
        "action": "data.addRecordV2", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": record_id,
        "data": {"cellData": {"fldsgYILsw": {"type": 5, "value": day_ms}},
                 "tableRank": rank,
                 "createdExtraInfo": {"name": "高邦", "enName": "高邦",
                                      "avatarUrl": "https://s3-imfile.feishucdn.com/static-resource/v1/v3_0012d_1dc5e106-efd0-4905-a263-20bdaff30cdg~?image_size=72x72&cut_type=default-face&quality=&format=jpeg&sticker_format=.webp"}}}],
     "syncFlag": 0},
    {"command": "SetRecord", "type": 2, "actions": [{
        "action": "data.setRecord", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": record_id, "viewType": 1,
        "data": {"fld2nIYjzF": {"value": "opt9cUNhA0", "type": 3},
                 "fldIEqbIkB": {"type": 1, "value": [{"type": "text", "text": TEST_TEXT}]}}}],
     "syncFlag": 0},
]
ops_b64 = base64.b64encode(gzip.compress(
    json.dumps(ops, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))).decode()
L.append(f"operations 就绪 recordId={record_id} rank={rank} 文本={TEST_TEXT}")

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
                        for _ in range(11)) + "-2c859b7ae1753bfe5d3893d099110ab4a8bf7443"}}
body_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))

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
    L.append("❌ 模板帧缺失")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("no-template"); raise SystemExit

frame = build_tlv([(fno, wt, body_s.encode("utf-8") if fno == 8 else v)
                   for fno, wt, v in parse_tlv(tpl)])
L.append(f"帧构造完成 {len(frame)}B")

# ---------- 发送 ----------
arr = ",".join(str(b) for b in frame)
res = page.eval_js(
    f"(window.__wsSock ? (window.__wsSock.send(new Uint8Array([{arr}]).buffer), 'sent') : 'no-sock')")
L.append(f"发送: {res}")

ok = False
for _ in range(20):
    time.sleep(1)
    try:
        blob = page.eval_js(
            "JSON.stringify((window.__wsRecv||[]).map(f=>f.s?'S'+f.s:'B'+f.b))")
        recv = json.loads(blob) if isinstance(blob, str) else []
    except Exception:
        continue
    txt = []
    for item in recv[-25:]:
        try:
            txt.append(item[1:] if item.startswith("S")
                       else base64.b64decode(item[1:]).decode("utf-8", errors="ignore"))
        except Exception:
            pass
    tail = "\n".join(txt)
    if "ACCEPT_COMMIT" in tail and TABLE in tail:
        L.append("✅ 收到 ACCEPT_COMMIT")
        ok = True
    if "APPLY_FINISH" in tail and TABLE in tail:
        m2 = re.findall(r'"version":(\d+)', tail)
        L.append(f"✅ 收到 APPLY_FINISH version={m2[-1] if m2 else '?'}（发送时 localRev={local_rev}）")
        break
L.append("M0 结论: " + ("写入成功 ✅" if ok else "未确认 ⚠"))

try:
    shot = page.call("Page.captureScreenshot", {"format": "png"})
    png = base64.b64decode(shot.get("data", ""))
    if png:
        sp = os.path.join(WS_DIR, "tools", "m0_screenshot.png")
        io.open(sp, "wb").write(png)
        L.append(f"截图: {sp} ({len(png)} 字节)")
except Exception as ex:
    L.append(f"截图失败: {ex}")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("done")
