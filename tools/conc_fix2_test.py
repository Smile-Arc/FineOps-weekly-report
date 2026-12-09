# -*- coding: utf-8 -*-
"""验证：历史分析接口补齐后，9.1-9.6 等区间的并发用户峰值是否可填"""
import io, os, subprocess, glob

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
PY = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
OUT = os.path.join(WS, "tools", "conc_fix2.txt")

src = next((f for f in glob.glob(r"C:\Users\Smile_Arc\Desktop\*.xlsx")
            if not os.path.basename(f).startswith("~$")), None)
L = [f"源文件: {src}"]
env = dict(os.environ); env["FINEOPS_NO_TASKSCHED"] = "1"
for label, s, e in (("9.1-9.6（原为空）", "2026-09-01", "2026-09-06"),
                    ("9.5-9.11（原本截断）", "2026-09-05", "2026-09-11"),
                    ("9.8-9.14", "2026-09-08", "2026-09-14"),
                    ("8.30-9.5（跨月）", "2026-08-30", "2026-09-05")):
    r = subprocess.run([PY, os.path.join(WS, "weekly_load_report.py"),
                        "--src", src, "--start", s, "--end", e, "--dry-run",
                        "--thresholds", "file"], capture_output=True, timeout=900, env=env)
    txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", errors="replace")
    L.append("")
    L.append(f"===== {label}  rc={r.returncode} =====")
    for line in txt.splitlines():
        if any(k in line for k in ("并发用户", "并发用户峰值占比", "Traceback", "Error")):
            L.append("  " + line.strip())
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
