# -*- coding: utf-8 -*-
"""看 exe 目录的台账 / 压力存储 / 文件时间"""
import io
import json
import os
import time

EXE_DIR = r"C:\Users\Smile_Arc\Desktop\FineOps周报填报"
WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS, "tools", "state2.txt")
L = []

for d, tag in ((EXE_DIR, "exe 目录"), (WS, "工作区")):
    L.append(f"\n=== {tag}: {d} ===")
    for f in sorted(os.listdir(d)):
        if f in ("feishu_profile",):
            continue
        p = os.path.join(d, f)
        if os.path.isfile(p):
            L.append(f"  {f}  {os.path.getsize(p)}B  改于 "
                     f"{time.strftime('%m-%d %H:%M:%S', time.localtime(os.path.getmtime(p)))}")

for p in (os.path.join(EXE_DIR, "feishu_ledger.json"),
          os.path.join(WS, "feishu_ledger.json")):
    L.append(f"\n--- {p} ---")
    if os.path.exists(p):
        L.append(io.open(p, encoding="utf-8", errors="replace").read()[:2000])
    else:
        L.append("（不存在）")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
