# -*- coding: utf-8 -*-
"""直接调 user_count_peak_history，定位为什么集成后为空"""
import io, sys, datetime as dt, traceback
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01")
import weekly_load_report as m

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\hist_dbg.txt"
L = []
cfg = m.load_config()
fo = m.FineOps(cfg).login()
group = m.ENVS["BI"]["group"]

for label, d0, d1 in (("9.1-9.6", (2026, 9, 1), (2026, 9, 6)),
                      ("9.8-9.14", (2026, 9, 8), (2026, 9, 14))):
    s = int(dt.datetime(*d0).timestamp()) * 1000
    e = int(dt.datetime(*d1, 23, 59, 59).timestamp()) * 1000
    try:
        r = fo.user_count_peak_history(group, s, e)
        L.append(f"{label}: {r}")
    except Exception:
        L.append(f"{label}: 异常\n{traceback.format_exc()}")

# 手写对照：直接请求并统计过滤前后数量
import json as _json, re as _re
s = int(dt.datetime(2026, 9, 1).timestamp()) * 1000
e = int(dt.datetime(2026, 9, 6, 23, 59, 59).timestamp()) * 1000
st, hdr, body = fo.request(
    "POST", f"{fo.base}/skywalking_oap/query/metrics/history/service?groupId={group}",
    json_body={"step": 3, "groupId": group, "workType": "", "date": "2026-09",
               "metricTable": "service_user_count"}, timeout=90)
rows = _json.loads(body.decode("utf-8")).get("data") or []
L.append(f"原始点数={len(rows)}")
if rows:
    L.append("前3点: " + _json.dumps(rows[:3], ensure_ascii=False))
inwin = 0
for x in rows:
    mt = _re.match(r"(\d{2}):(\d{2})\s+(\d{2})-(\d{2})$", str(x.get("date") or ""))
    if not mt:
        L.append(f"  解析失败: {x.get('date')!r}")
        continue
    hh, mi, mo, dd = (int(g) for g in mt.groups())
    ts = dt.datetime(2026, mo, dd, hh, mi)
    tms = int(ts.timestamp() * 1000)
    if s <= tms <= e:
        inwin += 1
L.append(f"窗口内点数={inwin}  start_ms={s} end_ms={e}")
L.append(f"start={dt.datetime.fromtimestamp(s/1000)} end={dt.datetime.fromtimestamp(e/1000)}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
