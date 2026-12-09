# -*- coding: utf-8 -*-
"""clientvars 关懒加载：看 data.table / base 里有没有 fields/records/revision"""
import base64, gzip, io, json, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\probe6.txt"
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
  const out = {tableKeys: Object.keys(tb), tableLen: JSON.stringify(tb).length};
  for (const k of Object.keys(tb)) {
    const v = tb[k];
    if (v && typeof v === 'object') {
      out['keys_' + k] = Object.keys(v).slice(0, 20);
      if (Array.isArray(v)) out['len_' + k] = v.length;
    } else out['val_' + k] = v;
  }
  return JSON.stringify(out);
})()
""")
L.append(v if isinstance(v, str) else json.dumps(v))

# base 再看一眼（有没有多出 tables 数据）
b64 = page.eval_js("window.__cv.data.base")
base = json.loads(gzip.decompress(base64.b64decode(b64)).decode("utf-8"))
for tb in base.get("tables", []) or []:
    L.append(f"tables: {list(tb.keys())[:20]}")
    break

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
