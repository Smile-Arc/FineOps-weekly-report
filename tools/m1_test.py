# -*- coding: utf-8 -*-
"""M1 端到端验证（试运行，不写入）：浏览器 → 会话参数 → 字段发现 → 组帧"""
import io, os, sys, json, datetime as dt
WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
OUT = os.path.join(WS, "tools", "m1_test.txt")

import weekly_load_report as m

logs = []
m.log = lambda msg: logs.append(str(msg))
L = []
cfg = m.load_config()
cfg["feishu_mode"] = "web"
cfg["feishu_enable"] = True
web = cfg.get("feishu_web") or {}
L.append("配置表: " + json.dumps({k: (v or {}).get("base_url", "")[:60]
                                 for k, v in (web.get("tables") or {}).items()},
                                ensure_ascii=False))

today = dt.date.today()
try:
    n = m.push_inspection_web(cfg, today, {"BI": 62, "FR": 33}, dry=True)
    L.append(f"试运行返回: {n} 条（dry=True 时不做真实写入计数）")
except Exception as ex:
    L.append(f"异常: {type(ex).__name__}: {ex}")
L.append("\n--- 日志 ---")
L += logs
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
