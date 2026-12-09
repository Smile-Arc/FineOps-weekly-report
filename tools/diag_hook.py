# -*- coding: utf-8 -*-
"""逐步诊断（追加写文件）：页面状态 + 心跳帧是否回来"""
import io
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS, "tools", "diag_hook_out.txt")


def w(s):
    with io.open(OUT, "a", encoding="utf-8") as f:
        f.write(str(s) + "\n")


io.open(OUT, "w", encoding="utf-8").write("")
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

cfg = m.load_config()
task = m.load_tasks(cfg)[0]
app, tid, vid = m._task_table_meta(task.get("base_url"))
w("task=%s table=%s" % (task.get("name"), tid))

fe = m.FeishuWeb(cfg.get("feishu_web") or {})
w("浏览器: " + str(fe.ensure_browser(task["base_url"])))
try:
    fe.connect(task["base_url"])
    w("connect OK")
except Exception as ex:
    w("connect 失败: %s: %s" % (type(ex).__name__, ex))

try:
    w("URL: " + str(fe.page.js("location.href"))[:140])
    w("hookV: " + str(fe.page.js("Number(window.__fsHookV||0)")))
except Exception as ex:
    w("页面读取异常: %s" % ex)

for i in range(14):
    time.sleep(10)
    try:
        n = int(fe.page.js("Number(window.__wsN||0)") or 0)
        logn = int(fe.page.js("(window.__wsLog||[]).length") or 0)
        recvn = int(fe.page.js("(window.__wsRecv||[]).length") or 0)
        hv = fe.page.js("Number(window.__fsHookV||0)")
    except Exception as ex:
        w("第%d轮读取异常: %s" % (i, ex))
        continue
    w("+%ds: wsN=%s wsLog=%s wsRecv=%s hookV=%s ticket=%r member=%r revs=%s" % (
        (i + 1) * 10, n, logn, recvn, hv, str(fe.ticket)[:8],
        str(fe.member_id)[:8], fe.revs))
    if fe.ticket and fe.member_id:
        w("已拿到 ticket/member，可继续")
        break

w("DONE")
