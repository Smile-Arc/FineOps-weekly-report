# -*- coding: utf-8 -*-
"""解出 fs_capture.txt 里所有 WS→ USER_CHANGES 帧的完整内层 JSON"""
import base64, io, re

SRC = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_capture.txt"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\user_changes.txt"

def balanced_json(buf, start):
    depth, i, in_str, esc = 0, start, False, False
    while i < len(buf):
        c = buf[i:i+1]
        if in_str:
            if esc: esc = False
            elif c == b'\\': esc = True
            elif c == b'"': in_str = False
        else:
            if c == b'"': in_str = True
            elif c == b'{': depth += 1
            elif c == b'}':
                depth -= 1
                if depth == 0:
                    return buf[start:i+1]
        i += 1
    return None

L = []
idx = 0
for ln in io.open(SRC, encoding="utf-8", errors="replace"):
    ln = ln.rstrip("\n")
    m = re.match(r"\[(WS→|WS←)\] #\S* (.+)", ln)
    if not m:
        continue
    idx += 1
    d, payload = m.group(1), m.group(2)
    if d != "WS→" or payload == "2":
        continue
    try:
        raw = base64.b64decode(payload)
    except Exception:
        continue
    txt = raw.decode("utf-8", errors="ignore")
    if "USER_CHANGES" not in txt:
        continue
    L.append(f"\n############ 帧#{idx} USER_CHANGES {len(raw)}B ############")
    pos = 0
    while True:
        pos = txt.find('{"', pos)
        if pos < 0:
            break
        js = balanced_json(raw, pos)
        if js is None:
            L.append(f"[未配平 JSON @{pos}] {txt[pos:pos+3000]}")
            break
        L.append(js.decode("utf-8", errors="replace"))
        pos += len(js)

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(L))
