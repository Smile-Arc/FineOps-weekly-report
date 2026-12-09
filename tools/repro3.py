# -*- coding: utf-8 -*-
"""复现：连续写入多条记录，看第 2/3 条是否因 localRev 不同步而失败"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "repro3.txt")
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
app, tid, vid = m._task_table_meta(URL)
L, LOG = [], []
m.log = lambda s: LOG.append(str(s))
CFG = os.path.join(WS, "config.json")
BAK = io.open(CFG, encoding="utf-8").read() if os.path.exists(CFG) else None

fe = m.FeishuWeb(m.load_config().get("feishu_web") or {})
done_ids = []
try:
    fe.ensure_browser(URL)
    fe.connect(URL)
    t = {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}
    L.append("goto_table=%s revs=%s" % (fe.goto_table(t, wait=40), fe.revs))
    sch = fe.discover_schema(timeout=40, table_id=tid)
    L.append("字段 %d 个；rev=%s" % (len(sch["fields"]), fe.revs.get(tid)))

    recs = [{"name": "复现%d" % i, "cells": {
        "巡检日期": {"kind": "date", "value": int(time.time() * 1000)},
        "巡检内容": {"kind": "option", "value": v},
        "巡检结果": {"kind": "text", "value": "写入复现-%d（临时）" % i},
    }} for i, v in enumerate(["调度压力峰值(%)", "数据更新任务", "定时调度任务"], 1)]

    task = {"table_id": tid, "view_id": vid, "schema": sch}
    for i, rec in enumerate(recs, 1):
        rev_before = fe.revs.get(tid)
        t0 = time.time()
        try:
            res = fe.write_task_records(task, m.dt.date.today(), [rec], dry=False)
            ok = res[0][2]
            L.append("第 %d 条: %s  rev %s→%s  用时 %.1fs" % (
                i, "✅成功" if ok else "❌失败", rev_before, fe.revs.get(tid),
                time.time() - t0))
            if ok and res[0][1]:
                done_ids.append(res[0][1])
        except Exception as ex:
            L.append("第 %d 条: ❌异常 %s: %s  rev %s→%s  用时 %.1fs" % (
                i, type(ex).__name__, ex, rev_before, fe.revs.get(tid),
                time.time() - t0))
        time.sleep(0.5)

    L.append("\n最终 rev=%s，成功 %d 条，recordIds=%s" % (
        fe.revs.get(tid), len(done_ids), done_ids))
    if done_ids:
        n = fe.del_records(tid, done_ids, view_id=vid)
        L.append("清理 %s 条" % n)
    try:
        fe.page.js("setTimeout(()=>location.reload(),800);'ok'")
    except Exception:
        pass
except Exception:
    import traceback
    L.append("❌ 异常:\n" + traceback.format_exc())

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
