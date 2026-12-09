# -*- coding: utf-8 -*-
"""确凿验证小数：写入 0.5 → 刷新页面 → 滚到底截图 → 删除"""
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

OUT = os.path.join(WS, "tools", "fix5_dec.txt")
PNG = os.path.join(WS, "tools", "fix5_dec.png")
URL = ("https://dongfengyipai.feishu.cn/base/OHNibmyCha2SuPspBFHcU54mnWg"
       "?table=tblyFqy2NWQJJKKv&view=vewKfUFqwm")
app, tid, vid = m._task_table_meta(URL)
L, LOG = [], []
m.log = lambda s: LOG.append(str(s))
CFG = os.path.join(WS, "config.json")
BAK = io.open(CFG, encoding="utf-8").read() if os.path.exists(CFG) else None

fe = m.FeishuWeb(m.load_config().get("feishu_web") or {})
try:
    fe.ensure_browser(URL)
    fe.connect(URL)
    t = {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}
    fe.goto_table(t, wait=30)
    sch = fe.discover_schema(timeout=40, table_id=tid)

    recs = [{"name": "小数验证", "cells": {
        "工作日期": {"kind": "date", "value": int(time.time() * 1000)},
        "工作内容": {"kind": "text", "value": "小数写入验证-0.5（临时行，将删除）"},
        "工作事项分类": {"kind": "option", "value": "日常巡检"},
        "运维填报工时": {"kind": "number", "value": 0.5},
    }}]
    res = fe.write_task_records({"table_id": tid, "view_id": vid, "schema": sch},
                                m.dt.date.today(), recs, dry=False)
    L.append("写入: %s" % res)
    rid = [r for _n, r, k in res if k and r]

    # 刷新页面让本地视图跟随
    try:
        fe.page.js("location.reload();'ok'")
    except Exception:
        pass
    time.sleep(14)
    # 滚到底
    for _ in range(140):
        try:
            fe.page.call("Input.dispatchMouseEvent",
                         {"type": "mouseWheel", "x": 760, "y": 520,
                          "deltaX": 0, "deltaY": 900, "modifiers": 0}, timeout=20)
        except Exception:
            pass
        time.sleep(0.06)
    time.sleep(3)
    s = fe.page.call("Page.captureScreenshot", {"format": "png"}, timeout=90)
    io.open(PNG, "wb").write(base64.b64decode(s.get("data", "")))
    L.append("截图: %s" % PNG)

    if rid:
        n = fe.del_records(tid, rid, view_id=vid)
        L.append("清理：已删除 %s 条（recordId=%s）" % (n, rid))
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
