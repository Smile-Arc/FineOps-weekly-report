# -*- coding: utf-8 -*-
import io, os, sys, importlib.util, traceback

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
OUT = os.path.join(WS, "tools", "gui_collect_test.txt")
buf = []
def w(*a):
    buf.append(" ".join(str(x) for x in a))
    io.open(OUT, "w", encoding="utf-8").write("\n".join(buf))

spec = importlib.util.spec_from_file_location("wlr", os.path.join(WS, "weekly_load_report.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
m.load_config()

try:
    w("=== 1) 每日采集（collect_daily）===")
    fo = m.FineOps(m.load_config()).login()
    rec = m.collect_daily(fo)
    w(f"  结果: {rec}")
    w(f"  存储文件: {m.PRESSURE_FILE} 存在={os.path.exists(m.PRESSURE_FILE)}")
    st = m.load_pressure_store()
    w(f"  读取存储: {st}")

    w("")
    w("=== 2) 从存储取周内最大值（9.5~9.11）===")
    import datetime as dt
    s = dt.datetime(2026, 9, 5); e = dt.datetime(2026, 9, 11, 23, 59, 59)
    w(f"  {m.pressure_from_store(st, s, e)}")

    w("")
    w("=== 3) GUI 能否构造（不进入 mainloop）===")
    try:
        import tkinter as tk
        gui = m.gui_main  # 只引用，不启动
        w("  gui_main 可用")
        # 实例化窗口
        import tkinter.ttk as ttk
        root = tk.Tk(); root.withdraw()
        w("  Tk 可创建")
        root.destroy()
    except Exception as ex:
        w(f"  GUI 异常: {type(ex).__name__}: {ex}")

    w("")
    w("=== 4) 自启动命令/XML 生成（不执行 schtasks，沙箱禁用）===")
    cmd, arg = m._autostart_command()
    w(f"  command={cmd}")
    w(f"  arguments={arg}")
    xml = m.TASK_XML.format(startboundary="2000-01-01T07:00:00", command=cmd, arguments=arg)
    w(f"  XML 长度={len(xml)}  含 LogonTrigger={'LogonTrigger' in xml}  含 CalendarTrigger={'CalendarTrigger' in xml}")
    w(f"  XML 前 200 字: {xml[:200]}")
except Exception:
    w("FATAL:\n" + traceback.format_exc())
