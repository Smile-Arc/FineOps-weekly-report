# -*- coding: utf-8 -*-
"""从 del_capture.txt 的页面钩子日志里，找出「删除帧」是发在哪个 WebSocket 上的"""
import base64
import io
import json
import os
import re

BASE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools"
CAP = os.path.join(BASE, "del_capture.txt")
OUT = os.path.join(BASE, "ws_url_probe.txt")
L = []

raw = io.open(CAP, encoding="utf-8", errors="replace").read()
L.append(f"文件 {len(raw)} 字符")
idx = raw.find("--- 页面钩子日志")
L.append(f"钩子日志位置: {idx}")
if idx < 0:
    L.append("没有钩子日志段；尾部 1500 字：\n" + raw[-1500:])
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    raise SystemExit

seg = raw[idx:]
m = re.search(r"---\n(\[.*)", seg, re.S)
try:
    log = json.loads(m.group(1))
except Exception as e:
    L.append(f"解析失败 {e}；原文前 800：{seg[:800]}")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    raise SystemExit

L.append(f"钩子帧数: {len(log)}")
urls = {}
for it in log:
    u = str(it.get("u") or "?")
    urls[u] = urls.get(u, 0) + 1
L.append("\n=== 出现过的 WebSocket 地址 ===")
for u, n in sorted(urls.items(), key=lambda x: -x[1]):
    L.append(f"  {n:>4} 帧  {u}")

L.append("\n=== 含 DeleteRecords / USER_CHANGES 的帧 ===")
for it in log:
    b = str(it.get("b") or "")
    if not b:
        continue
    try:
        rawd = it["b"] if not str(it.get("b", "")).startswith("B") else base64.b64decode(b[1:])
        t = base64.b64decode(b + "=" * (-len(b) % 4))
        txt = t.decode("utf-8", errors="ignore")
    except Exception:
        txt = b
    if "DeleteRecords" in txt or "USER_CHANGES" in txt or "addRecordV2" in txt:
        L.append(f"  [{it.get('t')}] url={str(it.get('u'))[:110]} len={len(txt)}")
        for kw in ("DeleteRecordsV2", "addRecordV2", "USER_CHANGES", "deleteRecordV2"):
            if kw in txt:
                p = txt.find(kw)
                L.append(f"     …{txt[max(0, p - 120):p + 260]}…")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(log))
