# -*- coding: utf-8 -*-
"""1) 清掉残留的 feishu_profile msedge 进程；2) 桌面创建「启动飞书登记浏览器.lnk」"""
import ctypes, io, os, subprocess

OUT = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\tools\lnk_out.txt"
L = []

# 1) 只杀命令行里带 feishu_profile 的 msedge（不动用户自己的浏览器）
ps = ("Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
      "Where-Object { $_.CommandLine -like '*feishu_profile*' } | "
      "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $_.ProcessId }")
r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=60)
L.append("清理残留进程: " + r.stdout.decode("gbk", errors="replace").strip())

# 2) 桌面快捷方式
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PROFILE = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01\feishu_profile"
URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
       "?table=tblbt94FOkP4EXAC&view=vew0iTB998")
args = (f'--user-data-dir="{PROFILE}" --remote-debugging-port=9333 '
        f'--no-first-run --no-default-browser-check "{URL}"')

ps2 = ("$ws = New-Object -ComObject WScript.Shell; "
       "$desk = [System.Environment]::GetFolderPath('Desktop'); "
       "$s = $ws.CreateShortcut(\"$desk\\启动飞书登记浏览器.lnk\"); "
       f"$s.TargetPath = '{EDGE}'; "
       f"$s.Arguments = '{args.replace(chr(39), chr(39)*2)}'; "
       "$s.IconLocation = '" + EDGE + ",0'; "
       "$s.Save(); "
       "Test-Path \"$desk\\启动飞书登记浏览器.lnk\"")
r2 = subprocess.run(["powershell", "-NoProfile", "-Command", ps2], capture_output=True, timeout=60)
L.append("快捷方式创建: " + r2.stdout.decode("gbk", errors="replace").strip())
if r2.returncode != 0:
    L.append("stderr: " + r2.stderr.decode("gbk", errors="replace")[:400])

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
