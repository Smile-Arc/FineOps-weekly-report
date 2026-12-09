# -*- coding: utf-8 -*-
import io, os, subprocess, time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
EXE = os.path.join(WS, "build_exe", "dist", "FineOps周报填报.exe")
SRC = r"C:\Users\Smile_Arc\Desktop\2026-W37-周报（9.5-9.11）_已填写.xlsx"
OUT = os.path.join(WS, "tools", "exe_win_test.txt")
L = []


def run_wait(args, title, timeout=240):
    L.append("=" * 84)
    L.append(title)
    env = dict(os.environ); env["PYTHONIOENCODING"] = "utf-8"; env["PYTHONUTF8"] = "1"
    try:
        r = subprocess.run(args, capture_output=True, timeout=timeout, env=env)
        L.append(f"    rc={r.returncode}  stdout={len(r.stdout or b'')}B  stderr={len(r.stderr or b'')}B")
    except subprocess.TimeoutExpired:
        L.append("    超时")
    except Exception as e:
        L.append(f"    异常 {type(e).__name__}: {e}")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))


def smoke_gui(exe, title):
    L.append("=" * 84)
    L.append(title)
    env = dict(os.environ); env["FINEOPS_NO_TASKSCHED"] = "1"
    try:
        p = subprocess.Popen([exe], env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL)
        time.sleep(7)
        alive = p.poll() is None
        L.append(f"    7 秒后进程存活 = {alive}  (True=GUI 正常保持运行)")
        if alive:
            # 用 taskkill 连同 PyInstaller 子进程一起结束
            k = subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                               capture_output=True, timeout=30)
            L.append(f"    taskkill rc={k.returncode}  "
                     f"{(k.stdout or k.stderr or b'').decode('gbk', errors='replace').strip()[:120]}")
            time.sleep(1)
            L.append(f"    结束后仍存活 = {p.poll() is None}")
    except Exception as e:
        L.append(f"    异常 {type(e).__name__}: {e}")
    io.open(OUT, "w", encoding="utf-8").write("\n".join(L))


run_wait([EXE, "--src", SRC, "--thresholds", "file", "--dry-run"],
         "1) windowed exe 的 CLI dry-run（无控制台，看退出码）")
smoke_gui(EXE, "2) GUI 冒烟测试（无参数启动 7 秒后强杀）")
print("ok")
