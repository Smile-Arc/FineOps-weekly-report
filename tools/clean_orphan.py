# -*- coding: utf-8 -*-
"""清理测试残留行（台账里没有、但表格里存在的孤儿 record）"""
import io
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "clean_orphan.txt")
L = []
logs = []
m.log = lambda msg: logs.append(str(msg))

RIDS = ["rec00n6r56s4ri"]
cfg = m.load_config()
base = (cfg.get("feishu_web") or {}).get("last_url") or m._first_task_url(cfg)
app, tid, vid = m._task_table_meta(base)
L.append("目标表: %s / table_id=%s view=%s" % (base, tid, vid))

fe = m.FeishuWeb(cfg.get("feishu_web") or {})
try:
    fe.ensure_browser(base)
    fe.connect(base)
    fe.wait_params()
    t = {"base_url": base, "table_id": tid, "view_id": vid, "table_name": "BI"}
    if not fe.goto_table(t):
        L.append("❌ 未切到目标表")
    else:
        n = fe.del_records(tid, RIDS, view_id=vid, dry=False)
        L.append("删除回执: %s 条" % n)
except Exception as ex:
    L.append("❌ 异常: %s: %s" % (type(ex).__name__, ex))

L.append("\n--- 日志 ---")
L += logs
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
