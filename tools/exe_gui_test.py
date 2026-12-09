# -*- coding: utf-8 -*-
import io, os, subprocess

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
EXE = os.path.join(WS, "build_exe", "dist", "FineOps周报填报.exe")
SRC = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写.xlsx"
OUT = os.path.join(WS, "tools", "exe_gui_test.txt")
L = []


def run(args, title, timeout=300):
    L.append("=" * 84)
    L.append(title)
    env = dict(os.environ); env["PYTHONIOENCODING"] = "utf-8"; env["PYTHONUTF8"] = "1"
    try:
        r = subprocess.run(args, capture_output=True, timeout=timeout, env=env)
        txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", errors="replace")
        for line in txt.strip().splitlines()[-14:]:
            L.append("    " + line)
        L.append(f"    (rc={r.returncode})")
    except subprocess.TimeoutExpired:
        L.append("    超时")
    except Exception as e:
        L.append(f"    异常 {type(e).__name__}: {e}")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))


run([EXE, "--src", SRC, "--thresholds", "file", "--dry-run"], "1) CLI 模式 dry-run（GUI 版 exe）")

L.append("")
L.append("2) GUI 冒烟测试（无参数启动，6 秒后强制关闭）")
env = dict(os.environ); env["PYTHONIOENCODING"] = "utf-8"; env["PYTHONUTF8"] = "1"
try:
    p = subprocess.Popen([EXE], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    try:
        out, _ = p.communicate(timeout=6)
        L.append("    子进程 6 秒内自行结束（GUI 未保持运行！）")
        L.append("    输出: " + (out or b"").decode("utf-8", errors="replace")[:400])
    except subprocess.TimeoutExpired:
        p.kill(); out, _ = p.communicate()
        L.append("    子进程 6 秒仍在运行 —— **GUI 已成功启动**（已强制关闭）")
        L.append("    输出: " + (out or b"").decode("utf-8", errors="replace")[:400])
except Exception as e:
    L.append(f"    异常 {type(e).__name__}: {e}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
