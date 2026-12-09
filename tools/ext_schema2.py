# -*- coding: utf-8 -*-
"""第二诊断：等页面就绪后用「按 id 合并」的新算法解析，并 dump 原始字段对象"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "ext_schema2.txt")
URL = ("https://dongfengyipai.feishu.cn/base/OHNibmyCha2SuPspBFHcU54mnWg"
       "?table=tblyFqy2NWQJJKKv&view=vewKfUFqwm")
app, tid, vid = m._task_table_meta(URL)

# 新算法：按字段 id 合并（name/type/options 取并集），跳过无名
V2 = r"""
(() => {
  const byId = {};
  const seen = new WeakSet();
  const fldRe = /^fld[a-zA-Z0-9]{4,40}$/;
  const optRe = /^opt[a-zA-Z0-9]{4,40}$/;
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 18) return;
    if (seen.has(o)) return;
    seen.add(o);
    try {
      if (typeof o.id === 'string' && fldRe.test(o.id) && o.type !== undefined) {
        const r = byId[o.id] || (byId[o.id] = {id: o.id, name: '', type: undefined, options: []});
        if (typeof o.name === 'string' && o.name.trim() && !r.name) r.name = o.name.trim();
        if (o.type !== undefined) r.type = o.type;
        const prop = o.property || {};
        for (const op of (prop.options || [])) {
          if (op && typeof op.id === 'string' && optRe.test(op.id)
              && typeof op.name === 'string' && op.name.trim()) {
            if (!r.options.some(x => x.id === op.id)) r.options.push({name: op.name, id: op.id});
          }
        }
      }
    } catch (e) {}
    let keys;
    try { keys = Object.keys(o); } catch (e) { return; }
    for (const k of keys) {
      let v; try { v = o[k]; } catch (e) { continue; }
      if (v && typeof v === 'object' && !(v instanceof Node)) walk(v, depth + 1);
    }
  };
  try {
    for (const k of Object.keys(window)) {
      let v; try { v = window[k]; } catch (e) { continue; }
      if (!v || typeof v !== 'object') continue;
      if (v instanceof Node || v instanceof Window || v instanceof Location) continue;
      walk(v, 0);
    }
  } catch (e) {}
  const fields = {}, options = {}, all = [];
  for (const id of Object.keys(byId)) {
    const r = byId[id];
    all.push({id: r.id, name: r.name, type: r.type, optCnt: r.options.length});
    if (!r.name) continue;
    fields[r.name] = {id: r.id, type: r.type, options: r.options};
    for (const o of r.options) options[o.name] = o.id;
  }
  return JSON.stringify({fields, options, all});
})()
"""

L = []
cfg = m.load_config()
fe = m.FeishuWeb(cfg.get("feishu_web") or {})
L.append("ensure_browser: %s" % fe.ensure_browser(URL))
fe.connect(URL)
t = {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}
fe.connect(URL)
try:
    fe.wait_params(timeout=25, need={tid})
    L.append("wait_params OK revs=%s" % fe.revs)
except Exception as ex:
    L.append("wait_params 失败: %s" % ex)
L.append("goto_table: %s" % fe.goto_table(t, wait=20))
L.append("URL=%s" % str(fe.page.js("location.href"))[:110])

# 等页面模型就绪（轮询直到有字段）
best = None
for i in range(15):
    time.sleep(2)
    try:
        raw = fe.page.js(V2, timeout=60)
        d = json.loads(raw or "{}")
    except Exception as ex:
        L.append("第%d轮解析异常: %s" % (i, ex))
        continue
    n = len(d.get("fields") or {})
    L.append("第%d轮(+%ds): 具名字段 %d 个, 全部 fld 对象 %d 个" % (
        i, (i + 1) * 2, n, len(d.get("all") or [])))
    if n:
        best = d
        break

if best:
    L.append("\n=== 新算法结果 ===")
    for nm, f in (best.get("fields") or {}).items():
        L.append("  [OK] %s | id=%s type=%s opts=%d%s" % (
            nm, f["id"], f["type"], len(f.get("options") or []),
            (" → " + f["options"][0]["name"][:20]) if f.get("options") else ""))
    L.append("\n选项总数: %d" % len(best.get("options") or {}))
    L.append("\n=== 所有 fld 对象（含无名）===")
    for r in (best.get("all") or []):
        L.append("  %s | %s | type=%s optCnt=%s" % (
            r["id"], r["name"] or "(无名)", r["type"], r["optCnt"]))
else:
    L.append("⚠ 15 轮后仍没解析到具名字段")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
