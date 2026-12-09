# -*- coding: utf-8 -*-
"""dump __wsRecv（响应帧）找 user_ticket/member_id/localRev 的真实位置与格式"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "wsrecv_dump.txt")
cfg = m.load_config()
task = m.load_tasks(cfg)[0]
fe = m.FeishuWeb(cfg.get("feishu_web") or {})
fe.ensure_browser(task["base_url"])
fe.connect(task["base_url"])
time.sleep(3)

try:
    blob = fe.page.js("JSON.stringify((window.__wsRecv||[]).map(f=>f.s||('B'+f.b)))")
    items = json.loads(blob) if isinstance(blob, str) else []
except Exception as ex:
    items = ["读取失败: %s" % ex]

L = ["__wsRecv 共 %d 帧" % len(items)]
for i, it in enumerate(items):
    try:
        raw = m.base64.b64decode(it[1:]) if it.startswith("B") else it.encode()
    except Exception:
        raw = it.encode() if isinstance(it, str) else b""
    txt = raw.decode("utf-8", errors="ignore")
    has_ch = '"channels"' in txt
    has_tk = "user_ticket" in txt
    has_mb = "member_id" in txt
    has_ver = '"version"' in txt or "engine_channel" in txt
    L.append("[%d] %s channels=%s ticket=%s member=%s ver=%s len=%d :: %s" % (
        i, "BIN" if it.startswith("B") else "STR", has_ch, has_tk, has_mb,
        has_ver, len(txt), txt[:200].replace("\n", " ")))

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
