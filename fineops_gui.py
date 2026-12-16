"""Desktop task orchestration. Network/file tasks stay off the Tk thread."""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
from pathlib import Path
import queue
import tkinter as tk
from tkinter import ttk, filedialog, scrolledtext
import fineops_messages as messagebox
import customtkinter as ctk
from fineops_views import Workspace
from fineops_runtime import VERSION, TaskController, data_dir, validate_config, redact, atomic_json


class App(Workspace, ctk.CTk):
    def destroy(self):
        messagebox.cancel_widget_callbacks(self)
        super().destroy()

    def __init__(self, core, demo=False):
        super().__init__()
        self.core, self.demo = core, demo
        self.demo_thresholds = None
        if demo:
            self.cfg = copy.deepcopy(core.DEFAULT_CONFIG)
            self.cfg.update(host="https://demo.invalid", username="demo", password="", feishu_tasks=[])
            self.tasks = []
        else:
            self.cfg = copy.deepcopy(core.load_config())
            self.tasks = core.load_tasks(self.cfg)
        self.controller = TaskController()
        self.logs = queue.Queue()
        core.log._queue = self.logs
        self.preview = self.sample = None
        self.preview_key = None
        self.result_file = ""
        self.retry = None
        self.closing = False
        self.actions, self.inputs, self.vars = [], [], {}
        self.title(f"FineOps 周报助手  {VERSION}" + (" · 演示数据" if demo else ""))
        self._style()
        scale = ctk.ScalingTracker.get_window_scaling(self)
        w = min(1120, round((self.winfo_screenwidth() - 70) / scale))
        h = min(620, round((self.winfo_screenheight() - 100) / scale))
        x, y = max(0,round((self.winfo_screenwidth()-w*scale)/2)), max(0,round((self.winfo_screenheight()-h*scale)/2)-25)
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.minsize(min(760,w), min(520,h))
        self._build()
        self.refresh_daily_history()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.after(80, self.poll)
        self.bind("<Control-s>", lambda _: self.save_settings())
        if demo:
            from fineops_demo import prepare_demo
            src, sample = prepare_demo(core)
            self.demo_sample = sample
            self.vars["src"].set(src)
            self.vars["out"].set(str(Path(src).with_name("演示周报输出.xlsx")))
            self.connection.set("演示模式 · 使用合成指标")
        core.log(f"FineOps {VERSION} 已启动。用户数据：{data_dir()}")

    def report_callback_exception(self, exc_type, value, traceback):
        self.core.log("[界面操作失败] " + redact(value))
        if not self.closing:
            messagebox.showerror("无法完成操作", redact(value), parent=self)

    def config_snapshot(self, credentials=True, *, cpu_window=None):
        cfg = copy.deepcopy(self.cfg)
        for key in ("host", "username", "password", "atrust_exe", "cpu_window"):
            cfg[key] = self.vars[key].get().strip() if key != "password" else self.vars[key].get()
        if cpu_window is not None:
            cfg["cpu_window"] = cpu_window
        for key in ("conc_limit_bi", "conc_limit_fr", "atrust_wait"):
            try: cfg[key] = int(self.vars[key].get())
            except ValueError:
                title={"conc_limit_bi":"BI 并发承载上限","conc_limit_fr":"FR 并发承载上限","boot_delay_min":"登录后延迟","atrust_wait":"网络恢复等待"}[key]
                raise ValueError(f"{title}须为整数")
        try: cfg["gc_percentile"] = float(self.vars["gc_percentile"].get())
        except ValueError: raise ValueError("GC 分位数须为 0 到 1 之间的数字")
        for key in ("host", "username", "password"):
            if not self.demo and "FINOPS_" + key.upper() in os.environ:
                cfg[key] = os.environ["FINOPS_" + key.upper()]
        cfg["remember_password"] = self.remember.get()
        cfg["feishu_tasks"] = copy.deepcopy(self.tasks)
        cfg.update({"last_" + k: self.vars[k].get() for k in ("src", "out", "start", "end")})
        self.core.register_secret(cfg.get("password")); self.core.register_secret(cfg.get("username"))
        if not self.demo: validate_config(cfg, credentials=credentials)
        return cfg

    def report_args(self):
        cfg = self.config_snapshot()
        src = self.vars["src"].get().strip(); out = self.vars["out"].get().strip()
        start, end = self.core.parse_week(src, self.vars["start"].get(), self.vars["end"].get())
        if not out:
            out = self.core.suggest_output(src, start, end); self.vars["out"].set(out)
        cfg["last_out"] = out
        self.core.validate_report_output(src, out)
        threshold = None
        if self.saved_thresholds.get():
            threshold = copy.deepcopy(self.demo_thresholds) if self.demo else self.core.load_saved_thresholds()
        if self.saved_thresholds.get() and not threshold: raise ValueError("没有可沿用的阈值快照，请采用模板阈值")
        key = json.dumps([cfg, src, out, str(start), str(end), threshold], sort_keys=True, ensure_ascii=False)
        return cfg, src, out, start, end, threshold, key

    def start(self, name, work, done=None, retry=None):
        if self.controller.busy: return False
        self.done_callback = done
        self.retry = retry
        if not self.controller.start(name, work): return False
        self.busy_states = [(w, w.instate(["disabled"])) for w in self.actions + self.inputs]
        for w in self.actions + self.inputs: w.state(["disabled"])
        self.cancel_button.state(["!disabled"]); self.retry_button.state(["disabled"])
        self.status.set(f"正在{name}… 可切换页面查看日志")
        self.progress.configure(mode="indeterminate"); self.progress.start()
        return True

    def poll(self):
        try:
            while True:
                line = self.logs.get_nowait()
                self.log_text.configure(state="normal")
                tag = "error" if any(x in line for x in ("失败", "错误")) else "warning" if any(x in line for x in ("警告", "缺失", "不完整")) else ""
                self.log_text.insert("end", line + "\n", tag)
                if int(self.log_text.index("end-1c").split(".")[0]) > 3000: self.log_text.delete("1.0", "501.0")
                if not self.log_text.tag_ranges("sel"):
                    self.log_text.see("end")
                self.log_text.configure(state="disabled")
        except queue.Empty: pass
        try:
            kind, name, value = self.controller.events.get_nowait()
        except queue.Empty: pass
        else:
            self.controller.finish(); self.progress.stop(); self.progress.configure(mode="determinate"); self.progress.set(0)
            for w, disabled in self.busy_states: w.state(["disabled"] if disabled else ["!disabled"])
            self.cancel_button.state(["disabled"])
            if name == "即时查询" and kind in ("error", "cancelled"):
                self.quick_panel.clear("查询已取消" if kind == "cancelled" else "查询失败，请查看运行记录")
            if kind == "error":
                self.status.set(f"{name}失败 · 详见日志" + ("，可重试" if self.retry else ""))
                self.core.log("[失败] " + value[1]); self.tabs.select(self.log_tab)
                self.retry_button.state(["!disabled"] if self.retry else ["disabled"])
                if not self.closing: messagebox.showerror(name + "失败", value[0], parent=self)
            elif kind == "cancelled":
                self.status.set("任务已取消 · 界面已恢复，可重新执行")
                self.core.log("[取消] " + name)
            else:
                self.status.set(name + "完成")
                if self.done_callback and not self.closing:
                    try: self.done_callback(value)
                    except Exception as ex:
                        self.core.log("[界面结果] " + str(ex)); messagebox.showerror("显示结果失败", redact(ex), parent=self)
            self.sync_result_actions()
            if self.closing: self.destroy(); return
        if self.winfo_exists(): self.after(80, self.poll)

    def cancel(self):
        self.controller.cancel(); self.cancel_button.state(["disabled"])
        self.status.set("正在取消 · 等待当前操作返回或超时后安全结束")

    def retry_task(self):
        if self.retry and not self.controller.busy: self.retry()

    def save_settings(self):
        if self.controller.busy: return
        self._save_settings(self.config_snapshot(credentials=False))

    def _save_settings(self, cfg):
        if self.demo:
            self.cfg = cfg
            self.status.set("演示设置仅本次有效，未写入正式配置")
            return
        if not self.core.save_config(cfg): raise RuntimeError("设置保存失败，详情见日志")
        self.cfg = cfg; self.status.set("设置已保存 · 密码按所选方式处理")

    def preflight(self):
        cfg, src, out, *unused = self.report_args()
        def work():
            info = self.core.validate_template(src)
            # Check directory writability with a disposable file, never touch output.
            import tempfile
            with tempfile.TemporaryFile(dir=Path(out).parent): pass
            if not self.demo:
                fo = self.core.FineOps(cfg).login(); fo.q("up")
                fo.project_id(next(iter(self.core.ENVS.values()))["group"])
            return info
        def done(info):
            self.connection.set("演示模式 · 模板与输出目录检查通过" if self.demo else "模板与登录/Prometheus/decision 检查通过")
            warnings = info.get("warnings") or []
            messagebox.showinfo("检查完成", "模板定位与输出目录检查通过。\n" + ("演示模式未连接业务平台。" if self.demo else "SkyWalking 将在采集时按实际区间检查。") + ("\n" + "\n".join(warnings) if warnings else ""), parent=self)
        self.start("检查配置与模板", work, done, self.preflight)

    def collect_report(self):
        args = self.report_args(); cfg, src, out, start, end, thr, key = args
        def work():
            self.core.validate_template(src)
            if self.demo:
                self.core.interruptible_wait(.3); data = copy.deepcopy(self.demo_sample)
            else:
                fo = self.core.FineOps(cfg).login()
                data = self.core.collect(fo, int(start.timestamp()), int(end.timestamp()),
                    {"BI": cfg["conc_limit_bi"], "FR": cfg["conc_limit_fr"]}, cfg["cpu_window"], cfg["gc_percentile"])
            return data, self.core.preview_report(src, data, thr, {"BI":cfg["conc_limit_bi"],"FR":cfg["conc_limit_fr"]})
        def done(value):
            self.sample, self.preview = value; self.preview_key = key; self.preview_args = args
            self.select_results("周报预览")
            rows = self.preview.get("rows", [])
            self.render_results()
            issues = list(dict.fromkeys(self.preview.get("warnings", [])))
            last = end.strftime("%m-%d" if start.year == end.year else "%Y-%m-%d")
            self.preview_status.set(f"{start:%Y-%m-%d} 至 {last} · {len(rows)} 项 · {len(issues)} 条提示")
            for issue in issues: self.core.log("[预览提示] " + str(issue))
            self.tabs.select(self.preview_tab); self.connection.set("采集已完成 · 请核对数据状态")
        self.start("采集并预览", work, done, self.collect_report)

    def show_detail(self, _=None):
        sel = self.tree.selection()
        if not sel or not self.preview: return
        row = self.preview["rows"][int(sel[0])]
        text = (f"{row.get('target', '')}  ·  {row.get('metric', '')}\n"
                f"来源：{row.get('source') or '未提供'}\n"
                f"判定规则：{row.get('basis') or '见模板阈值'}\n"
                f"单元格：{row.get('cell', '')}　预警：{row.get('warn', '—')}　扩容：{row.get('scale', '—')}")
        if row.get('reason'): text += "\n说明：" + str(row['reason'])
        if row.get('avg') is not None: text += f"\n平均：{row['avg']:.4g}{row.get('unit','')}　峰值：{row.get('value')} {row.get('unit','')}"
        if row.get('query'): text += "\n查询：" + str(row['query'])
        self.detail_text = text
        self.detail_summary.set(f"{row.get('target', '')} · {row.get('metric', '')}")

    def open_metric_detail(self):
        self.show_detail()
        if not self.detail_text: return
        from fineops_dialogs import show_metric_details
        return show_metric_details(self, self.detail_text)

    def generate(self):
        if self.result_mode.get() == "即时查询":
            raise ValueError("即时查询不生成 Excel，请切换至周报预览")
        if not self.preview or self.sample is None: raise ValueError("请先采集并查看预览")
        args = self.report_args()
        if args[-1] != self.preview_key: raise ValueError("配置、模板、统计期或输出位置已变化，请重新采集预览")
        cfg, src, out, start, end, thr, key = args
        warnings = self.preview.get("warnings") or []
        text = f"模板：{src}\n输出：{out}\n统计期：{start:%Y-%m-%d} 至 {end:%Y-%m-%d}（北京时间）\n\n"
        if Path(out).exists(): text += "目标已存在，将备份后覆盖。\n"
        if warnings or self.sample.get("issues"): text += "包含缺失/不完整数据，请核对预览与日志；缺失值留空。\n"
        if not messagebox.askyesno("确认生成 Excel", text + "\n按当前预览生成？", parent=self, confirm_text="生成 Excel"): return
        def work():
            real, eff = self.core.fill(src, out, self.sample, apply_thr=thr,
                conc={"BI":cfg["conc_limit_bi"],"FR":cfg["conc_limit_fr"]}, expected_signature=self.preview.get("template_signature"))
            if self.demo:
                self.demo_thresholds = copy.deepcopy(eff)
            else:
                self.core.save_thresholds(eff)
            return real
        def done(path):
            self.result_file = path
            self.preview_key = None  # double click cannot repeat a committed operation
            self.status.set("Excel 已生成 · 可点击「定位文件」")
            messagebox.showinfo("生成成功", f"文件名：{Path(path).name}\n\n点击「定位文件」打开所在位置。", parent=self, severity="success")
            if not self.demo and not self.core.save_config(cfg):
                self.status.set("Excel 已生成，但设置保存失败，详情见日志")
                return
            self.cfg = cfg
        self.start("生成 Excel", work, done)

    def daily(self):
        cfg = self.config_snapshot()
        if self.demo:
            self.status.set("演示模式：立即统计不调用真实接口"); return
        def done(result):
            self.refresh_daily_history()
            if result.failures:
                self.status.set(f"峰值统计部分完成 · {len(result.failures)} 个来源需核对")
                self.retry_button.state(["!disabled"])
                details = "\n".join(redact(item) for item in result.failures)
                messagebox.showwarning("峰值统计部分完成", "已保存可用数据。以下来源需核对，可重试。\n\n" + details, parent=self)
                return
            self.status.set("峰值统计完成 · 所有来源采样已保存")
            messagebox.showinfo("统计完成", "已按北京时间保存所有来源的采样点。双击峰值历史可查看各来源的时间范围和覆盖缺口。", parent=self)
        self.start("统计峰值", lambda: self.core.collect_daily(self.core.FineOps(cfg).login(), cfg), done, self.daily)

    def show_peak_schedule(self):
        from fineops_dialogs import show_peak_schedule
        return show_peak_schedule(self)

    def show_peak_history_details(self, event=None):
        from fineops_dialogs import show_peak_history_details
        selected=self.daily_history_tree.selection()
        if selected and self.history_stores:
            return show_peak_history_details(self,selected[0].removeprefix("history-"),self.history_stores)

    def test_connection(self):
        cfg = self.config_snapshot()
        if self.demo: self.connection.set("演示模式 · 不连接真实平台"); return
        def work():
            fo = self.core.FineOps(cfg).login(); results = []
            for label, fn in (("Prometheus",lambda: fo.q("up")),("decision-ops",lambda: fo.project_id(next(iter(self.core.ENVS.values()))["group"])),("SkyWalking",lambda: fo.user_count_peak(next(iter(self.core.ENVS.values()))["group"],int((dt.datetime.now().timestamp()-3600)*1000),int(dt.datetime.now().timestamp()*1000)))):
                self.core.check_cancelled()
                try:
                    result = fn(); results.append(f"{label}：可访问" + ("（未返回数据）" if not result or isinstance(result,dict) and result.get("empty") else ""))
                except self.core.TaskCancelled: raise
                except Exception as ex: results.append(f"{label}：失败 · {ex}")
            return results
        def done(lines):
            self.connection.set("连接检查完成 · " + ("存在接口失败" if any("失败" in x for x in lines) else "三类接口可访问"))
            messagebox.showinfo("连接检查", "\n".join(lines), parent=self)
        self.start("检查连接", work, done, self.test_connection)

    def pick_src(self):
        path = filedialog.askopenfilename(parent=self, title="选择周报模板", filetypes=[("Excel 工作簿", "*.xlsx")])
        if path:
            self.vars["src"].set(path)
            start, end = self.core.parse_week(path, self.vars["start"].get(), self.vars["end"].get())
            self.vars["out"].set(self.core.suggest_output(path,start,end))

    def pick_out(self):
        path = filedialog.asksaveasfilename(parent=self, title="选择输出位置", defaultextension=".xlsx", filetypes=[("Excel", "*.xlsx")], initialfile=Path(self.vars["out"].get() or "周报.xlsx").name)
        if path: self.vars["out"].set(path)

    def infer_period(self):
        s,e = self.core.parse_week(self.vars["src"].get(),None,None)
        self.vars["start"].set(f"{s:%Y-%m-%d}"); self.vars["end"].set(f"{e:%Y-%m-%d}")
        self.vars["out"].set(self.core.suggest_output(self.vars["src"].get(),s,e))

    def set_period(self, last_week=False):
        today=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
        end=today-dt.timedelta(days=today.weekday()+1) if last_week else today
        start=end-dt.timedelta(days=6)
        self.vars["start"].set(str(start));self.vars["end"].set(str(end))
        if self.vars["src"].get():
            self.vars["out"].set(self.core.suggest_output(self.vars["src"].get(),start,end))

    def pick_date(self,key):
        from fineops_dialogs import choose_date
        return choose_date(self,key)

    def edit_thresholds(self):
        from fineops_thresholds import open_editor
        open_editor(self)

    def pick_atrust(self):
        path = filedialog.askopenfilename(parent=self, title="选择 aTrust 程序或快捷方式", filetypes=[("程序或快捷方式", "*.exe *.lnk"),("所有文件", "*.*")])
        if path: self.vars["atrust_exe"].set(path)

    def open_output(self):
        path = Path(self.result_file or self.vars["out"].get() or data_dir())
        os.startfile(str(path if path.is_dir() else path.parent))

    def reveal_result(self):
        if not self.result_file or not Path(self.result_file).exists(): raise ValueError("尚未生成结果文件")
        import subprocess
        subprocess.Popen(["explorer.exe", "/select,", str(Path(self.result_file).resolve())])

    def refresh_tasks(self):
        selection = self.task_tree.selection()
        self.task_tree.delete(*self.task_tree.get_children())
        for task in self.tasks:
            self.task_tree.insert("", "end", iid=task["id"], values=(task.get("name"),task.get("table_name") or task.get("table_id"),len(task.get("records") or []),"是" if task.get("enabled") else "否"))
        if hasattr(self, "task_empty"):
            self._show_empty(self.task_tree, self.task_empty, not self.tasks)
        if selection and self.task_tree.exists(selection[0]):
            self.task_tree.selection_set(selection[0])
            self.task_tree.focus(selection[0])
            self.task_tree.see(selection[0])

    def selected_task(self):
        selection = self.task_tree.selection()
        if not selection: raise ValueError("请先选择一个飞书任务")
        return next(t for t in self.tasks if t["id"] == selection[0])

    def _save_tasks(self, tasks):
        if self.controller.busy:
            raise RuntimeError("请等当前操作完成后再修改飞书任务")
        cfg = self.config_snapshot(credentials=False)
        cfg["feishu_tasks"] = copy.deepcopy(tasks)
        self._save_settings(cfg)
        self.tasks = tasks
        self.refresh_tasks()

    def add_task(self):
        if self.demo: raise ValueError("演示模式不打开外部表格编辑器，请在正常模式配置飞书任务")
        dialog = self.core.TaskEditor(self); self.wait_window(dialog)
        if dialog.result:
            self._save_tasks([*self.tasks, dialog.result])

    def edit_task(self):
        if self.demo: raise ValueError("演示模式不打开外部表格编辑器，请在正常模式配置飞书任务")
        old = self.selected_task(); dialog = self.core.TaskEditor(self, copy.deepcopy(old)); self.wait_window(dialog)
        if dialog.result:
            self._save_tasks([dialog.result if item is old else item for item in self.tasks])

    def remove_task(self):
        task = self.selected_task()
        if messagebox.askyesno("移除本地任务", f"移除「{task.get('name')}」的本地配置？飞书记录不会因此删除。", parent=self, confirm_text="移除任务", danger=True):
            self._save_tasks([item for item in self.tasks if item is not task])

    def toggle_task(self):
        task = self.selected_task()
        updated = dict(task, enabled=not task.get("enabled"))
        self._save_tasks([updated if item is task else item for item in self.tasks])

    def pressures(self):
        # A report can cover a past week. Today's inspection must use today's
        # daily store; never substitute the peak from an arbitrary report period.
        return None

    def feishu_preview(self, selected=False):
        cfg = self.config_snapshot(credentials=False)
        ids = [self.selected_task()["id"]] if selected else None
        day = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
        preview = self.core.preview_inspection_web(cfg, day, pressures=self.pressures(), only_ids=ids)
        if not preview.get("rows"): raise ValueError("没有可执行的任务，请添加或启用任务")
        from fineops_dialogs import inspection_dialog, inspection_scope
        def commit(dialog):
            if self.demo: raise ValueError("演示模式不能提交飞书")
            scope, reason = inspection_scope(self.core,preview)
            if reason:
                messagebox.showwarning("暂不能提交",reason,parent=dialog)
                return
            if not messagebox.askyesno("确认写入飞书", f"{scope}\n\n确认向以上目标写入？",parent=dialog,confirm_text="写入飞书"): return
            dialog.destroy()
            self.start("填报飞书", lambda: self.core.push_inspection_web(cfg,day,pressures=self.pressures(),only_ids=ids,expected_preview=preview), lambda n: messagebox.showinfo("飞书执行结束", f"本次确认写入 {n} 条。已登记/待核对项请查看日志与台账。", parent=self))
        return inspection_dialog(self,preview,commit)

    def undo_feishu(self):
        if self.demo:
            self.status.set("演示模式不读取正式飞书台账")
            return
        cfg = self.config_snapshot(credentials=False); day = dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
        preview = self.core.preview_undo_inspection_web(day)
        from fineops_dialogs import inspection_dialog, inspection_scope
        def undo(dialog):
            scope, reason = inspection_scope(self.core, preview, undo=True)
            if reason:
                messagebox.showwarning("无法撤销", reason, parent=dialog)
                return
            if not messagebox.askyesno("确认删除飞书记录", f"{scope}\n\n将从上述原始目标删除记录，删除结果将写入日志。确认继续？",parent=dialog, confirm_text="确认删除", danger=True): return
            dialog.destroy(); self.start("撤销飞书登记",lambda:self.core.undo_inspection_web(cfg,day,expected_preview=preview),lambda n:messagebox.showinfo("撤销结束",f"删除结果：{n}，请核对日志。",parent=self))
        return inspection_dialog(self,preview,undo,undo=True)

    def check_feishu(self):
        cfg = self.config_snapshot(credentials=False)
        if self.demo: return
        selected = self.task_tree.selection()
        tasks = [t for t in self.tasks if not selected or t.get("id") == selected[0]]
        if not tasks: raise ValueError("请先添加一个有效的飞书任务")
        for task in tasks:
            self.core._feishu_target(task)
        def work():
            results = []
            for task in tasks:
                self.core.check_cancelled()
                local = copy.deepcopy(cfg)
                local["feishu_tasks"] = [copy.deepcopy(task)]
                state, msg = self.core.env_check_feishu(local, popup_if_logged_out=True, need=True)
                results.append((task.get("name") or task["id"], state, msg))
                if state == "logged_out": break  # 扫码由用户完成，不重复弹出其它租户。
            return results
        def done(results):
            lines = [f"{name}：{msg}" for name, _state, msg in results]
            self.status.set("飞书检查完成 · " + ("登录态正常" if all(s == "ok" for _n,s,_m in results) else "有目标需要处理"))
            messagebox.showinfo("飞书登录态", "\n\n".join(lines), parent=self)
        self.start("检查飞书登录态", work, done, self.check_feishu)

    def apply_peak_schedule(self, plan, enabled, window=None):
        import fineops_schedule
        if self.controller.busy: return False
        if self.demo: raise ValueError("演示模式只能预览定时设置，不会修改 Windows 任务")
        cfg=self.config_snapshot(credentials=enabled)
        cfg["peak_schedule"]=fineops_schedule.settings({"peak_schedule":plan})
        cfg["peak_schedule"]["once_completed"]=False
        cfg["autostart_enabled"]=enabled
        if enabled and not fineops_schedule.next_runs(cfg["peak_schedule"],1):
            raise ValueError("该计划没有未来运行时间，请检查日期和 Cron 年份")
        if enabled and not cfg.get("remember_password") and "FINOPS_PASSWORD" not in os.environ:
            raise ValueError("定时统计需要在连接与设置中勾选本机加密记住密码，或配置用户环境变量 FINOPS_PASSWORD")
        old=copy.deepcopy(self.cfg)
        def work():
            if enabled:
                ok,msg,mode=self.core.enable_autostart(cfg)
                cfg["autostart_mode"]=mode
            else:
                ok,msg=self.core.disable_autostart()
            if not ok:
                restored=self.core.enable_autostart(old)[0] if old.get("autostart_enabled") else self.core.disable_autostart()[0]
                raise RuntimeError(msg+("；已恢复原任务状态" if restored else "；请检查系统任务状态"))
            if not self.core.save_config(cfg):
                rollback=self.core.enable_autostart(old)[0] if old.get("autostart_enabled") else self.core.disable_autostart()[0]
                raise RuntimeError("配置保存失败；"+("已恢复原任务状态" if rollback else "恢复任务失败，请检查 Windows 任务状态"))
            if enabled:
                try:
                    self.core._launch_schedule_daemon()
                    msg += "；后台调度进程已启动"
                except Exception as ex:
                    self.core.log("[定时统计] 后台进程暂未启动，下次登录后可恢复：" + str(ex))
                    msg += "；后台进程暂未启动，下次 Windows 登录后可恢复"
            return msg
        def done(msg):
            self.cfg=cfg
            self.refresh_daily_history()
            if window and window.winfo_exists(): window.destroy()
            messagebox.showinfo("定时统计",msg,parent=self)
        return self.start("保存定时统计",work,done)

    def enable_auto(self):
        return self.show_peak_schedule()

    def disable_auto(self):
        return self.show_peak_schedule()

    def import_config(self):
        if self.controller.busy: return
        if self.demo:
            self.status.set("请在正常模式导入旧配置")
            return
        path=filedialog.askopenfilename(parent=self,title="导入旧配置（原文件保持不变）",filetypes=[("JSON配置","*.json")])
        if not path:return
        with open(path,encoding="utf-8") as f: cfg=json.load(f)
        if not isinstance(cfg,dict):raise ValueError("配置须为JSON对象")
        if "feishu_tasks" not in cfg:
            cfg["feishu_tasks"] = self.core.migrate_feishu_tasks(cfg)
        tasks = self.core._feishu_tasks_readonly(cfg)
        seen = set()
        for task in tasks:
            if not isinstance(task, dict) or not task.get("id") or task["id"] in seen:
                raise ValueError("导入的任务 ID 缺失或重复，请先修正旧配置")
            seen.add(task["id"])
            self.core._feishu_target(task)
            if not isinstance(task.get("records", []), list):
                raise ValueError("导入任务的 records 须为列表")
        cfg={**copy.deepcopy(self.core.DEFAULT_CONFIG),**cfg};cfg.pop("_config_error",None)
        cfg["feishu_tasks"] = tasks
        # 只迁移配置和已知 JSON；旧 profile 引用不会带入当前用户身份目录。
        cfg["feishu_web"] = copy.deepcopy(cfg.get("feishu_web") or {})
        cfg["feishu_web"].pop("profile", None)
        cfg["autostart_enabled"] = False
        if cfg.get("password_protected"):
            cfg["password"]=self.core.unprotect_secret(cfg["password_protected"])
        validate_config(cfg,credentials=False)
        states = []
        for name in ("pressure_store.json","user_count_store.json","feishu_ledger.json","thresholds.json"):
            old=Path(path).parent/name;new=Path(data_dir())/name
            if old.is_file() and not new.exists():
                with old.open(encoding="utf-8") as f: value=json.load(f)
                if not isinstance(value,dict):raise ValueError(f"旧文件 {name} 须为 JSON 对象，尚未迁移任何内容")
                states.append((new,value))
        task_lines = "\n".join(f"{t.get('name') or t['id']}：{t.get('base_url')}" for t in tasks) or "无飞书任务"
        notice = (f"来源：{path}\n目标：{data_dir()}\n\n将导入服务器、历史输入和以下任务目标：\n{task_lines}"
                  f"\n\n仅补入尚不存在的历史文件：{', '.join(p.name for p,_v in states) or '无'}"
                  "\n密码默认仅供本次会话；如需保存，请在导入后重新勾选加密保存。"
                  "\n自启动需在本机重新启用。旧文件保持原样，不复制浏览器登录态。")
        if not messagebox.askyesno("确认迁移配置",notice,parent=self,confirm_text="迁移配置"):return
        cfg["remember_password"] = False
        cfg.pop("password_protected", None)
        for key in ("host", "username", "password"):
            if "FINOPS_" + key.upper() in os.environ:
                cfg[key] = os.environ["FINOPS_" + key.upper()]
        self.core.register_secret(cfg.get("password"))
        self.core.register_secret(cfg.get("username"))
        self._save_settings(cfg)
        for key,var in self.vars.items():
            value=cfg.get(key,cfg.get("last_"+key))
            if value is not None:var.set(str(value))
        self.remember.set(False)
        self.tasks = copy.deepcopy(tasks)
        self.task_tree.selection_remove(*self.task_tree.selection())
        self.refresh_tasks()
        self.preview = self.sample = self.preview_key = self.preview_args = None
        self.result_file = ""
        self.retry = None
        self.retry_button.state(["disabled"])
        self.connection.set("连接尚未检查")
        self.preview_status.set("配置已导入，请重新采集预览。")
        self.quick_panel.clear()
        self.quick_panel.cpu.set(self.vars["cpu_window"].get())
        self.result_filter.set("全部指标")
        self.result_search.set("")  # Triggers render_results with the new, empty preview.
        for new, value in states:
            try:
                if not new.exists(): atomic_json(new, value)
            except (OSError, ValueError) as exc:
                raise RuntimeError(f"配置已导入，但历史文件 {new.name} 迁移失败，请重试导入。{exc}") from exc
        self.refresh_daily_history()
        self.status.set("旧配置与未存在的历史台账已迁移")

    def detect_atrust(self):
        cfg=self.config_snapshot(credentials=False)
        def done(result):
            path,how=result
            if path:self.vars["atrust_exe"].set(path)
            messagebox.showinfo("aTrust",f"{how}\n{path or '未找到，请手动选择'}",parent=self)
        self.start("查找 aTrust",lambda:self.core.find_atrust(cfg,save=False),done)

    def shortcut(self):
        if self.demo:return
        self.start("创建快捷方式",self.core.create_desktop_shortcut,lambda result:messagebox.showinfo("快捷方式",str(result[1]),parent=self))

    def reset_log_search(self, *_):
        self.log_text.tag_remove("sel", "1.0", "end")
        self.log_feedback.set("")

    def find_log(self):
        text=self.log_filter.get()
        if not text:
            self.log_text.tag_remove("sel","1.0","end")
            self.log_feedback.set("请输入日志关键词")
            return
        start=self.log_text.index("sel.last") if self.log_text.tag_ranges("sel") else "1.0"
        pos=self.log_text.search(text,start,stopindex="end",nocase=True) or self.log_text.search(text,"1.0",stopindex="end",nocase=True)
        self.log_text.tag_remove("sel","1.0","end")
        self.log_feedback.set("已定位匹配日志" if pos else "未找到匹配日志")
        if pos:
            self.log_text.tag_add("sel",pos,f"{pos}+{len(text)}c");self.log_text.see(pos)

    def export_log(self):
        path=filedialog.asksaveasfilename(parent=self,title="导出脱敏日志",defaultextension=".log",initialfile="FineOps诊断.log")
        if path:Path(path).write_text(redact(self.log_text.get("1.0","end")),encoding="utf-8")

    def close(self):
        if self.controller.busy:
            if not messagebox.askyesno("任务仍在执行","取消任务并在当前请求结束后关闭？已确认完成的文件/飞书写入不会回滚。",parent=self,confirm_text="取消并关闭"):return
            self.closing=True;self.cancel();return
        self.core.log._queue=None
        self.destroy()


def launch(core, demo=False):
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError,OSError): pass
    App(core,demo=demo).mainloop()
