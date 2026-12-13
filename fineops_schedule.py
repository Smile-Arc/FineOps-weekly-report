"""Precise, persistent scheduling helpers for the FineOps peak collector."""
from __future__ import annotations

import datetime as dt
import re
import hashlib
import json
import threading
import xml.etree.ElementTree as ET

from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger
from croniter import croniter

TZ = dt.timezone(dt.timedelta(hours=8), name="Asia/Shanghai")
DEFAULTS = {
    "mode": "interval", "spec": "3600", "timezone": "Asia/Shanghai",
    "catch_up": True, "misfire_grace_seconds": 86400,
    "lookback_hours": 48, "delay_min": 2, "retry_count": 3, "retry_min": 5,
}
NS = "http://schemas.microsoft.com/windows/2004/02/mit/task"


def settings(cfg):
    raw = dict(cfg.get("peak_schedule", {}) or {})
    # Upgrade the previous minute-based schedule without changing its cadence.
    if "mode" not in raw and "interval_min" in raw:
        raw = {**raw, "mode": "interval", "spec": str(int(raw["interval_min"]) * 60)}
    result = {**DEFAULTS, **raw}
    if result["timezone"] != "Asia/Shanghai":
        raise ValueError("当前版本定时任务使用 Asia/Shanghai（北京时间）")
    if not isinstance(result["catch_up"], bool):
        raise ValueError("错过运行补跑选项必须为布尔值")
    for key, low, high in (("lookback_hours", 24, 168), ("delay_min", 0, 60),
                           ("retry_count", 0, 5), ("retry_min", 1, 60)):
        value = result[key]
        if isinstance(value, bool) or not re.fullmatch(r"\d+", str(value)) or not low <= int(value) <= high:
            raise ValueError(f"{key} 须为 {low}–{high} 的整数")
        result[key] = int(value)
    if result["mode"] not in {"once", "interval", "cron"}:
        raise ValueError("请选择单次、固定间隔或 Cron 定时方式")
    if result["mode"] == "once":
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", str(result["spec"])):
            raise ValueError("单次时间格式为 YYYY-MM-DD HH:MM:SS（北京时间）")
        try:
            run_at = dt.datetime.fromisoformat(result["spec"])
        except (TypeError, ValueError) as ex:
            raise ValueError("单次时间格式为 YYYY-MM-DD HH:MM:SS") from ex
        if run_at.tzinfo is None:
            run_at = run_at.replace(tzinfo=TZ)
        result["spec"] = run_at.astimezone(TZ).strftime("%Y-%m-%d %H:%M:%S")
    elif result["mode"] == "interval":
        value = str(result["spec"])
        if not re.fullmatch(r"\d+", value) or not 1 <= int(value) <= 31_536_000:
            raise ValueError("间隔须为 1–31536000 秒的整数")
        result["spec"] = str(int(value))
    else:
        result["spec"] = str(result["spec"]).strip()
        cron_trigger(result["spec"])  # fail early with a useful validation error
    return result


def _expanded_cron(expression):
    fields = expression.split()
    if len(fields) not in (5, 6, 7):
        raise ValueError("Cron 使用 5 段 分 时 日 月 周；6 段 秒 分 时 日 月 周；7 段 秒 分 时 日 月 周 年")
    has_seconds = len(fields) == 6 or len(fields) == 7
    has_year = len(fields) == 7
    try:
        expanded, _ = croniter.expand(expression, strict=True,
                                      second_at_beginning=has_seconds)
        if not croniter.is_valid(expression, strict=True,
                                 second_at_beginning=has_seconds):
            raise ValueError("字段取值或日期组合无效")
    except (ValueError, KeyError, TypeError) as ex:
        raise ValueError(f"Cron 表达式无效：{ex}") from ex
    # croniter's expanded order is minute/hour/day/month/weekday/[second]/[year].
    if has_seconds:
        minute, hour, day, month, weekday, second = expanded[:6]
    else:
        minute, hour, day, month, weekday = expanded[:5]
        second = [0]
    year = expanded[6] if has_year else "*"
    fields_to_check = [minute, hour, day, month, weekday, second, year]
    fields_to_check = ["*" if value == ["*"] else value for value in fields_to_check]
    minute, hour, day, month, weekday, second, year = fields_to_check
    for value in fields_to_check:
        if value == "*":
            continue
        if not isinstance(value, list) or any(not isinstance(item, int) for item in value):
            raise ValueError("Cron 仅支持数字、*、范围、列表和步长；请检查 L/W/# 等扩展字段")
    return minute, hour, day, month, weekday, second, year


def cron_trigger(expression):
    minute, hour, day, month, weekday, second, year = _expanded_cron(expression)
    def field(values):
        return "*" if values == "*" else ",".join(str(item) for item in values)
    def aps_weekdays(values):
        if values == "*":
            return "*"
        # Standard cron numbers Sunday as 0; APScheduler numbers Monday as 0.
        return ",".join(str((item - 1) % 7) for item in values)
    # croniter follows traditional crontab's DOM/DOW OR rule; represent that
    # explicitly because APScheduler CronTrigger normally intersects fields.
    both_days_constrained = day != "*" and weekday != "*"
    common = {"minute": field(minute), "hour": field(hour), "month": field(month),
              "year": field(year), "second": field(second), "timezone": TZ}
    if both_days_constrained:
        return OrTrigger([
            CronTrigger(**common, day=field(day)),
            CronTrigger(**common, day_of_week=aps_weekdays(weekday)),
        ])
    return CronTrigger(**common, day=field(day), day_of_week=aps_weekdays(weekday))


def trigger_for(plan, now=None):
    plan = settings({"peak_schedule": plan})
    now = (now or dt.datetime.now(TZ)).astimezone(TZ)
    if plan["mode"] == "once":
        run_at = dt.datetime.strptime(plan["spec"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
        return DateTrigger(run_date=run_at, timezone=TZ)
    if plan["mode"] == "interval":
        return IntervalTrigger(seconds=int(plan["spec"]), start_date=now + dt.timedelta(seconds=int(plan["spec"])), timezone=TZ)
    return cron_trigger(plan["spec"])


def next_runs(plan, count=5, now=None):
    now = (now or dt.datetime.now(TZ)).astimezone(TZ)
    plan = settings({"peak_schedule": plan})
    if plan["mode"] == "once":
        one_time = dt.datetime.strptime(plan["spec"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
        if one_time <= now:
            raise ValueError("单次运行时间必须晚于当前北京时间")
    trigger = trigger_for(plan, now)
    result = []
    previous = None
    for _ in range(count):
        following = trigger.get_next_fire_time(previous, now)
        if following is None:
            break
        result.append(following.astimezone(TZ))
        previous, now = following, following + dt.timedelta(microseconds=1)
        if plan["mode"] == "once":
            break
    if not result:
        raise ValueError("该计划没有未来运行时间，请检查 Cron 日期和年份")
    return result


def task_xml(command, arguments, user, working_directory, delay_min=1, catch_up=True):
    """Register a quiet, current-user daemon at logon; it owns persistent APS jobs."""
    if isinstance(delay_min, bool) or not re.fullmatch(r"\d+", str(delay_min)) or not 0 <= int(delay_min) <= 60:
        raise ValueError("登录后启动延迟须为 0–60 分钟")
    ET.register_namespace("", NS)
    def node(parent, name, value=None):
        child = ET.SubElement(parent, "{" + NS + "}" + name)
        if value is not None:
            child.text = str(value).lower() if isinstance(value, bool) else str(value)
        return child
    task = ET.Element("{" + NS + "}Task", {"version": "1.2"})
    triggers = node(task, "Triggers")
    logon = node(triggers, "LogonTrigger")
    node(logon, "Enabled", True)
    node(logon, "UserId", user)
    if int(delay_min):
        node(logon, "Delay", f"PT{int(delay_min)}M")
    principals = node(task, "Principals")
    principal = node(principals, "Principal"); principal.set("id", "Author")
    node(principal, "UserId", user)
    node(principal, "LogonType", "InteractiveToken")
    node(principal, "RunLevel", "LeastPrivilege")
    options = node(task, "Settings")
    for key, value in (("MultipleInstancesPolicy", "IgnoreNew"), ("DisallowStartIfOnBatteries", False),
                       ("StopIfGoingOnBatteries", False), ("StartWhenAvailable", bool(catch_up)),
                       ("WakeToRun", False), ("ExecutionTimeLimit", "PT0S")):
        node(options, key, value)
    retry = node(options, "RestartOnFailure")
    node(retry, "Interval", "PT1M")
    node(retry, "Count", 3)
    actions = node(task, "Actions"); actions.set("Context", "Author")
    execute = node(actions, "Exec")
    node(execute, "Command", command)
    node(execute, "Arguments", arguments)
    node(execute, "WorkingDirectory", working_directory)
    return '<?xml version="1.0" encoding="UTF-16"?>\n' + ET.tostring(task, encoding="unicode")


def job_store_url(directory):
    """Build a SQLAlchemy SQLite URL that safely handles Windows paths/spaces."""
    from sqlalchemy.engine import URL
    from pathlib import Path
    return URL.create("sqlite", database=str(Path(directory) / "scheduler.sqlite"))


def plan_signature(cfg):
    plan = settings(cfg)
    plan.pop("once_completed", None)
    return json.dumps({"enabled": bool(cfg.get("autostart_enabled")), "plan": plan},
                      ensure_ascii=False, sort_keys=True)


class PersistentSchedule:
    """Keep the base cadence and one bounded retry chain in the persistent store.

    Completion belongs to this state file, not the user's editable configuration.
    Startup reconciles existing jobs without replacing their next-run timestamps.
    """
    PREFIX = "fineops-peak-"

    def __init__(self, scheduler, job, load_config, save_state, log, state=None, now=None):
        self.scheduler, self.job = scheduler, job
        self.load_config, self.save_state, self.log = load_config, save_state, log
        self.state = dict(state or {})
        self.now = now or (lambda: dt.datetime.now(TZ))
        self.lock = threading.RLock()
        self.awaiting_once = False
        self.config_unavailable = False
        self.active_plan = None

    def ids(self, signature):
        base = self.PREFIX + hashlib.sha256(signature.encode()).hexdigest()[:20]
        return base, base + "-retry"

    def remove(self, job_id):
        from apscheduler.jobstores.base import JobLookupError
        try:
            self.scheduler.remove_job(job_id)
        except JobLookupError:
            pass

    def add(self, job_id, trigger, plan, signature):
        self.scheduler.add_job(self.job, trigger, id=job_id, replace_existing=True,
                               kwargs={"expected_signature": signature},
                               misfire_grace_time=86400 if plan["catch_up"] else 1)

    def persist(self):
        self.save_state(dict(self.state))

    def sync(self):
        """True runs, False stops explicitly, None pauses until a valid read."""
        with self.lock:
            try:
                cfg = self.load_config()
                if cfg.get("_config_error"):
                    raise ValueError("配置读取失败")
                plan = settings(cfg)
                signature = plan_signature(cfg)
            except (OSError, ValueError, TypeError):
                if not self.config_unavailable:
                    self.log("[定时统计] 无法读取有效配置，保留原计划和重试记录，5 秒后重读")
                self.config_unavailable = True
                return None
            if self.config_unavailable:
                self.log("[定时统计] 配置读取已恢复")
                self.config_unavailable = False
            self.active_plan = plan
            main_id, retry_id = self.ids(signature)
            if self.state.get("peak_schedule_signature") != signature:
                for item in self.scheduler.get_jobs():
                    if item.id.startswith(self.PREFIX):
                        self.remove(item.id)
                self.state = {"peak_schedule_signature": signature, "retry_attempts": 0,
                              "once_completed": bool(plan.get("once_completed", False))}
                self.awaiting_once = False
                self.persist()
                self.log("[定时统计] 已加载北京时间任务：" + plan["mode"] + " · " + plan["spec"])
            if not cfg.get("autostart_enabled"):
                self.remove(main_id)
                self.remove(retry_id)
                return False
            if plan["mode"] == "once" and self.state.get("once_completed"):
                self.remove(main_id)
                self.remove(retry_id)
                return True
            # Date jobs disappear from the job store before their function ends.
            # Keep this process's intent until its execution event arrives. On
            # process restart, reconcile the persisted jobs afresh.
            if plan["mode"] == "once" and self.awaiting_once:
                return True
            if self.scheduler.get_job(main_id) or self.scheduler.get_job(retry_id):
                self.awaiting_once = plan["mode"] == "once"
                return True
            if plan["mode"] == "once":
                fire = dt.datetime.strptime(plan["spec"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)
                if (self.now() - fire).total_seconds() > (86400 if plan["catch_up"] else 1):
                    self.state["once_completed"] = True
                    self.persist()
                    self.log("[定时统计] 单次任务超过补跑时限，已跳过")
                    return True
            self.add(main_id, trigger_for(plan, self.now()), plan, signature)
            self.awaiting_once = plan["mode"] == "once"
            return True

    def on_event(self, event):
        from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MISSED
        with self.lock:
            # Finish the active job even if its configuration file is temporarily unreadable.
            signature = self.state.get("peak_schedule_signature")
            plan = self.active_plan
            if not signature or plan is None:
                return
            main_id, retry_id = self.ids(signature)
            if event.job_id not in (main_id, retry_id):
                return
            if event.code == EVENT_JOB_MISSED:
                self.log("[定时统计] 任务超过补跑时限，已跳过")
                if plan["mode"] == "once":
                    self.state["once_completed"] = True
                self.state["retry_attempts"] = 0
            elif event.code == EVENT_JOB_ERROR:
                self.log("[定时统计] 调度任务失败：" + str(event.exception))
                # A failing regular run does not create a second retry chain.
                if event.job_id == main_id and self.scheduler.get_job(retry_id):
                    return
                attempts = self.state.get("retry_attempts", 0) if event.job_id == retry_id else 0
                if attempts < plan["retry_count"]:
                    self.state["retry_attempts"] = attempts + 1
                    fire = self.now() + dt.timedelta(minutes=plan["retry_min"])
                    self.add(retry_id, DateTrigger(run_date=fire, timezone=TZ), plan, signature)
                    self.log(f"[定时统计] 将在 {fire:%Y-%m-%d %H:%M:%S} 重试（{attempts+1}/{plan['retry_count']}）")
                else:
                    self.state["retry_attempts"] = 0
                    if plan["mode"] == "once":
                        self.state["once_completed"] = True
            else:
                self.remove(retry_id)
                self.state["retry_attempts"] = 0
                if plan["mode"] == "once":
                    self.state["once_completed"] = True
            self.persist()
