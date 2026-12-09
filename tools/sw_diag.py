# -*- coding: utf-8 -*-
"""诊断：并发用户峰值(service_user_count) 对不同区间/步长的返回"""
import io, sys, datetime as dt
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01")
import weekly_load_report as m

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\sw_diag.txt"
L = []
cfg = m.load_config()
fo = m.FineOps(cfg).login()
L.append("登录成功")

group = m.ENVS["BI"]["group"]
ranges = [
    ("今天", dt.date(2026, 9, 14), dt.date(2026, 9, 14)),
    ("9.13-9.14", dt.date(2026, 9, 13), dt.date(2026, 9, 14)),
    ("9.12-9.13", dt.date(2026, 9, 12), dt.date(2026, 9, 13)),
    ("9.11-9.12", dt.date(2026, 9, 11), dt.date(2026, 9, 12)),
    ("9.10-9.11", dt.date(2026, 9, 10), dt.date(2026, 9, 11)),
    ("9.8-9.9", dt.date(2026, 9, 8), dt.date(2026, 9, 9)),
    ("9.5-9.11", dt.date(2026, 9, 5), dt.date(2026, 9, 11)),
    ("9.1-9.6", dt.date(2026, 9, 1), dt.date(2026, 9, 6)),
    ("8.31-9.1", dt.date(2026, 8, 31), dt.date(2026, 9, 1)),
]
for name, d0, d1 in ranges:
    s = int(dt.datetime.combine(d0, dt.time()).timestamp()) * 1000
    e = int(dt.datetime.combine(d1, dt.time(23, 59, 59)).timestamp()) * 1000
    row = [f"{name:<12}"]
    for step in (30, 60, 120):
        try:
            mx, when = fo.user_count_peak(group, s, e, step=step)
            row.append(f"step{step}: {mx} ({when})")
        except Exception as ex:
            row.append(f"step{step}: ERR {ex}")
    L.append("  " + "  |  ".join(row))

# 原始响应样本
L.append("")
L.append("== 9.1-9.6 原始响应（step=30）==")
s = int(dt.datetime(2026, 9, 1).timestamp()) * 1000
e = int(dt.datetime(2026, 9, 6, 23, 59, 59).timestamp()) * 1000
st, hdr, body = fo.request("POST", f"{fo.base}/skywalking_oap/query/metrics/service?groupId={group}",
                           json_body={"startTime": s, "endTime": e, "groupId": group,
                                      "workType": "", "step": 30, "metricTable": "service_user_count"},
                           timeout=120)
L.append(f"HTTP {st}  body[:800]={body[:800]!r}")

L.append("")
L.append("== 9.5-9.11 原始响应（step=30）==")
s2 = int(dt.datetime(2026, 9, 5).timestamp()) * 1000
e2 = int(dt.datetime(2026, 9, 11, 23, 59, 59).timestamp()) * 1000
st2, hdr2, body2 = fo.request("POST", f"{fo.base}/skywalking_oap/query/metrics/service?groupId={group}",
                              json_body={"startTime": s2, "endTime": e2, "groupId": group,
                                         "workType": "", "step": 30, "metricTable": "service_user_count"},
                              timeout=120)
L.append(f"HTTP {st2}  点数≈{body2.count(b'value')}  body[:400]={body2[:400]!r}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
