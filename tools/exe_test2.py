# -*- coding: utf-8 -*-
"""复测 exe：已填写文件应原地更新"""
import io, os, subprocess

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
EXE = os.path.join(WS, "build_exe", "dist", "FineOps周报填报.exe")
SRC = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写.xlsx"
OUT = os.path.join(WS, "tools", "exe_test2.txt")
L = []


def run(args, title):
    L.append("=" * 84)
    L.append(title)
    env = dict(os.environ); env["PYTHONIOENCODING"] = "utf-8"; env["PYTHONUTF8"] = "1"
    try:
        r = subprocess.run(args, capture_output=True, timeout=300, env=env)
        txt = ((r.stdout or b"") + (r.stderr or b"")).decode("gbk", errors="replace")
        for line in txt.strip().splitlines()[-6:]:
            L.append("    " + line)
        L.append(f"    (rc={r.returncode})")
    except Exception as e:
        L.append(f"    异常 {type(e).__name__}: {e}")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))


run([EXE, "--src", SRC, "--thresholds", "file"], "1) 选「已填写」文件 → 应原地更新")
L.append("")
L.append("=== 桌面文件核对 ===")
for f in sorted(os.listdir(r"C:\Users\Smile_Arc\Desktop")):
    if "周报" in f:
        L.append(f"  {f}  {os.path.getsize(os.path.join(r'C:\\Users\\Smile_Arc\\Desktop', f))}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
