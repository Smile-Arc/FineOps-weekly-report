# -*- coding: utf-8 -*-
"""端到端：①真实页面按表过滤（应只得到本表字段）②写入含小数 0.5 的数字字段并核对"""
import base64
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "fix5_e2e.txt")
PNG = os.path.join(WS, "tools", "fix5_row.png")
URL = ("https://dongfengyipai.feishu.cn/base/OHNibmyCha2SuPspBFHcU54mnWg"
       "?table=tblyFqy2NWQJJKKv&view=vewKfUFqwm")
app, tid, vid = m._task_table_meta(URL)
L, LOG = [], []
m.log = lambda s: LOG.append(str(s))
CFG = os.path.join(WS, "config.json")
BAK = io.open(CFG, encoding="utf-8").read() if os.path.exists(CFG) else None

fe = m.FeishuWeb(m.load_config().get("feishu_web") or {})
try:
    L.append("ensure_browser: %s" % fe.ensure_browser(URL))
    fe.connect(URL)
    t = {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}
    ok = fe.goto_table(t, wait=30)
    L.append("goto_table=%s revs=%s" % (ok, fe.revs))

    # ① 真实页面：带 table_id 过滤
    sch = fe.discover_schema(timeout=40, table_id=tid)
    L.append("\n带 table_id 过滤 → %d 个字段" % len(sch["fields"]))
    for nm, f in sch["fields"].items():
        L.append("   %-16s type=%-5s kind=%-11s opts=%d" % (
            nm, f["type"], m.field_kind(f["type"]), len(f.get("options") or [])))
    sch2 = fe.discover_schema(timeout=40)      # 不过滤对照
    L.append("不带过滤（对照）→ %d 个字段" % len(sch2["fields"]))

    # ② 端到端写入：数字字段 0.5
    recs = [{"name": "小数验证", "cells": {
        "工作日期": {"kind": "date", "value": int(time.time() * 1000)},
        "工作内容": {"kind": "text", "value": "小数写入验证（临时行）"},
        "工作事项分类": {"kind": "option", "value": "日常巡检"},
        "运维填报工时": {"kind": "number", "value": 0.5},
    }}]
    task = {"table_id": tid, "view_id": vid, "schema": sch}
    res = fe.write_task_records(task, m.dt.date.today(), recs, dry=False)
    L.append("\n写入结果: %s" % res)
    rid = [r for _n, r, k in res if k and r]
    L.append("recordId: %s" % rid)
    time.sleep(3)
    try:
        s = fe.page.call("Page.captureScreenshot", {"format": "png"}, timeout=60)
        io.open(PNG, "wb").write(base64.b64decode(s.get("data", "")))
        L.append("截图: %s" % PNG)
    except Exception as ex:
        L.append("截图失败: %s" % ex)
    # 清理
    if rid:
        try:
            n = fe.del_records(tid, rid, view_id=vid)
            L.append("清理：已删除 %s 条" % n)
        except Exception as ex:
            L.append("⚠ 清理失败: %s（recordId=%s 需手工删）" % (ex, rid))
except Exception:
    import traceback
    L.append("❌ 异常:\n" + traceback.format_exc())

L.append("\n--- 日志 ---")
L += LOG
try:
    if BAK is None:
        if os.path.exists(CFG):
            os.remove(CFG)
        L.append("\n（已清理测试生成的 config.json）")
    else:
        io.open(CFG, "w", encoding="utf-8").write(BAK)
except Exception as ex:
    L.append("\n⚠ 恢复 config 失败: %s" % ex)
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
