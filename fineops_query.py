"""Ad hoc metrics. No templates, ledgers, daily stores or report state."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import datetime as dt
import math
import re
import time

from fineops_peaks import TZ
from fineops_runtime import TaskCancelled, check_cancelled, redact

STEPS = ("15s", "30s", "1m", "2m", "5m", "10m", "15m", "30m", "1h")
MAX_POINTS = 2016
FORMAT = "%Y-%m-%d %H:%M:%S"


def seconds(text):
    match = re.fullmatch(r"([1-9][0-9]{0,6})([smhd])", text.strip())
    if not match:
        raise ValueError("时长须为正整数加 s、m、h 或 d，例如 30s、15m、1h")
    return int(match[1]) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[match[2]]


def clock(stamp):
    return dt.datetime.fromtimestamp(stamp, TZ).strftime(FORMAT)


def demo_rows(data):
    names = {"cpu": "CPU", "mem": "内存", "disk": "磁盘", "inode": "Inode"}
    rows = []
    for group in ("servers", "apps"):
        for target, metrics in data[group].items():
            for name, item in metrics.items():
                value = item.get("peak")
                if value is not None and item.get("kind") not in (None, "gc"):
                    value *= 100
                rows.append(dict(target=target, metric=names.get(name, name), value=value, avg=item.get("avg"),
                                 unit="s" if item.get("kind") == "gc" else "%", source="合成示例",
                                 status="有效" if value is not None else "失败", count="—",
                                 note=item.get("reason") or "演示数据不随时间变化"))
    return rows


@dataclass(frozen=True)
class Window:
    start: int
    end: int
    step: str
    cpu: str

    @classmethod
    def parse(cls, duration, start, end, step, cpu, *, now=None):
        now = int(time.time() if now is None else now)
        if duration is not None:
            start, end = now - seconds(duration), now
        else:
            try:
                start, end = [int(dt.datetime.strptime(t.strip(), FORMAT).replace(tzinfo=TZ).timestamp())
                              for t in (start, end)]
            except (ValueError, OverflowError, OSError) as exc:
                raise ValueError("起止时间格式：年-月-日 时:分:秒（北京时间）") from exc
        if end > now or start >= end:
            raise ValueError("结束时间必须晚于起点且不能晚于现在")
        span = end - start
        if not 15 <= span <= 7 * 86400:
            raise ValueError("统计区间须为 15 秒至 7 天")
        step = step.strip()
        if step == "自动":
            step = next(s for s in STEPS if span <= MAX_POINTS * seconds(s))
        elif step not in STEPS:
            raise ValueError("查询步长请选择自动或以下值之一：" + "、".join(STEPS))
        if seconds(step) > span or span > MAX_POINTS * seconds(step):
            raise ValueError("查询步长超出区间或超过 2016 个计算点，请选择自动步长")
        cpu = cpu.strip()
        if not 30 <= seconds(cpu) <= 3600:
            raise ValueError("CPU 平均窗口须为 30 秒至 1 小时")
        return cls(start, end, step, cpu)


def _summarize(series, window, interval, percentile=None):
    """Aggregate per series first, as in the report, never sum unrelated instances."""
    stamps, values, means = set(), [], []
    incomplete = 0
    for points in series:
        samples = {t: v for t, v in points if window.start < t <= window.end and math.isfinite(v)}
        if not samples:
            incomplete += 1
            continue
        # (start, end]: the last expected point can be exactly at end.
        times = sorted(samples)
        if (times[0] - window.start > interval or window.end - times[-1] >= interval
                or any(b - a > interval for a, b in zip(times, times[1:]))):
            incomplete += 1
        stamps.update(samples)
        ordered = sorted(samples.values())
        means.append(sum(ordered) / len(ordered))
        if percentile is None:
            values.append(ordered[-1])
        else:
            pos = (len(ordered) - 1) * percentile
            lo, hi = math.floor(pos), math.ceil(pos)
            values.append(ordered[lo] + (ordered[hi] - ordered[lo]) * (pos - lo))
    if not stamps:
        return dict(status="无数据", count=0)
    return dict(status="有缺口" if incomplete else "有效", count=len(stamps),
                value=max(values), avg=max(means), first=min(stamps), last=max(stamps),
                series=len(series), incomplete=incomplete)


def query(core, client, window, cfg):
    """Query only the requested interval (start, end], without the report's 5m floor."""
    rows = []
    step = seconds(window.step)

    def prom(expr, label, note, hosts=None, ratio=False, percentile=None):
        check_cancelled()
        groups = defaultdict(list)
        error = ""
        try:
            expression = f"({expr})[{window.end - window.start}s:{window.step}]"
            for series in client.q(expression, time=window.end):
                target = series["metric"]["instance"].split(":")[0] if hosts is not None else env
                points = []
                for stamp, raw in series["values"]:
                    value = core.finite_number(raw)
                    if value is not None:
                        points.append((float(stamp), value * 100 if ratio else value))
                groups[target].append(points)
        except TaskCancelled:
            raise
        except Exception as exc:
            error = redact(str(exc)) or "查询失败"
        for target in hosts if hosts is not None else [env]:
            item = dict(target=target, metric=label, source="Prometheus", note=note,
                        unit="s" if percentile is not None else "%")
            if error:
                item.update(status="失败", note=error, count=0)
            else:
                item.update(_summarize(groups[target], window, step, percentile))
            rows.append(item)

    for env, settings in core.ENVS.items():
        hosts = [ip for ip, platform in core.SERVER_ENV.items() if platform == env]
        names = {"cpu": "CPU", "mem": "内存", "disk": "磁盘", "inode": "Inode"}
        for key, expr in core.server_metrics(env, window.cpu).items():
            note = f"每个计算点向前取 {window.cpu} 的 CPU 平均值" if key == "cpu" else "按计算点统计"
            prom(expr, names[key], note, hosts=hosts)
        for label, _, kind, template in core.APP_METRICS:
            check_cancelled()
            if template:
                expr = template.replace("{app}", f'{{target_belong_app="{settings["app"]}"}}')
                if kind == "gc":
                    pct = cfg["gc_percentile"]
                    prom(expr, f"GC · P{pct * 100:g}", "每个计算点向前累计 2 分钟 GC 时长", percentile=pct)
                else:
                    prom(expr, label, "按计算点统计", ratio=True)
                continue
            pressure = kind == "sched_pressure"
            interval = 1800 if pressure else 60
            item = dict(target=env, metric=label, unit="%", source="decision-ops" if pressure else "SkyWalking")
            try:
                if pressure:
                    raw = getattr(client.schedule_pressure(settings["group"]), "samples", [])
                    factor = 1
                    item["note"] = "最近 24 小时接口，约每 30 分钟一个点"
                else:
                    result = client.user_count_peak(settings["group"], window.start * 1000,
                                                    window.end * 1000, step=1)
                    raw = result.get("samples", [])
                    limit = cfg["conc_limit_" + env.lower()]
                    factor = 100 / limit
                    item["note"] = f"1 分钟并发人数 ÷ 承载上限 {limit}"
                points = [(t / 1000, v * factor) for t, v in raw]
                item.update(_summarize([points], window, interval))
            except TaskCancelled:
                raise
            except Exception as exc:
                item.update(status="失败", count=0, note=redact(str(exc)))
            rows.append(item)
    check_cancelled()
    return rows
