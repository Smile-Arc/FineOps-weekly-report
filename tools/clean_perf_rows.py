# -*- coding: utf-8 -*-
"""清理：找出 BI 表里含「性能测试」的行并删除（recordId 未知，先从页面里挖）"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "clean_perf.txt")
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
app, tid, vid = m._task_table_meta(URL)
KEY = "性能测试"

# ① DOM 里带 record-id 的元素
DOM_JS = ("JSON.stringify(Array.from(document.querySelectorAll('[data-record-id]'))"
          ".filter(e=>(e.innerText||'').includes('%s'))"
          ".map(e=>e.getAttribute('data-record-id')))" % KEY)
# ② 页面内存里 rec 开头的对象，序列化后含关键词
MEM_JS = r"""
(() => {
  const out = [];
  const seen = new WeakSet();
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 12) return;
    if (seen.has(o)) return;
    seen.add(o);
    try {
      if (typeof o.id === 'string' && /^rec[a-zA-Z0-9]{6,}$/.test(o.id)) {
        let s = '';
        try { s = JSON.stringify(o); } catch (e) { s = ''; }
        if (s && s.indexOf('KEYWORD') >= 0) out.push(o.id);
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
  return JSON.stringify(Array.from(new Set(out)));
})()
""".replace("KEYWORD", KEY)

L = []
fe = m.FeishuWeb(m.load_config().get("feishu_web") or {})
try:
    fe.ensure_browser(URL)
    fe.connect(URL)
    t = {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}
    L.append("goto_table=%s" % fe.goto_table(t, wait=40))
    # 先刷新，确保页面拿到最新数据
    try:
        fe.page.js("location.reload();'ok'")
    except Exception:
        pass
    time.sleep(14)
    fe.goto_table(t, wait=40)
    ids = []
    for name, js in (("DOM", DOM_JS), ("内存", MEM_JS)):
        try:
            got = fe.page.js(js, timeout=90)
            arr = json.loads(got or "[]")
            L.append("%s 找到 %d 个: %s" % (name, len(arr), arr[:6]))
            ids += [x for x in arr if x]
        except Exception as ex:
            L.append("%s 查找失败: %s" % (name, ex))
    ids = sorted(set(ids))
    L.append("待删 recordId: %s" % ids)
    if ids:
        n = fe.del_records(tid, ids, view_id=vid)
        L.append("已删除 %s 条" % n)
    else:
        L.append("⚠ 没找到（这些行需要手工删除）")
    try:
        fe.page.js("setTimeout(()=>location.reload(),800);'ok'")
    except Exception:
        pass
except Exception:
    import traceback
    L.append("❌ 异常:\n" + traceback.format_exc())

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
