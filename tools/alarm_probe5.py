# -*- coding: utf-8 -*-
"""探方案 C 第五轮（收尾）：确认三件事的最终答案

1) Prometheus 是否支持 reload / 规则文件是否可写（决定"加规则"路径是否走得通）
   —— /-/reload 需要 --web.enable-lifecycle，先看 flags 里有没有
2) SkyWalking GraphQL 是否可用（并发用户/调度压力的另一条出路）
3) /ops/alertmanager 是否能列出完整 receivers 与 templates（确认通知渠道落点）
"""
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://10.0.0.10"
USER, PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\alarm_probe5.txt"
L = []


def say(s=""):
    print(s, flush=True)
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
JAR = {}


def req(method, url, body=None, extra=None, timeout=45, ctype=None):
    data = None
    h = {"Cookie": "; ".join(f"{k}={v}" for k, v in JAR.items()),
         "User-Agent": "Mozilla/5.0", "Accept": "*/*"}
    if extra:
        h.update(extra)
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode() if not isinstance(body, bytes) else body
        h["Content-Type"] = ctype or "application/json"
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


def jget(path, timeout=60):
    st, hd, bd = req("GET", BASE + path, timeout=timeout)
    txt = bd.decode("utf-8", errors="replace")
    try:
        return st, json.loads(txt)
    except Exception:
        return st, {"_raw": txt[:300]}


def main():
    st, hd, bd = req("POST", BASE + "/ops/decision/login",
                     body={"username": USER, "password": PWD})
    if "accessToken" not in bd.decode("utf-8", errors="replace"):
        say("登录失败")
        return
    say("登录成功")

    say("\n" + "=" * 74)
    say("① Prometheus 运行参数：看有没有开 lifecycle / 规则文件是否可热加载")
    say("=" * 74)
    st, j = jget("/ops/prometheus/api/v1/status/flags")
    flags = (j.get("data") or {})
    for k in sorted(flags):
        if any(s in k for s in ["web", "lifecycle", "rule", "reload", "config"]):
            say(f"  {k} = {flags[k]}")
    say(f"\n  --web.enable-lifecycle 存在？ {'web.enable-lifecycle' in flags}")
    say(f"  enable-feature = {flags.get('enable-feature')!r}")

    say("\n-- 试 POST /-/reload --")
    st, hd, bd = req("POST", BASE + "/ops/prometheus/-/reload")
    say(f"  HTTP {st} :: {' '.join(bd.decode('utf-8', errors='replace').split())[:200]}")

    say("\n" + "=" * 74)
    say("② SkyWalking GraphQL：并发用户/调度压力能否从这里取")
    say("=" * 74)
    q = {'query': '{ alarmStatus { ... on AlarmStatus { name } } }'}
    body = json.dumps({"query": "{ version }"}).encode()
    st, hd, bd = req("POST", BASE + "/skywalking_oap/graphql", body=body,
                     extra={"Content-Type": "application/json"})
    say(f"[version] HTTP {st} :: {' '.join(bd.decode('utf-8', errors='replace').split())[:300]}")

    for gql in [
        '{ version }',
        '{ alarmStatus { ... on AlarmStatus { name } } }',
        '{ services(layer: "GENERAL") { name } }',
    ]:
        b = json.dumps({"query": gql}).encode()
        st, hd, bd = req("POST", BASE + "/skywalking_oap/graphql", body=b,
                         extra={"Content-Type": "application/json"})
        txt = " ".join(bd.decode("utf-8", errors="replace").split())
        say(f"\n[POST graphql] {gql[:60]}")
        say(f"  HTTP {st} :: {txt[:400]}")

    say("\n" + "=" * 74)
    say("③ Alertmanager 各子接口（确认通知出口细节）")
    say("=" * 74)
    for p in ["/ops/alertmanager/api/v2/status",
              "/ops/alertmanager/api/v2/receivers",
              "/ops/alertmanager/api/v2/alerts/groups",
              "/ops/alertmanager/api/v2/silences"]:
        st, hd, bd = req("GET", BASE + p)
        txt = " ".join(bd.decode("utf-8", errors="replace").split())
        say(f"[{p}] HTTP {st} :: {txt[:350]}")

    say("\n" + "=" * 74)
    say("④ Grafana 是否共存（另一条做告警可视化/通知的路）")
    say("=" * 74)
    for p in ["/ops/grafana/api/health",
              "/ops/grafana/api/alertmanager/grafana/config/api/v1/alerts",
              "/ops/grafana/api/v1/provisioning/alert-rules",
              "/ops/grafana/api/v1/provisioning/contact-points"]:
        st, hd, bd = req("GET", BASE + p)
        txt = " ".join(bd.decode("utf-8", errors="replace").split())
        say(f"[{p}] HTTP {st} :: {txt[:300]}")

    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    say("\n已写入 " + OUT)


if __name__ == "__main__":
    main()
