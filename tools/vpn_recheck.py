# -*- coding: utf-8 -*-
"""重验（已连公司 VPN）：确认 exporter 端口与直连通路是否真的可达。

上一轮结论建立在「TCP 全部 TimeoutError」之上，但当时未连 VPN → 该结论作废，需重验：
  1) FineOps 服务器本身的端口（9090 Prometheus / 9091 pushgateway / 80 nginx）
  2) 7 台业务服务器上的 exporter 端口（node_exporter 9100 / app_exporter 8080 等）
  3) 网络分段情况：10.0.0.10（FineOps）与 10.136.13.x（业务）是否都能到
  4) 若端口通，则「自建 Prometheus 直接 scrape FineOps/Pushgateway」这条路重新成立
"""
import io
import json
import socket
import urllib.error
import urllib.parse
import urllib.request

BASE = "http://10.0.0.10"
USER, PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\vpn_recheck.txt"
L = []


def say(s=""):
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
JAR = {}


def req(method, url, body=None, timeout=20, extra=None):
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


def tcp(host, port, timeout=4):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect((host, port))
        return True, ""
    except Exception as e:
        return False, type(e).__name__
    finally:
        s.close()


def http_probe(url, timeout=12):
    """直接 GET 看是否返回 Prometheus 文本格式"""
    try:
        r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with OPENER.open(r, timeout=timeout) as resp:
            b = resp.read(600).decode("utf-8", errors="replace")
            return resp.status, b
    except urllib.error.HTTPError as e:
        return e.code, e.read(300).decode("utf-8", errors="replace")
    except Exception as e:
        return -1, f"{type(e).__name__}: {e}"


def main():
    say("=== 0. 前置：登录 FineOps（确认 VPN 已通）===")
    st, bd = req("POST", BASE + "/ops/decision/login",
                 body={"username": USER, "password": PWD})
    txt = bd.decode("utf-8", errors="replace")
    say(f"  登录 HTTP {st} :: accessToken={'有' if 'accessToken' in txt else '无'} {txt[:120] if 'accessToken' not in txt else ''}")

    say("\n=== 1. FineOps 服务器 (10.0.0.10) 端口连通性 ===")
    for port, what in [(80, "nginx/决策平台"), (443, "https"), (9090, "Prometheus"),
                       (9093, "Alertmanager"), (9091, "pushgateway"),
                       (3000, "Grafana"), (11800, "SkyWalking OAP(gRPC)"),
                       (12800, "SkyWalking OAP(http)")]:
        ok, err = tcp("10.0.0.10", port)
        say(f"  10.0.0.10:{port:<6} {what:<22} {'✅ 通' if ok else '❌ ' + err}")

    say("\n=== 2. FineOps 侧各服务的 HTTP 直连（不经 nginx 前缀）===")
    for url, what in [("http://10.0.0.10:9090/-/healthy", "Prometheus 健康检查"),
                      ("http://10.0.0.10:9090/api/v1/status/flags", "Prometheus API"),
                      ("http://10.0.0.10:9091/metrics", "pushgateway metrics"),
                      ("http://10.0.0.10:9093/-/healthy", "Alertmanager 健康检查"),
                      ("http://10.0.0.10:9093/api/v2/status", "Alertmanager API"),
                      ("http://10.0.0.10:3000/api/health", "Grafana health"),
                      ("http://10.0.0.10:12800/graphql", "SkyWalking GraphQL")]:
        st2, body = http_probe(url)
        head = " ".join(body.split())[:110]
        say(f"  [{what}] HTTP {st2}")
        say(f"      {head}")

    say("\n=== 3. 业务服务器 exporter 端口连通性（自建 Prometheus 若直连需可达）===")
    targets = [
        ("10.136.13.183", [9100, 8080, 13777, 13787, 9000, 9200, 6379], "BI"),
        ("10.136.13.138", [9100, 8080, 13777, 13787, 9000, 9200, 6379], "BI"),
        ("10.136.13.10", [9100, 8080, 13777, 13787, 9000, 9200], "BI"),
        ("10.136.13.160", [9100, 8080, 9000, 9200, 6379, 10200, 1080, 12800], "BI"),
        ("10.136.13.21", [9100, 8080, 9000, 9200], "FR"),
        ("10.136.13.184", [9100, 8080, 9000, 9200], "FR"),
        ("10.136.13.80", [9100, 8080, 9000, 9200, 6379], "FR"),
    ]
    for ip, ports, env in targets:
        say(f"\n  --- {ip} ({env}) ---")
        # 先测主机是否可达
        host_ok, herr = tcp(ip, 9100)
        for p in ports:
            ok, err = tcp(ip, p)
            say(f"      {ip}:{p:<6} {'✅ 通' if ok else '❌ ' + err}")

    say("\n=== 4. 若端口通，实测能否直接抓到 exporter 指标文本 ===")
    for url, what in [("http://10.136.13.183:9100/metrics", "node_exporter(.183)"),
                      ("http://10.136.13.138:9100/metrics", "node_exporter(.138)"),
                      ("http://10.136.13.21:9100/metrics", "node_exporter(.21 FR)"),
                      ("http://10.136.13.183:8080/metrics", "app_exporter(.183:8080)"),
                      ("http://10.136.13.183:13777/metrics", "engine_worker(.183:13777)")]:
        st3, body = http_probe(url)
        n = len(body)
        first = " ".join(body.split())[:120]
        say(f"  [{what}] HTTP {st3} len~{n}")
        say(f"      {first}")

    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("OK")


if __name__ == "__main__":
    main()
