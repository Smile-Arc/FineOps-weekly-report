# -*- coding: utf-8 -*-
"""口径分层单测：日累计跨边界且更大时，是否被正确降级/标注"""
import io, sys, datetime as dt
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01")
import weekly_load_report as m

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\strict_test.txt"
L = []
D = dt.datetime
S, E = D(2026, 9, 5), D(2026, 9, 11, 23, 59, 59)

# 场景A：首日 9.05 08:10 采集（24h 窗口 = 9.04 08:10~9.05 08:10，跨出区间起点），值 99（含 9.04 的高峰）
#        9.06~9.11 正常采集，窗口都在区间内
storeA = {"2026-09-05": {"BI": {"v": 99, "t": "2026-09-05T08:10:00"}}}
for d in range(6, 12):
    storeA[f"2026-09-{d:02d}"] = {"BI": {"v": 30 + d, "t": f"2026-09-{d:02d}T08:10:00"}}
covA = m.store_coverage(storeA, S, E, now=D(2026, 9, 14, 19, 0))
c = covA["BI"]
L.append(f"场景A 同口径max_strict={c['max_strict']} 跨边界max_loose={c['max_loose']} "
         f"suspect={[(f'{d:%m-%d}', v, t) for d, v, t in c['suspect']]}")

# 场景B：只有跨边界那条（9.05 值 99），其余全缺
storeB = {"2026-09-05": {"BI": {"v": 99, "t": "2026-09-05T08:10:00"}}}
covB = m.store_coverage(storeB, S, E, now=D(2026, 9, 14, 19, 0))
c = covB["BI"]
L.append(f"场景B 同口径max_strict={c['max_strict']} 跨边界max_loose={c['max_loose']} "
         f"missing={len(c['missing'])}天")

# 场景C：旧格式（无采集时刻）→ 只能算可疑
storeC = {"2026-09-06": {"BI": 77}}
covC = m.store_coverage(storeC, S, E, now=D(2026, 9, 14, 19, 0))
c = covC["BI"]
L.append(f"场景C(旧格式无时刻) max_strict={c['max_strict']} max_loose={c['max_loose']}")

# 用 collect() 内部的 pick_value 逻辑做等价验证（直接复刻判断规则）
def pick(cov_env, online):
    notes = []
    strict = [(k, v) for k, v in online if v is not None]
    if cov_env["max_strict"] is not None:
        strict.append(("日累计", cov_env["max_strict"]))
    if strict:
        src, val = max(strict, key=lambda x: x[1])
        loose = cov_env["max_loose"]
        if loose is not None and loose > val:
            notes.append(f"未采用跨边界日累计 {loose}")
        return val, src, notes
    if cov_env["max_loose"] is not None:
        notes.append("仅有跨边界记录，已采用但可能含区间外峰值")
        return cov_env["max_loose"], "日累计(跨边界)", notes
    return None, None, notes

L.append("")
L.append("=== 关键场景：历史分析(完整口径)=34，日累计残缺但=99 ===")
for name, cov in (("场景A", covA), ("场景B", covB), ("场景C", covC)):
    v, src, notes = pick(cov[name and "BI"], [("历史分析", 34)])
    L.append(f"{name}: 采用值={v} 来源={src} 备注={notes}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
