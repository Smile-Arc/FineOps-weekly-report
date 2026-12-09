# -*- coding: utf-8 -*-
import io, os, sys
sys.path.insert(0, r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01")
os.environ["FINEOPS_NO_TASKSCHED"] = ""   # 确保不跳过，但要防 schtasks 真执行——用 monkeypatch
import weekly_load_report as m

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\auto_test.txt"
L = []

cfg = {"morning_start": "07:30", "autostart_enabled": True}

# 1) XML 生成 + 合法性
tmp = m._write_task_xml(cfg)
L.append(f"xml 文件: {tmp} 存在={os.path.exists(tmp)} 大小={os.path.getsize(tmp)}")
import xml.etree.ElementTree as ET
tree = ET.parse(tmp)   # 解析失败会抛异常
ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
uid = tree.find(".//t:Principals/t:Principal/t:UserId", ns)
sb = tree.find(".//t:Triggers/t:CalendarTrigger/t:StartBoundary", ns)
cmd = tree.find(".//t:Actions/t:Exec/t:Command", ns)
args = tree.find(".//t:Actions/t:Exec/t:Arguments", ns)
L.append(f"  UserId = {uid.text}")
L.append(f"  StartBoundary = {sb.text}")
L.append(f"  Command = {cmd.text}")
L.append(f"  Arguments = {args.text}")

# 2) runkey 读写删回路（用临时值名，不污染真实注册表）
real_name = m.RUN_VALUE_NAME
m.RUN_VALUE_NAME = "_fineops_selftest_"
try:
    m._runkey_set()
    L.append(f"runkey 写入后存在: {m._runkey_enabled()}")
    m._runkey_remove()
    L.append(f"runkey 删除后存在: {m._runkey_enabled()}")
finally:
    m.RUN_VALUE_NAME = real_name

# 3) enable_autostart 在受限环境下应优雅失败并给出可读信息
real_run = subprocess_run = None
import subprocess
orig_run = subprocess.run
def fake_run(cmd, **kw):
    # 拦截 schtasks/powershell，模拟「拒绝访问」
    if cmd and cmd[0].lower() in ("schtasks", "powershell"):
        class R:
            returncode = 1
            stdout = b""
            stderr = "拒绝访问。".encode("gbk")
        return R()
    return orig_run(cmd, **kw)
subprocess.run = fake_run
try:
    ok, msg, mode = m.enable_autostart(cfg)
    L.append(f"受限环境 enable: ok={ok} mode={mode}")
    L.append("  msg = " + (msg or "")[:200].replace("\n", " | "))
finally:
    subprocess.run = orig_run

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
