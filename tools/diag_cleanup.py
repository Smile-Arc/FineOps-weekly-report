# -*- coding: utf-8 -*-
"""诊断专属 Edge / CDP 是否可用，列出当前页面，并清理测试残留行"""
import io
import json
import os
import sys
import urllib.request

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS, "tools", "diag_cleanup.txt")
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
L = []

try:
    with op.open("http://127.0.0.1:9333/json/list", timeout=5) as r:
        tabs = json.loads(r.read().decode())
    L.append("CDP OK，%d 个目标" % len(tabs))
    for t in tabs:
        if t.get("type") == "page":
            L.append("  - %s | %s" % (str(t.get("title", ""))[:40], str(t.get("url", ""))[:110]))
except Exception as ex:
    L.append("CDP 不可用: %s: %s" % (type(ex).__name__, ex))

sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

L.append("\n=== 台账残留（最近 6 天）===")
led = m.load_feishu_ledger()
for d in sorted(led)[-6:]:
    day = led[d] or {}
    ids = day.get("ids") or {}
    txt = []
    for k, v in ids.items():
        txt.append("%s=%s" % (k, v))
    L.append("  %s: ids{%s} content_keys=%s" % (
        d, ", ".join(txt) or "-", list((day.get("content") or {}).keys())))

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
