# -*- coding: utf-8 -*-
"""从 ws_frames.json 解出每帧的完整 JSON（protobuf 字段8 = json 字符串）"""
import base64, io, json

SRC = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\ws_frames.json"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\ws_json_full.txt"

frames = json.load(io.open(SRC, encoding="utf-8"))
L = []

def balanced_json(buf, start):
    """从 buf[start]=='{' 开始取配平的 JSON 文本"""
    depth, i, in_str, esc = 0, start, False, False
    while i < len(buf):
        c = buf[i:i+1]
        if in_str:
            if esc:
                esc = False
            elif c == b'\\':
                esc = True
            elif c == b'"':
                in_str = False
        else:
            if c == b'"':
                in_str = True
            elif c == b'{':
                depth += 1
            elif c == b'}':
                depth -= 1
                if depth == 0:
                    return buf[start:i+1]
        i += 1
    return buf[start:]          # 截断的 JSON，尽量返回

for f in frames:
    raw = base64.b64decode(f["raw_b64"]) if f.get("raw_b64") else f.get("s", "").encode()
    if len(raw) < 20:
        continue
    L.append(f"\n########## 帧#{f['i']}  {len(raw)}B ##########")
    start = 0
    n = 0
    while True:
        pos = raw.find(b'{"', start)
        if pos < 0:
            break
        js = balanced_json(raw, pos)
        try:
            obj = json.loads(js.decode("utf-8"))
            L.append(f"--- JSON@{pos} (配平完整) ---")
            L.append(json.dumps(obj, ensure_ascii=False, indent=1)[:9000])
            n += 1
        except Exception:
            # 未配平（被截断），也打出来
            L.append(f"--- JSON@{pos} (未配平/截断, {len(js)}B) ---")
            L.append(js.decode("utf-8", errors="replace")[:9000])
            n += 1
        start = pos + max(len(js), 2)
        if n >= 6:
            break

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(L))
