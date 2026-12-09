# -*- coding: utf-8 -*-
"""实测：字段对象能否定位到「所属表」→ 用于只收集当前表的字段
用东风奕派多表 base 验证（该 base 有 VFILE/QIS/PMES/TMS 等多张表）"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "owner_probe.txt")
URL = ("https://dongfengyipai.feishu.cn/base/OHNibmyCha2SuPspBFHcU54mnWg"
       "?table=tblyFqy2NWQJJKKv&view=vewKfUFqwm")
app, tid, vid = m._task_table_meta(URL)

# 探测每个 fld 对象的「所属表」线索
OWNER_JS = r"""
(() => {
  const out = [];
  const seen = new WeakSet();
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 18) return;
    if (seen.has(o)) return;
    seen.add(o);
    try {
      if (typeof o.id === 'string' && /^fld[a-zA-Z0-9]{4,40}$/.test(o.id) && o.type !== undefined) {
        const rec = {id: o.id, name: (typeof o.name === 'string' ? o.name : '').slice(0, 20),
                     type: o.type, hints: {}};
        // 各种可能的「所属表」线索
        for (const k of ['tableId', '_tableId', 'baseId', '_baseId', 'tableID']) {
          try { if (typeof o[k] === 'string') rec.hints[k] = o[k]; } catch (e) {}
        }
        for (const k of ['table', '_table', 'fieldRef']) {
          try {
            const t = o[k];
            if (t && typeof t === 'object') {
              const cand = t.id || t._id || t.tableId || t.token;
              rec.hints[k + '.id'] = (typeof cand === 'string') ? cand : Object.keys(t).slice(0, 6).join(',');
            } else if (typeof t === 'string') rec.hints[k] = t;
          } catch (e) {}
        }
        out.push(rec);
      }
    } catch (e) {}
    let ks;
    try { ks = Object.keys(o); } catch (e) { return; }
    for (const k of ks) {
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
  return JSON.stringify(out);
})()
"""

L = []
cfg = m.load_config()
fe = m.FeishuWeb(cfg.get("feishu_web") or {})
L.append("当前表 tableId = %s" % tid)
try:
    fe.ensure_browser(URL)
    fe.connect(URL)
    t = {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}
    fe.goto_table(t, wait=25)
    time.sleep(5)
    # 先看页面里有多少张表的标签（同 base 多表）
    tabs = fe.page.js(
        "JSON.stringify(Array.from(document.querySelectorAll('[class*=tab]'))"
        ".map(e=>e.innerText&&e.innerText.trim()).filter(Boolean).slice(0,20))")
    L.append("页面 tab 文本: %s" % str(tabs)[:300])
    raw = fe.page.js(OWNER_JS, timeout=90)
    items = json.loads(raw or "[]")
    L.append("收集到 fld 对象 %d 个" % len(items))
    agg = {}
    for it in items:
        key = json.dumps(it.get("hints") or {}, ensure_ascii=False)
        agg.setdefault(key, []).append(it)
    L.append("\n按「所属表线索」分组：")
    for k, v in sorted(agg.items(), key=lambda x: -len(x[1])):
        L.append("  %-70s × %d  例: %s" % (k[:70], len(v),
                                        ", ".join(x["name"] for x in v[:5])))
    L.append("\n样例（前 15 个）：")
    for it in items[:15]:
        L.append("  %s | %-18s type=%-5s hints=%s" % (
            it["id"], it["name"], it["type"], json.dumps(it["hints"], ensure_ascii=False)))
except Exception:
    import traceback
    L.append("❌ 异常:\n" + traceback.format_exc())

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
