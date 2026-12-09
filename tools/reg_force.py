# -*- coding: utf-8 -*-
"""等价于新 GUI 里「立即登记今天」的强制重新登记路径：
1) 作废本地台账里今天的记录（表格里的行已被手工删除）
2) 实时取一次 24h 调度压力并记入日累计
3) push_inspection_web(dry=False) 真写 5 行
4) 把台账同步到 exe 目录（让 exe 也知道今天已登记）
"""
import datetime as dt
import io
import json
import os
import shutil
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
EXE_DIR = r"C:\Users\Smile_Arc\Desktop\FineOps周报填报"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m          # noqa: E402

OUT = os.path.join(WS, "tools", "reg_force.txt")
L = []
logs = []
m.log = lambda msg: logs.append(str(msg))

cfg = m.load_config()
today = dt.date.today()
L.append(f"今天 = {today}")

L.append("作废前（工作区台账）: " + json.dumps(m.load_feishu_ledger(), ensure_ascii=False)[:300])
m.clear_ledger_day(today)
L.append("已作废今天的台账记录")

# 实时取 24h 峰值
try:
    fo = m.FineOps(cfg).login()
    pressures = {}
    for env in ("BI", "FR"):
        mx, n, _t0, _t1 = fo.schedule_pressure(m.ENVS[env]["group"])
        pressures[env] = mx
        L.append(f"  [调度压力/{env}] 实时 24h 峰值 = {mx}%（{n} 点）")
    store = m.load_pressure_store()
    m.store_daily_max(store, today.isoformat(), pressures,
                      dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    m.save_pressure_store(store)
    L.append(f"已记入日累计: {pressures}")
except Exception as ex:
    L.append(f"❌ 取调度压力失败: {type(ex).__name__}: {ex}")
    pressures = {e: None for e in ("BI", "FR")}

try:
    n = m.push_inspection_web(cfg, today, pressures, dry=False)
    L.append(f"push_inspection_web 写入 {n} 条")
except Exception as ex:
    L.append(f"❌ 登记异常: {type(ex).__name__}: {ex}")

led = m.load_feishu_ledger()
L.append("\n工作区台账: " + json.dumps(led, ensure_ascii=False, indent=1))
# 同步到 exe 目录
try:
    shutil.copy2(os.path.join(WS, "feishu_ledger.json"),
                 os.path.join(EXE_DIR, "feishu_ledger.json"))
    L.append("台账已同步到 exe 目录")
except Exception as ex:
    L.append(f"⚠ 台账同步失败: {ex}")
try:
    shutil.copy2(os.path.join(WS, "pressure_store.json"),
                 os.path.join(EXE_DIR, "pressure_store.json"))
    L.append("pressure_store 已同步到 exe 目录")
except Exception as ex:
    L.append(f"⚠ pressure_store 同步失败: {ex}")

L.append("\n--- 生产日志 ---")
L += logs
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
