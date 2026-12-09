# -*- coding: utf-8 -*-
"""诊断：exe 目录内容 / 配置 / 台账 / 压力存储 / 浏览器端口状态"""
import io
import json
import os
import time
import urllib.request

EXE_DIR = r"C:\Users\Smile_Arc\Desktop\FineOps周报填报"
WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "state.txt")
L = []


def show_file(p, title, limit=2500):
    L.append(f"\n===== {title}: {p} =====")
    if not os.path.exists(p):
        L.append("（不存在）")
        return
    try:
        t = io.open(p, encoding="utf-8", errors="replace").read()
        L.append(t[:limit])
    except Exception as e:
        L.append(f"读取失败: {e}")


L.append("=== exe 目录 ===")
if os.path.isdir(EXE_DIR):
    for f in sorted(os.listdir(EXE_DIR)):
        p = os.path.join(EXE_DIR, f)
        try:
            L.append(f"  {f}  {os.path.getsize(p)} 字节  改于 "
                     f"{time.strftime('%m-%d %H:%M', time.localtime(os.path.getmtime(p)))}")
        except Exception:
            L.append(f"  {f}")
else:
    L.append("目录不存在")

show_file(os.path.join(EXE_DIR, "config.json"), "exe 配置")
show_file(os.path.join(EXE_DIR, "feishu_ledger.json"), "台账")
show_file(os.path.join(WS_DIR, "feishu_ledger.json"), "台账(工作区)")
show_file(os.path.join(WS_DIR, "pressure_store.json"), "调度压力累计(工作区)", 1200)
show_file(os.path.join(EXE_DIR, "run.log"), "run.log 尾部", 200)

# run.log 取尾部
p = os.path.join(EXE_DIR, "run.log")
if os.path.exists(p):
    try:
        t = io.open(p, encoding="utf-8", errors="replace").read()
        L.append("\n===== run.log 最后 2500 字 =====")
        L.append(t[-2500:])
    except Exception as e:
        L.append(f"run.log 读取失败: {e}")

L.append("\n=== 浏览器调试端口 ===")
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    with op.open("http://127.0.0.1:9333/json/version", timeout=5) as r:
        L.append("9333 OK: " + str(json.loads(r.read().decode()).get("Browser")))
    with op.open("http://127.0.0.1:9333/json", timeout=5) as r:
        for t in json.loads(r.read().decode()):
            if t.get("type") == "page":
                L.append(f"  page: {str(t.get('title'))[:30]} | {str(t.get('url'))[:100]}")
except Exception as e:
    L.append(f"9333 不可用: {e}")

# 进程
import subprocess
r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq msedge.exe", "/FO", "CSV", "/NH"],
                   capture_output=True, timeout=20)
lines = [x for x in (r.stdout or b"").decode("gbk", errors="replace").splitlines() if "msedge" in x.lower()]
L.append(f"msedge 进程数: {len(lines)}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
