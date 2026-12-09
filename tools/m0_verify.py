# -*- coding: utf-8 -*-
"""验证：把表格滚到底部截图，看 M0 测试行是否真的写进去了 + 读记录数"""
import base64, io, json, os, re, subprocess, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "m0_verify.txt")
PROFILE = os.path.join(WS_DIR, "feishu_profile")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
L = []
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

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

# 等表格渲染
for _ in range(30):
    time.sleep(2)
    try:
        txt = page.eval_js("(document.body.innerText||'').slice(0,4000)")
    except Exception:
        continue
    if txt and "条记录" in str(txt):
        break
m = re.search(r"(\d+)\s*条记录", str(txt))
L.append(f"当前记录数（底部统计）: {m.group(1) if m else '未识别'}")

# 滚到底：在表格区域连续派发滚轮事件
for i in range(45):
    page.call("Input.dispatchMouseEvent", {
        "type": "mouseWheel", "x": 700, "y": 500, "deltaX": 0, "deltaY": 600,
        "modifiers": 0})
    time.sleep(0.12)
time.sleep(2)

shot = page.call("Page.captureScreenshot", {"format": "png"})
png = base64.b64decode(shot.get("data", ""))
sp = os.path.join(WS_DIR, "tools", "m0_bottom.png")
io.open(sp, "wb").write(png)
L.append(f"底部截图: {sp} ({len(png)} 字节)")

try:
    txt2 = page.eval_js("(document.body.innerText||'').slice(0,4000)")
    m2 = re.search(r"(\d+)\s*条记录", str(txt2))
    L.append(f"滚动后记录数: {m2.group(1) if m2 else '未识别'}")
except Exception:
    pass

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
