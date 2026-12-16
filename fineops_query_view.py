"""Read-only, template-independent results on the existing results page."""
import time
import tkinter as tk
import customtkinter as ctk

import fineops_query as query
from fineops_dialogs import show_metric_details
from fineops_ui import BORDER, CARD, FONT, PRIMARY, SUB, CheckBox, ComboBox, Entry, StateMixin, icon, label


class PeriodSwitch(StateMixin, ctk.CTkSegmentedButton):
    """Participate in the same task lock as the time inputs."""


def number(value, unit):
    if value is None:
        return "—"
    return f"{value:.4f}".rstrip("0").rstrip(".") + unit


class QueryPanel(ctk.CTkFrame):
    def __init__(self, parent, app):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.summary = tk.StringVar()
        self.note = tk.StringVar()
        self.duration = tk.StringVar(value="1h")
        self.step = tk.StringVar(value="自动")
        self.default_cpu = app.vars["cpu_window"].get()
        self.cpu = tk.StringVar(value=self.default_cpu)
        self.start_at = tk.StringVar()
        self.end_at = tk.StringVar()
        self.fixed_initialized = False
        self.result_status = None
        self.mode = tk.StringVar(value="最近")
        controls = ctk.CTkFrame(self, fg_color=CARD, corner_radius=8, border_width=1, border_color=BORDER)
        controls.pack(fill="x", pady=(0, 6))
        first = ctk.CTkFrame(controls, fg_color="transparent")
        first.pack(fill="x", padx=10, pady=(9, 6))
        self.period = PeriodSwitch(first, values=["最近", "起止时间"], variable=self.mode,
            selected_color=PRIMARY, selected_hover_color=PRIMARY, font=(FONT, 12), height=30, width=116)
        self.period.pack(side="left", padx=(0, 10))
        self.recent = ctk.CTkFrame(first, fg_color="transparent")
        self.fixed = ctk.CTkFrame(first, fg_color="transparent")
        duration = ComboBox(self.recent, textvariable=self.duration, width=105, height=32,
                            values=["15s", "1m", "5m", "15m", "30m", "1h", "6h", "24h", "7d"])
        duration.pack(side="left")
        label(self.recent, "15 秒至 7 天 · 截至查询时刻", 12, SUB).pack(side="left", padx=10)
        for col, variable in enumerate((self.start_at, self.end_at)):
            self.fixed.grid_columnconfigure(col * 2, weight=1, uniform="time")
            entry = Entry(self.fixed, textvariable=variable, width=100, height=32, font=(FONT, 12))
            entry.grid(row=0, column=col * 2, sticky="ew")
            app.inputs.append(entry)
        label(self.fixed, "至", 12, SUB).grid(row=0, column=1, padx=5)
        self.mode.trace_add("write", self.switch_time)
        self.switch_time()
        second = ctk.CTkFrame(controls, fg_color="transparent")
        second.pack(fill="x", padx=10, pady=(0, 9))
        label(second, "查询步长", 12, SUB).pack(side="left")
        step = ComboBox(second, textvariable=self.step, values=["自动", *query.STEPS], width=92, height=32)
        step.pack(side="left", padx=(6, 14))
        label(second, "CPU 平均窗口", 12, SUB).pack(side="left")
        cpu = ComboBox(second, textvariable=self.cpu, values=["30s", "1m", "2m", "5m", "15m", "30m", "1h"],
                       width=88, height=32)
        cpu.pack(side="left", padx=(6, 0))
        app.inputs.extend([self.period, duration, step, cpu])
        self.run_button = app.button(second, "立即查询", self.run, primary=True, width=108,
                                     height=33, image=icon("search", CARD, 16))
        self.run_button.pack(side="right")
        bottom = ctk.CTkFrame(self, fg_color="transparent")
        bottom.pack(side="bottom", fill="x", pady=(5, 0))
        self.detail_button = app.button(bottom, "指标详情", self.details, kind="quiet", track=False,
                                        width=88, height=28)
        self.detail_button.pack(side="right")
        self.only_issues = tk.BooleanVar(value=False)
        self.filter_button = CheckBox(bottom, text="仅需核对", variable=self.only_issues, width=100,
                                      command=self.render)
        self.filter_button.pack(side="right", padx=8)
        label(bottom, "", 11, SUB, textvariable=self.note, anchor="w").pack(side="left")
        box = ctk.CTkFrame(self, fg_color=CARD, corner_radius=8)
        box.pack(fill="both", expand=True)
        self.tree = app.make_tree(box, (("target", "对象", 119), ("name", "指标", 185),
            ("value", "峰值 / 分位", 98), ("avg", "平均", 94), ("points", "计算点", 67),
            ("status", "状态", 75)), column_fit="query")
        self.tree.tag_configure("issue", foreground="#9A5411", background="#FFF6E5")
        self.tree.tag_configure("stripe", background="#F7FAFC")
        self.tree.bind("<Double-1>", self.details)
        self.tree.bind("<Return>", self.details)
        self.empty = label(box, "暂无即时查询结果", 14, SUB)
        self.clear()
        for variable in (self.mode, self.duration, self.start_at, self.end_at, self.step, self.cpu,
                         *(app.vars[k] for k in ("host", "username", "password", "gc_percentile",
                                                 "conc_limit_bi", "conc_limit_fr"))):
            variable.trace_add("write", self.inputs_changed)
        app.vars["cpu_window"].trace_add("write", self.sync_cpu)

    def sync_cpu(self, *_):
        current = self.app.vars["cpu_window"].get()
        if self.cpu.get() == self.default_cpu:
            self.cpu.set(current)
        self.default_cpu = current

    def inputs_changed(self, *_):
        if self.rows:
            self.clear("参数已变化，请重新查询")
            if self.app.retry == self.retry and not self.app.controller.busy:
                self.app.retry_button.state(["disabled"])
                self.app.retry = None
                if self.app.status.get() == self.result_status:
                    self.app.status.set("即时查询参数已变化，请重新查询")

    def switch_time(self, *_):
        if self.mode.get() == "起止时间" and not self.fixed_initialized:
            self.fixed_initialized = True
            now = int(time.time())
            self.start_at.set(query.clock(now - 3600))
            self.end_at.set(query.clock(now))
        self.fixed.pack_forget()
        self.recent.pack_forget()
        active = self.recent if self.mode.get() == "最近" else self.fixed
        active.pack(side="left", fill="x", expand=True)

    def clear(self, message="暂无即时查询结果"):
        self.rows = []
        self.only_issues.set(False)
        self.filter_button.state(["disabled"])
        self.tree.delete(*self.tree.get_children())
        self.empty.configure(text=message)
        self.empty.place(relx=.5, rely=.55, anchor="center")
        self.detail_button.state(["disabled"])
        self.summary.set("BI 与 FR · 服务器和应用指标")
        self.note.set("常规最细 15 秒 · 并发 1 分钟 · 压力约 30 分钟")

    def render(self):
        self.tree.delete(*self.tree.get_children())
        for i, row in enumerate(self.rows):
            valid = row["status"] == "有效"
            if self.only_issues.get() and valid:
                continue
            tag = "issue" if not valid else "stripe" if i % 2 else ""
            name = row["metric"].removesuffix("使用率").replace("HTTP/HTTPS 线程数", "HTTP(S) 线程数")
            if name.startswith("2 分钟 GC"):
                name = "2 分钟 GC"
            self.tree.insert("", "end", iid=str(i), tags=(tag,), values=(
                row["target"], name, number(row.get("value"), row["unit"]),
                number(row.get("avg"), row["unit"]), row["count"], row["status"]))
        visible = self.tree.get_children()
        if visible:
            self.empty.place_forget()
            self.tree.selection_set(visible[0])
            self.tree.focus(visible[0])
            self.tree.yview_moveto(0)
            self.detail_button.state(["!disabled"])
        else:
            self.empty.configure(text="没有需核对的指标")
            self.empty.place(relx=.5, rely=.55, anchor="center")
            self.detail_button.state(["disabled"])

    def retry(self):
        self.app.select_results("即时查询")
        self.app.tabs.select(self.app.preview_tab)
        self.run()

    def run(self):
        app = self.app
        if app.controller.busy:
            return
        window = query.Window.parse(self.duration.get() if self.mode.get() == "最近" else None,
                                    self.start_at.get(), self.end_at.get(), self.step.get(), self.cpu.get())
        cfg = app.config_snapshot(cpu_window=window.cpu)
        demo = app.demo_sample if app.demo else None

        def work():
            if demo is not None:
                return query.demo_rows(demo)
            return query.query(app.core, app.core.FineOps(cfg).login(), window, cfg)

        def done(rows):
            self.rows = rows
            self.render()
            self.filter_button.state(["!disabled"])
            good = sum(r["status"] == "有效" for r in rows)
            failed = sum(r["status"] == "失败" for r in rows)
            prefix = "合成示例" if demo is not None else "查询结果"
            first, last = query.clock(window.start), query.clock(window.end)
            self.summary.set(f"{prefix} · {first} 至 {last[11:] if first[:10] == last[:10] else last}")
            self.note.set(f"{good}/{len(rows)} 项有效 · 步长 {window.step} · CPU {window.cpu}")
            if failed and demo is None:
                app.retry_button.state(["!disabled"])
                app.core.log(f"[即时查询] {failed} 项请求失败，可在指标详情查看原因")
            if failed == len(rows):
                app.status.set("即时查询全部失败 · 请查看指标详情或重试")
            else:
                app.status.set(f"{prefix} · {len(rows) - good} 项需核对" if good < len(rows) else f"{prefix} · 全部有效")
            self.result_status = app.status.get()

        if app.start("即时查询", work, done, self.retry):
            self.clear("正在查询…")

    def details(self, _event=None):
        selected = self.tree.selection()
        if not selected:
            self.note.set("请先选中一项指标")
            return
        row = self.rows[int(selected[0])]
        details = [self.summary.get(), f"来源：{row['source']} · {row['status']}",
                   f"统计值：{number(row.get('value'), row['unit'])}　平均：{number(row.get('avg'), row['unit'])}",
                   f"计算点：{row['count']}"]
        if "first" in row:
            details.append(f"首末点：{query.clock(row['first'])} 至 {query.clock(row['last'])}")
        if row.get("series", 0) > 1:
            details.append(f"返回 {row['series']} 条序列，其中 {row['incomplete']} 条有缺口。"
                           "点数按时间去重。统计值和平均值分别取各序列的最大值，可能来自不同序列。")
        if row["source"] == "Prometheus":
            details.append("计算点按查询步长生成，不能据此判断原始采样是否完整。")
        details.append(row["note"])
        show_metric_details(self.app, "\n\n".join(details), f"{row['target']} · {row['metric']}")
