# -*- coding: utf-8 -*-
"""探方案 C 第三轮：把 Prometheus 里已有的告警规则全量导出，看清覆盖面与缺口。

关键结论已确认：cookie 认证可读 /ops/prometheus/api/v1/rules，且存在 Alertmanager。
本轮要回答的问题：
  1) 现有规则文件 /etc/prometheus/rule/*.yml 里有哪些组、哪些规则、覆盖哪些指标
  2) 我们周报的 15 项指标，哪些已经被现有规则覆盖
  3) 规则文件路径是否可写（决定能不能"加规则"还是只能"另起一路"）
  4) Alertmanager 的通知渠道是什么（决定告警能不能发出去）
"""
import io
import json
import re
import urllib.error
import urllib.request

BASE = "http://10.0.0.10"
USER, PWD = "admin", "CHANGE_ME_FINOPS_PASSWORD"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\alarm_probe3.txt"
L = []


def say(s=""):
    print(s, flush=True)
    L.append(str(s))


OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
JAR = {}


def req(method, url, body=None, extra=None, timeout=40, raw=False):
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


def jget(path):
    st, hd, bd = req("GET", BASE + path)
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

    say("\n" + "=" * 72)
    say("① 现有告警规则全量（Prometheus rules API）")
    say("=" * 72)
    st, j = jget("/ops/prometheus/api/v1/rules")
    say(f"HTTP {st}  status={j.get('status')}")
    groups = (j.get("data") or {}).get("groups") or []
    say(f"共 {len(groups)} 个规则组\n")

    covered = set()
    total = 0
    for g in groups:
        rs = g.get("rules") or []
        say(f"── 组「{g.get('name')}」  文件={g.get('file')}  规则数={len(rs)}")
        for r in rs:
            total += 1
            q = r.get("query") or ""
            say(f"   • {r.get('name')}")
            say(f"       query : {q}")
            say(f"       state : {r.get('state')}  duration: {r.get('duration')}s  "
                f"labels: {r.get('labels')}")
            desc = (r.get("annotations") or {}).get("description") or ""
            say(f"       说明  : {' '.join(desc.split())[:160]}")
            for m in re.findall(r'[a-z_][a-z0-9_]*', q):
                covered.add(m)
        say("")

    say("=" * 72)
    say(f"规则总数：{total}")
    say("=" * 72)

    say("\n" + "=" * 72)
    say("② 用到的全部 metric 名（供判断覆盖面）")
    say("=" * 72)
    say(", ".join(sorted(covered)))

    say("\n" + "=" * 72)
    say("③ 对齐周报 15 项指标，看谁已有规则")
    say("=" * 72)
    WANT = [
        ("工程磁盘使用率", "disk_use_project / disk_space_project"),
        ("CodeCache 使用率", "jvm_code_cache_current / jvm_code_cache_size"),
        ("MetaSpace 使用率", "jvm_metaspace_current / jvm_metaspace_size"),
        ("配置库连接数使用率", "total_finedb_connection_used / finedb_connection_max"),
        ("Redis 连接数使用率", "redis_connection_used / redis_connection_max"),
        ("应用打开文件数使用率", "process_open_fds / process_max_fds"),
        ("Redis 内存使用率", "redis_memory_used_bytes / redis_config_maxmemory"),
        ("HTTP/HTTPS 线程数使用率", "threadPool_tomcat_current / threadPool_tomcat_max_threads"),
        ("2 分钟 GC 时长", "jvm_gc_collection_seconds_sum"),
        ("调度压力百分比", "(运维平台接口，非 Prometheus)"),
        ("并发用户峰值占比", "(SkyWalking OAP，非 Prometheus)"),
        ("CPU 使用率", "node_cpu_seconds_total"),
        ("内存使用率", "node_memory_MemAvailable_bytes"),
        ("磁盘使用率", "node_filesystem_avail_bytes"),
        ("Inode 使用率", "node_inodeinfo_usePercent"),
    ]
    for name, expr in WANT:
        keys = [k.strip() for k in re.findall(r'[a-z_][a-z0-9_]*', expr)]
        hit = [k for k in keys if k in covered]
        mark = "✅ 已有规则" if hit else "❌ 无规则"
        say(f"  {mark}  {name:<22} 命中: {hit or '—'}")

    say("\n" + "=" * 72)
    say("④ Alertmanager：容器名与服务发现")
    say("=" * 72)
    st, j = jget("/ops/prometheus/api/v1/alertmanagers")
    say(f"HTTP {st} -> {json.dumps(j, ensure_ascii=False)}")
    st, j = jget("/ops/prometheus/api/v1/status/config")
    cfg = ((j.get("data") or {}).get("yaml") or "")
    say("\n-- prometheus.yml 全文 --")
    say(cfg)

    say("\n" + "=" * 72)
    say("⑤ 试探 Alertmanager 自身接口（多种路径/端口）")
    say("=" * 72)
    for p in ["/ops/prometheus/alertmanager/api/v2/status",
              "/ops/alertmanager/api/v2/status",
              "/ops/prometheus/api/v2/status"]:
        st, hd, bd = req("GET", BASE + p)
        say(f"[{p}] HTTP {st} :: {' '.join(bd.decode('utf-8', errors='replace').split())[:300]}")

    say("\n" + "=" * 72)
    say("⑥ 规则文件可写性（用 decision 的文件接口探，仅读目录列表）")
    say("=" * 72)
    for p in ["/ops/decision/file?path=/etc/prometheus/rule/default.yml",
              "/ops/decision/file?path=/etc/prometheus/rule/",
              "/ops/decision/file?path=/com/fr/ops/web/resources/dist/login.ops.js"]:
        st, hd, bd = req("GET", BASE + p)
        say(f"  {p}\n     HTTP {st} ct={hd.get('Content-Type')} len={len(bd)} :: "
            f"{' '.join(bd.decode('utf-8', errors='replace').split())[:200]}")

    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    say("\n已写入 " + OUT)


if __name__ == "__main__":
    main()
