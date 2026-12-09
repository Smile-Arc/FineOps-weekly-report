# -*- coding: utf-8 -*-
"""探测：切到帆软Report表后，接收帧里有没有字段定义（field id / 选项 id）"""
import base64, io, json, os, re, subprocess, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "schema_probe.txt")
PROFILE = os.path.join(WS_DIR, "feishu_profile")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
FR_URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
          "?table=tblNNgmytPgk2OFD&view=vew0iTB998")
HOOK = io.open(os.path.join(WS_DIR, "tools", "_hook_src.js"), encoding="utf-8").read()
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

subprocess.run(["powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
                "Where-Object { $_.CommandLine -like '*feishu_profile*' } | "
                "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
               capture_output=True, timeout=60)
time.sleep(1.5)
subprocess.Popen([EDGE, f"--user-data-dir={PROFILE}", f"--remote-debugging-port={PORT}",
                  "--no-first-run", "--no-default-browser-check", FR_URL])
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
time.sleep(30)      # 等应用启动 + 快照

L = []
for side in ("__wsRecv", "__wsLog"):
    try:
        items = json.loads(page.eval_js(
            f"JSON.stringify((window.{side}||[]).map(f=>f.s?'S'+f.s:'B'+f.b))") or "[]")
    except Exception as ex:
        L.append(f"{side} 读取失败 {ex}")
        continue
    L.append(f"\n===== {side}: {len(items)} 帧 =====")
    for i, it in enumerate(items):
        try:
            raw = it[1:].encode() if it.startswith("S") else base64.b64decode(it[1:])
        except Exception:
            continue
        txt = raw.decode("utf-8", errors="ignore")
        if any(k in txt for k in ("巡检", "fld", "选项", "select", "选项",
                                 "fieldName", "field_name", "property")):
            L.append(f"\n--- {side} 帧#{i} ({len(raw)}B) ---")
            # 把 JSON 片段截出来
            pos = txt.find('{"')
            L.append(txt[pos:pos + 2500] if pos >= 0 else txt[:1500])

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
page.close()
print("ok", len(L))
