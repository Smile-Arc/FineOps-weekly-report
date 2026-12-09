# -*- coding: utf-8 -*-
import io, os, subprocess, time
EXE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\build_exe\dist\FineOps周报填报.exe"
OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\exe_re.txt"
env = dict(os.environ, FINEOPS_NO_TASKSCHED="1", PYTHONIOENCODING="utf-8")
L = [f"exe 大小: {os.path.getsize(EXE):,}  修改: {time.strftime('%H:%M:%S', time.localtime(os.path.getmtime(EXE)))}"]

# 1) --help 冒烟（windowed exe 无 stdout，验证不崩溃即可）
r = subprocess.run([EXE, "--help"], capture_output=True, timeout=60, env=env)
L.append(f"--help rc={r.returncode}")

# 2) dry-run 全链路（选已填过的文件→原地更新路径，只算不写）
SRC = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写.xlsx"
if os.path.exists(SRC):
    r = subprocess.run([EXE, "--src", SRC, "--dry-run", "--thresholds", "file"],
                       capture_output=True, timeout=300, env=env)
    L.append(f"dry-run rc={r.returncode}")
else:
    L.append("跳过 dry-run（桌面源文件不存在）")

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
