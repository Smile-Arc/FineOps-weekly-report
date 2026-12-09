# -*- coding: utf-8 -*-
"""端到端真写验证：经页面 WS 发送 AddRecordsV2，在「帆软Report」表加一条测试记录"""
import base64, gzip, io, json, re, sys, time, uuid, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\write_test.txt"
APP = "YOUR_FEISHU_BASE_TOKEN"
L = []

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:9333/json", timeout=5) as r:
    tabs = json.loads(r.read().decode())
t = next(t for t in tabs if t.get("type") == "page" and "szlanyou.feishu.cn" in t.get("url", ""))
page = CDPPage(t["webSocketDebuggerUrl"])

# ---------- 1. 注入钩子（幂等） ----------
page.eval_js(r"""
(() => {
  if (self.__wsHooked) return 'already';
  self.__wsLog = []; self.__wsSock = null;
  const origSend = WebSocket.prototype.send;
  WebSocket.prototype.send = function(data) {
    try {
      self.__wsSock = this;
      let e = {t: Date.now(), url: String(this.url||'').slice(0,150)};
      if (typeof data === 'string') e.s = data.slice(0,60000);
      else if (data instanceof ArrayBuffer)
        e.b = btoa(String.fromCharCode(...new Uint8Array(data).slice(0,120000)));
      else if (data && data.buffer instanceof ArrayBuffer)
        e.b = btoa(String.fromCharCode(...new Uint8Array(data.buffer,
                       data.byteOffset||0, Math.min(data.byteLength,120000))));
      if (e.s || e.b) { self.__wsLog.push(e); if (self.__wsLog.length>120) self.__wsLog.shift(); }
    } catch (x) {}
    return origSend.call(this, data);
  };
  self.__wsHooked = true; return 'hooked';
})()
""")

# ---------- 2. 页面内 fetch clientvars（帆软Report 表） ----------
TABLE = "tblNNgmytPgk2OFD"
VIEW = "vew0iTB998"
page.eval_js(f"""
fetch('/space/api/v1/bitable/{APP}/clientvars?tableID={TABLE}&viewID=&recordLimit=200'
      +'&ondemandLimit=200&needBase=true&viewLazyLoad=true&ondemandVer=2'
      +'&noMissCS=true&optimizationFlag=1&removeFmlExtra=true',
      {{credentials:'include'}})
  .then(r=>r.json()).then(j=>window.__cv=j).catch(e=>window.__cv={{err:String(e)}})
""")
for _ in range(20):
    time.sleep(0.5)
    v = page.eval_js("window.__cv ? 'ready' : 'wait'")
    if v == "ready":
        break
cv = page.eval_js("JSON.stringify(window.__cv)")
cv = json.loads(cv)
if cv.get("err"):
    L.append(f"clientvars 失败: {cv['err']}")
    raise SystemExit(io.open(OUT, "w", encoding="utf-8").write("\n".join(L)) or 1)
L.append(f"clientvars code={cv.get('code')}")

data = cv.get("data", {})
# 结构勘察
L.append("data 顶层键: " + ", ".join(list(data.keys())[:20]))

# revision
rev = None
def find_rev(obj, path=""):
    """在 clientvars 里找 revision 字段"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if "rev" in k.lower() and isinstance(v, (int, float)):
                yield path + "/" + k, v
            yield from find_rev(v, path + "/" + k)
    elif isinstance(obj, list) and obj:
        yield from find_rev(obj[0], path + "[0]")

revs = list(find_rev(data))
L.append(f"候选 revision: {revs[:8]}")

# 字段定义
def find_fields(obj, path=""):
    if isinstance(obj, dict):
        if "fields" in obj and isinstance(obj["fields"], list):
            yield path + "/fields", obj["fields"]
        for k, v in obj.items():
            yield from find_fields(v, path + "/" + k)
    elif isinstance(obj, list) and obj:
        yield from find_fields(obj[0], path + "[0]")

for p, flds in find_fields(data):
    L.append(f"fields@{p}: {[(f.get('id'), f.get('name'), f.get('type')) for f in flds][:8]}")
    # 选项
    for f in flds:
        if f.get("id") == "fld2nIYjzF":
            L.append(f"  巡检内容字段: {json.dumps(f, ensure_ascii=False)[:800]}")
    break

# 记录与 rank
rec_found = list(find_fields(data))  # reuse pattern: find "records"
def find_records(obj, path=""):
    if isinstance(obj, dict):
        if "records" in obj and isinstance(obj["records"], list) and obj["records"]:
            yield path + "/records", obj["records"]
        for k, v in obj.items():
            yield from find_records(v, path + "/" + k)
    elif isinstance(obj, list) and obj:
        yield from find_records(obj[0], path + "[0]")

for p, recs in find_records(data):
    L.append(f"records@{p}: {len(recs)} 条")
    L.append("  末条记录: " + json.dumps(recs[-1], ensure_ascii=False)[:800])
    break

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
page.close()
print("ok")
