# -*- coding: utf-8 -*-
"""诊断新表字段：解析结果 + 字段对象的键与「权限/只读」标记"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "perm_diag.txt")
TARGETS = [
    ("新表", "https://szlanyou.feishu.cn/base/KE3NbpOK6aTP29sj6zuc8yPpnh"
             "?table=tbl3px2pUly8cxXU&view=vew71rdSfj"),
    ("BI表", "https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
             "?table=tblbt94FOkP4EXAC&view=vew0iTB998"),
]

# dump 每个 fld 对象的键 + 疑似权限/只读标记
DUMP_JS = r"""
(() => {
  const byId = {};
  const seen = new WeakSet();
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 18) return;
    if (seen.has(o)) return;
    seen.add(o);
    try {
      if (typeof o.id === 'string' && /^fld[a-zA-Z0-9]{4,40}$/.test(o.id) && o.type !== undefined) {
        const r = byId[o.id] || (byId[o.id] = {id: o.id, name: '', type: undefined,
                                              keys: [], marks: {}, raw: null});
        if (typeof o.name === 'string' && o.name.trim() && !r.name) r.name = o.name.trim();
        if (o.type !== undefined) r.type = o.type;
        for (const k of Object.keys(o)) {
          if (!r.keys.includes(k)) r.keys.push(k);
          if (/read|edit|perm|lock|disable|auth|allow|owner|role/i.test(k)) {
            try { r.marks[k] = JSON.stringify(o[k]).slice(0, 120); } catch (e) {}
          }
        }
        if (!r.raw) {
          try {
            const c = {};
            for (const k of Object.keys(o)) {
              if (k !== 'property' && typeof o[k] !== 'object') c[k] = o[k];
            }
            const p = o.property || {};
            c._propKeys = Object.keys(p).slice(0, 25);
            r.raw = c;
          } catch (e) {}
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
  return JSON.stringify(Object.keys(byId).map(id => byId[id]));
})()
"""

L = []
cfg = m.load_config()
fe = m.FeishuWeb(cfg.get("feishu_web") or {})
for label, URL in TARGETS:
    app, tid, vid = m._task_table_meta(URL)
    L.append("\n" + "=" * 70)
    L.append("=== %s  %s  table=%s" % (label, URL[:70], tid))
    try:
        L.append("ensure_browser: %s" % fe.ensure_browser(URL))
        fe.connect(URL)
        t = {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}
        ok = fe.goto_table(t, wait=20)
        L.append("goto_table=%s  URL=%s" % (ok, str(fe.page.js("location.href"))[:100]))
        sch = fe.discover_schema(timeout=40, wait=True)
        fields = sch.get("fields") or {}
        L.append("解析到 %d 个字段：" % len(fields))
        for nm, f in fields.items():
            L.append("   %-18s id=%-12s type=%-5s kind=%-11s opts=%d" % (
                nm, f["id"], f["type"], m.field_kind(f["type"]), len(f.get("options") or [])))
        time.sleep(2)
        raw = fe.page.js(DUMP_JS, timeout=90)
        items = json.loads(raw or "[]")
        L.append("字段对象明细（%d 个）：" % len(items))
        for it in items:
            L.append("  · %s | %s | type=%s" % (it.get("id"), it.get("name") or "(无名)", it.get("type")))
            L.append("      keys=%s" % json.dumps(it.get("keys"), ensure_ascii=False))
            if it.get("marks"):
                L.append("      ⚑ marks=%s" % json.dumps(it["marks"], ensure_ascii=False))
            if it.get("raw"):
                L.append("      raw=%s" % json.dumps(it["raw"], ensure_ascii=False)[:260])
    except Exception:
        import traceback
        L.append("❌ 异常:\n" + traceback.format_exc())

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
