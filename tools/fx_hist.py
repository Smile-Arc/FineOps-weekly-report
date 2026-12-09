# -*- coding: utf-8 -*-
"""1) 列出 HAR 里 history/service 的 13 个 metricTable；2) 实测各 metricTable 的返回"""
import collections, io, json, sys
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01")
import weekly_load_report as m

HAR = r"C:\Users\Smile_Arc\Desktop\10.0.0.10.har"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fx_hist.txt"
L = []

h = json.load(io.open(HAR, encoding="utf-8"))
bodies = []
for e in h["log"]["entries"]:
    if "/query/metrics/history/service" in e["request"]["url"]:
        pd = e["request"].get("postData", {}).get("text", "")
        if pd:
            bodies.append(json.loads(pd))
L.append(f"history/service 请求 {len(bodies)} 个（含重复）")
seen = collections.OrderedDict()
for b in bodies:
    seen[(b.get("metricTable"), b.get("step"))] = b
for (mt, st), b in seen.items():
    L.append(f"  metricTable={mt:<28} step={st}  {json.dumps(b, ensure_ascii=False)[:160]}")

# ---- 实测：对每个 metricTable 用 date=2026-09 查一次 ----
cfg = m.load_config()
fo = m.FineOps(cfg).login()
group = m.ENVS["BI"]["group"]
L.append("")
L.append("=== 实测 date=2026-09 ===")
for (mt, st), b in seen.items():
    body = {"step": st or 0, "groupId": group, "workType": "", "date": "2026-09",
            "metricTable": mt}
    try:
        stt, hdr, resp = fo.request(
            "POST", f"{fo.base}/skywalking_oap/query/metrics/history/service?groupId={group}",
            json_body=body, timeout=90)
        j = json.loads(resp.decode("utf-8"))
        data = j.get("data") or []
        # 找出 09-01..09-06 的样本
        early = [d for d in data if any(f"09-0{i}" in str(d.get("date")) for i in range(1, 7))]
        L.append(f"  {mt:<28} 点数={len(data):<6} 含9.1-9.6的点={len(early)}"
                 f"  首点={json.dumps(data[0], ensure_ascii=False) if data else None}")
        if early:
            vals = sorted({str(d.get('date')): d.get('value') for d in early}.items())
            L.append(f"      9.1-9.6 明细: {vals[:12]}")
    except Exception as ex:
        L.append(f"  {mt:<28} 失败: {ex}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
