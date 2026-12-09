# -*- coding: utf-8 -*-
"""启动专属 Edge 配置 + 调试端口，打开飞书多维表格"""
import io, os, subprocess, json, time, urllib.request

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\cdp_launch.txt"
PROFILE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\feishu_profile"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
PORT = 9333
L = []

if not os.path.isdir(PROFILE):
    os.makedirs(PROFILE)
    L.append(f"已创建专属配置目录: {PROFILE}")

subprocess.Popen([EDGE, f"--user-data-dir={PROFILE}",
                  f"--remote-debugging-port={PORT}",
                  "--no-first-run", "--no-default-browser-check",
                  "--window-size", "1280,900", URL])
L.append(f"Edge 已启动 (调试端口 {PORT})")

# 等 CDP 就绪
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # 绕过系统代理
for i in range(30):
    time.sleep(1)
    try:
        with opener.open(f"http://127.0.0.1:{PORT}/json/version", timeout=3) as r:
            v = json.loads(r.read().decode())
        L.append(f"CDP 就绪: {v.get('Browser')}")
        break
    except Exception:
        pass
else:
    L.append("CDP 30 秒未就绪")

try:
    with opener.open(f"http://127.0.0.1:{PORT}/json", timeout=5) as r:
        tabs = json.loads(r.read().decode())
    for t in tabs:
        if t.get("type") == "page":
            L.append(f"  页面: {t.get('title','')[:40]}  {t.get('url','')[:90]}")
except Exception as ex:
    L.append(f"列页面失败: {ex}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
