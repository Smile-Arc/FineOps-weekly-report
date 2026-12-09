# -*- coding: utf-8 -*-
"""单次发送 + 完整回执观测：确认服务端是否受理我们的帧（用 signature 精确匹配）"""
import base64
import gzip
import io
import json
import os
import random
import re
import sys
import time
import uuid

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
sys.path.insert(0, os.path.join(WS, "tools"))
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m          # noqa: E402

OUT = os.path.join(WS, "tools", "send_diag.txt")
BI = "tblbt94FOkP4EXAC"
L = []

cfg = m.load_config()
web = cfg.get("feishu_web") or {}
fe = m.FeishuWeb(web)
t = dict((web.get("tables") or {})["BI"])
t.update(app=m._feishu_parse_base(t["base_url"]))
t["table_id"] = BI
t["view_id"] = "vew0iTB998"
fe.tables["BI"] = t

fe.connect(t["base_url"])
fe.wait_params()
rev0 = fe.revs.get(BI)
L.append(f"会话就绪 member_id={fe.member_id} rev0={rev0}")
L.append("socket 清单: " + str(fe.page.js("window.__fsDump?window.__fsDump():'n/a'")))

# 手动构造一个 AddRecordsV2（与生产一致），但把 signature 单独拿出来追踪
sig = str(uuid.uuid4())
rec_id = "rec" + "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(11))
rank = "i" + m._b36(int(time.time() * 1000) % (36 ** 6)).rjust(8, "0")
op = {"command": "AddRecordsV2", "type": 2, "actions": [{
    "action": "data.addRecordV2", "type": 2, "tableId": BI, "viewId": "vew0iTB998",
    "recordId": rec_id,
    "data": {"cellData": {}, "tableRank": rank,
             "createdExtraInfo": {"name": "自动登记", "enName": "自动登记", "avatarUrl": ""}}}],
    "syncFlag": 0}
body = {"type": "BITABLE_TABLE",
        "data": {"member_id": fe.member_id, "user_ticket": fe.ticket,
                 "type": "USER_CHANGES", "token": BI, "lang": "zh", "suiteLang": "zh",
                 "localRev": rev0,
                 "operations": base64.b64encode(gzip.compress(
                     json.dumps([op], ensure_ascii=False, separators=(",", ":")).encode())).decode(),
                 "signature": sig, "content_type": "gzip/base64",
                 "route_key": t["app"]},
        "version": 2, "req_id": random.randint(100, 99999),
        "context": {"os": "windows", "app_version": "1.0.20.1451", "os_version": "10",
                    "platform": "web",
                    "request_id": "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789")
                                          for _ in range(11)) + "-2c859b7ae1753bfe5d3893d099110ab4a8bf7443"}}
tpl = base64.b64decode("".join(m._TEMPLATE_FRAME_B64))
frame = m._pb_build([(f, wt, json.dumps(body, ensure_ascii=False,
                                        separators=(",", ":")).encode("utf-8")
                      if f == 8 else v) for f, wt, v in m._pb_parse(tpl)])
arr = ",".join(str(b) for b in frame)
res = fe.page.js("(()=>{try{const s=(window.__fsPick?window.__fsPick():window.__wsSock);"
                 "if(!s)return 'no-sock';"
                 f"s.send(new Uint8Array([{arr}]).buffer);"
                 "return 'sent|'+String(s.url).slice(0,70)+'|readyState='+s.readyState;}"
                 "catch(e){return 'err|'+e}})()")
L.append(f"发送结果: {res}")
L.append(f"signature={sig} recordId={rec_id} rank={rank} 帧长={len(frame)}")

# 观测 30s
seen = set()
for i in range(15):
    time.sleep(2)
    try:
        blob = fe.page.js("JSON.stringify((window.__wsRecv||[]).map(f=>f.s||('B'+f.b)))")
        items = json.loads(blob) if isinstance(blob, str) else []
    except Exception as e:
        L.append(f"  读 __wsRecv 失败 {e}")
        continue
    for it in items:
        try:
            raw = it.encode() if not it.startswith("B") else base64.b64decode(it[1:])
            txt = raw.decode("utf-8", errors="ignore")
        except Exception:
            continue
        for kw in ("ACCEPT_COMMIT", "APPLY_FINISH", "REJECT", "error", "msg"):
            if kw in txt:
                key = (kw, txt[:120])
                if key in seen:
                    break
                seen.add(key)
                vs = re.findall(r'"version":(\d+)', txt)
                L.append(f"  [{i * 2 + 1}s] recv len={len(raw)} {kw} version={vs} "
                         f"oursig={'YES' if sig in txt else 'no'}\n     head={txt[:220]!r}")
                break
    # 我们发出的帧是否被记录（证明 socket 与钩子都通）
    try:
        sl = fe.page.js("String((window.__wsLog||[]).length)")
        rv = fe.page.js(f"String(window.__wsRecv?window.__wsRecv.length:-1)")
    except Exception:
        sl = rv = "?"
    L.append(f"  [{i * 2 + 1}s] __wsLog={sl} __wsRecv={rv} revs={fe.revs.get(BI)}")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
