# -*- coding: utf-8 -*-
"""探查新表页面：截图 + 页面标题/正文片段（判断是无权限还是未加载）"""
import base64
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "new_table.txt")
PNG = os.path.join(WS, "tools", "new_table.png")
URL = ("https://szlanyou.feishu.cn/base/KE3NbpOK6aTP29sj6zuc8yPpnh"
       "?table=tbl3px2pUly8cxXU&view=vew71rdSfj")
app, tid, vid = m._task_table_meta(URL)
L = []
cfg = m.load_config()
fe = m.FeishuWeb(cfg.get("feishu_web") or {})
try:
    L.append("ensure_browser: %s" % fe.ensure_browser(URL))
    fe.connect(URL)
    fe.page.js("location.href='%s'" % URL)
    for i in range(6):
        time.sleep(5)
        try:
            u = str(fe.page.js("location.href") or "")
            t = str(fe.page.js("document.title") or "")
            txt = str(fe.page.js("(document.body&&document.body.innerText||'').slice(0,600)") or "")
            has_fld = str(fe.page.js("String(!!document.querySelector('[class*=field]'))"))
        except Exception as ex:
            L.append("+%ds 读取异常 %s" % ((i + 1) * 5, ex))
            continue
        L.append("\n+%ds URL=%s" % ((i + 1) * 5, u[:150]))
        L.append("     title=%r" % t[:80])
        L.append("     有field节点=%s" % has_fld)
        L.append("     正文=%r" % txt[:220].replace("\n", " | "))
        if "无权限" in txt or "无法访问" in txt or "申请" in txt:
            L.append("     ⚠ 疑似权限提示页")
    # 截图
    try:
        s = fe.page.call("Page.captureScreenshot", {"format": "png"}, timeout=90)
        io.open(PNG, "wb").write(base64.b64decode(s.get("data", "")))
        L.append("\n截图: %s" % PNG)
    except Exception as ex:
        L.append("截图失败: %s" % ex)
    L.append("\nrevs=%s" % fe.revs)
except Exception:
    import traceback
    L.append("❌ 异常:\n" + traceback.format_exc())

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
