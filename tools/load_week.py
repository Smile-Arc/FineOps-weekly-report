# -*- coding: utf-8 -*-
"""
FineBI / FineReport 近一周负载数据采集（只读）
- 认证：cookie（/ops/prometheus/** 只吃 cookie，带 Bearer 会被 nginx 拦 401）
- 全部走 GET /ops/prometheus/api/v1/query_range
- 输出：tools/load_week.json + tools/load_week.txt
"""
import io, json, time, datetime as dt
import urllib.request, urllib.parse, http.cookiejar

BASE = "http://10.0.0.10"
USER = "admin"
PWD = "CHANGE_ME_FINOPS_PASSWORD"

OUT_J = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\load_week.json"
OUT_T = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\load_week.txt"

cj = http.cookiejar.CookieJar()
OP = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

LOG = []
def log(s=""):
    print(s)
    LOG.append(str(s))

def login():
    body = json.dumps({"username": USER, "password": PWD}).encode("utf-8")
    req = urllib.request.Request(BASE + "/ops/decision/login", data=body,
                                 headers={"Content-Type": "application/json"})
    r = OP.open(req, timeout=30)
    d = json.loads(r.read().decode("utf-8"))
    ok = d.get("status") == "success" or d.get("errorCode") in ("", None) or "accessToken" in json.dumps(d)[:200]
    log("[login] http=%s keys=%s" % (r.status, list(d.keys())[:8]))
    return d

def prom_get(path, params):
    url = BASE + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    r = OP.open(req, timeout=60)
    raw = r.read().decode("utf-8", "replace")
    return r.status, raw

def query_range(expr, start, end, step):
    st, raw = prom_get("/ops/prometheus/api/v1/query_range", {
        "query": expr, "start": str(start), "end": str(end), "step": str(step)})
    try:
        return json.loads(raw)
    except Exception:
        return {"status": "error", "raw": raw[:300], "http": st}

# ------------------------------------------------------------------ 时间窗口
NOW = int(time.time())
# 对齐到整点，往前 7 天
END = NOW - (NOW % 3600)
START = END - 7 * 86400
STEP = 300  # 5 分钟

ENV_BI = "FineBI XC正式环境"
ENV_FR = "FineReport XC正式环境"

# ------------------------------------------------------------------ 指标定义
# 每项: (key, 显示名, promql模板(用 {APP} 占位), 单位, 聚合方式)
METRICS = [
    # ---- 应用层：任务/负载 ----
    ("running",     "正在执行的任务数",  'max(running_task_count{{target_belong_app="{APP}"}})',
     "个", "max"),
    ("queuing",     "等待执行的任务数",  'max(queuing_task_count{{target_belong_app="{APP}"}})',
     "个", "max"),
    ("done_rate",   "已完成任务数(次/min)", 'sum(increase(done_task_count{{target_belong_app="{APP}"}}[1m]))',
     "次/min", "max"),
    ("load_score",  "负载评分(/1.2)",    'max(dec_load_score{{target_belong_app="{APP}"}}/1.2)',
     "%", "max"),
    # ---- 应用层：会话 ----
    ("session_live", "存活会话数",       'sum(dec_session_live_count{{target_belong_app="{APP}"}})',
     "个", "max"),
    ("session_new",  "新建会话数",       'sum(dec_session_new_count{{target_belong_app="{APP}"}})',
     "个", "max"),
    # ---- 应用层：资源 ----
    ("mem_pct",     "内存使用率",        'max(process_memory_use_percent{{target_belong_app="{APP}"}})',
     "%", "max"),
    ("cpu_pct",     "CPU使用率",         'max(100*rate(process_cpu_seconds_total{{target_belong_app="{APP}"}}[5m]))',
     "%", "max"),
    ("fds_pct",     "文件打开数占比",    'max(100*process_open_fds{{target_belong_app="{APP}"}}/clamp_min(process_max_fds{{target_belong_app="{APP}"}},1))',
     "%", "max"),
    ("threads",     "线程总数",          'sum(process_thread_group_detail{{target_belong_app="{APP}"}})',
     "个", "max"),
    # ---- 应用层：GC ----
    ("gc_time",     "GC总耗时(2m窗口)",  'max(sum by(instance)(increase(jvm_gc_collection_seconds_sum{{target_belong_app="{APP}"}}[2m])))',
     "s", "max"),
    ("gc_full_cnt", "FullGC次数(2m)",    'sum(increase(jvm_full_gc_collection_seconds_count{{target_belong_app="{APP}"}}[2m]))',
     "次", "max"),
    ("gc_young_cnt","YoungGC次数(2m)",   'sum(increase(jvm_young_gc_collection_seconds_count{{target_belong_app="{APP}"}}[2m]))',
     "次", "max"),
    # ---- 应用层：连接池 ----
    ("finedb_conn", "配置库连接数",      'sum(total_finedb_connection_used{{target_belong_app="{APP}"}})',
     "个", "max"),
    ("redis_conn",  "Redis连接数",       'sum(redis_connection_used{{target_belong_app="{APP}"}})',
     "个", "max"),
    # ---- 应用层：线程池 ----
    ("tomcat_cur",  "Tomcat当前线程",    'sum(threadPool_tomcat_current{{target_belong_app="{APP}"}})',
     "个", "max"),
    ("tomcat_pct",  "Tomcat线程使用率",  'max(100*threadPool_tomcat_current{{target_belong_app="{APP}"}}/clamp_min(threadPool_tomcat_max_threads{{target_belong_app="{APP}"}},1))',
     "%", "max"),
    # ---- 应用层：磁盘 ----
    ("disk_project","工程磁盘使用率",    'max(100*disk_use_project{{target_belong_app="{APP}"}}/clamp_min(disk_space_project{{target_belong_app="{APP}"}},1))',
     "%", "max"),
    # ---- 集群健康 ----
    ("app_up",      "应用节点存活数",    'count(process_memory_use_percent{{job=~".*app_schedule.*",target_belong_app="{APP}"}})',
     "个", "max"),
    ("conn_bad",    "集群联通性异常项",  'sum(connectivity{{target_belong_app="{APP}",type=~".*unhealthy.*"}})',
     "项", "max"),
    # ---- 服务器层（按 job 前缀） ----
    ("srv_cpu",     "服务器CPU使用率",   'max(100*(1-avg by(instance)(rate(node_cpu_seconds_total{{job=~"{JOB}.*",mode="idle"}}[5m]))))',
     "%", "max"),
    ("srv_mem",     "服务器内存使用率",  'max(100*(1-node_memory_MemAvailable_bytes{{job=~"{JOB}.*"}}/node_memory_MemTotal_bytes{{job=~"{JOB}.*"}}))',
     "%", "max"),
    ("srv_disk",    "服务器磁盘使用率",  'max(100*(1-node_filesystem_avail_bytes{{job=~"{JOB}.*",fstype!~"tmpfs|rootfs"}}/node_filesystem_size_bytes{{job=~"{JOB}.*",fstype!~"tmpfs|rootfs"}}))',
     "%", "max"),
    ("srv_inode",   "服务器Inode使用率", 'max(node_inodeinfo_usePercent{{job=~"{JOB}.*",mountpoint="/"}})',
     "%", "max"),
]

JOB_BI = "fanruan260524180643"
JOB_FR = "fanruan260524174632"

# ------------------------------------------------------------------ 取数
def series_stats(res):
    """把 query_range 结果压成 (ts[], vals[]) —— 取所有 series 的逐点最大值"""
    out = {}
    if res.get("status") != "success":
        return None
    for s in res.get("data", {}).get("result", []):
        for ts, v in s.get("values", []):
            try:
                f = float(v)
            except Exception:
                continue
            if f != f:  # NaN
                continue
            t = int(ts)
            if t not in out or f > out[t]:
                out[t] = f
    if not out:
        return None
    tss = sorted(out.keys())
    return tss, [out[t] for t in tss]

def fetch_metric(expr):
    res = query_range(expr, START, END, STEP)
    st = series_stats(res)
    if st is None:
        return None
    tss, vals = st
    return tss, vals

def main():
    login()
    log("窗口: %s ~ %s  (step=%ds)" % (
        dt.datetime.fromtimestamp(START).strftime("%Y-%m-%d %H:%M"),
        dt.datetime.fromtimestamp(END).strftime("%Y-%m-%d %H:%M"), STEP))

    data = {"window": {"start": START, "end": END, "step": STEP},
            "envs": {}}

    for env, job in ((ENV_BI, JOB_BI), (ENV_FR, JOB_FR)):
        log("\n" + "=" * 78)
        log("环境: %s" % env)
        log("=" * 78)
        ed = {}
        for key, name, tpl, unit, agg in METRICS:
            expr = tpl.format(APP=env, JOB=job)
            st = fetch_metric(expr)
            if st is None:
                log("  [--] %-22s 无数据  | %s" % (name, expr[:70]))
                ed[key] = None
                continue
            tss, vals = st
            vmax = max(vals); vmin = min(vals)
            vavg = sum(vals) / len(vals)
            tmax = tss[vals.index(vmax)]
            ed[key] = {"name": name, "unit": unit, "expr": expr,
                       "ts": tss, "vals": vals,
                       "max": vmax, "min": vmin, "avg": vavg,
                       "min": vmin, "tmax": tmax, "n": len(vals)}
            log("  [OK] %-22s n=%-4d max=%-10.2f avg=%-10.2f min=%-10.2f peak=%s (%s)"
                % (name, len(vals), vmax, vavg, vmin,
                   dt.datetime.fromtimestamp(tmax).strftime("%m-%d %H:%M"), unit))
        data["envs"][env] = ed

    with io.open(OUT_J, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    with io.open(OUT_T, "w", encoding="utf-8") as f:
        f.write("\n".join(LOG))
    log("\n已写出: %s" % OUT_J)

if __name__ == "__main__":
    main()
