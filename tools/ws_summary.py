# -*- coding: utf-8 -*-
"""汇总 fs_capture.txt 所有 WS 帧：x-command、path、json.type、含中文"""
import base64, io, re

SRC = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_capture.txt"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\ws_summary.txt"
L = []
idx = 0
for ln in io.open(SRC, encoding="utf-8", errors="replace"):
    ln = ln.rstrip("\n")
    m = re.match(r"\[(WS→|WS←)\] #\S* (.+)", ln)
    if not m:
        continue
    idx += 1
    d, payload = m.group(1), m.group(2)
    if payload == "2":
        L.append(f"#{idx:3d} {d} ping短帧")
        continue
    try:
        raw = base64.b64decode(payload)
    except Exception:
        L.append(f"#{idx:3d} {d} 非base64 {payload[:60]!r}")
        continue
    txt = raw.decode("utf-8", errors="ignore")
    cmd = re.findall(r"api\.[a-z.]+|/api/[a-z/_]+", txt)
    jtypes = re.findall(r'"type":"([^"]+)"', txt)
    cn = re.findall(r"[\u4e00-\u9fff]{2,}", txt)
    has_apply = "APPLY_FINISH" in txt
    # 找 op 关键词
    ops = re.findall(r"InsertRecord|DeleteRecord|EditRecord|AddRecord|UpdateRecord|"
                     r"add_record|cell|Cell|revision|applyOp|ops", txt)
    L.append(f"#{idx:3d} {d} {len(raw):5d}B cmd={cmd[:2]} types={jtypes[:4]} "
             f"ops={sorted(set(ops))[:5]} 中文={cn[:6]}{' APPLY' if has_apply else ''}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", idx)
