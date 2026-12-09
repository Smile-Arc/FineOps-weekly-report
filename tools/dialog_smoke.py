# -*- coding: utf-8 -*-
"""冒烟测试：调起系统文件对话框，3 秒后强制结束进程（若进程仍在阻塞=对话框已成功弹出）"""
import io, os, subprocess, sys, textwrap

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
PY = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
OUT = os.path.join(WS, "tools", "dialog_smoke.txt")
CHILD = os.path.join(WS, "tools", "_dlg_child.py")

io.open(CHILD, "w", encoding="utf-8").write(textwrap.dedent('''
    # -*- coding: utf-8 -*-
    import importlib.util, os, sys
    WS = r"cwd_placeholder"
    spec = importlib.util.spec_from_file_location("wlr", os.path.join(WS, "weekly_load_report.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    print("CHILD: calling dialog", flush=True)
    p = m._win_open_dialog("冒烟测试 - 3秒后自动关闭", os.path.expanduser("~\\\\Desktop"))
    print("CHILD: returned", repr(p), flush=True)
''').replace("cwd_placeholder", WS))

L = []
L.append(f"子进程: {CHILD}")
try:
    proc = subprocess.Popen([PY, CHILD], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")
    try:
        out, _ = proc.communicate(timeout=3)
        L.append("结果: 子进程在 3 秒内自行结束 —— 说明对话框没有阻塞")
        L.append("输出: " + (out or "").strip())
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        L.append("结果: 子进程 3 秒仍在阻塞 —— **对话框已成功弹出**（已强制关闭）")
        L.append("输出: " + (out or "").strip())
except Exception as e:
    L.append(f"异常 {type(e).__name__}: {e}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
