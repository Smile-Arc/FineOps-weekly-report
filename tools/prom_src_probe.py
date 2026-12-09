# -*- coding: utf-8 -*-
"""深挖：FineOps 的指标数据到底从哪来的？

关键线索（上一轮探测）：
  - FineOps Prometheus 的 targets 只有 1 个：pushgateway（且 job 名 origin_pushgateway）
  - 但 up 序列只有 1 条，而 series 有 20545 条、981 个 metric 名
  → 说明**绝大部分数据是别人 push 进来的，不是 FineOps scrape 的**

这带来一个重要推论：既然数据是 push 到 pushgateway 的，
那"另一台服务器上的 Prometheus"能不能也拿到这些数据，取决于 push 的源头是谁。

本轮要查清：
  1) 20545 条 series 的 job/label 分布 —— 数据到底怎么进来的
  2) pushgateway 里有什么（推送的 job 清单）
  3) 那些 exporter（node_exporter / app_exporter）是不是根本不暴露端口
  4) 有没有别的采集通道（agent 主动上报？）
"""
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://10.0.0.10"
USER, PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\prom_src_probe.txt"
L = []


def say(s=""):
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
JAR = {}


def req(method, url, body=None, timeout=90, extra=None):
    data = None
    h = {"Cookie": "; ".join(f"{k}={v}" for k, v in JAR.items()),
         "User-Agent": "Mozilla/5.0", "Accept": "*/*"}
    if extra:
        h.update(extra)
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode()
        h.setdefault("Content-Type", "application/json")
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
        return -1, f"{type(e).__name__}: {e}".encode()


def q(expr, timeout=150):
    st, bd = req("GET", BASE + "/ops/prometheus/api/v1/query?" +
                 urllib.parse.urlencode({"query": expr}), timeout=timeout)
    try:
        j = json.loads(bd.decode("utf-8", errors="replace"))
    except Exception:
        return None, f"非JSON HTTP{st}: {bd[:120]!r}"
    if j.get("status") != "success":
        return None, j.get("error")
    return j["data"]["result"], None


def main():
    st, bd = req("POST", BASE + "/ops/decision/login",
                 body={"username": USER, "password": PWD})
    if "accessToken" not in bd.decode("utf-8", errors="replace"):
        say("登录失败")
        io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
        return
    say("登录成功")

    say("\n" + "=" * 78)
    say("① job 分布：数据从哪些来源进来")
    say("=" * 78)
    r, err = q('count by(job) ({__name__=~".+"})')
    if err:
        say(f"  ❌ {err}")
    else:
        rows = sorted(((x["metric"].get("job") or "(无job)"), int(float(x["value"][1]))) for x in r)
        say(f"  共 {len(rows)} 个 job：")
        for job, n in rows:
            say(f"      {job:<58} {n:>7} series")
        say(f"  ── 合计 {sum(n for _, n in rows)} series")

    say("\n" + "=" * 78)
    say("② pushgateway 里被推送的 job（真正的数据入口）")
    say("=" * 78)
    for expr in ['count by(push_job) ({__name__=~".+"})',
                 'count by(exported_job) ({__name__=~".+"})',
                 'count by(source) ({__name__=~".+"})']:
        r, err = q(expr)
        if err or not r:
            say(f"  [{expr[:44]}] {'ERR:'+str(err) if err else '无数据'}")
            continue
        say(f"  [{expr[:44]}] {len(r)} 组")
        for x in r[:25]:
            m = x["metric"]
            k = next((v for v in m.values()), "")
            say(f"      {str(k):<52} {int(float(x['value'][1])):>7}")

    say("\n" + "=" * 78)
    say("③ 关键 label 盘点：instance / job / env / target_belong_app")
    say("=" * 78)
    for lbl in ["instance", "target_belong_app", "env", "service_type"]:
        r, err = q(f'count by({lbl}) ({{__name__=~".+"}})')
        if err or not r:
            say(f"  [{lbl}] {'ERR:'+str(err) if err else '无数据'}")
            continue
        vals = sorted((x["metric"].get(lbl) or "(空)", int(float(x["value"][1]))) for x in r)
        say(f"  [{lbl}] 共 {len(vals)} 个值：")
        for v, n in vals[:30]:
            say(f"      {str(v):<48} {n:>7}")

    say("\n" + "=" * 78)
    say("④ node_exporter 指标的 instance 分布（看能否直连）")
    say("=" * 78)
    r, err = q('count by(instance, job) ({__name__=~"node_.*"})')
    if err:
        say(f"  ❌ {err}")
    else:
        rows = sorted((x["metric"].get("instance"), x["metric"].get("job"),
                       int(float(x["value"][1]))) for x in r)
        say(f"  node_ 系列 {len(rows)} 个 (instance,job)：")
        for inst, job, n in rows[:40]:
            say(f"      {str(inst):<26} {str(job):<50} {n:>6}")

    say("\n" + "=" * 78)
    say("⑤ 是否有 scrape 配置以外的采集通道（agent 上报）")
    say("=" * 78)
    st, bd = req("GET", BASE + "/ops/prometheus/api/v1/status/config")
    try:
        cfg = json.loads(bd.decode()).get("data", {}).get("yaml") or ""
        sc = cfg.split("scrape_configs:")[-1]
        say("  -- prometheus.yml 的 scrape_configs --")
        say(sc[:3000] if sc.strip() else "(空)")
    except Exception as e:
        say(f"  解析失败: {e}")

    say("\n" + "=" * 78)
    say("⑥ pushgateway 端口可达性（自建 Prometheus 可改为直接抓它）")
    say("=" * 78)
    import socket
    for host, port in [("10.0.0.10", 9091), ("10.0.0.10", 9090)]:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(3)
        try:
            s.connect((host, port))
            say(f"  {host}:{port} ✅ 可连")
        except Exception as e:
            say(f"  {host}:{port} ❌ {type(e).__name__}")
        finally:
            s.close()

    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))


if __name__ == "__main__":
    main()
