# -*- coding: utf-8 -*-
"""定位：revision、fields、options、records、rank"""
import io, json, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\probe7.txt"
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblNNgmytPgk2OFD"
L = []

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

page.eval_js(f"""
fetch('/space/api/v1/bitable/{APP}/clientvars?tableID={TABLE}&viewID=&recordLimit=500'
      +'&ondemandLimit=500&needBase=true&viewLazyLoad=false&ondemandVer=2'
      +'&noMissCS=true&optimizationFlag=1&removeFmlExtra=true',
      {{credentials:'include'}})
  .then(r=>r.json()).then(j=>window.__cv=j).catch(e=>window.__cv={{err:String(e)}})
""")
for _ in range(30):
    time.sleep(0.5)
    if page.eval_js("window.__cv ? 'ready' : 'wait'") == "ready":
        break

v = page.eval_js(r"""
(() => {
  const d = (window.__cv||{}).data || {};
  const tb = d.table || {};
  const n = Object.keys(tb).length;
  const out = {rows: n};
  const r0 = tb["0"];
  out.row0 = JSON.stringify(r0).slice(0, 900);
  // 找含 fldsgYILsw 的行样本
  for (const k of Object.keys(tb)) {
    const row = tb[k];
    const s = JSON.stringify(row);
    if (s.includes("fldsgYILsw")) { out.sampleWithDate = s.slice(0, 900); break; }
  }
  // revision
  const scan = (o, p, depth, acc) => {
    if (depth > 4 || !o || typeof o !== 'object') return;
    for (const k of Object.keys(o)) {
      const v = o[k];
      if (/rev/i.test(k) && (typeof v === 'number')) acc.push(p + '/' + k + '=' + v);
      scan(v, p + '/' + k, depth + 1, acc);
    }
  };
  out.revs = [];
  scan(d, 'data', 0, out.revs);
  out.revs = out.revs.slice(0, 12);
  // views / fields（可能在 d 其他键）
  for (const k of Object.keys(d)) {
    if (k === 'table') continue;
    const s2 = JSON.stringify(d[k]);
    if (s2 && s2.includes('fld2nIYjzF')) {
      out.fieldsWhere = k;
      const m = s2.match(/.{80}fld2nIYjzF.{400}/);
      out.fieldsCtx = m ? m[0] : s2.slice(0, 400);
      break;
    }
  }
  return JSON.stringify(out);
})()
""")
L.append(v if isinstance(v, str) else json.dumps(v))
page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
