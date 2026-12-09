# -*- coding: utf-8 -*-
"""诊断 AddRecordsV2 为何拿不到 APPLY_FINISH：打印发送前后的 WS 帧摘要"""
import io
import json
import os
import re
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "probe_add.txt")
L = []
logs = []
m.log = lambda msg: logs.append(str(msg))


def dump(tag):
    try:
        txt = m.FeishuWeb.__dict__ and None
    except Exception:
        pass
    return None


cfg = m.load_config()
task = m.load_tasks(cfg)[0]
app, tid, vid = m._task_table_meta(task.get("base_url"))
L.append(f"任务={task.get('name')} app={app} table={tid} view(task)={task.get('view_id')} view(url)={vid}")

fe = m.FeishuWeb(cfg.get("feishu_web") or {})
L.append("浏览器: " + str(fe.ensure_browser(task["base_url"])))
fe.connect(task["base_url"])
fe.wait_params(timeout=120, need={tid})
L.append(f"wait_params 后 revs={fe.revs}")
L.append("ticket/member: %s / %s" % (str(fe.ticket)[:12], str(fe.member_id)[:12]))

try:
    L.append("__wsRecv 长度: " + str(fe.page.js("(window.__wsRecv||[]).length")))
    L.append("dump: " + str(fe.page.js("window.__fsDump?window.__fsDump():'n/a'"))[:300])
    L.append("pick url: " + str(fe.page.js("(window.__fsPick&&window.__fsPick())?window.__fsPick().url:'none'"))[:120])
except Exception as ex:
    L.append("页面诊断异常: %s" % ex)

# 记录发送前的帧数
before = 0
try:
    before = int(fe.page.js("(window.__wsRecv||[]).length") or 0)
except Exception:
    pass

# 真发一条（用完整 view/app）
rec_id = "rec" + "probe" + "".join("a" for _ in range(6))
rank = "i" + m._b36(int(time.time() * 1000) % (36 ** 6)).rjust(8, "0")
date_ms = int(m.dt.datetime.combine(m.dt.date.today(), m.dt.time()).timestamp() * 1000)
schema = fe.discover_schema()
fields = schema.get("fields") or {}
opts = schema.get("options") or {}
L.append("字段: " + json.dumps({k: v.get("id") for k, v in fields.items()}, ensure_ascii=False))
L.append("选项: " + json.dumps(opts, ensure_ascii=False)[:300])

fid_date = None
for n, f in fields.items():
    if m.field_kind(f.get("type")) == "date":
        fid_date = f.get("id")
        break
add = {"command": "AddRecordsV2", "type": 2, "actions": [{
    "action": "data.addRecordV2", "type": 2, "tableId": tid, "viewId": vid,
    "recordId": rec_id,
    "data": {"cellData": ({fid_date: {"type": 5, "value": date_ms}} if fid_date else {}),
             "tableRank": rank,
             "createdExtraInfo": {"name": "probe", "enName": "probe", "avatarUrl": ""}}}],
    "syncFlag": 0}
L.append("add op: " + json.dumps(add, ensure_ascii=False)[:400])

try:
    fe.send_ops(tid, add, app=app)
    L.append("send_ops → OK（拿到回执）")
except Exception as ex:
    L.append(f"send_ops → 失败: {type(ex).__name__}: {ex}")

time.sleep(2)
tail = []
try:
    n = int(fe.page.js("(window.__wsRecv||[]).length") or 0)
    L.append(f"__wsRecv: {before} → {n}")
    got = json.loads(fe.page.js(
        f"JSON.stringify((window.__wsRecv||[]).slice({max(0, n-8)}).map(f=>f.s||('B'+f.b)))"))
    for it in got:
        try:
            raw = it.encode() if not it.startswith("B") else m.base64.b64decode(it[1:])
        except Exception:
            continue
        t = raw.decode("utf-8", errors="ignore")
        keys = re.findall(r'"(?:type|command|action)":"([A-Za-z_.]+)"', t)
        vs = re.findall(r'"version":(\d+)', t)
        toks = re.findall(r'"token":"([A-Za-z0-9]+)"', t)
        tail.append(f"    typeone={keys[:6]} version={vs[-3:]} token={toks[:3]} len={len(t)}")
except Exception as ex:
    tail.append(f"  读取帧异常 {ex}")
L += tail

# 清理
try:
    fe.del_records(tid, [rec_id], view_id=vid, app=app)
    L.append("清理：已删除探针行")
except Exception as ex:
    L.append(f"清理失败: {type(ex).__name__}: {ex}")

L.append("\n--- 日志 ---")
L += logs
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
