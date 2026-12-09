# -*- coding: utf-8 -*-
"""探方案 C 第四轮：Alertmanager 通知链路全貌。

第三轮已确认：
  - Prometheus 3.5.0 有 28 条告警规则（3 组），规则文件 /etc/prometheus/rule/*.yml
  - Alertmanager 存活于 /ops/alertmanager/，SMTP 已配（smtp_smarthost: mails.dfmc.com.cn:25）
本轮要回答：
  1) Alertmanager 完整配置：route / receivers / 有没有飞书/webhook 出口
  2) 当前有没有正在 firing 的告警
  3) 是否有静默(silence)规则
  4) 规则文件能不能写（决定"加规则"还是"只能改用现有规则"）
  5) 检查周报缺的 4 项：配置库连接数 / Redis 连接数 / 调度压力 / 并发用户，对应的 metric 到底存不存在
"""
import io
import json
import re
import urllib.error
import urllib.request

BASE = "http://10.0.0.10"
USER, PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\alarm_probe4.txt"
L = []


def say(s=""):
    print(s, flush=True)
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
JAR = {}


def req(method, url, body=None, extra=None, timeout=45):
    data = None
    h = {"Cookie": "; ".join(f"{k}={v}" for k, v in JAR.items()),
         "User-Agent": "Mozilla/5.0", "Accept": "*/*"}
    if extra:
        h.update(extra)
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
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()
    except Exception as e:
        return -1, {}, str(e).encode()


def jget(path, timeout=45):
    st, hd, bd = req("GET", BASE + path, timeout=timeout)
    txt = bd.decode("utf-8", errors="replace")
    try:
        return st, json.loads(txt)
    except Exception:
        return st, {"_raw": txt[:400]}


def main():
    st, hd, bd = req("POST", BASE + "/ops/decision/login",
                     body={"username": USER, "password": PWD})
    if "accessToken" not in bd.decode("utf-8", errors="replace"):
        say("登录失败")
        return
    say(f"登录成功 cookie={list(JAR.keys())}")

    say("\n" + "=" * 74)
    say("① Alertmanager 完整配置（route / receivers / 通知出口）")
    say("=" * 74)
    st, j = jget("/ops/alertmanager/api/v2/status")
    say(f"HTTP {st}")
    cfg = ((j.get("config") or {}).get("original") or "")
    if cfg:
        say("-- alertmanager.yml 全文 --")
        say(cfg)
        say("-- 摘要 --")
        recv = re.findall(r'-\s*name:\s*(\S+)', cfg.split("receivers:")[-1]) if "receivers:" in cfg else []
        say(f"receivers: {recv}")
        for kw in ["webhook", "wechat", "feishu", "dingtalk", "slack", "pagerduty", "smtp", "email"]:
            n = len(re.findall(kw, cfg, re.I))
            if n:
                say(f"   含 '{kw}' × {n}")
        rts = re.search(r'routes:(.*?)(?=receivers:)', cfg, re.S)
        if rts:
            say("-- routes 段 --")
            say(" ".join(rts.group(1).split())[:800])
    else:
        say(json.dumps(j, ensure_ascii=False)[:800])

    say("\n" + "=" * 74)
    say("② 当前 firing 的告警 / 静默规则")
    say("=" * 74)
    for p in ["/ops/alertmanager/api/v2/alerts",
              "/ops/alertmanager/api/v2/alerts?active=true&silenced=false&inhibited=false",
              "/ops/alertmanager/api/v2/silences",
              "/ops/alertmanager/api/v2/receivers",
              "/ops/prometheus/api/v1/alerts"]:
        st, hd, bd = req("GET", BASE + p)
        txt = " ".join(bd.decode("utf-8", errors="replace").split())
        say(f"[{p}] HTTP {st} len={len(bd)}")
        say(f"    {txt[:600]}")

    say("\n" + "=" * 74)
    say("③ 规则文件能否写入（写接口探测：POST/PUT 到 rule 相关路径）")
    say("=" * 74)
    for p, m in [("/ops/decision/ops/rule/update", "POST"),
                 ("/ops/decision/ops/config/rule", "POST"),
                 ("/ops/decision/ops/alert/rule/save", "POST"),
                 ("/ops/prometheus/api/v1/rules", "POST")]:
        st, hd, bd = req(m, BASE + p, body={})
        say(f"[{m} {p}] HTTP {st} :: {' '.join(bd.decode('utf-8', errors='replace').split())[:240]}")

    say("\n" + "=" * 74)
    say("④ 补齐缺口：周报缺的 4 项指标，metric 是否真实存在")
    say("=" * 74)
    probes = [
        ("配置库连接数 total_finedb_connection_used", "total_finedb_connection_used"),
        ("配置库连接数 finedb_connection_max", "finedb_connection_max"),
        ("Redis连接数 redis_connection_used", "redis_connection_used"),
        ("Redis连接数 redis_connection_max", "redis_connection_max"),
        ("Redis内存 redis_memory_max_bytes", "redis_memory_max_bytes"),
        ("Redis内存 redis_config_maxmemory", "redis_config_maxmemory"),
        ("并发用户(是否有skywalking指标)", "service_user_count"),
        ("调度压力(是否prometheus有)", "schedule_pressure"),
        ("FullGC计数 jvm_full_gc_collection_seconds_count", "jvm_full_gc_collection_seconds_count"),
        ("应用GC sum jvm_gc_collection_seconds_sum", "jvm_gc_collection_seconds_sum"),
    ]
    import urllib.parse
    for name, expr in probes:
        st, j = jget("/ops/prometheus/api/v1/query?query=" + urllib.parse.quote(expr), timeout=60)
        res = (j.get("data") or {}).get("result") or []
        say(f"  {name}")
        say(f"      HTTP {st} 序列数={len(res)}  err={j.get('error') or '-'}")
        for r in res[:3]:
            mm = r.get("metric") or {}
            tag = mm.get("target_belong_app") or mm.get("job") or ""
            say(f"        {mm.get('instance','')} [{tag}] = {r.get('value',[None,None])[1]}")
        if not res and j.get("_raw"):
            say(f"        raw: {j['_raw'][:200]}")

    say("\n" + "=" * 74)
    say("⑤ SkyWalking OAP 是否有自己的告警接口（并发用户/调度压力出路）")
    say("=" * 74)
    for p in ["/skywalking_oap/alarm",
              "/skywalking_oap/query/alarm",
              "/skywalking_oap/query/alarm/list",
              "/skywalking_oap/query/alarms",
              "/skywalking_oap/graphql"]:
        st, hd, bd = req("GET", BASE + p)
        say(f"[{p}] HTTP {st} :: {' '.join(bd.decode('utf-8', errors='replace').split())[:220]}")

    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    say("\n已写入 " + OUT)


if __name__ == "__main__":
    main()
