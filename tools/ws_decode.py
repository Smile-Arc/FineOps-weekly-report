# -*- coding: utf-8 -*-
"""解码 fs_capture.txt 里的 WS 帧（base64 protobuf），找记录创建操作"""
import base64, io, re, json

SRC = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_capture.txt"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_ws_decode.txt"

L = []
for ln in io.open(SRC, encoding="utf-8", errors="replace"):
    ln = ln.rstrip("\n")
    m = re.match(r"\[(WS→|WS←)\] #\S* (.+)", ln)
    if not m:
        continue
    direction, payload = m.group(1), m.group(2)
    if payload in ("2",):
        L.append(f"{direction} 短帧: {payload!r}")
        continue
    try:
        raw = base64.b64decode(payload)
    except Exception:
        L.append(f"{direction} 非base64: {payload[:100]}")
        continue
    # 提取可读片段
    texts = re.findall(rb"[\x20-\x7e]{4,}", raw)
    utf8s = re.findall(r"(?:[\u4e00-\u9fff]|[\x20-\x7e]){4,}", raw.decode("utf-8", errors="ignore"))
    L.append(f"{direction} {len(raw)}B  hex头={raw[:16].hex()}")
    joined = b" | ".join(texts).decode("latin1")
    L.append(f"      ASCII片段: {joined[:600]}")
    if utf8s and utf8s != texts:
        u = " | ".join(utf8s)
        if "\\u" not in u:
            L.append(f"      含中文片段: {u[:400]}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(L))
