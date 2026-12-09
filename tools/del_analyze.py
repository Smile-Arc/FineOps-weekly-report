# -*- coding: utf-8 -*-
"""分析 del_capture.txt：找出删除动作的帧并解析结构"""
import io
import json
import os
import re

BASE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools"
CAP = os.path.join(BASE, "del_capture.txt")
OUT = os.path.join(BASE, "del_analyze.txt")
L = []

L.append("=== 状态文件 ===")
sp = os.path.join(BASE, "del_status.txt")
L.append(io.open(sp, encoding="utf-8", errors="replace").read() if os.path.exists(sp) else "无")

if not os.path.exists(CAP):
    L.append("抓包文件不存在")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    raise SystemExit

raw = io.open(CAP, encoding="utf-8", errors="replace").read()
L.append(f"\n=== 抓包文件 {len(raw)} 字符 ===")

# 按帧头切分
parts = re.split(r"\n\[(\d{2}:\d{2}:\d{2})\]\[(WS[→←]) op=(\d+) len=(\d+)\]", raw)
L.append(f"帧段数: {(len(parts) - 1) // 5}")

frames = []
i = 1
while i + 4 < len(parts):
    ts, d, op, ln = parts[i], parts[i + 1], parts[i + 2], parts[i + 3]
    body = parts[i + 4]
    frames.append({"ts": ts, "dir": d, "op": op, "len": int(ln), "body": body})
    i += 5

L.append(f"解析出帧: {len(frames)}")

KW = ("Delete", "delete", "RecordId", "recordId", "recordIds", "delRecord")
hit = [f for f in frames if any(k in f["body"] for k in KW)]
L.append(f"含删除关键词的帧: {len(hit)}")

for idx, f in enumerate(hit):
    L.append(f"\n########## 命中帧 {idx + 1}  {f['ts']} {f['dir']} op={f['op']} len={f['len']} ##########")
    b = f["body"]
    # 1) 直接找 JSON 片段
    for m in re.finditer(r'\{[^{}]{0,400}(?:Delete|delete)[^{}]{0,400}\}', b):
        L.append("  [JSON片段] " + m.group(0)[:1200])
    # 2) 找关键词上下文
    for k in KW:
        for m in re.finditer(re.escape(k), b):
            s = max(0, m.start() - 400)
            L.append(f"  [上下文 {k}] ...{b[s:m.start() + 600]}...")
            break
    # 3) 尝试 base64+gzip 解压
    try:
        import base64
        import gzip
        for m in re.finditer(r'[A-Za-z0-9+/=]{80,}', b):
            t = m.group(0)
            try:
                pad = t + "=" * (-len(t) % 4)
                d = gzip.decompress(base64.b64decode(pad))
                L.append("  [gunzip 成功] " + d.decode("utf-8", errors="replace")[:3000])
                break
            except Exception:
                continue
    except Exception as e:
        L.append(f"  gunzip 失败: {e}")

# 另外：把所有帧的「命令名/type」汇总一下（看删除落在哪个命令里）
L.append("\n=== 全部帧摘要 ===")
for f in frames:
    b = f["body"]
    names = set(re.findall(r'"(?:command|type|cmd|action|op)"\s*:\s*"([A-Za-z_.]{3,40})"', b))
    mark = "  <<<" if any(k in b for k in KW) else ""
    L.append(f"{f['ts']} {f['dir']} len={f['len']:>7} {sorted(names)}{mark}")

# 页面钩子日志
m = re.search(r"---\s*页面钩子日志.*?---\n(.*?)(?:\n---|\Z)", raw, re.S)
if m:
    L.append("\n=== 页面钩子日志（截取） ===")
    try:
        log = json.loads(m.group(1).strip())
        for it in log:
            b = str(it.get("b", ""))
            mark = "  <<<" if any(k in b for k in KW) else ""
            L.append(f"{it.get('d')} len={len(b):>7}{mark} {b[:200]}")
    except Exception as e:
        L.append(f"解析钩子日志失败: {e}; 原文 {m.group(1)[:600]}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(frames), len(hit))
