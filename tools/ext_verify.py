# -*- coding: utf-8 -*-
"""用生产代码验证外部表字段解析（新 discover_schema：按 id 合并 + 等就绪 + 孤儿选项补齐）"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "ext_verify.txt")
URL = ("https://dongfengyipai.feishu.cn/base/OHNibmyCha2SuPspBFHcU54mnWg"
       "?table=tblyFqy2NWQJJKKv&view=vewKfUFqwm")
app, tid, vid = m._task_table_meta(URL)
L = []
LOG = []
m.log = lambda s: LOG.append(str(s))

fe = m.FeishuWeb(m.load_config().get("feishu_web") or {})
try:
    L.append("ensure_browser: %s" % fe.ensure_browser(URL))
    fe.connect(URL)
    L.append("goto_table: %s" % fe.goto_table(
        {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}, wait=20))
    t0 = time.time()
    sch = fe.discover_schema(timeout=40, wait=True)     # ← 生产代码：等页面就绪
    fields = sch.get("fields") or {}
    L.append("discover_schema(wait=True) 用时 %.1fs，字段 %d 个" % (time.time() - t0, len(fields)))
    for nm, f in fields.items():
        k = m.field_kind(f.get("type"))
        extra = ""
        if k == "unsupported":
            extra = "  ← " + m.field_skip_reason(f.get("type"))
        elif f.get("options"):
            extra = "  选项 %d 个，首项=%s" % (len(f["options"]), f["options"][0]["name"])
        L.append("  [%s] %-16s id=%s type=%s%s" % (k, nm, f["id"], f["type"], extra))
    L.append("选项表: %d 项" % len(sch.get("options") or {}))
    L.append("\n可配置字段（日期/单选/文本/数字）:")
    for nm, f in fields.items():
        if m.field_kind(f.get("type")) != "unsupported":
            L.append("  · %s" % nm)
except Exception:
    import traceback
    L.append("❌ 异常:\n" + traceback.format_exc())
L.append("\n--- 日志 ---")
L += LOG
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
