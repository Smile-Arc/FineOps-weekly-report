# -*- coding: utf-8 -*-
"""回归：选项按「字段自己」的选项匹配（不再用全局映射，避免跨字段串用 id）"""
import io
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "fix7_test.txt")
L = []

L.append("=== ① _pick_option：按字段自己的选项匹配 ===")
# 两个字段有「同名但 id 不同」的选项（真实场景：联系人名称 / 所属系统 都列系统名）
fldA = {"id": "fldA", "type": 3, "options": [
    {"name": "奕派科技IDC", "id": "optA_IDC"},
    {"name": "奕派科技-系统", "id": "optA_SYS"}]}
fldB = {"id": "fldB", "type": 3, "options": [
    {"name": "奕派科技-系统", "id": "optB_SYS"},
    {"name": "奕派科技IDC", "id": "optB_IDC"}]}
L.append("  字段A「奕派科技IDC」 → %s（应 optA_IDC）" % m._pick_option(fldA, "奕派科技IDC"))
L.append("  字段A「奕派科技-系统」→ %s（应 optA_SYS）" % m._pick_option(fldA, "奕派科技-系统"))
L.append("  字段B「奕派科技-系统」→ %s（应 optB_SYS，不能串成 optA_SYS）"
         % m._pick_option(fldB, "奕派科技-系统"))
L.append("  字段B「奕派科技IDC」 → %s（应 optB_IDC）" % m._pick_option(fldB, "奕派科技IDC"))
L.append("  空格容错：「奕派科技 - 系统」→ %s" % m._pick_option(fldA, " 奕派科技 - 系统 "))
L.append("  不存在的选项 → %r（应 None）" % m._pick_option(fldA, "不存在的选项"))
old_way = {"奕派科技-系统": "optB_SYS"}     # 旧的全局映射：被后出现的字段覆盖
L.append("  （旧全局映射下 A 字段会拿到 %r —— 正是写不进去的原因）"
         % old_way.get("奕派科技-系统"))

L.append("\n=== ② 端到端：真实表按字段选项写入单选字段 ===")
URL = ("https://dongfengyipai.feishu.cn/base/OHNibmyCha2SuPspBFHcU54mnWg"
       "?table=tblyFqy2NWQJJKKv&view=vewKfUFqwm")
app, tid, vid = m._task_table_meta(URL)
LOG = []
m.log = lambda s: LOG.append(str(s))
CFG = os.path.join(WS, "config.json")
BAK = io.open(CFG, encoding="utf-8").read() if os.path.exists(CFG) else None
import time  # noqa: E402
fe = m.FeishuWeb(m.load_config().get("feishu_web") or {})
rid = []
try:
    fe.ensure_browser(URL)
    fe.connect(URL)
    L.append("  goto_table=%s" % fe.goto_table(
        {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}, wait=40))
    sch = fe.discover_schema(timeout=40, table_id=tid)
    bs = sch["fields"]["业务系统"]
    wk = sch["fields"]["工作事项分类"]
    L.append("  业务系统 选项 %d 个；工作事项分类 选项 %d 个"
             % (len(bs.get("options") or []), len(wk.get("options") or [])))
    v1 = bs["options"][0]["name"]
    v2 = wk["options"][0]["name"]
    L.append("  将写入：业务系统=%s / 工作事项分类=%s" % (v1, v2))
    recs = [{"name": "选项验证", "cells": {
        "工作日期": {"kind": "date", "value": int(time.time() * 1000)},
        "工作内容": {"kind": "text", "value": "选项字段验证（临时）"},
        "工作事项分类": {"kind": "option", "value": v2},
        "业务系统": {"kind": "option", "value": v1},
        "运维填报工时": {"kind": "number", "value": 0.5},
    }}]
    res = fe.write_task_records({"table_id": tid, "view_id": vid, "schema": sch},
                                m.dt.date.today(), recs, dry=False)
    L.append("  写入: %s" % res)
    L.append("  last_missing = %s（应为空）" % fe.last_missing)
    rid = [r for _n, r, k in res if k and r]
    if rid:
        L.append("  清理 %s 条" % fe.del_records(tid, rid, view_id=vid))
except Exception:
    import traceback
    L.append("  ❌ 异常:\n" + traceback.format_exc())

L.append("\n--- 日志 ---")
L += LOG
try:
    if BAK is None:
        if os.path.exists(CFG):
            os.remove(CFG)
    else:
        io.open(CFG, "w", encoding="utf-8").write(BAK)
except Exception:
    pass
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
