# -*- coding: utf-8 -*-
"""解码 del_capture.txt 里的 WS 帧：外层 base64(protobuf) → 内层 JSON → operations(gzip+base64) → OT 操作结构"""
import base64
import gzip
import io
import json
import os
import re

BASE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools"
CAP = os.path.join(BASE, "del_capture.txt")
OUT = os.path.join(BASE, "del_decoded.txt")
L = []


def rd_varint(b, i):
    v, sh = 0, 0
    while True:
        x = b[i]
        i += 1
        v |= (x & 0x7F) << sh
        sh += 7
        if not (x & 0x80):
            return v, i


def pb(buf):
    """通用 protobuf 解析 → [(field, wire, value)]；value 为 int 或 bytes"""
    out, i = [], 0
    n = len(buf)
    while i < n:
        try:
            key, i = rd_varint(buf, i)
        except IndexError:
            break
        fno, wt = key >> 3, key & 7
        if wt == 0:
            v, i = rd_varint(buf, i)
            out.append((fno, wt, v))
        elif wt == 2:
            ln, i = rd_varint(buf, i)
            out.append((fno, wt, buf[i:i + ln]))
            i += ln
        elif wt == 5:
            out.append((fno, wt, buf[i:i + 4]))
            i += 4
        elif wt == 1:
            out.append((fno, wt, buf[i:i + 8]))
            i += 8
        else:
            break
    return out


def txt(b):
    try:
        return b.decode("utf-8")
    except Exception:
        return None


def pb_pretty(buf, indent=0, depth=0):
    """递归美化输出 protobuf"""
    pad = "  " * indent
    if depth > 6:
        return [pad + "...(太深)"]
    lines = []
    for fno, wt, v in pb(buf):
        if wt == 0:
            lines.append(f"{pad}f{fno} = {v}")
        else:
            s = txt(v)
            if s is not None and (s.startswith("{") or s.startswith("[")):
                lines.append(f"{pad}f{fno} (JSON, {len(v)}B):")
                try:
                    lines.append(json.dumps(json.loads(s), ensure_ascii=False, indent=1))
                except Exception:
                    lines.append(pad + "  " + s[:2000])
            elif s is not None and s.isprintable():
                lines.append(f"{pad}f{fno} = \"{s[:400]}\"")
            else:
                sub = pb(v)
                if sub and all(1 <= f <= 20 for f, _, _ in sub):
                    lines.append(f"{pad}f{fno} (嵌套, {len(v)}B):")
                    lines += pb_pretty(v, indent + 1, depth + 1)
                else:
                    lines.append(f"{pad}f{fno} = <binary {len(v)}B> {v[:48].hex()}")
    return lines


raw = io.open(CAP, encoding="utf-8", errors="replace").read()
raw = raw.replace("\x00", "")

# 帧切分：[HH:MM:SS][WS→ op=None len=N]  /  [HH:MM:SS][WS← len=N]
chunks = re.split(r"\n\[(\d{2}:\d{2}:\d{2})\]\[(WS→|WS←)[^\]]*len=(\d+)\]\s*", raw)
L.append(f"帧段数: {(len(chunks) - 1) // 4}")

frames = []
i = 1
while i + 3 < len(chunks):
    frames.append({"ts": chunks[i], "dir": chunks[i + 1], "len": int(chunks[i + 2]), "body": chunks[i + 3]})
    i += 4

L.append(f"解析出帧 {len(frames)} 个\n")

for f in frames:
    if f["dir"] != "WS→":
        continue
    body = f["body"].strip()
    L.append(f"\n{'=' * 70}\n### {f['ts']} {f['dir']} 原始 base64 {len(body)} 字符")
    if len(body) < 8:
        L.append(f"  （短帧：{body!r}）")
        continue
    try:
        blob = base64.b64decode(body + "=" * (-len(body) % 4))
    except Exception as e:
        L.append(f"  base64 解码失败: {e}")
        continue
    fields = pb(blob)
    L.append(f"  外层 protobuf {len(blob)}B，字段: {[(n, w) for n, w, _ in fields]}")

    inner_json = None
    for n, w, v in fields:
        if w == 2:
            s = txt(v)
            if s and s.startswith("{"):
                inner_json = s
                L.append(f"  → 内层 JSON 在 f{n}")
                break
    if inner_json:
        try:
            j = json.loads(inner_json)
        except Exception as e:
            L.append(f"  JSON 解析失败: {e}; 原文 {inner_json[:800]}")
            continue
        brief = {k: (f"<{len(v)}字符>" if isinstance(v, str) and len(v) > 80 else v)
                 for k, v in j.items() if k != "data"}
        L.append("  内层概要: " + json.dumps(brief, ensure_ascii=False))
        d = j.get("data")
        if isinstance(d, dict):
            d2 = {k: (f"<{len(v)}字符>" if isinstance(v, str) and len(v) > 80 else v)
                  for k, v in d.items() if k != "operations"}
            L.append("  data 概要: " + json.dumps(d2, ensure_ascii=False))
            ops = d.get("operations")
            if ops:
                try:
                    opsraw = gzip.decompress(base64.b64decode(ops + "=" * (-len(ops) % 4)))
                except Exception as e:
                    L.append(f"  operations 解压失败: {e}")
                    continue
                L.append(f"\n  >>> operations 解压后 {len(opsraw)}B，结构如下：")
                L += pb_pretty(opsraw, indent=2)
                ops_txt = opsraw.decode("utf-8", errors="replace")
                L.append("\n  >>> 可读片段:")
                L.append("  " + ops_txt[:3000].replace("\n", "\n  "))
        elif d is not None:
            L.append("  data: " + str(d)[:300])

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(frames))
