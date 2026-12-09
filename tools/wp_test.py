# -*- coding: utf-8 -*-
"""直接调 wait_params，验证 ticket/member/revs 提取是否恢复"""
import io
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS, "tools", "wp_test.txt")
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

L = []
cfg = m.load_config()
task = m.load_tasks(cfg)[0]
app, tid, vid = m._task_table_meta(task.get("base_url"))

fe = m.FeishuWeb(cfg.get("feishu_web") or {})
L.append("浏览器: " + str(fe.ensure_browser(task["base_url"])))
fe.connect(task["base_url"])
L.append("hookV=" + str(fe.page.js("Number(window.__fsHookV||0)")))

t0 = time.time()
try:
    fe.wait_params(timeout=120, need={tid})
    L.append("wait_params OK 用时 %.1fs" % (time.time() - t0))
    L.append("ticket=%r member=%r" % (str(fe.ticket)[:10], fe.member_id))
    L.append("revs=%s" % fe.revs)
except Exception as ex:
    L.append("wait_params 失败: %s: %s" % (type(ex).__name__, ex))

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
