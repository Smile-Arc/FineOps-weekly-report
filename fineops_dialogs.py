"""Readable, consistently styled previews and local settings dialogs."""
from __future__ import annotations

import calendar
import copy
import datetime as dt
import re
import tkinter as tk
import fineops_messages as messagebox
from fineops_messages import ModalWindow
import customtkinter as ctk
from fineops_ui import BG,CARD,TEXT,SUB,PRIMARY,SOFT,FONT,Button,Entry,CheckBox,ComboBox,label,card,text_area


def dialog(app,title,width=820,height=620):
    return ModalWindow(app,title,width,height)


def show_metric_details(app, text, title="指标详情"):
    window=dialog(app,title + " · 来源与判定依据",780,490)
    label(window,title,22,bold=True).pack(anchor="w",padx=24,pady=(22,12))
    footer=ctk.CTkFrame(window,fg_color="transparent")
    footer.pack(side="bottom",fill="x",padx=24,pady=(12,18))
    Button(footer,"关闭",window.destroy,width=90).pack(side="right")
    frame,body=text_area(window)
    frame.pack(fill="both",expand=True,padx=24)
    body.insert("1.0",text); body.configure(state="disabled")
    return window


def show_peak_history_details(app, day, stores):
    import fineops_peaks as peaks
    def clock(value):
        try:
            stamp = dt.datetime.fromisoformat(str(value))
            if stamp.tzinfo:
                stamp = stamp.astimezone(dt.timezone(dt.timedelta(hours=8)))
            return stamp.strftime("%H:%M:%S" if stamp.date().isoformat() == day else "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return str(value or "未知")
    lines=[f"{day} · 北京时间 UTC+08:00", "以下范围来自实际采样时间，不等同于连续监测。不同来源分别核对。"]
    for name, store in zip(("调度压力", "并发用户"), stores):
        for env in ("BI", "FR"):
            lines.append(f"\n{name} / {env}")
            entry=(store.get(day) or {}).get(env)
            coverage=peaks.describe_day(store,day,env)
            if coverage:
                lines.extend((f"实际采样：{clock(coverage['first'])} 至 {clock(coverage['last'])}",
                              f"峰值：{coverage['max']}；发生时间：{clock(coverage['peak_at'])}",
                              f"去重后 {coverage['samples']} 点；超过采样容差的缺口 {len(coverage['gaps'])} 段"))
                for start,end in coverage['gaps'][:30]: lines.append(f"  {clock(start)} 至 {clock(end)}")
                if len(coverage['gaps'])>30: lines.append("  其余缺口保留在本机样本中")
                if isinstance(entry,dict) and entry.get('legacy'):
                    lines.append("另有旧式累计保留；未混入精确日采样峰值。")
            elif entry is not None:
                value, collected=app.core._store_entry({env:entry},env)
                lines.append(f"旧式峰值：{value}；采集时刻：{clock(collected)}")
                lines.append("无原始时间点，统计范围未核实，不能证明覆盖一整天。")
            else: lines.append("无有效采样。")
    return show_metric_details(app,"\n".join(lines), "峰值历史详情")


_CRON_FIELDS = ("秒", "分", "时", "日", "月", "周", "年")
_CRON_EXAMPLES = ("0,30", "0,15,30,45", "9,18", "1,15", "1,7", "1-5", "2027")
_CRON_RANGES = ("0–59", "0–59", "0–23", "1–31", "1–12", "0–6（周日为 0）", "1970–2099")


def _cron_field_editor(parent, specification):
    """Edit individual fields while preserving the rest of the expression."""
    frame = ctk.CTkFrame(parent, fg_color=BG)
    selected = tk.StringVar(value="秒")
    field_nav = ctk.CTkSegmentedButton(frame, values=list(_CRON_FIELDS), variable=selected,
                                      font=(FONT, 12), selected_color=PRIMARY)
    field_nav.pack(fill="x", padx=10, pady=(8, 5))
    hint = tk.StringVar()
    label(frame, "", 11, SUB, textvariable=hint, anchor="w").pack(fill="x", padx=12)
    row = ctk.CTkFrame(frame, fg_color="transparent")
    row.pack(fill="x", padx=10, pady=(5, 9))
    rule = tk.StringVar(value="每个")
    rules = ["每个", "指定值", "连续范围", "按步长", "自定义"]
    rule_box = ComboBox(row, values=rules, variable=rule, state="readonly", width=104, height=32)
    rule_box.pack(side="left", padx=(0, 6))
    value = tk.StringVar()
    value_entry = Entry(row, textvariable=value, width=100, height=32)
    apply = Button(row, "应用字段", None, width=85, height=32)
    apply.pack(side="right")
    value_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))

    def read_fields():
        fields = specification.get().split()
        if len(fields) == 5:
            return ['0', *fields, '*'], 5
        if len(fields) == 6:
            return [*fields, '*'], 6
        if len(fields) == 7:
            return fields, 7
        return None, 0

    def refresh(*_):
        index = _CRON_FIELDS.index(selected.get())
        fields, _ = read_fields()
        hint.set(f"{selected.get()} · {_CRON_RANGES[index]} · 示例 {_CRON_EXAMPLES[index]}" if fields else
                 "请先输入 5、6 或 7 段表达式，或选用快速模板。")
        apply.configure(state="normal" if fields else "disabled")
        rule_box.configure(state="readonly" if fields else "disabled")
        current = fields[index] if fields else "*"
        if current == "*":
            kind, argument = "每个", ""
        elif re.fullmatch(r"[0-9]+(,[0-9]+)*", current):
            kind, argument = "指定值", current
        elif re.fullmatch(r"[0-9]+-[0-9]+", current):
            kind, argument = "连续范围", current
        elif re.fullmatch(r"\*/[0-9]+", current):
            kind, argument = "按步长", current[2:]
        else:
            kind, argument = "自定义", current
        rule.set(kind)
        value.set(argument)

    def on_rule(*_):
        value_entry.configure(state="disabled" if rule.get() == "每个" else "normal")

    def apply_field():
        fields, count = read_fields()
        if not fields:
            return
        index = _CRON_FIELDS.index(selected.get())
        argument = value.get().strip()
        kind = rule.get()
        patterns = {"指定值": r"[0-9]+(,[0-9]+)*", "连续范围": r"[0-9]+-[0-9]+",
                    "按步长": r"[1-9][0-9]*", "自定义": r"\S+"}
        if kind in patterns and not re.fullmatch(patterns[kind], argument):
            examples = {"指定值": "输入一个数字或以逗号分隔的数字", "连续范围": "请输入形如 1-5 的范围",
                        "按步长": "请输入大于零的步长", "自定义": "请输入一个不含空格的字段"}
            hint.set(examples[kind])
            return
        candidate = "*" if kind == "每个" else f"*/{argument}" if kind == "按步长" else argument
        if candidate == fields[index]:
            return
        fields[index] = candidate
        if index == 6:
            count = 7
        elif index == 0:
            count = max(count, 6)
        updated = {5: fields[1:6], 6: fields[:6], 7: fields}[count]
        # Validate against the same parser used by the actual scheduled job.
        from fineops_schedule import cron_trigger
        try:
            cron_trigger(" ".join(updated))
        except ValueError as exc:
            hint.set(str(exc).splitlines()[0])
            return
        specification.set(" ".join(updated))

    apply.configure(command=apply_field)
    value_entry.bind("<Return>", lambda _: apply_field())
    rule.trace_add("write", on_rule)
    selected.trace_add("write", refresh)
    specification.trace_add("write", refresh)
    refresh()
    frame.field_tab = selected
    frame.rule = rule
    frame.field_value = value
    frame.apply_field = apply
    frame.hint = hint
    return frame


def show_peak_schedule(app):
    import fineops_schedule

    plan = fineops_schedule.settings(app.cfg)
    window = dialog(app, "峰值统计 · 定时设置", 720, 700)
    window.minsize(520, 470)
    label(window, "定时峰值统计", 22, bold=True).pack(anchor="w", padx=24, pady=(18, 4))
    state = tk.StringVar(value="已启用 · 登录后自动运行" if app.cfg.get("autostart_enabled") else "未启用")
    label(window, "", 12, SUB, textvariable=state, wraplength=590, justify="left").pack(fill="x", padx=24, pady=(0, 8))
    footer = ctk.CTkFrame(window, fg_color=CARD, corner_radius=0)
    footer.pack(side="bottom", fill="x")
    error = tk.StringVar()
    error_label = label(footer, "", 12, "#BA5048", textvariable=error, wraplength=450, justify="left")
    error_label.pack(fill="x", padx=20, pady=(5, 0))
    footer.bind("<Configure>", lambda event: error_label.configure(wraplength=max(
        240, int(event.width / ctk.ScalingTracker.get_widget_scaling(footer)) - 40)), add="+")
    buttons = ctk.CTkFrame(footer, fg_color="transparent")
    buttons.pack(fill="x", padx=20, pady=(5, 12))
    Button(buttons, "关闭", window.destroy, width=76).pack(side="left")
    scroll = ctk.CTkScrollableFrame(window, fg_color=BG, corner_radius=0)
    scroll.pack(fill="both", expand=True, padx=18, pady=(0, 8))

    enabled = tk.BooleanVar(value=app.cfg.get("autostart_enabled", False))
    CheckBox(scroll, text="启用定时统计 · 登录 Windows 后后台运行", variable=enabled).pack(anchor="w", padx=8, pady=(4, 10))
    frame, body = card(scroll, "运行计划", "以下时间均为北京时间（UTC+08:00）。")
    frame.pack(fill="x", pady=(0, 8))
    mode_names = {"单次": "once", "固定间隔": "interval", "Cron": "cron"}
    mode = tk.StringVar(value=plan["mode"])
    mode_display = tk.StringVar(value=next(name for name, key in mode_names.items() if key == mode.get()))
    modes = ctk.CTkSegmentedButton(body, values=list(mode_names), variable=mode_display,
                                  font=(FONT, 12), selected_color=PRIMARY)
    modes.pack(fill="x", pady=(0, 8))
    specification = tk.StringVar(value=plan["spec"])
    fields = {"spec": specification}
    field_label = tk.StringVar()
    label(body, "", 12, SUB, textvariable=field_label, anchor="w").pack(fill="x", pady=(0, 3))
    Entry(body, textvariable=specification, height=34).pack(fill="x")
    help_text = tk.StringVar()
    help_label = label(body, "", 11, SUB, textvariable=help_text, justify="left", wraplength=400)
    help_label.pack(fill="x", pady=(4, 3))
    body.bind("<Configure>", lambda event: help_label.configure(wraplength=max(
        240, int(event.width / ctk.ScalingTracker.get_widget_scaling(body)) - 4)), add="+")
    presets = ctk.CTkFrame(body, fg_color="transparent")
    for title, expression in (("每小时", "0 * * * *"), ("每天 09:00", "0 9 * * *"),
                              ("工作日 09:00", "0 9 * * 1-5")):
        Button(presets, title, lambda expr=expression: specification.set(expr),
               width=82, height=29).pack(side="left", padx=(0, 5))
    editor = _cron_field_editor(body, specification)
    preview_row = ctk.CTkFrame(body, fg_color=BG)
    preview_row.pack(fill="x", pady=(5, 0))
    label(preview_row, "未来运行时间（最多 5 次）", 12, SUB, bold=True).pack(anchor="w", padx=10, pady=(6, 0))
    next_text = tk.StringVar()
    label(preview_row, "", 12, PRIMARY, textvariable=next_text, anchor="w", justify="left").pack(fill="x", padx=10, pady=(0, 6))

    advanced_toggle = Button(scroll, "展开补采与重试", None, width=135, height=31, kind="quiet")
    advanced_toggle.pack(anchor="w")
    advanced, advanced_body = card(scroll, "补采与重试", "休眠、断网或来源过期会影响实际采样。")
    catch_up = tk.BooleanVar(value=plan["catch_up"])
    flags = {"catch_up": catch_up}
    CheckBox(advanced_body, text="补跑错过不超过 24 小时的任务", variable=catch_up).pack(anchor="w", pady=(0, 8))
    for key, title in (("lookback_hours", "并发历史补采（24–168 小时）"),
                       ("retry_count", "失败重试次数（0–5）"),
                       ("retry_min", "重试间隔（1–60 分钟）")):
        row = ctk.CTkFrame(advanced_body, fg_color="transparent")
        row.pack(fill="x", pady=(0, 6))
        label(row, title, 12, SUB).pack(side="left")
        fields[key] = tk.StringVar(value=str(plan[key]))
        Entry(row, textvariable=fields[key], width=90, height=32).pack(side="right")

    def toggle_advanced():
        if advanced.winfo_manager():
            advanced.pack_forget()
            advanced_toggle.configure(text="展开补采与重试")
        else:
            advanced.pack(fill="x", pady=(5, 0))
            advanced_toggle.configure(text="收起补采与重试")

    advanced_toggle.configure(command=toggle_advanced)

    def read_plan():
        values = {key: value.get() for key, value in fields.items()}
        values.update(mode=mode.get(), catch_up=catch_up.get(), once_completed=False)
        return fineops_schedule.settings({"peak_schedule": values})

    def preview(*_):
        try:
            runs = fineops_schedule.next_runs(read_plan(), 5)
            next_text.set("\n".join(item.strftime("%Y-%m-%d %H:%M:%S") for item in runs))
            error.set("")
        except ValueError as exc:
            next_text.set("校验通过后显示")
            error.set(str(exc))

    drafts = {"interval": "3600", "cron": "0 9 * * 1-5", plan["mode"]: plan["spec"]}
    definitions = {
        "once": ("运行日期和时间", "格式 YYYY-MM-DD HH:MM:SS"),
        "interval": ("每隔多少秒", "例如 3600 表示每小时运行一次。"),
        "cron": ("Cron 表达式", "5 段分时日月周，6 段首加秒，7 段末加年。日与周同时限定时任一匹配。"),
    }

    def update_mode(*_):
        current = mode_names[mode_display.get()]
        if current != mode.get():
            drafts[mode.get()] = specification.get()
            mode.set(current)
            if current not in drafts:
                drafts[current] = (dt.datetime.now(fineops_schedule.TZ)+dt.timedelta(minutes=5)).strftime("%Y-%m-%d %H:%M:%S")
            specification.set(drafts[current])
        title, hint = definitions[current]
        field_label.set(title)
        help_text.set(hint)
        if current == "cron":
            presets.pack(fill="x", before=preview_row, pady=(3, 2))
            editor.pack(fill="x", before=preview_row, pady=(3, 4))
        else:
            presets.pack_forget()
            editor.pack_forget()
        preview()

    for value in fields.values():
        value.trace_add("write", preview)
    catch_up.trace_add("write", preview)
    mode_display.trace_add("write", update_mode)
    update_mode()

    def save():
        try:
            new = read_plan()
            if enabled.get():
                fineops_schedule.next_runs(new, 1)
            app.apply_peak_schedule(new, enabled.get(), window)
        except ValueError as exc:
            error.set(str(exc))

    save_button = Button(buttons, "保存并应用", save, kind="primary", width=120)
    save_button.pack(side="right")

    def inspect():
        if app.demo:
            state.set("演示模式 · 不查询或修改系统任务")
            return
        app.start("检查定时任务", app.core.peak_task_status, lambda value: state.set(value))

    check_button = Button(buttons, "检查任务", inspect, width=94)
    check_button.pack(side="right", padx=8)
    if app.demo:
        state.set("演示模式 · 仅预览，不查询或修改 Windows 任务")
        save_button.state(["disabled"])
        check_button.state(["disabled"])
    window.schedule_fields = fields
    window.schedule_flags = flags
    window.schedule_enabled = enabled
    window.save_button = save_button
    window.schedule_error = error
    window.schedule_footer = footer
    window.schedule_mode = mode
    window.schedule_mode_display = mode_display
    window.schedule_preview = next_text
    window.cron_editor = editor
    return window


def choose_date(app,key):
    try: initial=dt.date.fromisoformat(app.vars[key].get())
    except ValueError: initial=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).date()
    window=dialog(app,"选择统计日期",342,342); window.minsize(310,310); window.resizable(False,False)
    window.configure(fg_color=CARD)
    year,month=initial.year,initial.month
    header=ctk.CTkFrame(window,fg_color="transparent"); header.pack(fill="x",padx=18,pady=(20,12))
    title=label(header,"",16,bold=True)
    def shift(delta):
        nonlocal year,month
        index=year*12+month-1+delta; year,month=divmod(index,12); month+=1; draw()
    Button(header,"‹",lambda:shift(-1),kind="quiet",width=32,height=30).pack(side="left")
    Button(header,"›",lambda:shift(1),kind="quiet",width=32,height=30).pack(side="right")
    title.pack(expand=True)
    body=ctk.CTkFrame(window,fg_color="transparent"); body.pack(fill="both",expand=True,padx=18,pady=(0,15))
    def choose(day): app.vars[key].set(f"{year:04d}-{month:02d}-{day:02d}"); window.destroy()
    def draw():
        title.configure(text=f"{year} 年 {month} 月")
        for widget in body.winfo_children(): widget.destroy()
        for col,text in enumerate("一二三四五六日"):
            body.grid_columnconfigure(col,weight=1)
            label(body,text,12,SUB,anchor="center").grid(row=0,column=col,pady=(0,6))
        for row,week in enumerate(calendar.monthcalendar(year,month),1):
            for col,day in enumerate(week):
                if day:
                    b=Button(body,str(day),lambda d=day:choose(d),kind="primary" if dt.date(year,month,day)==initial else "quiet",width=34,height=32)
                    b.grid(row=row,column=col,padx=2,pady=2,sticky="ew")
    draw()
    return window


def show_threshold_editor(app,data):
    from fineops_thresholds import SERVER_LABELS, save_snapshot, validate_snapshot
    window=dialog(app,"阈值设置 · 仅本次演示" if app.demo else "阈值设置 · 本机快照",900,700)
    label(window,"阈值设置",22,bold=True).pack(anchor="w",padx=24,pady=(22,4))
    label(window,"保存仅本次演示有效，模板保持原样。" if app.demo else "保存后用于下次采集，模板保持原样。",12,SUB).pack(anchor="w",padx=24,pady=(0,6))
    footer=ctk.CTkFrame(window,fg_color=CARD,corner_radius=0); footer.pack(side="bottom",fill="x")
    error_var=tk.StringVar()
    error_label=label(footer,"",12,"#BA5048",textvariable=error_var,wraplength=290,justify="left")
    buttons=ctk.CTkFrame(footer,fg_color="transparent"); buttons.pack(fill="x",padx=24,pady=(6,16))
    Button(buttons,"关闭 / 不保存",window.destroy,width=116).pack(side="left")
    scroll=ctk.CTkScrollableFrame(window,fg_color=BG,corner_radius=0)
    scroll.pack(fill="both",expand=True,padx=18,pady=(0,16))
    scroll.grid_columnconfigure(0,weight=1)
    snapshot=data['thresholds']; fields={}
    frame,body=card(scroll,"服务器规则",f"来源：{data['source']}。保留严格大于及原有 AND / OR 关系。")
    frame.grid(row=0,column=0,sticky="ew",pady=(0,14))
    groups=[]
    def field(parent,key,title,value,height):
        group=ctk.CTkFrame(parent,fg_color="transparent",width=1)
        label(group,title,12,PRIMARY,True,wraplength=210,justify="left").pack(fill="x")
        editor=ctk.CTkTextbox(group,width=10,height=height,font=(FONT,13),fg_color="#F8FAFB",
                              text_color=TEXT,border_width=1,border_color="#CAD6DA",corner_radius=8,wrap="word")
        editor.insert("1.0",value)
        editor.pack(fill="x",pady=(2,8))
        fields[key]=editor
        return group
    for row,(key,name) in enumerate(SERVER_LABELS.items()):
        field(body,('header',key),name,snapshot['header'][key],62).grid(row=row,column=0,sticky="ew")
    frame,body=card(scroll,"应用指标","分别设置 BI 与 FR。每项保留预警阈值，可另设扩容阈值。")
    frame.grid(row=1,column=0,sticky="ew")
    for name,pair in snapshot['notes'].items():
        for index,value in enumerate(pair):
            title=f"{('BI','FR')[index]} · {name}"
            groups.append(field(body,('notes',name,index),title,value,76))
    def layout(event=None):
        wide=bool(event and event.width >= 500*ctk.ScalingTracker.get_widget_scaling(body))
        if getattr(window,"threshold_wide",None)==wide: return
        window.threshold_wide=wide
        body.grid_columnconfigure(0,weight=1,uniform="rules")
        body.grid_columnconfigure(1,weight=int(wide),uniform="rules" if wide else "")
        for i,group in enumerate(groups):
            row,col=divmod(i,2 if wide else 1)
            group.grid(row=row,column=col,sticky="ew",padx=4 if wide else 0)
    layout()
    body.bind("<Configure>",layout,add="+")
    window.threshold_fields=fields
    window.threshold_scroll=scroll
    def save():
        edited=copy.deepcopy(snapshot)
        for key,editor in fields.items():
            value=editor.get('1.0','end-1c')
            if key[0]=='header': edited['header'][key[1]]=value
            else: edited['notes'][key[1]][key[2]]=value
        try:
            if app.demo:
                app.demo_thresholds = validate_snapshot(app.core, edited)
            else:
                save_snapshot(app.core, edited)
        except Exception as exc:
            error_var.set(str(exc))
            error_label.pack(fill="x",padx=18,pady=4,after=buttons)
            return
        app.saved_thresholds.set(True); app.preview_key=None
        if app.demo:
            app.status.set("阈值仅本次演示有效，请重新采集预览")
            window.destroy()
            return
        app.status.set('已保存本机阈值快照，请重新采集预览')
        app.core.log('[阈值] 已保存本机快照；未修改 Excel 模板，请重新采集预览')
        window.destroy()
        messagebox.showinfo('阈值快照已保存','下次采集将沿用本机快照，请核对预览中的判定依据。',parent=app)
    Button(buttons,'保存阈值快照',save,kind='primary',width=132).pack(side='right')
    return window


def inspection_text(preview,undo=False):
    """Human-readable targets and values; internal record keys stay in the ledger."""
    lines=[f"日期：{preview.get('date') or preview.get('day') or '今天'}",'']
    for index,row in enumerate(preview.get('rows',[]),1):
        target=row.get('target') or row.get('base_url') or ''
        if isinstance(target,dict): target=target.get('url') or target.get('base_url') or ''
        lines.extend([f"{index:02d}  {row.get('task_name') or row.get('task_id') or '任务'} · {row.get('record_name') or row.get('name') or '记录'}",
                      f"目标：{target}"])
        if row.get('table_id'): lines.append(f"目标表：{row['table_id']}")
        if undo: lines.append(f"记录 ID：{row.get('record_id') or row.get('recordId') or '见台账'}")
        for name,cell in (row.get('fields') or row.get('cells') or {}).items():
            value=cell.get('value') if isinstance(cell,dict) else cell
            if isinstance(cell,dict) and cell.get('kind')=='date' and isinstance(value,(int,float)):
                value=dt.datetime.fromtimestamp(value/1000,dt.timezone(dt.timedelta(hours=8))).strftime('%Y-%m-%d')
            lines.append(f"  {name}：{value if value is not None else '缺失，尚不可提交'}")
        if row.get('missing'): lines.append('待处理：'+'、'.join(str(x) for x in row['missing']))
        if row.get('status'): lines.append('登记状态：'+str(row['status']))
        elif row.get('state'): lines.append('登记状态：'+{'confirmed':'已确认登记','unknown':'结果待核对','pending':'提交待核对','deleting':'删除待核对'}.get(row['state'],str(row['state'])))
        lines.extend(['','─'*48,''])
    return '\n'.join(lines)


def inspection_scope(core, preview, undo=False):
    rows = preview.get("rows", [])
    pending = rows if undo else [r for r in rows if r.get("status") == "待填报"]
    reasons = []
    if not rows:
        reasons.append("没有记录")
    elif undo:
        try:
            core.validate_undo_rows(rows)
        except RuntimeError as exc:
            reasons.append(str(exc))
    else:
        if any(not r.get("table_id") for r in pending):
            reasons.append("目标表待核对")
        if any(r.get("missing") for r in rows):
            reasons.append("字段缺失，请补齐后重新预览")
        if any(r.get("status") not in ("待填报", "今日已登记") for r in rows):
            reasons.append("登记状态待核对")
        if not reasons and not pending:
            reasons.append("今日已全部登记")
    targets = {}
    for row in pending or rows:
        target = row.get("target")
        table = target.get("table_id") if isinstance(target, dict) else row.get("table_id")
        name = table or "目标表待核对"
        targets[name] = targets.get(name, 0) + 1
    scope = "、".join(f"{name}（{n} 条）" for name,n in targets.items())
    action = "撤销" if undo else "提交"
    summary = f"{preview.get('date', '今天')} · 待{action} {len(pending)} 条 · {scope}"
    return summary, "，".join(reasons)


def inspection_dialog(app,preview,commit,undo=False):
    window=dialog(app,'撤销登记预览' if undo else '飞书填报预览')
    window.minsize(420, 340)
    summary,reason=inspection_scope(app.core,preview,undo)
    if app.demo: reason="演示模式 · 仅预览" + ("。" + reason if reason else "")
    label(window,'核对撤销目标' if undo else '核对填报内容',22,bold=True).pack(anchor='w',padx=24,pady=(16,4))
    footer=ctk.CTkFrame(window,fg_color=CARD,corner_radius=0); footer.pack(side='bottom',fill='x')
    Button(footer,'关闭预览',window.destroy,width=108).pack(side='left',padx=24,pady=16)
    window.commit_button=Button(footer,'确认撤销…' if undo else '确认提交…',lambda:commit(window),
                                kind='danger' if undo else 'primary',width=126,state='disabled' if reason else 'normal')
    window.commit_button.pack(side='right',padx=24,pady=16)
    if reason:
        label(window,reason,12,"#A83D35",True,wraplength=360,justify="left").pack(fill="x",padx=24,pady=(0,6))
    frame,text=text_area(window); frame.pack(fill='both',expand=True,padx=24,pady=(0,16))
    text.insert('end',summary+"\n\n"+inspection_text(preview,undo)); text.configure(state='disabled')
    return window
