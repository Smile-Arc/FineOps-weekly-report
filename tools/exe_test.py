# -*- coding: utf-8 -*-
"""实测打包后的 exe"""
import io, os, subprocess

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
EXE = os.path.join(WS, "build_exe", "dist", "FineOps周报填报.exe")
SRC = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写.xlsx"
OUT = os.path.join(WS, "tools", "exe_test.txt")
L = []


def run(args, title, timeout=300):
    L.append("=" * 84)
    L.append(title)
    L.append("  $ " + " ".join(f'"{a}"' if " " in a else a for a in args))
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    try:
        r = subprocess.run(args, capture_output=True, timeout=timeout, env=env)
        out = (r.stdout or b"") + (r.stderr or b"")
        txt = out.decode("utf-8", errors="replace")
        for line in txt.strip().splitlines():
            L.append("    " + line)
        L.append(f"    (rc={r.returncode})")
    except subprocess.TimeoutExpired:
        L.append("    超时（可能弹出了对话框等待交互）")
    except Exception as e:
        L.append(f"    异常 {type(e).__name__}: {e}")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))


L.append(f"exe 存在: {os.path.exists(EXE)}  大小: {os.path.getsize(EXE) if os.path.exists(EXE) else 0}")
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))

run([EXE, "--help"], "1) --help（验证 exe 能启动）")
run([EXE, "--src", SRC, "--dry-run", "--thresholds", "file"], "2) 指定文件 + 只算不写（验证完整取数链路）")
run([EXE, "--src", SRC, "--thresholds", "file"], "3) 真正写文件（验证 openpyxl 在 exe 里可用）")

L.append("")
L.append("=== exe 同目录是否生成 thresholds.json ===")
tf = os.path.join(os.path.dirname(EXE), "thresholds.json")
L.append(f"  {tf}: {'存在' if os.path.exists(tf) else '不存在'}")
if os.path.exists(tf):
    L.append("  内容前 300 字: " + io.open(tf, encoding="utf-8").read()[:300].replace("\n", " "))
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
