# -*- coding: utf-8 -*-
"""验证 page_error()：打不开的链接给出明确提示；正常表不误报"""
import io
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "page_err.txt")
CASES = [
    ("打不开的表", "https://szlanyou.feishu.cn/base/KE3NbpOK6aTP29sj6zuc8yPpnh"
                   "?table=tbl3px2pUly8cxXU&view=vew71rdSfj"),
    ("正常表", "https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
               "?table=tblbt94FOkP4EXAC&view=vew0iTB998"),
]
L = []
cfg = m.load_config()
fe = m.FeishuWeb(cfg.get("feishu_web") or {})
for label, URL in CASES:
    L.append("\n=== %s ===" % label)
    try:
        fe.ensure_browser(URL)
        fe.connect(URL)
        fe.page.js("location.href='%s'" % URL)
        time.sleep(12)
        err = fe.page_error()
        L.append("  page_error() = %r" % (err or ""))
        L.append("  → %s" % ("✅ 已给出明确提示" if (label == "打不开的表" and err)
                            else ("✅ 未误报" if (label == "正常表" and not err) else "⚠ 检查")))
    except Exception as ex:
        L.append("  异常: %s: %s" % (type(ex).__name__, ex))

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
