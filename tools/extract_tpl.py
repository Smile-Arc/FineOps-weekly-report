# -*- coding: utf-8 -*-
"""从 fs_capture.txt 提取一张 USER_CHANGES 模板帧 → base64 常量，供生产代码内嵌"""
import base64, io, re

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\tpl_const.txt"
TABLE = "tblbt94FOkP4EXAC"
for ln in io.open(WS_DIR + r"\tools\fs_capture.txt", encoding="utf-8", errors="replace"):
    m = re.match(r"\[WS→\] #\S* (.+)", ln.rstrip("\n"))
    if m and m.group(1) != "2":
        try:
            raw = base64.b64decode(m.group(1))
        except Exception:
            continue
        if b"USER_CHANGES" in raw and TABLE.encode() in raw:
            txt = ("TEMPLATE_FRAME_B64 = (\n")
            b64 = base64.b64encode(raw).decode()
            for i in range(0, len(b64), 100):
                txt += f'    "{b64[i:i+100]}"\n'
            txt += ")\n"
            io.open(OUT, "w", encoding="utf-8").write(txt)
            print("ok", len(raw), "bytes ->", len(b64), "b64 chars")
            break
else:
    print("not found")
