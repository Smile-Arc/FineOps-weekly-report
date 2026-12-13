import datetime as dt
import json
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

import test_support  # isolated default application state
import fineops_runtime as runtime
import weekly_load_report as app


def response(payload=None, status=200, content_type="application/json"):
    return status, {"Content-Type": content_type}, json.dumps(payload or {}).encode()


class NetworkTests(unittest.TestCase):
    def client(self):
        return app.FineOps({"host": "https://example.invalid", "username": "test",
                            "password": "test-password", "request_attempts": 3,
                            "request_timeout": 12}, logfn=lambda _: None)

    def test_session_timeout_identifies_endpoint_without_query(self):
        session = app.HttpSession()
        session.op.open = Mock(side_effect=urllib.error.URLError("sensitive text"))
        with self.assertRaises(app.NetError) as raised:
            session.request("GET", "https://example.invalid/metrics?token=secret")
        self.assertIn("GET /metrics", str(raised.exception))
        self.assertNotIn("secret", str(raised.exception))
        self.assertNotIn("sensitive text", str(raised.exception))

    @patch.object(app, "interruptible_wait")
    def test_timeout_and_temporary_http_errors_have_bounded_retries(self, wait):
        client = self.client()
        client.s.request = Mock(side_effect=[app.NetError("timeout"),
                                             response(status=503), response({"ok": True})])
        self.assertEqual(client._req("GET", client.base + "/metric", timeout=180)[0], 200)
        self.assertEqual(client.s.request.call_count, 3)
        self.assertEqual(client.s.request.call_args.kwargs["timeout"], 12)
        self.assertEqual(wait.call_count, 2)
        client.s.request = Mock(side_effect=app.NetError("timeout"))
        with self.assertRaises(app.NetError):
            client._req("GET", client.base + "/metric")
        self.assertEqual(client.s.request.call_count, 3)

    def test_expired_session_relogs_once_preserving_project_and_auth_difference(self):
        client = self.client()
        client.token = "old-token"
        client.s.add_cookie("ops_auth_token", "old-cookie", "example.invalid")
        client.s.add_cookie("opsClusterID", "project-A", "example.invalid")
        client.s.request = Mock(side_effect=[response(status=401),
            response({"data": {"accessToken": "new-token"}}), response({"data": []})])
        client.request("GET", client.base + "/ops/decision/ops/config/clusters", headers=client._auth)
        calls = client.s.request.call_args_list
        self.assertEqual(calls[-1].kwargs["headers"]["Authorization"], "Bearer new-token")
        self.assertEqual([c.value for c in client.s.jar if c.name == "opsClusterID"], ["project-A"])
        self.assertFalse(any(c.name == "ops_auth_token" for c in client.s.jar))
        client.s.request.reset_mock(side_effect=True)
        client.s.request.return_value = response({"data": []})
        client.request("POST", client.base + "/skywalking_oap/query/metrics/service")
        self.assertNotIn("headers", client.s.request.call_args.kwargs)

    def test_failed_reauthentication_and_permission_error_are_explicit(self):
        client = self.client()
        client.token = "token"
        client.s.request = Mock(side_effect=[response(status=401),
            response({"data": {"accessToken": "new-token"}}), response(status=401)])
        with self.assertRaisesRegex(RuntimeError, "重新登录后鉴权仍失效"):
            client.request("GET", client.base + "/metric")
        client.s.request = Mock(return_value=response({"errorCode": "business"}, 403))
        with self.assertRaisesRegex(RuntimeError, "没有访问权限"):
            client.request("GET", client.base + "/metric")
        self.assertEqual(client.s.request.call_count, 1)

    def test_non_json_does_not_echo_server_response(self):
        client = self.client()
        with self.assertRaisesRegex(RuntimeError, "无效 JSON") as raised:
            client.json_of(200, {}, b"<html>password=server-secret</html>")
        self.assertNotIn("server-secret", str(raised.exception))


class NumericAndTimeTests(unittest.TestCase):
    def test_nonfinite_missing_and_real_zero_remain_distinct(self):
        client = app.FineOps({"host": "https://example.invalid"})
        self.assertEqual(client.one([{"value": [0, "0"]}]), 0)
        for value in ["NaN", "+Inf", "-Inf", None, "broken"]:
            self.assertIsNone(client.one([{"value": [0, value]}]))
            self.assertIsNone(app._as_int(value))
        self.assertIsNone(client.one([]))

    def test_pressure_string_values_are_compared_numerically(self):
        client = app.FineOps({"host": "https://example.invalid"})
        client.project_id = Mock(return_value="project")
        client.request = Mock(return_value=response({"data": {"values": [
            {"value": [1, "9"]}, {"value": [2, "80"]}, {"value": [3, "NaN"]},
            {"value": [4, "0"]}]}}))
        self.assertEqual(client.schedule_pressure("group"), (80, 3, 1, 4))

    def test_skywalking_uses_requested_year_timezone_and_range(self):
        client = app.FineOps({"host": "https://example.invalid"})
        start = int(app.report_timestamp(dt.datetime(2025, 12, 31)) * 1000)
        end = int(app.report_timestamp(dt.datetime(2026, 1, 1, 23, 59, 59)) * 1000)
        client.request = Mock(return_value=response({"data": [
            {"date": "08:00 12-31", "value": "9"},
            {"date": "08:00 01-01", "value": "80"},
            {"date": "08:00 01-02", "value": "999"},
            {"date": "10:00 01-01", "value": "NaN"}]}))
        info = client.user_count_peak("group", start, end)
        self.assertEqual(info["max"], 80)
        self.assertEqual(info["n"], 2)
        self.assertEqual(app.report_datetime(info["first_ms"] / 1000), dt.datetime(2025, 12, 31, 8))
        self.assertEqual(app.report_timestamp(dt.datetime(1970, 1, 1, 8)), 0)

    def test_store_preserves_zero_max_and_marks_cross_boundary(self):
        store = {}
        app.store_daily_max(store, "2026-12-01", {"BI": 0}, "2026-12-01T09:00:00+08:00")
        app.store_daily_max(store, "2026-12-02", {"BI": 70}, "2026-12-02T09:00:00+08:00")
        app.store_daily_max(store, "2026-12-02", {"BI": float("nan")}, "2026-12-02T10:00:00+08:00")
        cov = app.store_coverage(store, dt.datetime(2026, 12, 1), dt.datetime(2026, 12, 2, 23, 59, 59))
        self.assertEqual(cov["BI"]["max_loose"], 0)
        self.assertEqual(cov["BI"]["max_strict"], 70)
        self.assertEqual(cov["FR"]["n_days"], 0)

    def test_monthly_partial_failure_preserves_successful_month(self):
        client = app.FineOps({"host": "https://example.invalid"})
        start = int(app.report_timestamp(dt.datetime(2025, 12, 31)) * 1000)
        end = int(app.report_timestamp(dt.datetime(2026, 1, 1, 23, 59, 59)) * 1000)
        client.request = Mock(side_effect=[response({"data": [
            {"date": "09:00 12-31", "value": "70"}]}), app.NetError("January timeout")])
        result = client.user_count_peak_history("group", start, end)
        self.assertEqual(result["max"], 70)
        self.assertEqual(result["n"], 1)
        self.assertEqual(result["months"], ["2025-12", "2026-01"])
        self.assertIn("2026-01", result["errors"][0])

    def test_corrupt_store_is_never_silently_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pressure.json"
            path.write_text("{broken", encoding="utf-8")
            with patch.object(app, "PRESSURE_FILE", str(path)):
                with self.assertRaisesRegex(RuntimeError, "损坏或不可读"):
                    app.load_pressure_store()
            self.assertEqual(path.read_text(encoding="utf-8"), "{broken")


class FakeSource:
    cfg = {}
    one = app.FineOps.one

    def peak_by(self, expr, start, end, by="instance"):
        if "jvm_code_cache" in expr:
            raise RuntimeError("GET /ops/prometheus/api/v1/query: HTTP 503")
        if by is None:
            return [{"value": [end, "0"]}]
        return [{"metric": {"instance": ip + ":9100"}, "value": [end, "0"]}
                for ip in app.SERVER_ENV]

    def mean_by(self, expr, start, end, by="instance"):
        return self.peak_by(expr, start, end, by)

    def pct(self, *args, **kwargs):
        return [{"value": [0, "NaN"]}]

    def schedule_pressure(self, group):
        return 70, 1, 0, 1

    def user_count_peak(self, *args):
        raise RuntimeError("SkyWalking real-time timeout")

    def user_count_peak_history(self, *args):
        return {"max": 60, "when": "12:00 12-01", "n": 1}


class ConcurrentCoverageTests(unittest.TestCase):
    def metric(self, minutes, local=(), history=None, value=30):
        start = int(app.report_timestamp(dt.datetime(2026, 12, 5, 23)))
        def rows(offsets):
            return [[(start + offset*60)*1000, value if 0 <= offset <= 120 else 999] for offset in offsets]
        source = FakeSource()
        points = rows(minutes)
        source.user_count_peak = Mock(return_value={"samples": points, "n": len(points),
            "max": max((v for _, v in points), default=None), "clamped": not minutes or min(minutes) > 15})
        source.user_count_peak_history = Mock(return_value={"max": history, "n": int(history is not None)})
        store = {}
        app.peaks.merge_samples(store, 'BI', rows(local), '2026-12-06T01:00:00+08:00', 1800)
        before = json.dumps(store)
        with patch.object(app, 'log'), patch.object(app, 'load_pressure_store', return_value={}), \
                patch.object(app, 'load_usercnt_store', return_value=store):
            result = app.collect(source, start, start + 7200, {'BI': 300, 'FR': 200}, '5m', .99)
        self.assertEqual(json.dumps(store), before)
        return result['apps']['BI']['并发用户峰值占比']

    def test_complete_zero_and_outside_peak_clipping(self):
        result = self.metric([150, 120, 90, 60, 30, 30, 0, -10], value=0)
        self.assertEqual(result['peak'], 0)
        self.assertEqual(result['status'], 'ok')
        self.assertIn('5 点', result['reason'])

    def test_leading_trailing_and_internal_gaps_keep_peak(self):
        for points in ([20, 30, 60, 90, 120], [0, 30, 60], [0, 30, 90, 120]):
            with self.subTest(points=points):
                result = self.metric(points, history=60)
                self.assertEqual(result['status'], 'partial')
                self.assertEqual(result['peak'], .2)
                self.assertIn('覆盖缺口', result['reason'])
                self.assertIn('3 小时', result['reason'])

    def test_local_points_can_complete_online_coverage_without_writing(self):
        result = self.metric([60, 120], local=[0, 30, 90])
        self.assertEqual(result['status'], 'ok')
        self.assertNotIn('缺口', result['reason'])
        self.assertEqual(self.metric([], local=[0, 30, 60, 90, 120])['status'], 'ok')

    def test_history_alone_is_partial_and_no_data_is_missing(self):
        result = self.metric([], history=0)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['peak'], 0)
        self.assertIn('无有效时间点', result['reason'])
        empty = self.metric([])
        self.assertEqual(empty['status'], 'missing')
        self.assertIsNone(empty['peak'])


class CollectionTests(unittest.TestCase):
    @patch.object(app, "log")
    @patch.object(app, "load_usercnt_store", return_value={})
    @patch.object(app, "load_pressure_store", return_value={})
    def test_partial_failures_preserve_success_and_units(self, *_):
        start = int(app.report_timestamp(dt.datetime(2026, 12, 1)))
        end = int(app.report_timestamp(dt.datetime(2026, 12, 7, 23, 59, 59)))
        with patch.object(app.time, "time", return_value=end - 100):
            result = app.collect(FakeSource(), start, end, {"BI": 300, "FR": 200}, "5m", .99)
        self.assertEqual(result["servers"][next(iter(app.SERVER_ENV))]["cpu"]["status"], "ok")
        bi = result["apps"]["BI"]
        self.assertEqual(bi["工程磁盘使用率"]["peak"], 0)
        self.assertEqual(bi["工程磁盘使用率"]["status"], "ok")
        self.assertEqual(bi["CodeCache 使用率"]["status"], "error")
        self.assertIsNone(bi["CodeCache 使用率"]["peak"])
        self.assertAlmostEqual(bi["调度压力百分比"]["peak"], .7)
        self.assertAlmostEqual(bi["并发用户峰值占比"]["peak"], .2)
        self.assertEqual(bi["并发用户峰值占比"]["status"], "partial")
        self.assertEqual(bi["并发用户峰值占比"]["source"], "历史分析")
        self.assertIsNone(bi["2 分钟 GC 时长（单位：s）"]["peak"])
        self.assertEqual(bi["2 分钟 GC 时长（单位：s）"]["status"], "missing")
        self.assertEqual(result["metadata"]["gc_step"], "2m")
        self.assertTrue(result["issues"])

    def test_cancellation_propagates_and_input_validation_precedes_requests(self):
        event = threading.Event()
        event.set()
        source = Mock()
        with runtime.cancellation(threading.Event()):
            with self.assertRaisesRegex(ValueError, "必须晚于"):
                app.collect(source, 2, 1, {"BI": 300, "FR": 200}, "5m", .99)
        with self.assertRaises(runtime.TaskCancelled), runtime.cancellation(event):
            app.collect(source, 1, 2, {"BI": 300, "FR": 200}, "5m", .99)
        source.peak_by.assert_not_called()

    @patch.object(app, "log")
    def test_cancellation_during_partial_collection_is_not_swallowed(self, _):
        source = FakeSource()
        source.peak_by = Mock(side_effect=runtime.TaskCancelled("cancel"))
        with self.assertRaises(runtime.TaskCancelled):
            app.collect(source, 1, 86400, {"BI": 300, "FR": 200}, "5m", .99)

    @patch.object(app, "log")
    def test_daily_partial_failure_and_atomic_persistence(self, _):
        with tempfile.TemporaryDirectory() as tmp:
            pp, up = str(Path(tmp) / "p.json"), str(Path(tmp) / "u.json")
            source = FakeSource()
            source.schedule_pressure = Mock(side_effect=[RuntimeError("decision timeout"), (0, 1, 1, 2)])
            with patch.object(app, "PRESSURE_FILE", pp), patch.object(app, "USERCNT_FILE", up):
                merged = app.collect_daily(source, {"feishu_enable": False})
            self.assertIn("调度压力/BI: decision timeout", merged.failures)
            self.assertIsNone(merged["BI"])
            self.assertEqual(merged["FR"], 0)
            self.assertTrue(Path(pp).is_file())
            self.assertTrue(Path(up).is_file())
            self.assertNotIn("NaN", Path(pp).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
