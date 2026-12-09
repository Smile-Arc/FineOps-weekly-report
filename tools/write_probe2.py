# -*- coding: utf-8 -*-
"""勘察 clientvars 的 data.table 结构：revision / fields / records / rank"""
import io, json, re, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\write_probe2.txt"
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblNNgmytPgk2OFD"
L = []

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

js = f"""
fetch('/space/api/v1/bitable/{APP}/clientvars?tableID={TABLE}&viewID=&recordLimit=200'
      +'&ondemandLimit=200&needBase=true&viewLazyLoad=true&ondemandVer=2'
      +'&noMissCS=true&optimizationFlag=1&removeFmlExtra=true',
      {{credentials:'include'}})
  .then(r=>r.json()).then(j=>window.__cv2=j).catch(e=>window.__cv2={{err:String(e)}})
"""
page.eval_js(js)
for _ in range(20):
    time.sleep(0.5)
    if page.eval_js("window.__cv2 ? 'ready' : 'wait'") == "ready":
        break

q = r"""
(() => {
  const d = (window.__cv2||{}).data || {};
  const tb = d.table || {};
  const out = {tableKeys: Object.keys(tb)};
  // 找 revision
  const scan = (o, p, depth) => {
    if (depth > 3 || !o || typeof o !== 'object') return;
    for (const k of Object.keys(o)) {
      const v = o[k];
      if (/rev/i.test(k) && (typeof v === 'number' || typeof v === 'string'))
        (out.revs = out.revs || []).push(p + '/' + k + ' = ' + v);
      if (Array.isArray(v) && v.length && typeof v[0] === 'object' && v[0] !== null) {
        const ks = Object.keys(v[0]);
        if (ks.some(x => /^fld|^rec/.test(x)) || /record|field/i.test(k))
          (out.lists = out.lists || []).push(p + '/' + k + ' len=' + v.length + ' itemKeys=' + ks.slice(0,8).join(','));
      }
      scan(v, p + '/' + k, depth + 1);
    }
  };
  scan(tb, 'table', 0);
  return JSON.stringify(out);
})()
"""
v = page.eval_js(js)
L.append(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
