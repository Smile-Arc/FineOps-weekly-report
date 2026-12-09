# -*- coding: utf-8 -*-
"""全文 regex 勘察 clientvars：字段、revision、记录、rank 的上下文"""
import io, json, re, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\probe3.txt"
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
  .then(r=>r.json()).then(j=>window.__cv3=j).catch(e=>window.__cv3={{err:String(e)}})
"""
page.eval_js(js)
for _ in range(20):
    time.sleep(0.5)
    if page.eval_js("window.__cv3 ? 'ready' : 'wait'") == "ready":
        break

v = page.eval_js("JSON.stringify(window.__cv3)")
s = v if isinstance(v, str) else json.dumps(v)
L.append(f"clientvars 总长 {len(s)}")

# 1) 字段上下文
for fid in ("fldsgYILsw", "fld2nIYjzF", "fldIEqbIkB"):
    for m in re.finditer(re.escape(fid), s):
        a = max(0, m.start() - 150)
        L.append(f"[{fid}] …{s[a:m.start()+250]}…")
        break

# 2) revision
for m in list(re.finditer(r'"(\w*[Rr]ev\w*)"\s*:\s*(\d+)', s))[:15]:
    L.append(f"rev候选: {m.group(1)} = {m.group(2)}  @{m.start()}")

# 3) 巡检内容选项（opt 开头 + 中文名）
for m in list(re.finditer(r'"opt\w+"\s*:\s*\{[^}]{0,200}\}', s))[:10]:
    L.append(f"选项: {m.group(0)[:200]}")
for m in list(re.finditer(r'.{60}调度压力峰值.{60}', s))[:3]:
    L.append(f"峰值选项上下文: {m.group(0)}")

# 4) 记录与 rank（i0 开头的 rank 字符串）
for m in list(re.finditer(r'"(i0[0-9a-z]{7})"', s))[:5]:
    a = max(0, m.start() - 120)
    L.append(f"rank 上下文: …{s[a:m.start()+80]}…")

page.close()
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok", len(L))
