# -*- coding: utf-8 -*-
"""M0 可行性验证（内部租户）：专属 Edge → CDP 提前注入钩子 → 重启页面抓启动订阅帧
→ 从帧里取 user_ticket / localRev → 组 USER_CHANGES 帧写入一条测试记录 → 校验并截图"""
import base64, gzip, io, json, os, random, re, subprocess, sys, time, urllib.request, uuid
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "m0.txt")
PROFILE = os.path.join(WS_DIR, "feishu_profile")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblbt94FOkP4EXAC"          # 帆软BI
VIEW = "vew0iTB998"
URL = f"https://szlanyou.feishu.cn/base/{APP}?table={TABLE}&view={VIEW}"
L = []

HOOK = r"""
(() => {
  try {
    if (self.__wsHooked) return;
    self.__wsLog = []; self.__wsRecv = []; self.__wsSock = null;
    const origSend = WebSocket.prototype.send;
    WebSocket.prototype.send = function(data) {
      try {
        self.__wsSock = this;
        let e = {t: Date.now(), url: String(this.url||'').slice(0,120)};
        if (typeof data === 'string') e.s = data.slice(0,60000);
        else if (data instanceof ArrayBuffer)
          e.b = btoa(String.fromCharCode(...new Uint8Array(data).slice(0,120000)));
        else if (data && data.buffer instanceof ArrayBuffer)
          e.b = btoa(String.fromCharCode(...new Uint8Array(data.buffer,
                         data.byteOffset||0, Math.min(data.byteLength,120000))));
        if (e.s || e.b) { self.__wsLog.push(e); if (self.__wsLog.length>200) self.__wsLog.shift(); }
      } catch (x) {}
      return origSend.call(this, data);
    };
    const attach = (sock) => {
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
          if (self.__wsRecv.length > 120) self.__wsRecv.shift();
        } catch (x) {}
      });
      sock.__recvHooked = true;
    };
    setInterval(() => attach(self.__wsSock), 800);
    self.__wsHooked = true;
  } catch (x) {}
})()
"""

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def cdp_targets():
    with opener.open(f"http://127.0.0.1:{PORT}/json", timeout=5) as r:
        return json.loads(r.read().decode())

# ---------- 0) 清理上次残留（只动专属 profile 的 msedge） ----------
subprocess.run(["powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
                "Where-Object { $_.CommandLine -like '*feishu_profile*' } | "
                "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
               capture_output=True, timeout=60)
time.sleep(1.5)

# ---------- 1) 启动专属 Edge ----------
subprocess.Popen([EDGE, f"--user-data-dir={PROFILE}", f"--remote-debugging-port={PORT}",
                  "--no-first-run", "--no-default-browser-check",
                  "--window-size=1500,950", URL])
L.append("Edge 已启动")

tgt = None
for _ in range(40):
    time.sleep(1)
    try:
        tabs = cdp_targets()
    except Exception:
        continue
    for t in tabs:
        if t.get("type") == "page" and "feishu.cn" in t.get("url", ""):
            tgt = t
            break
    if tgt:
        break
if not tgt:
    L.append("❌ 未找到页面 target（CDP 未就绪）")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("no-target")
    raise SystemExit

L.append(f"页面: {tgt['url'][:90]}")
page = CDPPage(tgt["webSocketDebuggerUrl"])
page.call("Page.enable")
# 关键：在页面脚本之前注入钩子，之后 reload 就能抓到启动期的订阅帧
page.call("Page.addScriptToEvaluateOnNewDocument", {"source": HOOK})
L.append("钩子已注册（addScriptToEvaluateOnNewDocument）")
page.call("Page.reload", {"ignoreCache": False})

# ---------- 2) 等登录 + 应用启动，收集启动帧 ----------
ticket = member_id = local_rev = None
login_required = False
for i in range(45):
    time.sleep(2)
    try:
        url = page.eval_js("location.href")
    except Exception:
        continue
    if url and "accounts.feishu.cn" in url:
        login_required = True
        L.append("⚠ 被重定向到登录页（专属浏览器登录态已失效）")
        break
    try:
        blob = page.eval_js(
            "JSON.stringify((window.__wsLog||[]).map(f=>(f.s||''))"
            ".concat((window.__wsLog||[]).filter(f=>f.b).map(f=>atob(f.b))))")
        frames = json.loads(blob) if isinstance(blob, str) else []
    except Exception:
        continue
    big = "\n".join(frames)
    m = re.search(r'"user_ticket":"([^"]+)"', big)
    if m:
        ticket = m.group(1)
    m = re.search(r'"member_id":(\d+)', big)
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
        L.append(f"✅ 启动帧里拿到参数（第 {i * 2}s）")
        break
L.append(f"ticket={'有(' + str(len(ticket)) + ')' if ticket else '无'} "
         f"member_id={member_id} localRev={local_rev}")

if login_required or not (ticket and member_id and local_rev):
    # 记录现状便于诊断
    try:
        n = page.eval_js("JSON.stringify({url:location.href.slice(0,80),title:document.title.slice(0,30),"
                         "n:(window.__wsLog||[]).length,hooked:!!window.__wsHooked})")
        L.append("现状: " + str(n))
    except Exception:
        pass
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("blocked")
    raise SystemExit

# ---------- 3) 构造写入（帆软BI：调度压力峰值(%) = 888，文本列） ----------
def b36(n):
    a = "0123456789abcdefghijklmnopqrstuvwxyz"
    s = ""
    while n:
        s = a[n % 36] + s
        n //= 36
    return s or "0"

record_id = "rec" + "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(11))
day_ms = int(time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")) * 1000)
ops = [
    {"command": "AddRecordsV2", "type": 2, "actions": [{
        "action": "data.addRecordV2", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": record_id,
        "data": {"cellData": {"fldsgYILsw": {"type": 5, "value": day_ms}},
                 "tableRank": "i" + b36(int("003nq58g", 36) + 1048576 * 40).rjust(8, "0")[:8],
                 "createdExtraInfo": {"name": "高邦", "enName": "高邦",
                                      "avatarUrl": "https://s3-imfile.feishucdn.com/static-resource/v1/v3_0012d_1dc5e106-efd0-4905-a263-20bdaff30cdg~?image_size=72x72&cut_type=default-face&quality=&format=jpeg&sticker_format=.webp"}}}],
     "syncFlag": 0},
    {"command": "SetRecord", "type": 2, "actions": [{
        "action": "data.setRecord", "type": 2, "tableId": TABLE, "viewId": VIEW,
        "recordId": record_id, "viewType": 1,
        "data": {"fld2nIYjzF": {"value": "opt9cUNhA0", "type": 3},
                 "fldIEqbIkB": {"type": 1, "value": [{"type": "text", "text": "888"}]}}}],
     "syncFlag": 0},
]
ops_b64 = base64.b64encode(gzip.compress(
    json.dumps(ops, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))).decode()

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

# 模板帧（昨抓的 tblbt94 USER_CHANGES）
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
    print("no-template")
    raise SystemExit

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
L.append(f"帧构造完成 {len(frame)}B，recordId={record_id}")

# ---------- 4) 发送 ----------
arr = ",".join(str(b) for b in frame)
res = page.eval_js(f"(window.__wsSock ? (window.__wsSock.send(new Uint8Array([{arr}]).buffer), 'sent') : 'no-sock')")
L.append(f"发送结果: {res}")

ok = False
for _ in range(15):
    time.sleep(1)
    try:
        blob = page.eval_js(
            "JSON.stringify((window.__wsRecv||[]).map(f=>(f.s||'')).concat("
            "(window.__wsRecv||[]).filter(f=>f.b).map(f=>atob(f.b))))")
        recv = json.loads(blob) if isinstance(blob, str) else []
    except Exception:
        continue
    tail = "\n".join(recv[-20:])
    if "ACCEPT_COMMIT" in tail and TABLE in tail:
        L.append("✅ 收到 ACCEPT_COMMIT")
        ok = True
    if "APPLY_FINISH" in tail and TABLE in tail:
        L.append("✅ 收到 APPLY_FINISH（版本递增）")
        break
L.append("M0 结论: " + ("写入成功 ✅" if ok else "未确认 ⚠（需看截图/表内是否出现 888）"))

# ---------- 5) 截图存证 ----------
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
