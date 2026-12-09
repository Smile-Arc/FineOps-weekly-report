# -*- coding: utf-8 -*-
import io, os, shutil, zipfile, glob, traceback, time

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
EXE = os.path.join(WS, "build_exe", "dist", "FineOps周报填报.exe")
NOTE = os.path.join(WS, "build_exe", "使用说明.txt")
REL = os.path.join(WS, "release", "FineOps周报填报")
DESK_REL = r"C:\Users\Smile_Arc\Desktop\FineOps周报填报"
ZIP = os.path.join(WS, "release", "FineOps周报填报.zip")
DESK_ZIP = r"C:\Users\Smile_Arc\Desktop\FineOps周报填报.zip"
OUT = os.path.join(WS, "tools", "pack.txt")
L = []
try:
    os.makedirs(REL, exist_ok=True)
    for f in (EXE, NOTE):
        shutil.copyfile(f, os.path.join(REL, os.path.basename(f)))
        L.append(f"复制 {os.path.basename(f)}  {os.path.getsize(f)} 字节")

    for old in glob.glob(os.path.join(WS, "tools", "FineOps周报填报*.zip")):
        try: os.remove(old)
        except Exception: pass
    try:
        if os.path.exists(ZIP):
            os.remove(ZIP)
    except PermissionError:
        ZIP = ZIP.replace(".zip", f"_{time.strftime('%H%M%S')}.zip")
        L.append(f"[提示] 旧 zip 被占用，改存 {os.path.basename(ZIP)}")

    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(REL)):
            z.write(os.path.join(REL, f), arcname=f"FineOps周报填报/{f}")
    L.append(f"压缩包 {ZIP}  {os.path.getsize(ZIP)} 字节")

    L.append("")
    L.append("=== 发布包内容 ===")
    for f in sorted(os.listdir(REL)):
        L.append(f"  {f:<28} {os.path.getsize(os.path.join(REL, f)):>10}")

    L.append("")
    L.append("=== 同步到桌面 ===")
    try:
        if os.path.isdir(DESK_REL):
            for f in os.listdir(REL):
                shutil.copyfile(os.path.join(REL, f), os.path.join(DESK_REL, f))
        else:
            shutil.copytree(REL, DESK_REL)
        L.append(f"  文件夹 OK: {DESK_REL}")
    except Exception as e:
        L.append(f"  文件夹失败: {e}")
    try:
        shutil.copyfile(ZIP, DESK_ZIP)
        L.append(f"  zip OK: {DESK_ZIP}")
    except Exception as e:
        L.append(f"  zip 失败: {e}")
except Exception:
    L.append("FATAL:\n" + traceback.format_exc())
io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
