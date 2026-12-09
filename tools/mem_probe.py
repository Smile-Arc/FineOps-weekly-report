# -*- coding: utf-8 -*-
"""深度内存搜索：找字段名「巡检内容」与选项名「数据更新任务」所在对象，提取字段id/选项id"""
import base64, io, json, os, re, subprocess, sys, time, urllib.request
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools")
from cdp import CDPPage

WS_DIR = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS_DIR, "tools", "mem_probe.txt")
PROFILE = os.path.join(WS_DIR, "feishu_profile")
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PORT = 9333
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

subprocess.run(["powershell", "-NoProfile", "-Command",
                "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
                "Where-Object { $_.CommandLine -like '*feishu_profile*' } | "
                "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
               capture_output=True, timeout=60)
time.sleep(1.5)
subprocess.Popen([EDGE, f"--user-data-dir={PROFILE}", f"--remote-debugging-port={PORT}",
                  "--no-first-run", "--no-default-browser-check", URL])
tgt = None
for _ in range(40):
    time.sleep(1)
    try:
        with opener.open(f"http://127.0.0.1:{PORT}/json", timeout=5) as r:
            tabs = json.loads(r.read().decode())
    except Exception:
        continue
    for t in tabs:
        if t.get("type") == "page" and "feishu.cn" in t.get("url", ""):
            tgt = t
            break
    if tgt:
        break
if not tgt:
    io.open(OUT, "w", encoding="utf-8").write("no target")
    print("no-target"); raise SystemExit

page = CDPPage(tgt["webSocketDebuggerUrl"])
time.sleep(25)      # 等渲染

SEARCH = r"""
(() => {
  const wants = ["巡检内容", "数据更新任务", "调度压力峰值(%)", "巡检结果"];
  const out = {fields: [], options: [], hits: 0, visited: 0};
  const seen = new WeakSet();
  const fldRe = /^fld[a-zA-Z0-9]{6,12}$/;
  const optRe = /^opt[a-zA-Z0-9]{6,14}$/;
  const walk = (o, depth) => {
    if (!o || typeof o !== 'object' || depth > 9) return;
    if (seen.has(o)) return;
    seen.add(o); out.visited++;
    let keys;
    try { keys = Object.keys(o); } catch (e) { return; }
    const found = [];
    let hasTarget = false;
    for (const k of keys) {
      let v; try { v = o[k]; } catch (e) { continue; }
      if (typeof v === 'string') {
        if (wants.includes(v)) { hasTarget = true; found.push([k, v]); }
      }
    }
    if (hasTarget) {
      out.hits++;
      // 该对象里找字段id / 选项id
      const rec = {at: found, keys: keys.slice(0, 24)};
      for (const k of keys) {
        let v; try { v = o[k]; } catch (e) { continue; }
        if (typeof v === 'string' && fldRe.test(v)) { out.fields.push([v, found[0][1]]); }
        if (typeof v === 'string' && optRe.test(v)) { out.options.push([v, found[0][1]]); }
      }
      if (out.hits <= 6) out.samples = (out.samples || []).concat(
        [{found: found, keys: keys.slice(0, 20)}]);
    }
    for (const k of keys) {
      let v; try { v = o[k]; } catch (e) { continue; }
      if (v && typeof v === 'object') walk(v, depth + 1);
    }
  };
  const roots = [];
  try { for (const k of Object.keys(window)) roots.push([k, window[k]]); } catch (e) {}
  for (const [k, v] of roots) {
    if (!v || typeof v !== 'object') continue;
    if (v instanceof Node || v instanceof Window || v instanceof Location) continue;
    if (Array.isArray(v) && v.length > 200) continue;
    try { walk(v, 0); } catch (e) {}
  }
  out.fields = out.fields.slice(0, 20);
  out.options = out.options.slice(0, 20);
  return JSON.stringify(out);
})()
"""
try:
    res = page.eval_js(SEARCH)
    io.open(OUT, "w", encoding="utf-8").write(str(res)[:6000])
except Exception as ex:
    io.open(OUT, "w", encoding="utf-8").write(f"搜索异常: {ex}")

page.close()
print("ok")
