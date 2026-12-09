# -*- coding: utf-8 -*-
"""GC 告警口径选型 · 第二轮：补全关键数据

第一轮已暴露出的核心事实：
  - FullGC 5min 增量为 0（A/B 口径近 6h 全程 0）→ 界面提供的两个选项日常"永远不告警"
  - 真正有波动的是 young+full 合计（C 口径 0~5.7s，E 口径周报 p99 3.9~10.3s）
  - metric 里 GC 实现有两族：G1（engine）与 PS（schedule），label gc 值不同

本轮要回答：
  1) 各实例的 JVM GC 实现族 → 决定"full GC"怎么识别（G1 Old / PS MarkSweep）
  2) 单次 GC 平均耗时（正确的 PromQL 写法）
  3) 负载高的时段（白天）数据表现 —— 现在凌晨 2 点，负载低，需要看白天
  4) young vs full 的时间占比 —— 判断"只盯 full"会不会漏掉大部分停顿
"""
import io
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://10.0.0.10"
USER, PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\gc_probe2.txt"
L = []


def say(s=""):
    print(s, flush=True)
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
JAR = {}


def req(method, url, body=None, timeout=180):
    data = None
    h = {"Cookie": "; ".join(f"{k}={v}" for k, v in JAR.items()),
         "User-Agent": "Mozilla/5.0", "Accept": "*/*"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode()
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with OPENER.open(r, timeout=timeout) as resp:
            for c in resp.headers.get_all("Set-Cookie") or []:
                kv = c.split(";")[0]
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    JAR[k.strip()] = v.strip()
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return -1, str(e).encode()


APP = 'target_belong_app="FineBI XC正式环境"'


def q(expr, t=None):
    p = {"query": expr}
    if t:
        p["time"] = t
    st, bd = req("GET", BASE + "/ops/prometheus/api/v1/query?" + urllib.parse.urlencode(p))
    try:
        j = json.loads(bd.decode("utf-8", errors="replace"))
    except Exception:
        return None, f"非JSON HTTP{st}: {bd[:150]!r}"
    if j.get("status") != "success":
        return None, j.get("error")
    return j["data"]["result"], None


def qr(expr, start, end, step):
    p = {"query": expr, "start": start, "end": end, "step": step}
    st, bd = req("GET", BASE + "/ops/prometheus/api/v1/query_range?" + urllib.parse.urlencode(p))
    try:
        j = json.loads(bd.decode("utf-8", errors="replace"))
    except Exception:
        return None, f"非JSON HTTP{st}"
    if j.get("status") != "success":
        return None, j.get("error")
    return j["data"]["result"], None


def main():
    st, bd = req("POST", BASE + "/ops/decision/login",
                 body={"username": USER, "password": PWD})
    if "accessToken" not in bd.decode("utf-8", errors="replace"):
        say("登录失败")
        return
    say("登录成功")
    now = int(time.time())

    say("\n" + "=" * 76)
    say("① GC 实现族与实例盘点（决定 full GC 怎么识别）")
    say("=" * 76)
    r, err = q(f'jvm_gc_collection_seconds_count{{{APP}}}')
    rows = []
    for x in (r or []):
        m = x["metric"]
        rows.append((m.get("instance"), m.get("gc"), m.get("job"), x["value"][1]))
    for inst, gc, job, v in sorted(rows):
        say(f"  {inst:<22} gc={str(gc):<22} {job.replace('fanruan260524180643_','')}  累计次数={v}")

    say("\n" + "=" * 76)
    say("② 单次 GC 平均耗时（young / full 分开，修正后的 PromQL）")
    say("=" * 76)
    for label, cnt, sm in [
        ("全部GC(young+full)均耗时", "jvm_gc_collection_seconds_count", "jvm_gc_collection_seconds_sum"),
        ("FullGC均耗时(按GC族识别)", "jvm_full_gc_collection_seconds_count", "jvm_full_gc_collection_seconds_sum"),
    ]:
        e = f'{sm}{{{APP}}} / clamp_min({cnt}{{{APP}}}, 1)'
        r, err = q(e)
        say(f"\n  [{label}] err={err}")
        for x in (r or []):
            m = x["metric"]
            say(f"      {m.get('instance'):<22} {str(m.get('gc')):<22} 平均={float(x['value'][1]):.4f} s")

    say("\n" + "=" * 76)
    say("③ young 与 full 的「时间占比」对比 —— 看只盯 full 会漏掉多少")
    say("=" * 76)
    for gcname in ['G1 Young Generation', 'G1 Old Generation', 'PS Scavenge', 'PS MarkSweep']:
        e = (f'sum by(instance)(rate(jvm_gc_collection_seconds_sum{{{APP},gc="{gcname}"}}[5m])) * 100')
        r, err = q(e)
        if err or not r:
            say(f"  {gcname:<24} {'ERR:' + str(err) if err else '无数据'}")
            continue
        for x in r:
            say(f"  {gcname:<24} {x['metric'].get('instance'):<22} 时间占比={float(x['value'][1]):.4f} %")

    say("\n" + "=" * 76)
    say("④ 白天负载时段对比：昨天 09:00~18:00 vs 现在（凌晨）")
    say("=" * 76)
    # 昨天 9:00 与 18:00（用平均值而不是瞬时，避免抽到恰好无 GC 的时刻）
    import datetime
    yest = datetime.datetime.now() - datetime.timedelta(days=1)
    t9 = int(yest.replace(hour=9, minute=0, second=0, microsecond=0).timestamp())
    t14 = int(yest.replace(hour=14, minute=0, second=0, microsecond=0).timestamp())
    t18 = int(yest.replace(hour=18, minute=0, second=0, microsecond=0).timestamp())
    t0 = int(datetime.datetime.now().replace(hour=2, minute=0, second=0, microsecond=0).timestamp())

    probes = [
        ("近5min FullGC总时间(s)",
         f'sum by(instance)(increase(jvm_full_gc_collection_seconds_sum{{{APP}}}[5m]))'),
        ("近5min 全部GC总时间(s)",
         f'sum by(instance)(increase(jvm_gc_collection_seconds_sum{{{APP}}}[5m]))'),
        ("单次2min GC最大(s)",
         f'max(max_over_time((sum by(instance)(increase(jvm_gc_collection_seconds_sum{{{APP}}}[2m])))[10m:2m]))'),
        ("2minGC p99(s)",
         f'max(quantile_over_time(0.99,(sum by(instance)(increase(jvm_gc_collection_seconds_sum{{{APP}}}[2m])))[1h:2m]))'),
    ]
    for name, e in probes:
        say(f"\n  [{name}]")
        for tagname, t in [("昨天09:00", t9), ("昨天14:00", t14), ("昨天18:00", t18), ("今天02:00", t0)]:
            r, err = q(e, t)
            if err or not r:
                say(f"      {tagname}  {'ERR:' + str(err) if err else '无数据'}")
                continue
            vs = [float(x["value"][1]) for x in r if x["value"][1] not in ("NaN",)]
            mx = max(vs) if vs else float("nan")
            say(f"      {tagname}  序列={len(r):<3} 最大={mx:.3f}")

    say("\n" + "=" * 76)
    say("⑤ 近 7 天走势（每天取当日峰值，看数值有多稳定）")
    say("=" * 76)
    for name, e in [("全天GC总时间(s/5m窗)", f'sum by(instance)(increase(jvm_gc_collection_seconds_sum{{{APP}}}[5m]))'),
                    ("单次2minGC(s)", f'max(max_over_time((sum by(instance)(increase(jvm_gc_collection_seconds_sum{{{APP}}}[2m])))[5m:2m]))')]:
        r, err = qr(f'max({e})', now - 7 * 86400, now, 3600)
        if err or not r:
            say(f"  [{name}] ERR {err}")
            continue
        vs = [float(p[1]) for p in r[0]["values"] if p[1] not in ("NaN",)]
        if not vs:
            say(f"  [{name}] 无数据")
            continue
        vs_s = sorted(vs)
        p50 = vs_s[len(vs_s) // 2]
        p95 = vs_s[int(len(vs_s) * 0.95)] if len(vs_s) > 3 else vs_s[-1]
        say(f"  [{name}] 点={len(vs)} max={max(vs):.3f} p95={p95:.3f} p50={p50:.3f} min={min(vs):.3f}")
        say(f"      全天曲线(每小时): {[round(v,1) for v in vs[:48]]}")

    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    say("\n已写入 " + OUT)


if __name__ == "__main__":
    main()
