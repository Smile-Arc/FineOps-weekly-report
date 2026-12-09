# -*- coding: utf-8 -*-
"""勘察 blocks/blockInfos 结构 + rev 位置"""
import base64, gzip, io, json, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\probe5.txt"
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblNNgmytPgk2OFD"
L = []

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

page.eval_js(f"""
fetch('/space/api/v1/bitable/{APP}/clientvars?tableID={TABLE}&viewID=&recordLimit=200'
      +'&ondemandLimit=200&needBase=true&viewLazyLoad=true&ondemandVer=2'
      +'&noMissCS=true&optimizationFlag=1&removeFmlExtra=true',
      {{credentials:'include'}})
  .then(r=>r.json()).then(j=>window.__cv=j).catch(e=>window.__cv={{err:String(e)}})
""")
for _ in range(20):
    time.sleep(0.5)
    if page.eval_js("window.__cv ? 'ready' : 'wait'") == "ready":
        break
b64 = page.eval_js("window.__cv.data.base")
base = json.loads(gzip.decompress(base64.b64decode(b64)).decode("utf-8"))
L.append(f"base.rev = {base.get('rev')}")
L.append(f"blockInfos = {json.dumps(base.get('blockInfos'), ensure_ascii=False)[:600]}")
blocks = base.get("blocks", [])
L.append(f"blocks 数量 {len(blocks)}  内容: {json.dumps(blocks, ensure_ascii=False)[:400]}")

bi = base.get("blockInfos") or {}
L.append("blockInfos = " + json.dumps(bi, ensure_ascii=False)[:2000])
L.append("rankInfo = " + json.dumps(base.get("rankInfo"), ensure_ascii=False)[:600])

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
