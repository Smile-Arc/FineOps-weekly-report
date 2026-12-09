# -*- coding: utf-8 -*-
"""覆盖度判定单测：残缺累计能否被识别（不需要联网）"""
import io, sys, datetime as dt
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01")
import weekly_load_report as m

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\cov_test.txt"
L = []
D = dt.datetime

def show(title, store, s, e, now=None):
    cov = m.store_coverage(store, s, e, now=now)
    for env in ("BI", "FR"):
        c = cov[env]
        L.append(f"{title} [{env}] max={c['max']} 覆盖={c['n_days']}/{c['days']} "
                 f"缺={[f'{d:%m-%d}' for d in c['missing']]} "
                 f"partial_today={c['partial_today']} last_t={c['last_t']}")

# 场景1：完整覆盖（新版格式，含采集时刻）
s1 = {f"2026-09-{d:02d}": {"BI": {"v": 30 + d, "t": f"2026-09-{d:02d}T08:10:00"},
                          "FR": {"v": 20 + d, "t": f"2026-09-{d:02d}T08:10:00"}}
      for d in range(1, 7)}
show("场景1 完整6天", s1, D(2026, 9, 1), D(2026, 9, 6, 23, 59, 59), now=D(2026, 9, 14, 19, 0))

# 场景2：只采到 9.5、9.6（前面漏采）—— 旧版纯数字格式
s2 = {"2026-09-05": {"BI": 41, "FR": 21}, "2026-09-06": {"BI": 43, "FR": 23}}
show("场景2 只覆盖1-6中的2天", s2, D(2026, 9, 1), D(2026, 9, 6, 23, 59, 59), now=D(2026, 9, 14, 19, 0))

# 场景3：中间漏一天（9.3）
s3 = {f"2026-09-{d:02d}": {"BI": {"v": 30, "t": f"2026-09-{d:02d}T08:05:00"}} for d in (1, 2, 4, 5, 6)}
show("场景3 缺9.3", s3, D(2026, 9, 1), D(2026, 9, 6, 23, 59, 59), now=D(2026, 9, 14, 19, 0))

# 场景4：区间含今天，但今天只采到早上 08:10（区间结束 23:59）
s4 = {f"2026-09-{d:02d}": {"BI": {"v": 30 + d, "t": f"2026-09-{d:02d}T08:10:00"}}
      for d in range(8, 15)}
show("场景4 区间含今天且只采到08:10", s4, D(2026, 9, 8), D(2026, 9, 14, 23, 59, 59),
     now=D(2026, 9, 14, 19, 0))

# 场景5：同一天多次采集，取最大且保留较晚的时刻
st = {}
m.store_daily_max(st, "2026-09-14", {"BI": 30, "FR": 20}, ts="2026-09-14T08:10:00")
m.store_daily_max(st, "2026-09-14", {"BI": 25, "FR": 44}, ts="2026-09-14T15:30:00")
L.append(f"场景5 同日两次采集: {st}")
show("场景5", st, D(2026, 9, 14), D(2026, 9, 14, 23, 59, 59), now=D(2026, 9, 14, 19, 0))

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
