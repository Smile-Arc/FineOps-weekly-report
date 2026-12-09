# -*- coding: utf-8 -*-
import io, os, sys, time
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01")
os.environ["FINEOPS_NO_TASKSCHED"] = ""
import weekly_load_report as m
import subprocess

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\dis_test.txt"
L = []

# 场景：计划任务存在；schtasks 删除被拒（拒绝访问）；提权后任务消失
TASK_EXISTS = {"v": True}
state = {"elevated": False}

def fake_run(cmd, **kw):
    exe = (cmd[0].lower() if cmd else "")
    if exe.endswith("schtasks.exe") or exe == "schtasks":
        argstr = " ".join(cmd)
        if "/Query" in argstr:
            class R: returncode = 0 if TASK_EXISTS["v"] else 1; stdout=b""; stderr=b""
            return R()
        if "/Delete" in argstr:
            if state["elevated"]:          # 提权后允许删除
                TASK_EXISTS["v"] = False
                class R: returncode = 0; stdout="成功".encode("gbk"); stderr=b""
                return R()
            class R: returncode = 1; stdout=b""; stderr="拒绝访问。".encode("gbk")
            return R()
    if exe.endswith("powershell") or exe == "powershell":
        class R: returncode = 1; stdout=b""; stderr="拒绝访问。".encode("gbk")
        return R()
    return orig_run(cmd, **kw)

orig_run = subprocess.run
subprocess.run = fake_run
orig_sleep = time.sleep
time.sleep = lambda s: None   # 跳过轮询等待

# runkey 不存在
m._runkey_enabled = lambda: False

try:
    # 1) 普通权限删除 → 应失败且错误信息可读
    ok, msg = m.disable_autostart()
    L.append(f"普通删除: ok={ok}  TASK_EXISTS={TASK_EXISTS['v']}")
    L.append("  msg = " + (msg or "").replace("\n", " | ")[:160])

    # 2) 提权删除 → 应成功，任务标记消失
    state["elevated"] = True
    ok, msg = m.disable_autostart(allow_elevate=True)
    L.append(f"提权删除: ok={ok}  TASK_EXISTS={TASK_EXISTS['v']}")
    L.append("  msg = " + (msg or "")[:120])

    # 3) 再删一次 → 任务已不存在，应 ok=True「未启用」
    ok, msg = m.disable_autostart()
    L.append(f"重复取消: ok={ok}  msg={msg}")
finally:
    subprocess.run = orig_run
    time.sleep = orig_sleep

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
