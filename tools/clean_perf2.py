# -*- coding: utf-8 -*-
"""再试：带路径的深层扫描，找出含关键词的对象及其 recordId"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "clean_perf2.txt")
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
app, tid, vid = m._task_table_meta(URL)
KEY = "性能测试"

JS = r"""
(() => {
  const hits = [];
  const recIds = [];
  const seen = new WeakSet();
  const walk = (o, depth, path) => {
    if (!o || typeof o !== 'object' || depth > 16) return;
    if (seen.has(o)) return;
    seen.add(o);
    let rid = '';
    try {
      if (typeof o.id === 'string' && /^rec[a-zA-Z0-9]{4,}$/.test(o.id)) { rid = o.id; recIds.push(o.id); }
      else if (typeof o.recordId === 'string' && /^rec/.test(o.recordId)) { rid = o.recordId; }
    } catch (e) {}
    let ks;
    try { ks = Object.keys(o); } catch (e) { return; }
    for (const k of ks) {
      let v; try { v = o[k]; } catch (e) { continue; }
      if (typeof v === 'string') {
        if (v.indexOf('KEYWORD') >= 0) {
          hits.push({path: path + '.' + k, val: v.slice(0, 40), rid: rid,
                     sib: ks.slice(0, 14)});
        }
      } else if (v && typeof v === 'object' && !(v instanceof Node)) {
        walk(v, depth + 1, path + '.' + k);
      }
    }
  };
  try {
    for (const k of Object.keys(window)) {
      let v; try { v = window[k]; } catch (e) { continue; }
      if (!v || typeof v !== 'object') continue;
      if (v instanceof Node || v instanceof Window || v instanceof Location) continue;
      walk(v, 0, k);
    }
  } catch (e) {}
  return JSON.stringify({hits: hits.slice(0, 20), recTotal: Array.from(new Set(recIds)).length});
})()
""".replace("KEYWORD", KEY)

L = []
fe = m.FeishuWeb(m.load_config().get("feishu_web") or {})
try:
    fe.ensure_browser(URL)
    fe.connect(URL)
    t = {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}
    fe.goto_table(t, wait=40)
    try:
        fe.page.js("location.reload();'ok'")
    except Exception:
        pass
    time.sleep(15)
    fe.goto_table(t, wait=40)
    got = fe.page.js(JS, timeout=120)
    d = json.loads(got or "{}")
    L.append("页面内存里 rec 开头的 id 总数: %s" % d.get("recTotal"))
    L.append("命中 %d 处：" % len(d.get("hits") or []))
    for h in (d.get("hits") or []):
        L.append("  path=%s\n     val=%r  rid=%r  兄弟键=%s" % (
            h.get("path", "")[:120], h.get("val"), h.get("rid"),
            json.dumps(h.get("sib"), ensure_ascii=False)))
except Exception:
    import traceback
    L.append("❌ 异常:\n" + traceback.format_exc())

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
