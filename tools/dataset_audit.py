# -*- coding: utf-8 -*-
"""审计：模板引用的服务器数据集是否存在（找出已删除的悬空引用）"""
import io, os, sys, json, shutil
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
import fvs_lib as L

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(ROOT, "tools", "_dataset_audit.txt")
WORK = os.path.join(ROOT, "parsed", "_audit")
L2 = []
def log(s=""):
    print(s); L2.append(str(s)); io.open(OUT, "w", encoding="utf-8").write("\n".join(L2))

# 现存服务器数据集（基线：本快照来自 FR 集群 dap.dfpv.com.cn/finereport）
BASE_CLUSTER = "FR"
ds = json.load(io.open(os.path.join(ROOT, "output", "FR服务器数据集.json"), encoding="utf-8"))
exist = {d["name"] for d in ds["datasets"] if d["name"]}
log("=" * 100)
log("服务器数据集引用审计")
log("=" * 100)
log("数据集基线: %s 集群（dap.dfpv.com.cn/finereport），现存 %d 个" % (BASE_CLUSTER, len(exist)))

# 模板 → 所属集群（据此判断能否与基线比较）
def cluster_of(p):
    rel = os.path.relpath(p, ROOT).replace("\\", "/")
    if rel.startswith("output/templates_FR") or "templates_fr" in rel.lower():
        return "FR"
    return "BI"

targets = []
for base in (os.path.join(ROOT, "output", "templates"),
             os.path.join(ROOT, "output", "templates_FR_probe")):
    if not os.path.isdir(base):
        continue
    for r, _, fs in os.walk(base):
        for f in fs:
            if os.path.splitext(f)[1].lower() in (".fvs", ".cpt", ".frm"):
                targets.append(os.path.join(r, f))
targets = sorted(set(targets))
log("待审模板: %d 个" % len(targets))

if os.path.isdir(WORK):
    shutil.rmtree(WORK)
os.makedirs(WORK, exist_ok=True)

rows, all_missing = [], {}
for i, p in enumerate(targets, 1):
    ex = os.path.join(WORK, "%03d" % i)
    info = L.parse_fvs(p, ex)
    refs = [d["server_ref"] for d in info["datasets"] if d.get("server_ref")]
    # 去重保序
    seen, uniq = set(), []
    for r in refs:
        if r and r not in seen:
            seen.add(r); uniq.append(r)
    # 只有同环境才能判定"已删除"；跨环境（FR 模板 vs BI 数据集）不算悬空
    same_env = (cluster_of(p) == BASE_CLUSTER)
    missing = [r for r in uniq if r not in exist] if same_env else []
    cross = [r for r in uniq if r not in exist] if not same_env else []
    inline = len([d for d in info["datasets"] if d["sql"].strip()])
    rows.append({"file": os.path.relpath(p, ROOT), "format": info["format"],
                 "cluster": cluster_of(p), "same_env": same_env,
                 "datasets": len(info["datasets"]), "inline": inline,
                 "server_refs": uniq, "missing": missing, "cross_env": cross,
                 "tables": info["tables"], "jumps": len({j["path"] for j in info["jumps"]})})
    for m in missing:
        all_missing.setdefault(m, []).append(os.path.basename(p))
    if not uniq:
        flag = "-"
    elif not same_env:
        flag = "↷ %d 引用（跨环境，未校验）" % len(uniq)
    elif missing:
        flag = "⚠ %d 悬空" % len(missing)
    else:
        flag = "✓ 全部存在"
    log("  [%02d] %-52s 数据集=%-3d 内联=%-3d 服务器引用=%-2d %s" % (
        i, os.path.basename(p)[:52], len(info["datasets"]), inline, len(uniq), flag))

log("\n" + "=" * 100)
log("一、有服务器数据集引用的模板")
log("=" * 100)
any_ref = [r for r in rows if r["server_refs"]]
for r in any_ref:
    log("\n  %s  (%s, %s 环境)" % (r["file"], r["format"], r["cluster"]))
    if not r["same_env"]:
        log("     ↷ 跨环境：基线为 %s，本模板属 %s，不能据此判定删除" % (BASE_CLUSTER, r["cluster"]))
        continue
    for ref in r["server_refs"]:
        ok = ref in exist
        log("     %s %-24s %s" % ("✓" if ok else "✗", ref, "存在" if ok else "**已删除 / 不存在**"))

log("\n" + "=" * 100)
log("二、悬空引用汇总（模板引用了但服务器上已不存在）")
log("=" * 100)
if all_missing:
    log("%-30s %s" % ("数据集名", "引用它的模板"))
    log("-" * 100)
    for name, tpls in sorted(all_missing.items()):
        log("%-30s %s" % (name, ", ".join(sorted(set(tpls)))))
    log("-" * 100)
    log("共 %d 个已删除/缺失的服务器数据集，涉及 %d 个模板" % (
        len(all_missing), len({t for ts in all_missing.values() for t in ts})))
else:
    log("无悬空引用 ✅")

log("\n" + "=" * 100)
log("三、统计")
log("=" * 100)
log("  模板总数            : %d" % len(rows))
log("  含服务器数据集引用的 : %d" % len(any_ref))
log("  引用的服务器数据集种类: %d" % len({r for x in rows for r in x["server_refs"]}))
log("  其中已删除          : %d" % len(all_missing))
log("  受影响模板          : %d" % len({t for ts in all_missing.values() for t in ts}))
_cross = [x for x in rows if not x["same_env"] and x["server_refs"]]
log("  跨环境未校验的模板  : %d %s" % (len(_cross), [os.path.basename(x["file"]) for x in _cross]))
log("  ── 说明：只有与基线同环境的模板才能判定数据集是否被删；")
log("      跨环境引用仅标注「未校验」，不构成删除结论。")

io.open(os.path.join(ROOT, "output", "服务器数据集引用审计.json"), "w", encoding="utf-8").write(
    json.dumps({"existing_count": len(exist), "templates": rows,
                "missing": {k: sorted(set(v)) for k, v in all_missing.items()}},
               ensure_ascii=False, indent=2))
shutil.rmtree(WORK, ignore_errors=True)
log("\n产物: output/服务器数据集引用审计.json")
