# -*- coding: utf-8 -*-
"""下载并解析 demo/发布模版清单.cpt，找数据来源"""
import io, os, sys, json
sys.path.insert(0, r"C:\Users\Smile_Arc\.workbuddy\skills\fineops-template-lineage\scripts")
import fvs_lib as L

RES = "demo/发布模版清单.cpt"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\output"

s = L.FineOpsSession(cluster="fr", logfn=lambda x: None)
s.login()
print("FineOps 登录 OK")
ok, fp, size, msg = L.download_template(s, RES, os.path.join(OUT, "_cpt"))
print("下载:", ok, size, "字节", msg)
if not ok:
    raise SystemExit(1)

ex = os.path.join(OUT, "_cpt_ex")
info = L.parse_fvs(fp, ex)
print("格式:", info["format"], " 数据集:", len(info["datasets"]))
for d in info["datasets"]:
    print("\n  数据集: %s  class=%s  连接=%s" % (d["name"], d["class"], d["connection"]))
    if d.get("sql"):
        print("    SQL(%d 字节):" % len(d["sql"]))
        for line in d["sql"].splitlines()[:40]:
            print("      " + line[:160])
    elif d.get("server_ref"):
        print("    服务器数据集引用: %s" % d["server_ref"])
    else:
        print("    （无 SQL / 无引用）")
print("\n引用表:", info["tables"])
