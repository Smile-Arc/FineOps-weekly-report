# -*- coding: utf-8 -*-
"""关键场景验证：页面空闲 35s（模拟 FineOps 取数期间）后再写入，是否仍成功"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "idle_test.txt")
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
    L.append("goto_table=%s rev=%s" % (fe.goto_table(t, wait=40), fe.revs.get(tid)))
    L.append("钩子版本 = %s（应为 3）" % fe.page.js("Number(window.__fsHookV||0)"))
    L.append("socket 清单 = %s" % str(fe.page.js(
        "window.__fsSockInfo?window.__fsSockInfo():'n/a'"))[:300])
    sch = fe.discover_schema(timeout=40, table_id=tid)

    L.append("\n→ 空闲 35 秒（模拟 FineOps 取数期间页面无人操作）…")
    time.sleep(35)
    L.append("空闲后 socket 清单 = %s" % str(fe.page.js(
        "window.__fsSockInfo?window.__fsSockInfo():'n/a'"))[:300])
    L.append("空闲后 __fsPick 可用 = %s" % fe.page.js("!!window.__fsPick&&!!window.__fsPick()"))
    L.append("空闲后 rev=%s" % fe.revs.get(tid))

    recs = [{"name": "空闲后写入", "cells": {
        "巡检日期": {"kind": "date", "value": int(time.time() * 1000)},
        "巡检内容": {"kind": "option", "value": "定时调度任务"},
        "巡检结果": {"kind": "text", "value": "空闲后写入验证（临时）"},
    }}]
    t0 = time.time()
    res = fe.write_task_records({"table_id": tid, "view_id": vid, "schema": sch},
                                m.dt.date.today(), recs, dry=False)
    L.append("\n空闲后写入: %s  用时 %.1fs" % (res, time.time() - t0))
    done_ids = [r for _n, r, k in res if k and r]

    # 再连续写 2 条，确认恢复后连续写入正常
    for i in (2, 3):
        recs = [{"name": "连续%d" % i, "cells": {
            "巡检日期": {"kind": "date", "value": int(time.time() * 1000)},
            "巡检内容": {"kind": "option", "value": "数据更新任务"},
            "巡检结果": {"kind": "text", "value": "连续写入%d（临时）" % i},
        }}]
        t0 = time.time()
        res = fe.write_task_records({"table_id": tid, "view_id": vid, "schema": sch},
                                    m.dt.date.today(), recs, dry=False)
        L.append("连续第 %d 条: %s  用时 %.1fs" % (i, res, time.time() - t0))
        done_ids += [r for _n, r, k in res if k and r]

    if done_ids:
        n = fe.del_records(tid, done_ids, view_id=vid)
        L.append("\n清理 %s 条" % n)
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
