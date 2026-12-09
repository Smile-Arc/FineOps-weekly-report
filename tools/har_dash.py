# -*- coding: utf-8 -*-
"""解析 HAR：提取 Grafana 仪表板定义 + 全部 PromQL 查询（含时间范围）。

重点：
  1) /ops/grafana/api/dashboards/uid/SgnAIYcIk 返回的仪表板 JSON —— 里面包含所有面板的
     PromQL 表达式、变量定义、时间范围设置
  2) /ops/grafana/api/ds/query 的 POST body —— 实际查询的规模
  3) 数据源 uid 与查询参数
"""
import io
import json
import re

HAR = r"C:\Users\Smile_Arc\Desktop\10.0.0.10.har"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\har_dash.txt"
OUT2 = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\har_queries.txt"
L = []


def say(s=""):
    L.append(str(s))


with io.open(HAR, "r", encoding="utf-8", errors="replace") as fh:
    har = json.load(fh)

entries = har["log"]["entries"]

# ---------- 1. 仪表板定义 ----------
say("=" * 78)
say("① Grafana 仪表板定义（uid=SgnAIYcIk）")
say("=" * 78)
for e in entries:
    u = e["request"]["url"]
    if "/api/dashboards/uid/" not in u:
        continue
    txt = (e.get("response", {}).get("content") or {}).get("text") or ""
    if not txt:
        continue
    try:
        d = json.loads(txt)
    except Exception as ex:
        say(f"解析失败: {ex}")
        continue
    db = d.get("dashboard") or {}
    say(f"\n标题   : {db.get('title')}")
    say(f"uid    : {db.get('uid')}")
    say(f"版本   : {db.get('version')}")
    say(f"时间范围: from={db.get('time', {}).get('from')}  to={db.get('time', {}).get('to')}")
    say(f"刷新   : {db.get('refresh')}")
    say(f"时区   : {db.get('timezone')}")

    say(f"\n-- 模板变量 --")
    for v in (db.get("templating", {}) or {}).get("list", []):
        say(f"  {v.get('name'):<24} type={v.get('type'):<12} "
            f"datasource={(v.get('datasource') or {}).get('type') if isinstance(v.get('datasource'), dict) else v.get('datasource')}")
        if v.get("query"):
            qq = v["query"]
            say(f"      query: {str(qq)[:200]}")

    say(f"\n-- 面板清单 --")
    panels = db.get("panels") or []

    def walk(ps, depth=0):
        for p in ps:
            ind = "  " * depth
            say(f"  {ind}[{p.get('type')}] {p.get('title')}")
            if p.get("targets"):
                for t in p["targets"]:
                    expr = (t.get("expr") or "").replace("\n", " ")
                    if expr:
                        say(f"  {ind}    expr: {expr[:260]}")
                    if t.get("legendFormat"):
                        say(f"  {ind}    legend: {t['legendFormat']}")
            if p.get("panels"):
                walk(p["panels"], depth + 1)

    walk(panels)

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))

# ---------- 2. 实际查询 ----------
L2 = []
L2.append("=" * 78)
L2.append("② /api/ds/query 实际发出的查询（POST body）")
L2.append("=" * 78)
for e in entries:
    if "ds/query" not in e["request"]["url"]:
        continue
    pd = e["request"].get("postData") or {}
    txt = pd.get("text") or ""
    if not txt:
        continue
    try:
        b = json.loads(txt)
    except Exception:
        continue
    L2.append(f"\n--- {e['request']['url'][-60:]} ---")
    for k in ("from", "to"):
        if k in b:
            L2.append(f"    {k} = {b[k]}")
    for q in b.get("queries", []):
        L2.append(f"    refId={q.get('refId')}  instant={q.get('instant')}  range={q.get('range')}")
        L2.append(f"        expr: {q.get('expr')}")
        L2.append(f"        legend: {q.get('legendFormat')}")
        L2.append(f"        interval: {q.get('interval')}  maxDataPoints: {q.get('maxDataPoints')}")

io.open(OUT2, "w", encoding="utf-8").write("\n".join(L2))
print("OK")
