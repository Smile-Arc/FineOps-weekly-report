# -*- coding: utf-8 -*-
"""验证 FR 集群能否走同一套接口下载模板 + 判断其模板格式"""
import io, os, sys, json, zipfile
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
import fvs_lib as L

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\_fr_probe.txt"
L2 = []
def log(s=""):
    print(s); L2.append(str(s)); io.open(OUT, "w", encoding="utf-8").write("\n".join(L2))

log("=" * 96)
log("FR 集群模板下载可行性探测")
log("=" * 96)

for cl in ("bi", "fr"):
    log("\n" + "=" * 96)
    log("集群: %s  (containerNamePrefix=%s)" % (cl, L.CLUSTERS[cl]))
    log("=" * 96)
    try:
        s = L.FineOpsSession(cluster=cl, logfn=lambda x: None)
        s.login()
        log("  登录 OK  projectId=%s" % s.project_id)
    except Exception as e:
        log("  ✗ 登录失败: %s" % e); continue

    # 列根目录
    for d in ("webroot/APP/reportlets/", "webroot/APP/reportlets"):
        q = L.urllib.parse.urlencode({"showFile": "true", "directory": d})
        st, hd, bd = s.call("GET", "/ops/decision/file/list?" + q, timeout=120)
        txt = bd.decode("utf-8", "replace")
        log("  GET file/list directory=%r → HTTP %s len=%d" % (d, st, len(bd)))
        if st == 200 and '"data"' in txt:
            j = json.loads(txt)
            items = j.get("data") or []
            dirs = [i for i in items if i.get("directory")]
            files = [i for i in items if not i.get("directory")]
            log("    子目录 %d 个: %s" % (len(dirs), [i["name"] for i in dirs][:12]))
            log("    文件   %d 个: %s" % (len(files), [(i["name"], i["size"]) for i in files][:8]))
            break
        else:
            log("    %s" % txt[:200])
        if st != 200:
            break

log("\n" + "=" * 96)
log("结论区")
log("=" * 96)
