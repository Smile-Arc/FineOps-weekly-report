# -*- coding: utf-8 -*-
"""
递归遍历模板依赖：下载 → 解析 → 取跳转 → 入队，直到没有新模板出现。
输出：汇总报告 / 依赖图谱 JSON / 模板清单 CSV / 表清单 CSV / Mermaid 图
"""
import io, os, re, json, csv, time, posixpath, sys, shutil
import fvs_lib as L

ROOT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
# 用法: fvs_crawl.py [资源路径] [bi|fr]
_ARGS = [a for a in sys.argv[1:] if a.strip()]
CLUSTER = (_ARGS[1] if len(_ARGS) > 1 else "bi").lower()
SEED = _ARGS[0] if _ARGS else ("奕派科技/融合数据平台/PC/销售总览/销售总览.fvs"
                               if CLUSTER == "bi" else "")
if not SEED:
    print("用法: fvs_crawl.py <资源路径> [bi|fr]")
    sys.exit(2)
SUF = "" if CLUSTER == "bi" else "_" + CLUSTER.upper()
TPL_ROOT = os.path.join(ROOT, "output", "templates" if CLUSTER == "bi" else "templates_" + CLUSTER.upper())
WORK = os.path.join(ROOT, "parsed", "fvs_crawl" + ("_" + CLUSTER.upper() if CLUSTER != "bi" else ""))
OUT_TXT = os.path.join(ROOT, "output", "模板遍历%s_汇总报告.txt" % SUF)
OUT_JSON = os.path.join(ROOT, "output", "模板遍历%s_图谱.json" % SUF)
OUT_TPL = os.path.join(ROOT, "output", "模板遍历%s_模板清单.csv" % SUF)
OUT_TAB = os.path.join(ROOT, "output", "模板遍历%s_表清单.csv" % SUF)
OUT_MMD = os.path.join(ROOT, "output", "模板遍历%s_依赖图.mmd" % SUF)
MAX_TPL = 300          # 安全上限

LOG = []
def log(s=""):
    print(s); LOG.append(str(s)); io.open(OUT_TXT, "w", encoding="utf-8").write("\n".join(LOG))

def norm_key(p):
    # 前导/尾随斜杠、大小写、反斜杠都归一，否则 "/A/B.fvs" 与 "A/B.fvs" 会被当成两个模板
    return p.replace("\\", "/").strip().strip("/").lower()

def resolve_rel(path, base_res):
    """跳转路径归一：去掉前导斜杠；相对路径按当前模板所在目录解析"""
    p = path.replace("\\", "/").strip()
    if p.startswith("/"):
        return p.strip("/")
    base_dir = posixpath.dirname(base_res.strip("/"))
    return posixpath.normpath(posixpath.join(base_dir, p)).strip("/")

def is_template(p):
    return os.path.splitext(p)[1].lower() in (".fvs", ".cpt", ".frm")

# ---------------------------------------------------------------- 主流程
log("=" * 100)
log("模板递归遍历")
log("=" * 100)
log("种子: %s  集群: %s" % (SEED, CLUSTER))
log("时间: %s" % time.strftime("%Y-%m-%d %H:%M:%S"))

os.makedirs(WORK, exist_ok=True)
sess = L.FineOpsSession(cluster=CLUSTER, logfn=log)
sess.login()
log("[会话] 登录 OK（projectId=%s）" % sess.project_id)

# 复用已有扁平文件 → 镜像位置
flat = os.path.join(TPL_ROOT, os.path.basename(SEED))
mirror = L.safe_local_path(TPL_ROOT, SEED)
if os.path.exists(flat) and not os.path.exists(mirror):
    os.makedirs(os.path.dirname(mirror), exist_ok=True)
    shutil.move(flat, mirror)
    log("[复用] 已将已有 %s 移动到镜像目录" % os.path.basename(flat))

queue = [SEED]
queued = {norm_key(SEED)}
nodes = {}          # key -> {...}
edges = {}          # (from_key,to_key) -> {from,to,raw,sources:set,kinds:set}
failures = []       # (res_path, reason)
order = []

t0 = time.time()
while queue:
    if len(nodes) >= MAX_TPL:
        log("⚠ 达到模板数上限 %d，停止" % MAX_TPL); break
    res = queue.pop(0)
    key = norm_key(res)
    if key in nodes:
        continue
    order.append(res)
    idx = len(order)
    log("\n[%02d] %s" % (idx, res))

    # 下载（存在则复用）
    local = L.safe_local_path(TPL_ROOT, res)
    size = os.path.getsize(local) if os.path.exists(local) else 0
    if os.path.exists(local) and size > 100:
        log("     复用本地文件 %.1f KiB" % (size / 1024.0))
    else:
        ok, local2, size, msg = L.download_template(sess, res, TPL_ROOT)
        if not ok:
            log("     ✗ 下载失败: %s" % msg)
            failures.append((res, msg))
            nodes[key] = {"res_path": res, "local": "", "size": 0, "format": "",
                          "entries": 0, "datasets": [], "tables": [], "jumps": [],
                          "error": "下载失败: " + msg}
            continue
        local = local2
        log("     ✓ 下载 %.1f KiB" % (size / 1024.0))

    # 解析
    ext_root = os.path.join(WORK, "%02d_%s" % (idx, re.sub(r"[\\/:*?\"<>|]", "_",
                                                           os.path.basename(res))))
    if os.path.isdir(ext_root):
        shutil.rmtree(ext_root)
    info = L.parse_fvs(local, ext_root)
    if info["error"]:
        log("     ✗ 解析异常: %s" % info["error"])
    log("     格式=%s 条目=%d 数据集=%d 表=%d 跳转=%d" % (
        info["format"], info["entries"], len(info["datasets"]),
        len(info["tables"]), len(info["jumps"])))
    if info["tables"]:
        log("     表: %s" % ", ".join(info["tables"]))

    nodes[key] = {"res_path": res, "local": local, "size": size,
                  "format": info["format"], "entries": info["entries"],
                  "datasets": [{"name": d["name"], "class": d["class"],
                                "connection": d["connection"],
                                "derived_from": d.get("derived_from", ""),
                                "tables": d.get("tables", []),
                                "sql_len": len(d["sql"])} for d in info["datasets"]],
                  "tables": info["tables"], "jumps": info["jumps"],
                  "error": info["error"]}

    # 入队新模板
    new_cnt = 0
    for j in info["jumps"]:
        tgt = j["path"]
        if not is_template(tgt):
            continue
        rp = resolve_rel(tgt, res)
        ek = (norm_key(res), norm_key(rp))
        e = edges.setdefault(ek, {"from": res, "to": rp, "sources": set(), "kinds": set()})
        e["sources"].add(j["source"]); e["kinds"].add(j["kind"])
        k2 = norm_key(rp)
        if k2 not in queued and k2 not in nodes:
            queued.add(k2); queue.append(rp); new_cnt += 1
    if new_cnt:
        log("     → 新增 %d 个待处理模板" % new_cnt)
    log("     队列剩余 %d，已完成 %d" % (len(queue), len(nodes)))

# ---------------------------------------------------------------- 汇总
log("\n" + "=" * 100)
log("一、遍历结果")
log("=" * 100)
log("  遍历到的模板             : %d 个（成功 %d / 失败 %d）" % (
    len(order), len([n for n in nodes.values() if not n["error"]]), len(failures)))
log("  下载/解析失败            : %d" % len(failures))
log("  发现跳转关系             : %d 条（按 源→目标 去重）" % len(edges))
log("  总耗时                   : %.1f 秒" % (time.time() - t0))

log("\n  模板清单：")
log("  %-4s %-72s %10s %6s %6s %6s" % ("#", "资源路径", "大小", "数据集", "表", "跳转"))
log("  " + "-" * 104)
for i, res in enumerate(order, 1):
    n = nodes.get(norm_key(res))
    if not n:
        continue
    log("  %-4d %-72s %9.1fK %6d %6d %6d%s" % (
        i, res[:72], n["size"] / 1024.0, len(n["datasets"]),
        len(n["tables"]), len(n["jumps"]), "" if not n["error"] else "  ⚠"))

if failures:
    log("\n  失败列表：")
    for r, m in failures:
        log("    ✗ %s — %s" % (r, m))

# 表汇总
log("\n" + "=" * 100)
log("二、全部模板涉及的数据表（去重）")
log("=" * 100)
tab = {}
for res in order:
    n = nodes.get(norm_key(res))
    if not n:
        continue
    for t in n["tables"]:
        tab.setdefault(t.lower(), {"table": t, "templates": []})
        tab[t.lower()]["templates"].append(res)
rows = sorted(tab.values(), key=lambda x: (-len(x["templates"]), x["table"].lower()))
log("%-46s %6s  %s" % ("表名", "模板数", "涉及模板（文件名）"))
log("-" * 100)
for r in rows:
    names = sorted({os.path.basename(x) for x in r["templates"]})
    log("%-46s %6d  %s" % (r["table"], len(names), ", ".join(names)))
log("-" * 100)
log("合计 %d 张不同的表" % len(rows))

# 依赖图
log("\n" + "=" * 100)
log("三、模板依赖关系")
log("=" * 100)
out_deg = {}
for e in edges.values():
    out_deg.setdefault(norm_key(e["from"]), []).append(e)
log("  %-60s → %s" % ("源模板", "目标模板"))
log("  " + "-" * 96)
for res in order:
    for e in out_deg.get(norm_key(res), []):
        log("  %-60s → %s" % (os.path.basename(res)[:60], os.path.basename(e["to"])))
if not edges:
    log("  （无）")

# 入度=0 的模板（除种子）= 只被间接引用或孤立
indeg = {norm_key(r): 0 for r in order}
for e in edges.values():
    k = norm_key(e["to"])
    if k in indeg:
        indeg[k] += 1
log("\n  无入边的模板（不是任何其他模板的跳转目标）：")
none_in = [r for r in order if indeg.get(norm_key(r), 0) == 0]
for r in none_in:
    log("    - %s" % r)
if not none_in:
    log("    （无，说明遍历是闭合的）")
elif len(none_in) == 1 and norm_key(none_in[0]) == norm_key(SEED):
    log("    （仅种子模板无入边，属正常：它是遍历起点）")
else:
    log("    ⚠ 存在非种子的无入边模板，可能是孤立入口")

# ---------------------------------------------------------------- 写文件
io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps({
    "seed": SEED,
    "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
    "templates": [nodes[norm_key(r)] for r in order if norm_key(r) in nodes],
    "edges": [{"from": v["from"], "to": v["to"], "sources": sorted(v["sources"]), "kinds": sorted(v["kinds"])} for v in edges.values()],
    "failures": [{"path": r, "reason": m} for r, m in failures],
    "tables": [{"table": r["table"], "template_count": len({os.path.basename(x) for x in r["templates"]}),
                "templates": sorted(set(r["templates"]))} for r in rows],
}, ensure_ascii=False, indent=2))

with io.open(OUT_TPL, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["序号", "资源路径", "大小(字节)", "格式", "压缩包条目数",
                "数据集数", "表数", "跳转数", "状态"])
    for i, res in enumerate(order, 1):
        n = nodes.get(norm_key(res))
        if not n:
            continue
        w.writerow([i, res, n["size"], n["format"], n["entries"],
                    len(n["datasets"]), len(n["tables"]), len(n["jumps"]),
                    "OK" if not n["error"] else n["error"]])

with io.open(OUT_TAB, "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f)
    w.writerow(["表名", "schema", "涉及模板数", "涉及模板"])
    for r in rows:
        sch = r["table"].split(".", 1)[0] if "." in r["table"] else ""
        w.writerow([r["table"], sch, len({os.path.basename(x) for x in r["templates"]}),
                    "; ".join(sorted({os.path.basename(x) for x in r["templates"]}))])

# Mermaid 图
mmd = ["graph LR"]
ids = {}
for i, res in enumerate(order, 1):
    ids[norm_key(res)] = "T%02d" % i
    mmd.append('  T%02d["%s"]' % (i, os.path.basename(res).replace(".fvs", "").replace('"', "")))
seen_e = set()
for e in edges.values():
    a, b = ids.get(norm_key(e["from"])), ids.get(norm_key(e["to"]))
    if a and b and (a, b) not in seen_e:
        seen_e.add((a, b))
        mmd.append("  %s --> %s" % (a, b))
io.open(OUT_MMD, "w", encoding="utf-8").write("\n".join(mmd))

log("\n" + "=" * 100)
log("产物")
log("=" * 100)
log("  汇总报告 : %s" % OUT_TXT)
log("  依赖图谱 : %s" % OUT_JSON)
log("  模板清单 : %s" % OUT_TPL)
log("  表清单   : %s" % OUT_TAB)
log("  Mermaid  : %s" % OUT_MMD)
log("  模板文件 : %s" % TPL_ROOT)
