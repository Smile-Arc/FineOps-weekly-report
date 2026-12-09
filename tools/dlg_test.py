# -*- coding: utf-8 -*-
"""校验任务编辑对话框的新交互（就地逐字段编辑）：逐行落盘，便于定位崩溃点"""
import io
import json
import os
import sys
import traceback

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
OUT = os.path.join(WS, "tools", "dlg_test.txt")


def w(s=""):
    with io.open(OUT, "a", encoding="utf-8") as f:
        f.write(str(s) + "\n")


io.open(OUT, "w", encoding="utf-8").write("")


def _watchdog():
    import threading, os
    def boom():
        w("❌ 超时未结束（可能卡在模态对话框）")
        os._exit(9)
    threading.Timer(45, boom).start()


try:
    _watchdog()
    import weekly_load_report as m
    import tkinter as tk
    w("tkinter OK, _TK_OK=%s" % m._TK_OK)
    root = tk.Tk()
    root.withdraw()
    w("root OK")

    def _nombx(*a, **k):
        raise RuntimeError("意外弹窗(会阻塞): %r %r" % (a, k))
    m.messagebox.showinfo = _nombx
    m.messagebox.askyesno = _nombx
    m.messagebox.showerror = _nombx

    SCHEMA = {"fields": {
        "巡检日期": {"id": "fldD", "type": 5, "options": []},
        "巡检内容": {"id": "fldC", "type": 3,
                     "options": [{"name": "调度压力峰值(%)", "id": "optA"},
                                 {"name": "定时调度任务", "id": "optB"}]},
        "巡检结果": {"id": "fldR", "type": 1, "options": []},
        "耗时(秒)": {"id": "fldN", "type": 2, "options": []},
        "附件": {"id": "fldF", "type": 17, "options": []},
    }, "options": {"调度压力峰值(%)": "optA", "定时调度任务": "optB"}}
    URL = ("https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
           "?table=tblTEST123&view=vewTEST")

    dlg = m.TaskEditor(root, None)
    w("TaskEditor 创建 OK")
    dlg.on_parsed(SCHEMA, URL, "tblTEST123")
    w("解析后字段行: " + json.dumps(sorted(dlg._rows.keys()), ensure_ascii=False))
    w("解析后记录 %d 条，首条 name=%r" % (len(dlg.records), dlg.records[0]["name"]))
    w("row_lbl: " + dlg.row_lbl.cget("text"))

    # —— 配置第 1 条记录（模拟用户就地编辑）——
    r = dlg._rows
    r["巡检日期"]["vars"]["mode"].set("today")             # 日期：今天（默认）
    r["巡检内容"]["vars"]["val"].set("定时调度任务")          # 单选
    r["巡检结果"]["vars"]["mode"].set("manual")
    r["巡检结果"]["vars"]["val"].set("无失败调度")            # 文本：自定义
    r["耗时(秒)"]["vars"]["mode"].set("source")
    r["耗时(秒)"]["vars"]["src"].set(m.TASK_SOURCE_LABELS[0])   # 数字：取自FineOps
    dlg._collect_current()
    w("第1行取值: " + json.dumps(dlg.records[0]["values"], ensure_ascii=False))

    # —— 添加第 2 条记录 ——
    dlg.add_record()
    w("添加一行后 %d 条" % len(dlg.records))
    w("  第2行默认(日期=今天): " + json.dumps(dlg.records[1]["values"], ensure_ascii=False))
    r["巡检日期"]["vars"]["mode"].set("fixed")
    r["巡检日期"]["vars"]["val"].set("2026-09-01")          # 固定日期
    r["巡检内容"]["vars"]["val"].set("调度压力峰值(%)")
    r["巡检结果"]["vars"]["mode"].set("skip")               # 不填
    r["耗时(秒)"]["vars"]["mode"].set("skip")
    dlg._collect_current()
    w("  第2行取值: " + json.dumps(dlg.records[1]["values"], ensure_ascii=False))

    # —— 往返：load 回第 1 条再 collect，确认不丢 ——
    dlg.cur = 0
    dlg._load_current()
    w("切回第1行后 row_lbl: " + dlg.row_lbl.cget("text"))
    w("  第1行单选回显: " + json.dumps(dlg._rows["巡检内容"]["vars"]["val"].get(), ensure_ascii=False))
    dlg._collect_current()
    w("  第1行再collect: " + json.dumps(dlg.records[0]["values"], ensure_ascii=False))

    # —— 保存 ——
    dlg.e_name.delete(0, "end"); dlg.e_name.insert(0, "测试任务")
    dlg.save()
    res = dlg.result or {}
    w("保存结果: " + json.dumps(res, ensure_ascii=False)[:900])
    w("  保存 records 条数: %d（应为 2）" % len(res.get("records") or []))

    # —— RuleEditor 单字段逻辑（仍保留该类）——
    for fname, ftype, kindname, want in (
            ("巡检日期", 5, "fixed", "2026-09-09"),
            ("巡检内容", 3, "option", "调度压力峰值(%)"),
            ("巡检结果", 1, "text", "自定义文本"),
            ("耗时(秒)", 2, "source", m.TASK_SOURCE_LABELS[0])):
        f = SCHEMA["fields"][fname]
        re_ = m.RuleEditor(root, fname, f, m.field_kind(ftype), None)
        if kindname == "fixed":
            re_.v_mode.set("fixed")
            re_.e_val.delete(0, "end"); re_.e_val.insert(0, want)
        elif kindname == "option":
            re_.v_mode.set("manual"); re_.cb.set(want)
        elif kindname == "text":
            re_.v_mode.set("manual")
            re_.e_val.delete(0, "end"); re_.e_val.insert(0, want)
        else:
            re_.v_mode.set("source"); re_.cb.set(want)
        re_.ok()
        w("  %s/%s → %s" % (fname, kindname, json.dumps(re_.result, ensure_ascii=False)))
    w("附件类型分类 = %s（应为 unsupported）" % m.field_kind(17))
    w("ALL DONE ✅")
except Exception:
    w("❌ 异常：")
    w(traceback.format_exc())
print("done")
import os as _os
_os._exit(0)
