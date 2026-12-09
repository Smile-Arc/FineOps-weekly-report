# -*- coding: utf-8 -*-
"""离线测试：飞书模块解析与 payload 构造（不调真实 API）"""
import io, os, sys, json
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01")
os.environ["FINEOPS_NO_TASKSCHED"] = ""
import weekly_load_report as m
import datetime as _dt

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_test.txt"
L = []

app, tab = m.parse_base_url(m.DEFAULT_FEISHU_URL)
L.append(f"parse_base_url: app_token={app} table_id={tab}")
assert app == "YOUR_FEISHU_BASE_TOKEN" and tab == "tblbt94FOkP4EXAC"
L.append(f"_fmt_pressure_result(62.0, False) = {m._fmt_pressure_result(62.0, False)!r}")
L.append(f"_fmt_pressure_result(62.0, True)  = {m._fmt_pressure_result(62.0, True)!r}")

day = _dt.date(2026, 9, 13)
ms = int(_dt.datetime.combine(day, _dt.time()).timestamp() * 1000)
L.append(f"day_ms(2026-09-13) = {ms}")

created = []
class MockClient:
    def __init__(self, *a, **k): pass
    def list_tables(self, app_token):
        return [{"name": "帆软BI", "table_id": "tblBI"}, {"name": "帆软Report", "table_id": "tblFR"}]
    def list_fields(self, app_token, tid):
        return [{"field_name": "巡检日期", "type": 5},
                {"field_name": "巡检内容", "type": 3},
                {"field_name": "巡检结果", "type": 1}]   # 文本
    def iter_records(self, app_token, tid):
        if tid == "tblBI":   # 已有一条 9-13 的「数据更新任务」→ 测去重
            yield {"fields": {"巡检日期": ms, "巡检内容": "数据更新任务"}}
    def create_record(self, app_token, tid, fields):
        created.append((tid, fields))

m.FeishuClient = MockClient
cfg = {"feishu_enable": True, "feishu_app_id": "cli_x", "feishu_app_secret": "s",
       "feishu_base_url": m.DEFAULT_FEISHU_URL}
logs = []
m.log = lambda msg: logs.append(msg)
m.push_feishu_inspection(cfg, day, {"BI": 62, "FR": 33})
L.append("")
L.append(f"共创建 {len(created)} 条（应为 4：BI 去重掉「数据更新任务」后 2 条 + FR 2 条）:")
for tid, f in created:
    L.append(f"  {tid}: {json.dumps(f, ensure_ascii=False)}")
L.append("")
L.append("日志:")
L += ["  " + x for x in logs]

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
