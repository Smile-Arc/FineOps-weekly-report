# -*- coding: utf-8 -*-
"""寻找字段元数据的来源：dump clientvars data 前 2500 字符 + 找 schema/fields 相关 URL"""
import io, json, re, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\probe4.txt"
APP = "YOUR_FEISHU_BASE_TOKEN"
TABLE = "tblNNgmytPgk2OFD"
L = []

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

# 1) clientvars data 开头
v = page.eval_js("JSON.stringify(window.__cv3 && window.__cv3.data)")
s = v if isinstance(v, str) else "{}"
L.append(f"data 长度 {len(s)}，前 2200 字符：")
L.append(s[:2200])

# 2) 试试几个可能的 fields API
for api in [
    f"/space/api/bitable/{APP}/fields/?tableId={TABLE}",
    f"/space/api/bitable/{APP}/table/{TABLE}/fields/",
    f"/space/api/v1/bitable/{APP}/fields?tableID={TABLE}",
    f"/space/api/batable/{APP}/fields?tableID={TABLE}",
]:
    page.eval_js(f"""
fetch('{api}', {{credentials:'include'}}).then(r=>r.text()).then(x=>window.__f=String(x).slice(0,300))
      .catch(e=>window.__f='ERR:'+e)
""")
    time.sleep(1.2)
    r2 = page.eval_js("window.__f")
    L.append(f"\nGET {api}\n  -> {str(r2)[:260]}")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
