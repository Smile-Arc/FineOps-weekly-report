# -*- coding: utf-8 -*-
"""回归：多字段联动互不干扰（闭包晚绑定 bug）——每个字段的 radio 只影响自己的控件"""
import io
import os
import sys

WS = r"C:\Users\Smile_Arc\WorkBuddy\2026-09-13-16-39-01"
sys.path.insert(0, WS)
os.environ["FINEOPS_NO_TASKSCHED"] = "1"
import weekly_load_report as m  # noqa: E402

OUT = os.path.join(WS, "tools", "fix6_test.txt")
L = []
try:
    import tkinter as tk
    root = tk.Tk()
    root.geometry("200x60+10+10")

    SCH = {"fields": {
        "文本A": {"id": "fA", "type": 1, "options": []},
        "文本B": {"id": "fB", "type": 1, "options": []},
        "文本C": {"id": "fC", "type": 1, "options": []},
        "日期D": {"id": "fD", "type": 5, "options": []},
    }, "options": {}}
    task = {
        "id": "t1", "name": "联动测试",
        "base_url": "https://szlanyou.feishu.cn/base/YOUR_FEISHU_BASE_TOKEN"
                    "?table=tblbt94FOkP4EXAC&view=vew0iTB998",
        "table_name": "tblbt94FOkP4EXAC", "schema": SCH,
        "records": [{"name": "记录1", "values": {
            "文本A": {"mode": "manual", "kind": "text", "value": "A值"},
            "文本B": {"mode": "source", "kind": "text", "value": "BI · 调度压力峰值"},
            "文本C": {"mode": "skip", "kind": "text"},
            "日期D": {"mode": "today", "kind": "date"},
        }}],
    }
    dlg = m.TaskEditor(root, task)
    dlg.update()

    def states():
        out = {}
        for n in ("文本A", "文本B", "文本C"):
            w = dlg._rows[n]["widgets"]
            out[n] = (dlg._rows[n]["vars"]["mode"].get(),
                      str(w["entry"].cget("state")), str(w["cb"].cget("state")))
        wd = dlg._rows["日期D"]["widgets"]
        out["日期D"] = (dlg._rows["日期D"]["vars"]["mode"].get(),
                        str(wd["entry"].cget("state")), "")
        return out

    L.append("=== 打开时（A=自定义 B=指标 C=不填 D=今天）===")
    for k, v in states().items():
        L.append("  %-6s mode=%-7s entry=%-9s combobox=%s" % (k, v[0], v[1], v[2]))
    ok1 = (states()["文本A"][1] == "normal" and states()["文本A"][2] == "disabled"
           and states()["文本B"][1] == "disabled" and states()["文本B"][2] == "readonly"
           and states()["文本C"][1] == "disabled" and states()["文本C"][2] == "disabled"
           and states()["日期D"][1] == "disabled")
    L.append("  → %s" % ("✅ 各自状态正确" if ok1 else "❌ 状态不对"))

    # 把 A 改成「不填」→ 只影响 A
    dlg._rows["文本A"]["vars"]["mode"].set("skip")
    dlg.update()
    L.append("\n=== 把「文本A」改成不填 ===")
    for k, v in states().items():
        L.append("  %-6s mode=%-7s entry=%-9s combobox=%s" % (k, v[0], v[1], v[2]))
    ok2 = (states()["文本A"][1] == "disabled"
           and states()["文本B"][2] == "readonly"      # B 仍是可选指标
           and states()["文本B"][1] == "disabled")
    L.append("  → %s" % ("✅ A 变灰，B/C 不受影响" if ok2 else "❌ 联动串了"))

    # 把 B 改成「自定义」→ B 的输入框应可填、combobox 应变灰
    dlg._rows["文本B"]["vars"]["mode"].set("manual")
    dlg.update()
    L.append("\n=== 把「文本B」改成自定义 ===")
    for k, v in states().items():
        L.append("  %-6s mode=%-7s entry=%-9s combobox=%s" % (k, v[0], v[1], v[2]))
    ok3 = (states()["文本B"][1] == "normal" and states()["文本B"][2] == "disabled"
           and states()["文本A"][1] == "disabled"      # A 仍是不填
           and states()["文本C"][1] == "disabled")
    L.append("  → %s" % ("✅ B 可填、A/C 不受影响" if ok3 else "❌ 联动串了"))

    # 日期：改成「固定」→ 日期输入框可填
    dlg._rows["日期D"]["vars"]["mode"].set("fixed")
    dlg.update()
    L.append("\n=== 把「日期D」改成固定 ===")
    for k, v in states().items():
        L.append("  %-6s mode=%-7s entry=%s" % (k, v[0], v[1]))
    ok4 = states()["日期D"][1] == "normal"
    L.append("  → %s" % ("✅ 日期输入框可填" if ok4 else "❌ 日期联动不对"))

    L.append("\n%s" % ("ALL OK ✅" if (ok1 and ok2 and ok3 and ok4) else "❌ 有失败项"))
    root.destroy()
except Exception:
    import traceback
    L.append("❌ 异常:\n" + traceback.format_exc())

io.open(OUT, "w", encoding="utf-8").write("\n".join(L))
print("ok")
import os as _os
_os._exit(0)
