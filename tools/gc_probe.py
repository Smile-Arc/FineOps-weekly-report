# -*- coding: utf-8 -*-
"""GC 告警口径选型：先量清楚各候选口径的行为差异，再下结论。

思路：
  1) 拿 BI 环境真实数据，对比 6 种候选口径在同一时间窗下的表现
  2) 关键要看：能否抓到"单次长暂停"（用户可感知卡顿的主因）
  3) 同时看数值量级，判断阈值好不好定、稳不稳定

候选口径：
  A. 近5分钟 FullGC 总时间（界面提供）      increase(jvm_full_gc_collection_seconds_sum[5m])
  B. 近5分钟 FullGC 次数（界面提供）        increase(jvm_full_gc_collection_seconds_count[5m])
  C. 单次 GC 最大暂停（young+full 合计）    max_over_time(increase(...sum[2m])[Xh:2m])
  D. GC 时间占比（young+full）              rate(sum[5m]) -> 百分比
  E. 周报口径：2分钟 GC 时长 p99            quantile_over_time(0.99, ...[Ws:2m])
  F. 单次 full GC 最长耗时（直接看 histogram/summary 的 max）
"""
import io
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://10.0.0.10"
USER, PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\gc_probe.txt"
L = []


def say(s=""):
    print(s, flush=True)
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
JAR = {}


def req(method, url, body=None, timeout=120):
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


APP_BI = 'target_belong_app="FineBI XC正式环境"'


def q(expr, t=None, timeout=180):
    """Prometheus instant query（cookie 认证！）"""
    p = {"query": expr}
    if t:
        p["time"] = t
    st, bd = req("GET", BASE + "/ops/prometheus/api/v1/query?" + urllib.parse.urlencode(p), timeout=timeout)
    try:
        j = json.loads(bd.decode("utf-8", errors="replace"))
    except Exception:
        return None, f"非JSON HTTP{st}: {bd[:150]!r}"
    if j.get("status") != "success":
        return None, j.get("error")
    return j["data"]["result"], None


def val1(expr, t=None):
    r, err = q(expr, t)
    if err:
        return None, err
    if not r:
        return None, "无数据"
    return float(r[0]["value"][1]), None


def main():
    st, bd = req("POST", BASE + "/ops/decision/login",
                 body={"username": USER, "password": PWD})
    if "accessToken" not in bd.decode("utf-8", errors="replace"):
        say(f"登录失败 HTTP {st}")
        return
    say(f"登录成功 cookie={list(JAR.keys())}")

    now = int(time.time())
    say(f"\nnow = {now}")

    say("\n" + "=" * 74)
    say("① 先看清 metric 结构：GC 系列有哪些 label / 值类型")
    say("=" * 74)
    for expr in [f'jvm_gc_collection_seconds_sum{{{APP_BI}}}',
                 f'jvm_gc_collection_seconds_count{{{APP_BI}}}',
                 f'jvm_full_gc_collection_seconds_sum{{{APP_BI}}}',
                 f'jvm_full_gc_collection_seconds_count{{{APP_BI}}}']:
        r, err = q(expr)
        say(f"\n[{expr.split('{')[0]}]  序列数={len(r) if r is not None else 'ERR'} err={err}")
        for x in (r or []):
            m = x["metric"]
            say(f"    inst={m.get('instance')} gc={m.get('gc')} job={m.get('job')} "
                f"val={x['value'][1]}")

    say("\n" + "=" * 74)
    say("② 六种候选口径在同一时刻的取值（BI 环境）")
    say("=" * 74)
    cands = [
        ("A 近5min FullGC总时间(s)", f'increase(jvm_full_gc_collection_seconds_sum{{{APP_BI}}}[5m])'),
        ("B 近5min FullGC次数", f'increase(jvm_full_gc_collection_seconds_count{{{APP_BI}}}[5m])'),
        ("C1 近1h 单次2minGC最大(s)", f'max_over_time((increase(jvm_gc_collection_seconds_sum{{{APP_BI}}}[2m]))[1h:2m])'),
        ("C2 近6h 单次2minGC最大(s)", f'max_over_time((increase(jvm_gc_collection_seconds_sum{{{APP_BI}}}[2m]))[6h:2m])'),
        ("D GC时间占比 5m(%)", f'100*rate(jvm_gc_collection_seconds_sum{{{APP_BI}}}[5m])'),
        ("E 周报口径 2minGC p99(s)", f'max(quantile_over_time(0.99,(sum by(instance)(increase(jvm_gc_collection_seconds_sum{{{APP_BI}}}[2m])))[6h:2m]))'),
        ("F 5m窗口GC时间(s) 不除", f'sum by(instance)(increase(jvm_gc_collection_seconds_sum{{{APP_BI}}}[5m]))'),
    ]
    for name, expr in cands:
        r, err = q(expr)
        if err:
            say(f"  {name:<28} ❌ {err}")
            continue
        if not r:
            say(f"  {name:<28} （无数据）")
            continue
        vs = [float(x["value"][1]) for x in r]
        say(f"  {name:<28} 序列={len(r):<3} 最大={max(vs):<12.3f} 最小={min(vs):<10.3f}")
        for x in r[:4]:
            m = x["metric"]
            tag = m.get("instance") or m.get("job") or ""
            say(f"        {tag:<26} = {x['value'][1]}")

    say("\n" + "=" * 74)
    say("③ 各口径的时间序列波动（近 6 小时，30min 步长）")
    say("=" * 74)
    for name, expr in cands[:6]:
        st2, bd2 = req("GET", BASE + "/ops/prometheus/api/v1/query_range?" + urllib.parse.urlencode(
            {"query": f'max({expr})' if not expr.startswith("max") else expr,
             "start": now - 6 * 3600, "end": now, "step": 1800}), timeout=180)
        try:
            j = json.loads(bd2.decode("utf-8", errors="replace"))
            res = j["data"]["result"]
        except Exception:
            say(f"  {name:<28} range 查询失败")
            continue
        if not res:
            say(f"  {name:<28} 无序列")
            continue
        vs = [float(p[1]) for p in res[0]["values"]]
        say(f"  {name:<28} 点数={len(vs):<3} max={max(vs):<10.3f} avg={sum(vs)/len(vs):<10.3f} min={min(vs):<10.3f}")
        say(f"        曲线: {[round(v,2) for v in vs]}")

    say("\n" + "=" * 74)
    say("④ 谁最能反映「单次长暂停」——看 full GC 单次耗时上限")
    say("=" * 74)
    for w in ["1h", "3h", "6h", "12h", "24h"]:
        e = (f'max(max_over_time(increase(jvm_full_gc_collection_seconds_sum{{{APP_BI}}}[5m])'
             f'/clamp_min(increase(jvm_full_gc_collection_seconds_count{{{APP_BI}}}[5m]),1)' 
             f'[ {w}:5m ]))')
        r, err = q(e)
        if err or not r:
            say(f"  [{w}] 单次fullGC均耗时: {'ERR ' + str(err) if err else '无数据'}")
        else:
            say(f"  [{w}] 单次fullGC均耗时最大 = {float(r[0]['value'][1]):.3f} s")

    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    say("\n已写入 " + OUT)


if __name__ == "__main__":
    main()
