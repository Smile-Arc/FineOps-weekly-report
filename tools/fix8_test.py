# -*- coding: utf-8 -*-
"""验证：浏览器数据目录选择逻辑（旧目录可用则沿用；不可用则切到用户级目录）"""
import io
import os
import sys
import tempfile

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "fix8_test.txt")
L = []
L.append("=== ① 当前机器的实际选择 ===")
L.append("  FEISHU_WEB_PROFILE = %s" % m.FEISHU_WEB_PROFILE)
L.append("  程序目录(legacy) = %s" % os.path.join(m.app_dir(), "feishu_profile"))
L.append("  沿用旧目录（本机 legacy 存在且可写）: %s"
         % (m.FEISHU_WEB_PROFILE == os.path.join(m.app_dir(), "feishu_profile")))

L.append("\n=== ② 模拟「legacy 不存在」→ 应切到用户级目录 ===")
tmp = tempfile.mkdtemp(prefix="wlr_test_")
_orig_app_dir = m.app_dir
m.app_dir = lambda: tmp
try:
    p = m._profile_dir()
    L.append("  结果 = %s" % p)
    lap = (os.environ.get("LOCALAPPDATA") or "").lower()
    L.append("  是否用户级目录: %s" % (bool(lap) and lap in p.lower()))
    L.append("  是否脱离临时目录: %s" % (tmp.lower() not in p.lower()))

    L.append("\n=== ③ 模拟「legacy 存在且可写」→ 应沿用 ===")
    legacy = os.path.join(tmp, "feishu_profile")
    os.makedirs(legacy, exist_ok=True)
    io.open(os.path.join(legacy, "x.txt"), "w", encoding="utf-8").write("x")
    p2 = m._profile_dir()
    L.append("  结果 = %s" % p2)
    L.append("  是否为 legacy: %s" % (p2 == legacy))

    L.append("\n=== ④ 模拟「legacy 只读/不可写」→ 应切到用户级 ===")
    lock = os.path.join(legacy, ".write_probe")
    # 用「同名目录占位」模拟写入失败：创建 .write_probe 为目录 → open(...,'w') 会失败
    os.makedirs(lock, exist_ok=True)
    L.append("  _dir_writable(legacy) = %s（应为 False）" % m._dir_writable(legacy))
    p3 = m._profile_dir()
    L.append("  结果 = %s" % p3)
    L.append("  是否已切走: %s" % (p3 != legacy))
finally:
    m.app_dir = _orig_app_dir
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

L.append("\nALL DONE ✅")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
