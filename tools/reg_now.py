# -*- coding: utf-8 -*-
"""真实验证「立即登记今天」的完整路径（等价于 GUI 里取消彩排后点按钮）：
1) 今天没有调度压力日累计 → 实时取一次 24h 峰值
2) push_inspection_web(dry=False) 真写 BI 3 行 + FR 2 行
3) 打印台账、localRev 变化；刷新页面滚到底截图
"""
import base64
import datetime as dt
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m          # noqa: E402

OUT = os.path.join(WS, "tools", "reg_now.txt")
L = []
logs = []
m.log = lambda msg: logs.append(str(msg))

cfg = m.load_config()
today = dt.date.today()
L.append(f"今天 = {today}；dry_run 配置 = {cfg.get('feishu_dry_run')}")

pressures = m.pressure_from_store(m.load_pressure_store(), today, today)
L.append(f"日累计里的今日压力 = {pressures}（None 表示今天还没采集过）")
miss = [e for e, v in pressures.items() if v is None]
if miss:
    L.append(f"→ 需要对 {miss} 实时取 24h 峰值")
    try:
        fo = m.FineOps(cfg).login()
        for env in miss:
            mx, n, _t0, _t1 = fo.schedule_pressure(m.ENVS[env]["group"])
            pressures[env] = mx
            L.append(f"  [调度压力/{env}] 实时 24h 峰值 = {mx}%（{n} 点）")
    except Exception as ex:
        L.append(f"  ⚠ 实时取数失败：{type(ex).__name__}: {ex}")

L.append(f"\n最终压力值 = {pressures}")

try:
    n = m.push_inspection_web(cfg, today, pressures, dry=False)
    L.append(f"\npush_inspection_web 返回：写入 {n} 条")
except Exception as ex:
    L.append(f"\n❌ 登记异常：{type(ex).__name__}: {ex}")

L.append("\n--- 台账 ---")
led = m.load_feishu_ledger()
L.append(json.dumps(led, ensure_ascii=False, indent=1))

L.append("\n--- 生产日志 ---")
L += logs

# 刷新页面 + 滚到底截图（看服务端真实状态）
try:
    sys.path.insert(0, os.path.join(WS, "tools"))
    import urllib.request
    from cdp import CDPPage
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with op.open("http://127.0.0.1:9333/json", timeout=6) as r:
        tabs = json.loads(r.read().decode())
    tgt = next((t for t in tabs if t.get("type") == "page" and "feishu" in str(t.get("url", ""))),
               None)
    if tgt:
        pg = CDPPage(tgt["webSocketDebuggerUrl"])
        pg.call("Page.enable")
        # 定位到 BI 表再刷
        pg.eval_js("location.href=location.href")
        pg.call("Page.reload", {"ignoreCache": False})
        time.sleep(14)
        for _ in range(70):
            try:
                pg.call("Input.dispatchMouseEvent",
                        {"type": "mouseWheel", "x": 760, "y": 520, "deltaX": 0,
                         "deltaY": 900, "modifiers": 0}, timeout=20)
            except Exception:
                pass
            time.sleep(0.12)
        time.sleep(3)
        s = pg.call("Page.captureScreenshot", {"format": "png"}, timeout=90)
        p = os.path.join(WS, "tools", "reg_now_bottom.png")
        io.open(p, "wb").write(base64.b64decode(s.get("data", "")))
        L.append(f"\n底部截图: {p}")
        pg.close()
    else:
        L.append("\n没有找到飞书页面 target（浏览器可能没在跑）")
except Exception as ex:
    L.append(f"\n截图失败：{type(ex).__name__}: {ex}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
