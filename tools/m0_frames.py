# -*- coding: utf-8 -*-
"""诊断：启动期抓到的帧都长什么样？找 localRev / revisions / version 的来源"""
import base64, io, json, os, re, subprocess, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "m0_frames.txt")
PROFILE = os.path.join(WS_DIR, "feishu_profile")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
TABLE = "tblbt94FOkP4EXAC"
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       f"?table={TABLE}&view=vew0iTB998")

HOOK = io.open(os.path.join(WS_DIR, "tools", "_hook_src.js"), encoding="utf-8").read()

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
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

# 收 130 秒（覆盖 30s 心跳至少 4 轮）
frames = []
for i in range(65):
    time.sleep(2)
    try:
        blob = page.eval_js(
            "JSON.stringify((window.__wsLog||[]).map(f=>({t:f.t,s:f.s,b:f.b})))")
        frames = json.loads(blob) if isinstance(blob, str) else []
    except Exception:
        continue

L = [f"共 {len(frames)} 帧（含发送侧；接收侧请另看 __wsRecv）"]
kw = {}
for idx, f in enumerate(frames):
    raw = f.get("s") or ""
    if f.get("b"):
        try:
            raw += base64.b64decode(f["b"]).decode("utf-8", errors="ignore")
        except Exception:
            pass
    for k in ("user_ticket", "revisions", "engine_channel", "version", "USER_CHANGES",
              "heartbeat", "watch", "WATCH", "token", TABLE):
        if k in raw:
            kw.setdefault(k, []).append(idx)
    L.append(f"\n--- 帧#{idx} {len(raw)}B ---")
    L.append(raw[:700])

L.append("\n\n=== 关键词出现帧号 ===")
for k, v in kw.items():
    L.append(f"  {k}: {v[:12]}")

# 也看看有没有 revisions 数值
for idx, f in enumerate(frames):
    raw = f.get("s") or ""
    if f.get("b"):
        try:
            raw += base64.b64decode(f["b"]).decode("utf-8", errors="ignore")
        except Exception:
            pass
    for m in re.finditer(r'"engine_channel":(\d+)', raw):
        L.append(f"  engine_channel={m.group(1)} 在帧#{idx}")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
