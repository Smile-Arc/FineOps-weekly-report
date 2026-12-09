# -*- coding: utf-8 -*-
"""dump 页面 __wsLog 帧内容（找 ticket/member_id 在哪个帧、什么格式）"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "wslog_dump.txt")
cfg = m.load_config()
task = m.load_tasks(cfg)[0]
fe = m.FeishuWeb(cfg.get("feishu_web") or {})
fe.ensure_browser(task["base_url"])
fe.connect(task["base_url"])

time.sleep(3)
try:
    blob = fe.page.js("JSON.stringify((window.__wsLog||[]).map(f=>f.s||('B'+f.b)))")
    items = json.loads(blob) if isinstance(blob, str) else []
except Exception as ex:
    items = ["读取失败: %s" % ex]

L = ["__wsLog 共 %d 帧" % len(items)]
for i, it in enumerate(items):
    try:
        raw = m.base64.b64decode(it[1:]) if it.startswith("B") else it.encode()
    except Exception:
        raw = it.encode() if isinstance(it, str) else b""
    txt = raw.decode("utf-8", errors="ignore")
    head = txt[:400].replace("\n", " ")
    has_ch = '"channels"' in txt
    has_tk = "user_ticket" in txt
    L.append("[%d] %s channels=%s ticket=%s len=%d :: %s" % (
        i, "BIN" if it.startswith("B") else "STR", has_ch, has_tk, len(txt), head))

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
