# -*- coding: utf-8 -*-
import io, json, datetime, requests, collections, traceback

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\fs_report.txt"
buf = []
def w(*a):
    buf.append(" ".join(str(x) for x in a))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf))

try:
    BASE = "http://10.0.0.10"
    S = requests.Session(); S.trust_env = False
    S.post(BASE + "/ops/decision/login",
           json={"username": "admin", "password": "CHANGE_ME_FINOPS_PASSWORD"}, timeout=20)
    PROM = BASE + "/ops/prometheus/api/v1"

    def q(expr):
        r = S.get(PROM + "/query", params={"query": expr}, timeout=90).json()
        if r.get("status") != "success":
            return "ERR " + str(r.get("error"))[:100]
        return r["data"]["result"]

    APPS = {"BI": "FineBI XC正式环境", "FR": "FineReport XC正式环境"}
    IPS = {"10.136.13.183": "BI", "10.136.13.138": "BI", "10.136.13.10": "BI", "10.136.13.160": "BI",
           "10.136.13.21": "FR", "10.136.13.184": "FR", "10.136.13.80": "FR"}

    w("=" * 100)
    w("A) 各节点 所有非 tmpfs/rootfs 挂载点（node_exporter 视角）")
    w("=" * 100)
    for ip, env in IPS.items():
        app = APPS[env]
        expr = ('(1 - node_filesystem_avail_bytes{instance=~"%s",fstype!~"tmpfs|rootfs",target_belong_app="%s"}'
                ' / node_filesystem_size_bytes{instance=~"%s",fstype!~"tmpfs|rootfs",target_belong_app="%s"}) * 100'
                % (ip, app, ip, app))
        res = q(expr)
        w(f"\n--- {ip} ({env}) ---")
        if isinstance(res, str):
            w("   " + res); continue
        rows = []
        for s in res:
            m = s["metric"]
            rows.append((m.get("mountpoint"), m.get("device"), m.get("fstype"), float(s["value"][1])))
        rows.sort(key=lambda x: -x[3])
        devs = collections.defaultdict(list)
        for mp, dv, ft, v in rows:
            w(f"   {v:>8.3f}%   {str(mp):<44} dev={str(dv):<30} fstype={ft}")
            devs[dv].append(v)
        if len(devs) == 1:
            w(f"   => 只有 1 个物理设备，极差 {max(rows[0][3] for _ in [0]) - min(r[3] for r in rows):.3f} 个百分点")
        else:
            w(f"   => {len(devs)} 个设备: " + ", ".join(f"{k}={v:.2f}%" for k, v in
                                                       ((d, max(vs)) for d, vs in devs.items())))

    w("")
    w("=" * 100)
    w("B) 口径对比：fstype=\"xfs\" vs fstype!~\"tmpfs|rootfs\" —— 每节点最大值")
    w("=" * 100)
    for ip, env in IPS.items():
        app = APPS[env]
        a = q(f'max(100*(1-node_filesystem_avail_bytes{{instance="{ip}",fstype="xfs"}}'
              f'/node_filesystem_size_bytes{{instance="{ip}",fstype="xfs"}}))')
        b = q(f'max(100*(1-node_filesystem_avail_bytes{{instance="{ip}",fstype!~"tmpfs|rootfs"}}'
              f'/node_filesystem_size_bytes{{instance="{ip}",fstype!~"tmpfs|rootfs"}}))')
        fa = f"{float(a[0]['value'][1]):.3f}" if a and not isinstance(a, str) else str(a)
        fb = f"{float(b[0]['value'][1]):.3f}" if b and not isinstance(b, str) else str(b)
        w(f"   {ip:<16} xfs={fa:<10} 非tmpfs={fb}")

    w("")
    w("=" * 100)
    w("C) 应用侧『工程磁盘使用率』（disk_use_project/disk_space_project）对比")
    w("=" * 100)
    for env, app in APPS.items():
        res = q(f'100*(disk_use_project{{target_belong_app="{app}"}}/disk_space_project{{target_belong_app="{app}"}})')
        w(f"--- {env} ---")
        if isinstance(res, str):
            w("   " + res); continue
        for s in sorted(res, key=lambda x: x["metric"].get("instance", "")):
            w(f"   {s['metric'].get('instance'):<22}{float(s['value'][1]):.3f}%")
        # 组件节点没有该指标
        w("   (组件节点 .160 / .80 无此指标)")

except Exception:
    w("FATAL:\n" + traceback.format_exc())
