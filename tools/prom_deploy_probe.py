# -*- coding: utf-8 -*-
"""评估：自建 Prometheus 从 FineOps 取数（覆盖全部 15 项指标告警）可行性。

要回答：
  Q1 数据怎么进自建 Prometheus？三条路 a)remote_write b)scrape 直连 exporter c)自建轮询转推
  Q2 数据规模（series 数）
  Q3 调度压力/并发用户这类非 Prometheus 数据源怎么进来
  Q4 exporter 端口连通性
"""
import io
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://10.0.0.10"
USER, PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\prom_deploy_probe.txt"
L = []


def say(s=""):
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
JAR = {}


def req(method, url, body=None, timeout=60, extra=None, raw_body=None):
    data = raw_body
    h = {"Cookie": "; ".join(f"{k}={v}" for k, v in JAR.items()),
         "User-Agent": "Mozilla/5.0", "Accept": "*/*"}
    if extra:
        h.update(extra)
    if body is not None and raw_body is None:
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


def q(expr, timeout=120):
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
    global act
    st, bd = req("POST", BASE + "/ops/decision/login",
                 body={"username": USER, "password": PWD})
    if "accessToken" not in bd.decode("utf-8", errors="replace"):
        say("登录失败")
        io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
        return
    say("登录成功")

    say("\n" + "=" * 78)
    say("Q1 三条数据通路验证")
    say("=" * 78)

    say("\n[a] FineOps Prometheus 的 remote-write 接收端")
    st, bd = req("GET", BASE + "/ops/prometheus/api/v1/status/flags")
    try:
        flags = json.loads(bd.decode()).get("data") or {}
    except Exception:
        flags = {}
    for k in ["web.enable-remote-write-receiver", "web.enable-otlp-receiver",
              "web.enable-admin-api", "web.enable-lifecycle"]:
        say(f"    {k} = {flags.get(k)}")
    say(f"    → remote-write 接收端 {'开启' if str(flags.get('web.enable-remote-write-receiver')).lower()=='true' else '关闭'}"
        f"：{'FineOps 不会主动推给你' if str(flags.get('web.enable-remote-write-receiver')).lower()!='true' else '可接收'}")
    st, bd = req("POST", BASE + "/ops/prometheus/api/v1/write", raw_body=b"",
                 extra={"Content-Type": "application/x-protobuf"})
    say(f"    实测 POST /api/v1/write → HTTP {st} :: "
        f"{' '.join(bd.decode('utf-8','replace').split())[:150]}")

    say("\n[b] FineOps 自己 scrape 的 target（自建 Prometheus 若直连需能访问这些地址）")
    st, bd = req("GET", BASE + "/ops/prometheus/api/v1/targets")
    act = []
    try:
        tj = json.loads(bd.decode())
        act = (tj.get("data") or {}).get("activeTargets") or []
        jobs = {}
        for t in act:
            lbl = t.get("labels") or {}
            jobs.setdefault(lbl.get("job"), []).append(t.get("scrapeUrl") or lbl.get("instance"))
        say(f"    活跃 target {len(act)} 个，按 job 归组：")
        for job, urls in sorted(jobs.items()):
            say(f"      {str(job):<50} × {len(urls)}")
            for u in urls[:2]:
                say(f"          {u}")
        dropped = (tj.get("data") or {}).get("droppedTargets") or []
        say(f"    droppedTargets: {len(dropped)}")
    except Exception as e:
        say(f"    解析失败: {e}")

    say("\n[c] exporter 地址与端口（判断自建 Prometheus 能否直连）")
    r, err = q('up')
    addr = []
    if err:
        say(f"    up 查询失败: {err}")
    else:
        addr = sorted({(x["metric"].get("instance"), x["metric"].get("job")) for x in r})
        say(f"    up 序列 {len(r)} 条 → {len(addr)} 个唯一 (instance, job)")

    say("\n" + "=" * 78)
    say("Q2 数据规模：自建 Prometheus 需要承载多少 series")
    say("=" * 78)
    for name, expr in [("全部 series", 'count({__name__=~".+"})'),
                       ("metric 名数量", 'count(count by(__name__)({__name__=~".+"}))'),
                       ("node_exporter series", 'count({job=~".*node_exporter.*"})'),
                       ("应用类 exporter series", 'count({job=~".*app_.*"})')]:
        r2, err2 = q(expr)
        if err2 or not r2:
            say(f"  {name:<24} {'ERR:'+str(err2) if err2 else '无数据'}")
        else:
            say(f"  {name:<24} {r2[0]['value'][1]}")

    say("\n" + "=" * 78)
    say("Q3 非 Prometheus 数据源（必须自己转格式）")
    say("=" * 78)
    for name, expr in [("schedule_pressure 调度压力", 'schedule_pressure'),
                       ("service_user_count 并发用户", 'service_user_count'),
                       ("任意含 schedule 的指标名", 'count({__name__=~".*schedul.*"})'),
                       ("任意含 user_count 的指标名", 'count({__name__=~".*user_count.*"})')]:
        r2, err2 = q(expr)
        n = len(r2) if r2 is not None else f"ERR {err2}"
        say(f"  {name:<30} → {n}")

    say("\n" + "=" * 78)
    say("Q4 从本机测试 exporter 端口连通性")
    say("=" * 78)
    hosts = set()
    for inst, job in addr:
        m = re.match(r"([\d.]+):(\d+)", str(inst))
        if m:
            hosts.add((m.group(1), int(m.group(2))))
    say(f"  共 {len(hosts)} 个端点，TCP 连通性：")
    ok = 0
    for ip, port in sorted(hosts)[:40]:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(2)
        try:
            s.connect((ip, port))
            say(f"      {ip}:{port:<6} ✅")
            ok += 1
        except Exception as e:
            say(f"      {ip}:{port:<6} ❌ {type(e).__name__}")
        finally:
            s.close()
    say(f"  可达 {ok}/{min(len(hosts),40)}")

    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))


if __name__ == "__main__":
    main()
