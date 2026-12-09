# -*- coding: utf-8 -*-
"""完整 dump 含 channels/ticket 的帧，定位 JSON 的确切结构"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "frame_full.txt")
cfg = m.load_config()
task = m.load_tasks(cfg)[0]
fe = m.FeishuWeb(cfg.get("feishu_web") or {})
fe.ensure_browser(task["base_url"])
fe.connect(task["base_url"])
time.sleep(3)

for arrname in ("__wsLog", "__wsRecv"):
    try:
        blob = fe.page.js("JSON.stringify((window[%r]||[]).map(f=>f.s||('B'+f.b)))" % arrname)
        items = json.loads(blob) if isinstance(blob, str) else []
    except Exception as ex:
        items = []

L = []
for arrname, items in (("__wsLog", None),):
    try:
        blob = fe.page.js("JSON.stringify((window.__wsLog||[]).map(f=>f.s||('B'+f.b)))")
        items = json.loads(blob) if isinstance(blob, str) else []
    except Exception:
        items = []
    for i, it in enumerate(items):
        try:
            raw = m.base64.b64decode(it[1:]) if it.startswith("B") else it.encode()
        except Exception:
            raw = it.encode() if isinstance(it, str) else b""
        txt = raw.decode("utf-8", errors="ignore")
        if "channels" not in txt:
            continue
        L.append("===== __wsLog[%d] len=%d =====" % (i, len(txt)))
        # 打印 channels 前后 1200 字符
        p = txt.find("channels")
        L.append(txt[max(0, p - 200): p + 1200])
        L.append("")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
