# -*- coding: utf-8 -*-
"""从飞书前端 JS bundle 里挖「删除记录」的 OT op 格式"""
import base64, io, json, os, re, subprocess, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "del_probe.txt")
CACHE = os.path.join(WS_DIR, "tools", "js_cache")
PROFILE = os.path.join(WS_DIR, "feishu_profile")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
L = []
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
os.makedirs(CACHE, exist_ok=True)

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
# 等应用把 bundle 都加载完
time.sleep(25)
urls = page.eval_js(
    "JSON.stringify(performance.getEntriesByType('resource')"
    ".map(e=>e.name).filter(n=>/\\.js($|\\?)/.test(n)))")
js_urls = json.loads(urls) if isinstance(urls, str) else []
L.append(f"页面加载的 JS 资源 {len(js_urls)} 个")
# 只挑 bitable/smartable/base 相关的（体量大、含 op 定义）
KEYS = ("smartable", "bitable", "base_", "/base/", "grid", "record")
cand = [u for u in js_urls if any(k in u.lower() for k in KEYS)]
L.append(f"其中 bitable/表相关 {len(cand)} 个")

hits = []
for i, u in enumerate(cand):
    name = os.path.join(CACHE, f"b{i:03d}.js")
    try:
        if not os.path.isfile(name):
            req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
            with opener.open(req, timeout=40) as r:
                data = r.read()
            io.open(name, "wb").write(data)
        else:
            data = io.open(name, "rb").read()
    except Exception as ex:
        L.append(f"  下载失败 {u[:80]}: {ex}")
        continue
    txt = data.decode("utf-8", errors="ignore")
    found = []
    for pat in (r'"DeleteRecords?"', r'"data\.deleteRecords?"', r'"deleteRecords?"',
                r'"RemoveRecords?"', r'"data\.removeRecords?"'):
        for m in re.finditer(pat, txt):
            seg = txt[max(0, m.start() - 220):m.start() + 380]
            found.append(seg)
    if found:
        hits.append((u, len(data), found))
        L.append(f"\n=== {u[:110]}  ({len(data)}B) 命中 {len(found)} 处 ===")
        seen = set()
        for seg in found[:6]:
            key = seg[:80]
            if key in seen:
                continue
            seen.add(key)
            L.append("  ..." + seg.replace("\n", " ") + "...")
L.append(f"\n命中文件数: {len(hits)}")
page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
