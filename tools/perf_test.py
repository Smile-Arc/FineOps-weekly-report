# -*- coding: utf-8 -*-
"""性能计时：复刻 push_inspection_web 全流程，分阶段记录耗时"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "perf.txt")
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
app, tid, vid = m._task_table_meta(URL)
L, LOG = [], []
m.log = lambda s: LOG.append(str(s))
CFG = os.path.join(WS, "config.json")
BAK = io.open(CFG, encoding="utf-8").read() if os.path.exists(CFG) else None

T = {}


def mark(k, t0):
    dt_ = time.time() - t0
    T[k] = dt_
    L.append("  %-28s %6.2fs" % (k, dt_))
    return time.time()


fe = m.FeishuWeb(m.load_config().get("feishu_web") or {})
rid = []
try:
    t = time.time()
    mode = fe.ensure_browser(URL)
    t = mark("1.ensure_browser(%s)" % mode, t)

    fe.connect(URL)
    t = mark("2.connect", t)

    fe.wait_params(timeout=60)
    t = mark("3.wait_params", t)

    tt = {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}
    ok = fe.goto_table(tt, wait=60)
    t = mark("4.goto_table(ok=%s)" % ok, t)

    sch = fe.discover_schema(timeout=30, table_id=tid)
    t = mark("5.discover_schema(%d 字段)" % len(sch["fields"]), t)

    recs = [{"name": "性能测试", "cells": {
        "巡检日期": {"kind": "date", "value": int(time.time() * 1000)},
        "巡检内容": {"kind": "option", "value": "定时调度任务"},
        "巡检结果": {"kind": "text", "value": "性能测试-临时行"},
    }}]
    res = fe.write_task_records({"table_id": tid, "view_id": vid, "schema": sch},
                                m.dt.date.today(), recs, dry=False)
    t = mark("6.write_task_records(1 条)", t)
    rid = [r for _n, r, k in res if k and r]

    # 再写一条，看边际成本
    recs2 = [{"name": "性能测试2", "cells": {
        "巡检日期": {"kind": "date", "value": int(time.time() * 1000)},
        "巡检内容": {"kind": "option", "value": "数据更新任务"},
        "巡检结果": {"kind": "text", "value": "性能测试-临时行2"},
    }}]
    res2 = fe.write_task_records({"table_id": tid, "view_id": vid, "schema": sch},
                                 m.dt.date.today(), recs2, dry=False)
    t = mark("7.write_task_records(再 1 条)", t)
    rid += [r for _n, r, k in res2 if k and r]

    # 清理（必须在 reload 之前：reload 会让 CDP 执行上下文失效）
    if rid:
        t0 = time.time()
        n = fe.del_records(tid, rid, view_id=vid)
        L.append("\n清理 %s 条用时 %.2fs" % (n, time.time() - t0))

    try:
        fe.page.js("setTimeout(()=>location.reload(),800);'ok'")
    except Exception:
        pass
    t = mark("8.reload(不等待)", t)

    L.append("\n总计 %.2fs" % sum(T.values()))
    L.append("  单条记录写入 ≈ %.2fs（add + SetRecord 已合并为一帧）"
             % (T.get("6.write_task_records(1 条)", 0)))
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
