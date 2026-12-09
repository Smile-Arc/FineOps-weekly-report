# -*- coding: utf-8 -*-
"""在页面内存里找 recordId：搜「键名形如 recXXX 且值含目标文本」的对象"""
import io
import json
import os
import sys
import time
import urllib.request

BASE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools"
sys.path.insert(0, BASE)
from cdp import CDPPage            # noqa: E402

OUT = os.path.join(BASE, "rec_find.txt")
MARK = "M0自动化测试"

JS = r"""
(() => {
  const out = [];
  const seen = new WeakSet();
  const recRe = /^rec[a-z0-9]{6,16}$/;
  let nodes = 0;
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 8) return;
    if (seen.has(o)) return;
    seen.add(o);
    nodes++;
    let keys;
    try { keys = Object.keys(o); } catch (e) { return; }
    const hitIds = keys.filter(k => recRe.test(k));
    if (hitIds.length) {
      let s = '';
      try { s = JSON.stringify(o); } catch (e) { s = ''; }
      if (s.indexOf(MARK) >= 0) {
        out.push({ids: hitIds.slice(0, 30), size: s.length, keys: keys.length});
      }
    }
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
  // 再退一步：全局里是否直接出现目标文本
  let direct = 0;
  try {
    const all = document.documentElement.innerHTML;
    direct = (all.split(MARK).length - 1);
  } catch (e) {}
  return JSON.stringify({nodes: nodes, direct: direct, hits: out.slice(0, 12)});
})()
""".replace("MARK", "\"" + MARK + "\"")

op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with op.open("http://127.0.0.1:9333/json", timeout=6) as r:
    tabs = json.loads(r.read().decode())
tgt = next(t for t in tabs if t.get("type") == "page" and "feishu" in str(t.get("url", "")))
pg = CDPPage(tgt["webSocketDebuggerUrl"])
pg.call("Page.enable")
L = []
raw = pg.eval_js(JS, timeout=120)
L.append("结果: " + str(raw)[:3000])
pg.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
