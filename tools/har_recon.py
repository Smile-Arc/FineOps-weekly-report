# -*- coding: utf-8 -*-
"""解析 HAR，摸清结构：有哪些请求、哪些带负载数据、时间范围多大。

先做侦察，不解析具体数值，只把"有哪些可用的 API 和数据形状"摸清楚。
"""
import io
import json
import re
from collections import Counter

HAR = r"C:\Users\Smile_Arc\Desktop\10.0.0.10.har"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\har_scan.txt"
L = []


def say(s=""):
    L.append(str(s))


with io.open(HAR, "r", encoding="utf-8", errors="replace") as fh:
    har = json.load(fh)

entries = har["log"]["entries"]
say(f"HAR 总请求数: {len(entries)}")

say("\n=== 时间范围 ===")
starts = [e.get("startedDateTime") for e in entries if e.get("startedDateTime")]
if starts:
    say(f"最早: {min(starts)}")
    say(f"最晚: {max(starts)}")

say("\n=== 主机分布 ===")
hosts = Counter()
for e in entries:
    u = e.get("request", {}).get("url", "")
    m = re.match(r"https?://([^/]+)", u)
    if m:
        hosts[m.group(1)] += 1
for h, n in hosts.most_common(20):
    say(f"  {h:<40} {n}")

say("\n=== 按 URL 路径归类（只统计可能是 API 的） ===")
paths = Counter()
for e in entries:
    u = e.get("request", {}).get("url", "")
    p = re.sub(r"\?.*$", "", u)
    m = re.match(r"https?://[^/]+(/.*)$", p)
    if m:
        paths[m.group(1)] += 1
say(f"唯一路径数: {len(paths)}")
for p, n in paths.most_common(80):
    say(f"  {n:>4}  {p}")

say("\n=== 含负载/监控关键词的请求 ===")
KW = re.compile(r"load|metric|monitor|pressure|dashboard|grafana|prometheus|"
                r"cluster|cpu|memory|disk|gc|thread|schedule|concurrent|"
                r"health|history|query_range|series|heat|node|app", re.I)
hits = []
for e in entries:
    u = e["request"]["url"]
    if KW.search(u):
        hits.append(e)
say(f"命中 {len(hits)} 条")
for e in hits[:60]:
    u = e["request"]["url"]
    short = u[:150]
    mime = (e.get("response", {}).get("content") or {}).get("mimeType", "")
    size = (e.get("response", {}).get("content") or {}).get("size", 0)
    say(f"  [{e['request']['method']}] {e['response']['status']} {size}B {mime[:30]}")
    say(f"      {short}")

say("\n=== POST 请求体（可能含查询参数） ===")
for e in entries:
    if e["request"]["method"] != "POST":
        continue
    pd = e["request"].get("postData") or {}
    txt = pd.get("text") or ""
    if txt.strip():
        say(f"  URL: {e['request']['url'][:130]}")
        say(f"      body: {txt[:300]}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("OK")
