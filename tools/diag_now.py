# -*- coding: utf-8 -*-
"""诊断专属 Edge 调试端口与页面状态，结果写入 diag_now.txt"""
import io
import json
import subprocess
import urllib.request

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\diag_now.txt"
L = []
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))

try:
    with op.open("http://127.0.0.1:9333/json/version", timeout=5) as r:
        v = json.loads(r.read().decode())
    L.append(f"CDP OK: {v.get('Browser')}")
    L.append(f"  ws: {v.get('webSocketDebuggerUrl')}")
    have_ver = True
except Exception as e:
    L.append(f"CDP 不可用: {e}")
    have_ver = False

if have_ver:
    try:
        with op.open("http://127.0.0.1:9333/json", timeout=5) as r:
            tabs = json.loads(r.read().decode())
        L.append(f"targets={len(tabs)}")
        for t in tabs:
            L.append(f"  [{t.get('type')}] {str(t.get('title'))[:34]} | {str(t.get('url'))[:100]}")
    except Exception as e:
        L.append(f"枚举 target 失败: {e}")

# 端口占用情况
try:
    r = subprocess.run(["netstat", "-ano"], capture_output=True, timeout=20)
    txt = (r.stdout or b"").decode("gbk", errors="replace")
    hits = [ln.strip() for ln in txt.splitlines() if "9333" in ln]
    L.append(f"netstat 9333 命中 {len(hits)} 行: " + (" | ".join(hits[:5]) if hits else "无"))
except Exception as e:
    L.append(f"netstat 失败: {e}")

# msedge 进程
try:
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq msedge.exe", "/FO", "CSV", "/NH"],
                       capture_output=True, timeout=20)
    txt = (r.stdout or b"").decode("gbk", errors="replace").strip()
    lines = [x for x in txt.splitlines() if x.strip() and "msedge" in x.lower()]
    L.append(f"msedge 进程数: {len(lines)}")
except Exception as e:
    L.append(f"tasklist 失败: {e}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
