# -*- coding: utf-8 -*-
"""重新加载页面（拿服务端真实状态）+ 读记录数 + 滚到底截图 + 检查删除回执帧"""
import base64, io, json, os, re, subprocess, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "del3.txt")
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
time.sleep(22)          # 等表格数据加载完

txt = ""
try:
    txt = str(page.eval_js("document.body.innerText") or "")
except Exception:
    pass
m = re.search(r"(\d+)\s*条记录", txt)
L.append(f"页面文本里的记录数: {m.group(1) if m else '未识别'}")
if "M0自动化测试" in txt:
    L.append("页面文本里出现了 M0自动化测试（说明有 DOM 层数据）")

# 滚到底
for _ in range(50):
    page.call("Input.dispatchMouseEvent",
              {"type": "mouseWheel", "x": 700, "y": 500, "deltaX": 0, "deltaY": 600})
    time.sleep(0.08)
time.sleep(2)
shot = page.call("Page.captureScreenshot", {"format": "png"})
sp = os.path.join(WS_DIR, "tools", "del3_bottom.png")
io.open(sp, "wb").write(base64.b64decode(shot.get("data", "")))
L.append(f"截图: {sp}")
try:
    txt2 = str(page.eval_js("document.body.innerText") or "")
    m2 = re.search(r"(\d+)\s*条记录", txt2)
    L.append(f"滚动后记录数: {m2.group(1) if m2 else '未识别'}")
except Exception:
    pass

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
