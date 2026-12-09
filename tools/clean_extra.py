# -*- coding: utf-8 -*-
"""清掉上一轮误留的 2 条 FR 孤儿行（不在台账里，直接按 recordId 删）"""
import io
import json
import os
import re
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
sys.path.insert(0, os.path.join(WS, "tools"))
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m          # noqa: E402

OUT = os.path.join(WS, "tools", "clean_extra.txt")
ORPHANS = ["recngomemec4gm", "recr8315hg78od"]
L = []
logs = []
m.log = lambda msg: logs.append(str(msg))

cfg = m.load_config()
web = cfg.get("feishu_web") or {}
fe = m.FeishuWeb(web)
for env in ("BI", "FR"):
    t = dict((web.get("tables") or {}).get(env) or {})
    t["app"] = m._feishu_parse_base(t["base_url"])
    mm = re.search(r"[?&]table=([A-Za-z0-9]+)", t["base_url"])
    t["table_id"] = mm.group(1) if mm else ""
    if not t.get("view_id"):
        mm = re.search(r"[?&]view=([A-Za-z0-9]+)", t["base_url"])
        t["view_id"] = mm.group(1) if mm else ""
    fe.tables[env] = t

fe.ensure_browser(fe.tables["BI"]["base_url"])
fe.connect(fe.tables["BI"]["base_url"])
fe.wait_params()
L.append(f"会话就绪 revs={fe.revs}")

t = fe.tables["FR"]
cur = str(fe.page.js("location.href") or "")
if t["table_id"] not in cur:
    fe.revs.pop(t["table_id"], None)
    L.append("切到 FR 表 …")
    fe.page.js(f"location.href='{t['base_url']}'")
    time.sleep(8)
    fe.wait_params(timeout=90, need={t["table_id"]})
L.append(f"FR rev = {fe.revs.get(t['table_id'])}")
n = fe.del_records(t["table_id"], ORPHANS, view_id=t.get("view_id"), dry=False)
L.append(f"已删除 {n} 条孤儿行：{ORPHANS}")
time.sleep(3)

L.append("\n--- 生产日志 ---")
L += logs
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
