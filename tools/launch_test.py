# -*- coding: utf-8 -*-
"""验证启动参数与窗口置顶：minimized 启动 → show_edge_window → bounds 应为正常尺寸"""
import io
import json
import os
import sys
import time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "launch_test.txt")
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
L = []
cfg = m.load_config()
fe = m.FeishuWeb(cfg.get("feishu_web") or {})

try:
    # 结掉现有实例，从头走"最小化启动"
    try:
        import subprocess
        subprocess.run(["taskkill", "/F", "/IM", "msedge.exe"],
                       capture_output=True, timeout=30)
    except Exception:
        pass
    time.sleep(2)

    mode = fe.ensure_browser(URL, minimized=True)
    L.append("启动方式: %s" % mode)
    fe._wait_port(25)

    # 模拟"环境检查"里的窗口恢复 + 置顶
    ok = m.show_edge_window(cfg)
    L.append("show_edge_window → %s" % ok)
    time.sleep(2)

    # 读回窗口 bounds
    with m._no_proxy_opener().open(f"http://127.0.0.1:{fe.port}/json", timeout=5) as r:
        tabs = json.loads(r.read().decode())
    tgt = next((t for t in tabs if t.get("type") == "page"), None)
    if tgt:
        res = m._browser_cmd(fe.port, [("Browser.getWindowForTarget",
                                        {"targetId": tgt["id"]})])
        L.append("窗口 bounds: %s" % json.dumps((res[0] if res else {}),
                                                ensure_ascii=False)[:300])
        L.append("页面 URL: %s" % (tgt.get("url") or "")[:120])
    L.append("✅ 若上面 bounds 是 left=60/top=40/1280x880 → 置顶与尺寸修复生效")
except Exception:
    import traceback
    L.append("❌ 异常:\n" + traceback.format_exc())

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
