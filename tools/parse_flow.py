# -*- coding: utf-8 -*-
"""真实验证解析流程：15s 超时解析 → 成功后自动关浏览器 → 再拉起确认登录态还在"""
import io
import json
import os
import sys
import time
import urllib.request

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
OUT = os.path.join(WS, "tools", "parse_flow.txt")
logs = []


def w(s=""):
    with io.open(OUT, "a", encoding="utf-8") as f:
        f.write(str(s) + "\n")


io.open(OUT, "w", encoding="utf-8").write("")
import weekly_load_report as m  # noqa: E402
m.log = lambda msg: logs.append(str(msg))

op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
cfg = m.load_config()
task = m.load_tasks(cfg)[0]
url = task.get("base_url")
app, tid, vid = m._task_table_meta(url)


def cdp_ok():
    try:
        with op.open("http://127.0.0.1:%d/json/version" % (cfg.get("feishu_web") or {}).get(
                "port", m.FEISHU_WEB_PORT), timeout=3) as r:
            return bool(json.loads(r.read().decode()))
    except Exception:
        return False


fe = m.FeishuWeb(cfg.get("feishu_web") or {})
t0 = time.time()
schema = None
try:
    fe.ensure_browser(url)
    fe.connect(url)
    fe.wait_params(timeout=15)
    t = {"base_url": url, "table_id": tid, "view_id": vid, "table_name": ""}
    if not fe.goto_table(t, wait=15):
        raise RuntimeError("未取到版本号")
    schema = fe.discover_schema(timeout=20)
    if not (schema.get("fields") or {}):
        raise RuntimeError("没解析到字段")
    w("解析成功，用时 %.1fs，字段 %d 个" % (time.time() - t0, len(schema["fields"])))
except Exception as ex:
    w("解析失败: %s: %s" % (type(ex).__name__, ex))
    schema = None

if schema:
    m.close_feishu_browser(fe)
    time.sleep(3)
    w("关闭后 CDP 存活: %s" % cdp_ok())

    # 再拉起 → 登录态应还在（不该跳到 accounts.feishu.cn）
    try:
        fe2 = m.FeishuWeb(cfg.get("feishu_web") or {})
        mode = fe2.ensure_browser(url)
        fe2.connect(url)
        fe2.wait_params(timeout=60, need={tid})
        u = str(fe2.page.js("location.href") or "")
        w("重新拉起: mode=%s URL含表=%s 登录页=%s revs=%s" % (
            mode, tid in u, "accounts.feishu.cn" in u, sorted(fe2.revs)))
    except Exception as ex:
        w("重新拉起失败: %s: %s" % (type(ex).__name__, ex))

w("\n--- 日志 ---")
w("\n".join(logs))
w("DONE")
