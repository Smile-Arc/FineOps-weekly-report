# -*- coding: utf-8 -*-
"""端到端验证「飞书填报任务」模型：用临时任务真写 1 行 → 核对 → 删掉
覆盖：日期=今天、选项字段（从解析出的选项里选）、文本字段（自定义值）
"""
import io
import json
import os
import subprocess
import sys
import time
import urllib.request

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
sys.path.insert(0, os.path.join(WS, "tools"))
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m          # noqa: E402

OUT = os.path.join(WS, "tools", "task_test.txt")
L = []
logs = []
m.log = lambda msg: logs.append(str(msg))
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))

# 备份 config.json：push_inspection_web 成功后会回填字段缓存 → save_config 会写盘，
# 测试结束后必须还原，别把测试任务留在真实配置里
_CFG = os.path.join(WS, "config.json")
_CFG_BACKUP = io.open(_CFG, encoding="utf-8").read() if os.path.exists(_CFG) else None


def port_ok():
    try:
        with op.open("http://127.0.0.1:9333/json/version", timeout=4) as r:
            return bool(json.loads(r.read().decode()))
    except Exception:
        return False


cfg = m.load_config()
L.append("=== 迁移出的任务（旧配置 → 任务模型）===")
for t in m.load_tasks(cfg):
    L.append(f"  {t.get('id')} | {t.get('name')} | 记录 {len(t.get('records') or [])} 条")
    for r in (t.get("records") or [])[:3]:
        L.append(f"      - {r.get('name')}: {json.dumps(r.get('values'), ensure_ascii=False)[:150]}")

# 预拉起浏览器（我这个会话里启动的进程会被回收，用 WMI 更稳）
if not port_ok():
    L.append("\n端口不通 → WMI 拉起专属 Edge")
    url0 = "https://szlanyou.feishu.cn/base/ROc2bj2Z6aNRrM0sJBYOc5y07nNh"
    url0 = m._first_task_url(cfg)
    cmdline = (f'"{m.FeishuWeb({})._edge_exe()}" --user-data-dir="{m.FEISHU_WEB_PROFILE}" '
               f'--remote-debugging-port=9333 --no-first-run --no-default-browser-check "{url0}"')
    ps = ("Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
          "@{CommandLine='" + cmdline.replace("'", "''") + "'} | Select-Object -ExpandProperty ProcessId")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=60)
    L.append("WMI PID: " + r.stdout.decode("gbk", errors="replace").strip())
    for i in range(30):
        time.sleep(1)
        if port_ok():
            L.append(f"CDP 就绪({i + 1}s)")
            break

# 构造临时任务：写入一行可识别的测试数据
day = m.dt.date.today()
base = (m.load_tasks(cfg)[0] or {}).get("base_url") or m._first_task_url(cfg)
test_task = {
    "id": "wbtest",
    "name": "任务模型验证（临时）",
    "enabled": True,
    "base_url": base,
    "records": [{
        "name": "WBTEST记录",
        "values": {
            "巡检日期": {"mode": "today", "kind": "date"},
            "巡检内容": {"mode": "manual", "kind": "option", "value": "定时调度任务"},
            # ⚠ 故意用旧格式来源标签，验证容错（BI·调度压力 → BI · 调度压力峰值）
            "巡检结果": {"mode": "source", "kind": "text", "value": "BI·调度压力"},
        },
    }],
}
cfg = dict(cfg)
cfg["feishu_tasks"] = [test_task]
L.append(f"\n临时任务用表: {base}")

try:
    n = m.push_inspection_web(cfg, day, None, dry=False, only_ids=["wbtest"])
    L.append(f"push_inspection_web(only_ids=['wbtest']) → 写入 {n} 条")
except Exception as ex:
    L.append(f"❌ 异常: {type(ex).__name__}: {ex}")

led = m.load_feishu_ledger()
L.append("\n台账（今天的 wbtest 部分）: " +
         json.dumps((led.get(day.isoformat()) or {}).get("ids", {}).get("wbtest"), ensure_ascii=False))
L.append("\n--- 生产日志 ---")
L += logs

# 清理：删掉测试行 + 台账里的 wbtest 记录
rid = ((led.get(day.isoformat()) or {}).get("ids", {}) or {}).get("wbtest") or []
if rid:
    try:
        fe = m.FeishuWeb(cfg.get("feishu_web") or {})
        url = base
        app, tid, vid = m._task_table_meta(url)
        fe.ensure_browser(url); fe.connect(url); fe.wait_params()
        t = {"base_url": url, "table_id": tid, "view_id": vid, "table_name": "BI"}
        if fe.goto_table(t):
            k = fe.del_records(tid, rid, view_id=vid, dry=False)
            L.append(f"\n清理：已删除测试行 {k} 条 {rid}")
        else:
            L.append("\n⚠ 清理失败：未切换到该表")
    except Exception as ex:
        L.append(f"\n⚠ 清理异常: {type(ex).__name__}: {ex}")
    try:
        led2 = m.load_feishu_ledger()
        dd, ii = m.ledger_read_day(led2, day.isoformat())
        dd.pop("wbtest", None); ii.pop("wbtest", None)
        m.ledger_write_day(led2, day.isoformat(), dd, ii)
        m.save_feishu_ledger(led2)
        L.append("台账里已移除 wbtest")
    except Exception as ex:
        L.append(f"⚠ 台账清理失败: {ex}")

# 还原测试前的 config.json（清除测试期间写入的字段缓存/临时任务）
try:
    if _CFG_BACKUP is None:
        if os.path.exists(_CFG):
            os.remove(_CFG)
        L.append("\n（已清理测试期间生成的 config.json）")
    else:
        io.open(_CFG, "w", encoding="utf-8").write(_CFG_BACKUP)
        L.append("\n（已还原 config.json）")
except Exception as ex:
    L.append("\n⚠ 恢复 config.json 失败: %s" % ex)

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
