# -*- coding: utf-8 -*-
"""用生产删除路径清理诊断留下的行，并验证删除真的落库（看 APPLY_FINISH 版本递增）"""
import base64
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

OUT = os.path.join(WS, "tools", "clean_verify.txt")
BI = "tblbt94FOkP4EXAC"
L = []
logs = []
m.log = lambda msg: logs.append(str(msg))

# 诊断遗留的两条：send_diag 写的行 + del_verify 写的行（后者可能已删，多删一次无害）
TARGETS = ["reckr9depwxj1y", "recfzjyaenh9qw"]

cfg = m.load_config()
web = cfg.get("feishu_web") or {}
fe = m.FeishuWeb(web)
t = dict((web.get("tables") or {})["BI"])
t.update(app=m._feishu_parse_base(t["base_url"]), table_id=BI, view_id="vew0iTB998")
fe.tables["BI"] = t

fe.connect(t["base_url"])
fe.wait_params()
rev0 = fe.revs.get(BI)
L.append(f"会话就绪 member_id={fe.member_id} 初始 localRev={rev0}")
L.append("socket: " + str(fe.page.js("window.__fsPickUrl?window.__fsPickUrl():'n/a'")))

# 记录发送前的 __wsRecv 长度，只看新回执
try:
    n_before = int(fe.page.js("String((window.__wsRecv||[]).length)"))
except Exception:
    n_before = 0
L.append(f"发送前 __wsRecv 长度 = {n_before}")

try:
    n = fe.del_records(BI, TARGETS, view_id="vew0iTB998")
    L.append(f"del_records 返回 {n}（逐条发送）")
except Exception as ex:
    L.append(f"❌ 删除异常: {type(ex).__name__}: {ex}")
time.sleep(6)

rev1 = fe.revs.get(BI)
L.append(f"删除后 localRev = {rev1}（期望 > {rev0}）")

# 把新收到的帧打出来，确认 ACCEPT/APPLY
try:
    blob = fe.page.js("JSON.stringify((window.__wsRecv||[]).map(f=>f.s||('B'+f.b)))")
    items = json.loads(blob) if isinstance(blob, str) else []
except Exception:
    items = []
L.append(f"删除后 __wsRecv 长度 = {len(items)}（新增 {len(items) - n_before}）")
for it in items[n_before:]:
    try:
        raw = it.encode() if not it.startswith("B") else base64.b64decode(it[1:])
        txt = raw.decode("utf-8", errors="ignore")
    except Exception:
        continue
    if "ACCEPT_COMMIT" in txt or "APPLY_FINISH" in txt:
        vs = re.findall(r'"version":(\d+)', txt)
        kind = "ACCEPT_COMMIT" if "ACCEPT_COMMIT" in txt else "APPLY_FINISH"
        L.append(f"  {kind} version={vs} len={len(raw)}")

# 刷新页面后滚到底截图（服务端真实状态）
try:
    fe.page.call("Page.reload", {"ignoreCache": False})
    time.sleep(12)
except Exception as e:
    L.append(f"reload 失败 {e}")
for _ in range(60):
    try:
        fe.page.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 760, "y": 520,
                                                 "deltaX": 0, "deltaY": 900, "modifiers": 0},
                     timeout=20)
    except Exception:
        pass
    time.sleep(0.12)
time.sleep(3)
shot = fe.page.call("Page.captureScreenshot", {"format": "png"}, timeout=90)
sp = os.path.join(WS, "tools", "clean_bottom.png")
io.open(sp, "wb").write(base64.b64decode(shot.get("data", "")))
L.append("底部截图: " + sp)
try:
    txt = str(fe.page.eval_js("(document.body.innerText||'').match(/(\\d+)\\s*条记录/)?.[0]||'?'"))
except Exception:
    txt = "?"
L.append("页面记录数: " + txt)

L.append("\n--- 生产日志 ---")
L += logs
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
