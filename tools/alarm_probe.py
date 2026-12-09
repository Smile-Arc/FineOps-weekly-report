# -*- coding: utf-8 -*-
"""探方案 C：FineOps 里到底开了哪些"告警/规则"接口，以及内置 Prometheus 的告警能力。

只做只读探测：全部用 GET（Prometheus rules/alerts 是标准 GET），
唯一例外是为了探"规则是否存在写接口"而做 OPTIONS 探测（不真正提交数据）。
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
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\alarm_probe.txt"

L = []


def say(s=""):
    print(s, flush=True)
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class Sess:
    def __init__(self):
        self.jar = {}

    def hdr(self, extra=None):
        h = {"Cookie": "; ".join(f"{k}={v}" for k, v in self.jar.items()),
             "User-Agent": "Mozilla/5.0", "Accept": "application/json, text/plain, */*"}
        if extra:
            h.update(extra)
        return h

    def req(self, method, url, body=None, extra=None, timeout=30):
        data = None
        h = self.hdr(extra)
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode()
            h["Content-Type"] = "application/json"
        r = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with OPENER.open(r, timeout=timeout) as resp:
                return resp.status, dict(resp.headers), resp.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()
        except Exception as e:
            return -1, {}, str(e).encode()


S = Sess()


def login():
    st, hd, bd = S.req("POST", BASE + "/ops/decision/login",
                       body={"username": USER, "password": PWD})
    txt = bd.decode("utf-8", errors="replace")
    if "accessToken" not in txt:
        say(f"登录失败 HTTP {st}: {txt[:200]}")
        return None
    j = json.loads(txt)
    sc = hd.get("Set-Cookie", "") or ""
    for part in sc.split(","):
        if "=" in part:
            kv = part.split(";")[0].strip()
            if "=" in kv:
                k, v = kv.split("=", 1)
                S.jar[k.strip()] = v.strip()
    tok = j["data"]["accessToken"]
    say(f"登录成功，cookie: {list(S.jar.keys())}")
    return tok


def show(tag, st, hd, bd, limit=400):
    ct = (hd.get("Content-Type") or "").split(";")[0]
    txt = bd.decode("utf-8", errors="replace")
    txt = " ".join(txt.split())
    say(f"[{tag}] HTTP {st} ct={ct} len={len(bd)}")
    say(f"    {txt[:limit]}")


def get(tag, path, tok=None, limit=400):
    h = {"Authorization": "Bearer " + tok} if tok else None
    st, hd, bd = S.req("GET", BASE + path, extra=h)
    show(tag, st, hd, bd, limit)
    return st, hd, bd


def main():
    tok = login()
    if not tok:
        return

    say("\n" + "=" * 70)
    say("① Prometheus 标准告警 API（rules / alerts / alertmanagers）")
    say("=" * 70)
    for p in ["/ops/prometheus/api/v1/rules",
              "/ops/prometheus/api/v1/alerts",
              "/ops/prometheus/api/v1/alertmanagers",
              "/ops/prometheus/api/v1/status/config",
              "/ops/prometheus/api/v1/status/flags",
              "/ops/prometheus/api/v1/status/runtimeinfo",
              "/ops/prometheus/api/v1/targets?state=active"]:
        try:
            get("PROM" + p.split("/api/v1")[-1][:28], p)
        except Exception as e:
            say(f"    !! {p} -> {e}")

    say("\n" + "=" * 70)
    say("② Alertmanager 是否共存")
    say("=" * 70)
    for p in ["/ops/alertmanager/api/v2/status",
              "/ops/alertmanager/api/v2/alerts",
              "/alertmanager/api/v2/status",
              "/ops/prometheus/alertmanager/api/v2/status"]:
        try:
            get("AM" + p[:40], p)
        except Exception as e:
            say(f"    !! {p} -> {e}")

    say("\n" + "=" * 70)
    say("③ 运维平台原生告警接口（猜测路径，逐个试）")
    say("=" * 70)
    cands = [
        "/ops/decision/ops/alert/list",
        "/ops/decision/ops/alert/config",
        "/ops/decision/ops/alarm/list",
        "/ops/decision/ops/alarm/config",
        "/ops/decision/ops/config/alarm",
        "/ops/decision/ops/config/alert",
        "/ops/decision/ops/warn/list",
        "/ops/decision/ops/monitor/alert",
        "/ops/decision/ops/alert/rule/list",
        "/ops/decision/ops/alert/rules",
        "/ops/decision/ops/notice/list",
        "/ops/decision/ops/config/notice",
        "/ops/decision/ops/message/list",
        "/ops/decision/ops/health/alert/list",
    ]
    for p in cands:
        try:
            get(p.split("/")[-1] + "@" + p.split("/")[-2], p, tok, limit=260)
        except Exception as e:
            say(f"    !! {p} -> {e}")
        time.sleep(0.1)

    say("\n" + "=" * 70)
    say("④ 前端资源里搜「告警」相关的 API 路径（最可靠的一招）")
    say("=" * 70)
    # 先拿 decision 首页 HTML，找出 JS bundle
    st, hd, bd = S.req("GET", BASE + "/ops/decision", extra={"Authorization": "Bearer " + tok})
    html = bd.decode("utf-8", errors="replace")
    say(f"首页 HTTP {st} len={len(html)}")
    import re
    js = re.findall(r'(?:src|href)="([^"]+\.(?:js|css))"', html)
    say(f"发现静态资源 {len(js)} 个:")
    for u in js[:40]:
        say("    " + u)
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    say("\n已写入 " + OUT)


if __name__ == "__main__":
    main()
