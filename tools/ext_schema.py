# -*- coding: utf-8 -*-
"""诊断外部企业表的字段解析：dump 发现的字段 + 原始 name/id 对象样本"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "ext_schema.txt")
LOG = []
m.log = lambda msg: LOG.append(str(msg))

URL = ("https://dongfengyipai.feishu.cn/base/OHNibmyCha2SuPspBFHcU54mnWg"
       "?table=tblyFqy2NWQJJKKv&view=vewKfUFqwm")
app, tid, vid = m._task_table_meta(URL)

# 附加诊断 JS：列出所有 {name,id} 对象及 id 形态（不套正则）
DIAG_JS = r"""
(() => {
  const out = {cnt: 0, samples: [], idLens: {}, prefixes: {}, typeVals: {}};
  const seen = new WeakSet();
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 16) return;
    if (seen.has(o)) return;
    seen.add(o);
    try {
      if (typeof o.name === 'string' && typeof o.id === 'string') {
        out.cnt++;
        const idLen = o.id.length;
        out.idLens[idLen] = (out.idLens[idLen] || 0) + 1;
        const pre = (o.id.match(/^[a-zA-Z]+/) || ['?'])[0];
        out.prefixes[pre] = (out.prefixes[pre] || 0) + 1;
        const t = String(o.type);
        out.typeVals[t] = (out.typeVals[t] || 0) + 1;
        if (out.samples.length < 40) {
          out.samples.push({name: o.name, id: o.id, type: o.type,
                            idlen: idLen, hasProp: !!o.property,
                            optCnt: (o.property && o.property.options || []).length});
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
  return JSON.stringify(out);
})()
"""

L = []
fe = m.FeishuWeb(m.load_config().get("feishu_web") or {})
try:
    L.append("ensure_browser: %s" % fe.ensure_browser(URL))
    fe.connect(URL)
    t = {"base_url": URL, "table_id": tid, "view_id": vid, "table_name": ""}
    L.append("connect OK, URL=%s" % str(fe.page.js("location.href"))[:110])
    try:
        fe.wait_params(timeout=25, need={tid})
        L.append("wait_params OK revs=%s" % fe.revs)
    except Exception as ex:
        L.append("wait_params 失败: %s" % ex)
    if not fe.goto_table(t, wait=20):
        L.append("⚠ goto_table 未成功")
    L.append("URL(切表后)=%s" % str(fe.page.js("location.href"))[:110])

    t0 = time.time()
    sch = fe.discover_schema(timeout=40)
    fields = sch.get("fields") or {}
    L.append("discover_schema 用时 %.1fs，发现 %d 个字段" % (time.time() - t0, len(fields)))
    for n, f in fields.items():
        L.append("  [OK] %s | id=%s type=%s opts=%d" % (
            n, f.get("id"), f.get("type"), len(f.get("options") or [])))

    t1 = time.time()
    diag = fe.page.js(DIAG_JS, timeout=90)
    L.append("诊断扫描用时 %.1fs" % (time.time() - t1))
    try:
        d = json.loads(diag or "{}")
        L.append("所有 name+id 对象数: %s" % d.get("cnt"))
        L.append("id 长度分布: %s" % json.dumps(d.get("idLens"), ensure_ascii=False))
        L.append("id 前缀分布: %s" % json.dumps(d.get("prefixes"), ensure_ascii=False))
        L.append("type 分布: %s" % json.dumps(d.get("typeVals"), ensure_ascii=False))
        L.append("样本:")
        for s in (d.get("samples") or []):
            L.append("  %s" % json.dumps(s, ensure_ascii=False))
    except Exception as ex:
        L.append("诊断解析失败: %s; raw=%s" % (ex, str(diag)[:300]))
except Exception:
    import traceback
    L.append("❌ 异常:\n" + traceback.format_exc())

L.append("\n--- 日志 ---")
L += LOG
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
