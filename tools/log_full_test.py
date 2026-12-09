# -*- coding: utf-8 -*-
"""针对 9.1-9.6 跑一次，输出全部日志行（确认调度压力留空行为 + 并发用户告警文案）"""
import io, os, subprocess, glob

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
PY = r"C:\Users\Smile_Arc\.workbuddy\binaries\python\envs\default\Scripts\python.exe"
OUT = os.path.join(WS, "tools", "log_full.txt")
src = next((f for f in glob.glob(r"C:\Users\Smile_Arc\Desktop\*W36*.xlsx")
            if not os.path.basename(f).startswith("~$")), None)
env = dict(os.environ); env["FINEOPS_NO_TASKSCHED"] = "1"
r = subprocess.run([PY, os.path.join(WS, "weekly_load_report.py"), "--src", src,
                    "--start", "2026-09-01", "--end", "2026-09-06", "--dry-run",
                    "--thresholds", "file"], capture_output=True, timeout=900, env=env)
txt = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", errors="replace")
io.open(OUT, "w", encoding="utf-8").write(f"rc={r.returncode}\n" + txt)
print("ok")
