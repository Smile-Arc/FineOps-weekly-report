# -*- coding: utf-8 -*-
"""验证并发用户修复：9.1-9.6（超留存）与 9.5-9.11（部分截断）two dry-runs"""
import io, os, subprocess, glob

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
PY = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
OUT = os.path.join(WS, "tools", "conc_fix.txt")

src = None
for pat in (r"C:\Users\Smile_Arc\Desktop\*周报*.xlsx", r"C:\Users\Smile_Arc\Desktop\*.xlsx"):
    c = [f for f in glob.glob(pat) if not os.path.basename(f).startswith("~$")]
    if c:
        src = c[0]
        break

L = [f"源文件: {src}"]
if not src:
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
    print("no-src")
    raise SystemExit

env = dict(os.environ); env["FINEOPS_NO_TASKSCHED"] = "1"
for label, s, e in (("9.1-9.6（超出留存期）", "2026-09-01", "2026-09-06"),
                    ("9.5-9.11（部分截断）", "2026-09-05", "2026-09-11"),
                    ("9.8-9.14（留存期内）", "2026-09-08", "2026-09-14")):
    r = subprocess.run([PY, os.path.join(WS, "weekly_load_report.py"),
                        "--src", src, "--start", s, "--end", e, "--dry-run",
                        "--thresholds", "file"],
                       capture_output=True, timeout=600, env=env)
    txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", errors="replace")
    L.append("")
    L.append(f"===== {label}  rc={r.returncode} =====")
    for line in txt.splitlines():
        if any(k in line for k in ("并发用户", "调度压力", "统计区间", "出错", "Traceback", "Error")):
            L.append("  " + line.strip())

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
