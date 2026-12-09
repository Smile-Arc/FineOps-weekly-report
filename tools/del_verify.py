# -*- coding: utf-8 -*-
"""删除功能真实往返验证 v2（表格是 canvas 渲染，用截图作视觉证据）：
1) 用生产代码 add_records 真写一行（巡检结果=「删除验证临时行」）
2) 滚到底截图（应能看到这一行）
3) 用生产代码 del_records 删掉这一行（验证抓包得到的删除格式）
4) 滚到底截图（应看不到这一行） + 记录前后 localRev
"""
import base64
import io
import json
import os
import re
import sys
import time

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS_DIR)
sys.path.insert(0, os.path.join(WS_DIR, "tools"))
os.environ["FINEOPS_NO_TASKSCHED"] = "1"

import weekly_load_report as m          # noqa: E402

OUT = os.path.join(WS_DIR, "tools", "del_verify.txt")
BI_TABLE = "tblbt94FOkP4EXAC"
L = []
logs = []
m.log = lambda msg: logs.append(str(msg))


def bottom_shot(page, name, scrolls=60):
    """把鼠标放在表格区域连续滚到底，再截图"""
    for _ in range(scrolls):
        try:
            page.call("Input.dispatchMouseEvent",
                      {"type": "mouseWheel", "x": 760, "y": 520, "deltaX": 0,
                       "deltaY": 900, "modifiers": 0}, timeout=20)
        except Exception:
            pass
        time.sleep(0.12)
    time.sleep(3)
    shot = page.call("Page.captureScreenshot", {"format": "png"}, timeout=90)
    p = os.path.join(WS_DIR, "tools", name)
    io.open(p, "wb").write(base64.b64decode(shot.get("data", "")))
    return p


def main():
    cfg = m.load_config()
    web = cfg.get("feishu_web") or {}
    fe = m.FeishuWeb(web)

    # 填充表映射（与 push_inspection_web 一致）
    for env in ("BI", "FR"):
        t = (web.get("tables") or {}).get(env) or {}
        if not t.get("base_url"):
            continue
        t = dict(t, app=m._feishu_parse_base(t["base_url"]))
        mm = re.search(r"[?&]table=([A-Za-z0-9]+)", t["base_url"])
        t["table_id"] = t.get("table_id") or (mm.group(1) if mm else "")
        if not t.get("view_id"):
            mm = re.search(r"[?&]view=([A-Za-z0-9]+)", t["base_url"])
            if mm:
                t["view_id"] = mm.group(1)
        fe.tables[env] = t
    L.append("表映射: " + json.dumps({k: v["table_id"] for k, v in fe.tables.items()}))

    fe.connect(web["tables"]["BI"]["base_url"])
    fe.wait_params()
    page = fe.page
    L.append(f"会话就绪: member_id={fe.member_id} revs={fe.revs}")
    rev0 = fe.revs.get(BI_TABLE)
    L.append(f"0) 初始 localRev = {rev0}")

    day = m.dt.date.today()
    try:
        res = fe.add_records("BI", day, [("定时调度任务", "删除验证临时行")], dry=False)
    except Exception as ex:
        L.append(f"❌ 写入异常: {type(ex).__name__}: {ex}")
        res = []
    L.append(f"1) add_records → {res}")
    rev1 = fe.revs.get(BI_TABLE)
    L.append(f"   add 后 localRev = {rev1}（+{(rev1 or 0) - (rev0 or 0)}）")
    rec_id = res[0][3] if res else None
    time.sleep(3)
    L.append("2) 写入后底部截图: " + bottom_shot(page, "del_v2_after_add.png"))

    if not rec_id:
        L.append("❌ 没拿到 recordId，无法继续")
        return

    try:
        nn = fe.del_records(BI_TABLE, [rec_id], view_id="vew0iTB998", dry=False)
        L.append(f"3) del_records 返回 {nn}；删除后 localRev = {fe.revs.get(BI_TABLE)}"
                 f"（+{(fe.revs.get(BI_TABLE) or 0) - (rev1 or 0)}）")
        ok = True
    except Exception as ex:
        L.append(f"❌ 删除异常: {type(ex).__name__}: {ex}")
        ok = False
    time.sleep(4)
    L.append("4) 删除后底部截图: " + bottom_shot(page, "del_v2_after_delete.png"))

    L.append(f"\n判定：删除无异常={ok}；"
             f"localRev 递增={rev1 != rev0} → {rev0}→{rev1}→{fe.revs.get(BI_TABLE)}；"
             f"recordId={rec_id}")


try:
    main()
except Exception as ex:
    L.append(f"❌ 主流程异常: {type(ex).__name__}: {ex}")
L.append("\n--- 生产日志 ---")
L += logs
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
